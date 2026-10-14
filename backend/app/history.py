"""Download History & Duplicate Registry Engine (OWASP ASVS v4.0.3).

Provides a local, thread-safe SQLite-backed registry to track downloaded YouTube videos.
Stores:
- canonical video_id
- download mode ('video' / 'mp3')
- destination file_path
- cryptographic sha256_hash of the output file
- video title
- completion timestamp

Allows instant duplicate detection during URL extraction and prevents redundant re-downloads.
"""

from __future__ import annotations

import hashlib
import logging
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from backend.app.config import settings

logger = logging.getLogger("yt_downloader.history")


def compute_file_sha256(file_path: Path | str, chunk_size: int = 65536) -> Optional[str]:
    """Compute cryptographic SHA-256 digest of a local file in bounded chunks.

    Args:
        file_path: Path to target file.
        chunk_size: Read buffer size in bytes (default 64 KB).

    Returns:
        Hexadecimal SHA-256 string, or None if file does not exist or cannot be read.
    """
    p = Path(file_path)
    if not p.is_file():
        return None

    sha256 = hashlib.sha256()
    try:
        with open(p, "rb") as f:
            while chunk := f.read(chunk_size):
                sha256.update(chunk)
        return sha256.hexdigest()
    except OSError as err:
        logger.warning("Could not calculate SHA-256 for file '%s': %s", p, err)
        return None


class DownloadHistoryManager:
    """Thread-safe SQLite database manager for tracking downloaded videos and duplicate detection."""

    def __init__(self, db_path: Optional[Path | str] = None) -> None:
        """Initialize database connection and ensure schema existence."""
        if db_path is None:
            data_dir = settings.BASE_DIR / "data"
            data_dir.mkdir(parents=True, exist_ok=True)
            self._db_path = data_dir / "history.db"
        else:
            self._db_path = Path(db_path)
            self._db_path.parent.mkdir(parents=True, exist_ok=True)

        self._lock = threading.RLock()
        self._init_db()

    def _get_connection(self) -> sqlite3.Connection:
        """Create a new SQLite connection with foreign keys and WAL mode."""
        conn = sqlite3.connect(
            str(self._db_path),
            timeout=10.0,
            check_same_thread=False,
        )
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        return conn

    def _init_db(self) -> None:
        """Create database tables and indexes if they do not exist."""
        with self._lock:
            with self._get_connection() as conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS download_history (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        video_id TEXT NOT NULL,
                        mode TEXT NOT NULL,
                        file_path TEXT NOT NULL,
                        sha256_hash TEXT,
                        title TEXT,
                        timestamp REAL NOT NULL
                    );
                    """
                )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_history_video_id ON download_history(video_id);"
                )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_history_timestamp ON download_history(timestamp);"
                )
                conn.commit()

    def record_download(
        self,
        video_id: str,
        mode: str,
        file_path: str,
        sha256_hash: Optional[str] = None,
        title: Optional[str] = None,
        timestamp: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Record or update a completed download in the history registry.

        Args:
            video_id: Standard 11-char canonical YouTube video ID.
            mode: Download format ('video' or 'mp3').
            file_path: Output filesystem destination.
            sha256_hash: Optional pre-calculated file hash (computed if omitted).
            title: Optional video title.
            timestamp: Epoch completion time (defaults to time.time()).

        Returns:
            Dictionary representation of the saved record.
        """
        clean_vid = video_id.strip()
        clean_mode = mode.strip().lower()
        clean_path = str(file_path).strip()
        ts = timestamp if timestamp is not None else time.time()

        # Compute SHA-256 hash if not explicitly provided
        final_hash = sha256_hash
        if not final_hash and clean_path:
            final_hash = compute_file_sha256(clean_path)

        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.execute(
                    """
                    INSERT INTO download_history (video_id, mode, file_path, sha256_hash, title, timestamp)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (clean_vid, clean_mode, clean_path, final_hash, title, ts),
                )
                record_id = cursor.lastrowid
                conn.commit()

        logger.info(
            "Registered download in history: video_id=%s, mode=%s, path=%s",
            clean_vid,
            clean_mode,
            clean_path,
        )

        return {
            "id": record_id,
            "video_id": clean_vid,
            "mode": clean_mode,
            "file_path": clean_path,
            "sha256_hash": final_hash,
            "title": title,
            "timestamp": ts,
        }

    def is_downloaded(self, video_id: str, mode: Optional[str] = None) -> bool:
        """Check if a video ID has already been successfully downloaded.

        Args:
            video_id: Standard 11-char YouTube video ID.
            mode: Optional filter by mode ('video' or 'mp3').

        Returns:
            True if video_id is present in history, False otherwise.
        """
        clean_vid = video_id.strip()
        with self._lock:
            with self._get_connection() as conn:
                if mode:
                    clean_mode = mode.strip().lower()
                    cursor = conn.execute(
                        "SELECT 1 FROM download_history WHERE video_id = ? AND mode = ? LIMIT 1;",
                        (clean_vid, clean_mode),
                    )
                else:
                    cursor = conn.execute(
                        "SELECT 1 FROM download_history WHERE video_id = ? LIMIT 1;",
                        (clean_vid,),
                    )
                return cursor.fetchone() is not None

    def get_record(self, video_id: str, mode: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """Retrieve the most recent download record for a video ID.

        Args:
            video_id: YouTube video ID.
            mode: Optional mode filter.

        Returns:
            Record dictionary or None.
        """
        clean_vid = video_id.strip()
        with self._lock:
            with self._get_connection() as conn:
                if mode:
                    clean_mode = mode.strip().lower()
                    cursor = conn.execute(
                        """
                        SELECT id, video_id, mode, file_path, sha256_hash, title, timestamp
                        FROM download_history
                        WHERE video_id = ? AND mode = ?
                        ORDER BY timestamp DESC
                        LIMIT 1;
                        """,
                        (clean_vid, clean_mode),
                    )
                else:
                    cursor = conn.execute(
                        """
                        SELECT id, video_id, mode, file_path, sha256_hash, title, timestamp
                        FROM download_history
                        WHERE video_id = ?
                        ORDER BY timestamp DESC
                        LIMIT 1;
                        """,
                        (clean_vid,),
                    )
                row = cursor.fetchone()
                if row:
                    return dict(row)
                return None

    def get_history(self, limit: int = 100, offset: int = 0) -> List[Dict[str, Any]]:
        """Query historical download records ordered chronologically descending."""
        bounded_limit = min(500, max(1, limit))
        bounded_offset = max(0, offset)

        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.execute(
                    """
                    SELECT id, video_id, mode, file_path, sha256_hash, title, timestamp
                    FROM download_history
                    ORDER BY timestamp DESC
                    LIMIT ? OFFSET ?;
                    """,
                    (bounded_limit, bounded_offset),
                )
                return [dict(row) for row in cursor.fetchall()]

    def delete_record(self, video_id: str) -> bool:
        """Delete historical records for a video ID."""
        clean_vid = video_id.strip()
        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.execute(
                    "DELETE FROM download_history WHERE video_id = ?;",
                    (clean_vid,),
                )
                conn.commit()
                return cursor.rowcount > 0

    def clear_history(self) -> None:
        """Purge all download history records."""
        with self._lock:
            with self._get_connection() as conn:
                conn.execute("DELETE FROM download_history;")
                conn.commit()
        logger.info("Purged all entries from download history registry.")

    def backup_and_encrypt(self, enc_path: Optional[Path | str] = None) -> Path:
        """Safely snapshot SQLite database and encrypt with AES-256-GCM (OWASP ASVS Level 2).

        Args:
            enc_path: Output encrypted backup file path (default: history.db.enc).

        Returns:
            Resolved Path to the encrypted file.
        """
        from backend.app.crypto_store import crypto_store

        with self._lock:
            return crypto_store.backup_and_encrypt_database(self._db_path, enc_path)

    def restore_from_encrypted(self, enc_path: Path | str) -> None:
        """Verify AES-256-GCM integrity tag and restore SQLite database from backup.

        Args:
            enc_path: Path to the encrypted backup file.

        Raises:
            TamperError: If encrypted backup was altered or fails GCM tag authentication.
        """
        from backend.app.crypto_store import crypto_store

        with self._lock:
            crypto_store.restore_encrypted_database(enc_path, self._db_path)


# Singleton registry instance for desktop backend
history_manager = DownloadHistoryManager()

