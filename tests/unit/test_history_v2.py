import os
import tempfile
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

from backend.app.history import DownloadHistoryManager
from backend.app.server import create_app, Settings


@pytest.fixture
def temp_history_db(tmp_path: Path):
    db_file = tmp_path / "test_history.db"
    mgr = DownloadHistoryManager(db_path=db_file)
    return mgr, db_file


def test_history_crud_and_duplicates(temp_history_db, tmp_path: Path):
    mgr, db_file = temp_history_db

    # Create dummy media file to test file_exists
    media_file = tmp_path / "sample_video.mp4"
    media_file.write_bytes(b"12345")

    # Add record
    rec = mgr.add_record(
        url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        video_id="dQw4w9WgXcQ",
        title="Never Gonna Give You Up",
        download_format="mp4",
        quality="1080p",
        file_path=str(media_file),
        file_size=5,
    )
    rec_id = rec["id"]
    assert rec_id > 0

    # Check duplicate by URL
    dup1 = mgr.check_duplicate("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
    assert dup1["is_duplicate"] is True
    assert dup1["existing"]["video_id"] == "dQw4w9WgXcQ"
    assert dup1["existing"]["file_exists"] is True

    # Check duplicate by short URL
    dup2 = mgr.check_duplicate("https://youtu.be/dQw4w9WgXcQ")
    assert dup2["is_duplicate"] is True

    # Check duplicate for non-existing URL
    dup3 = mgr.check_duplicate("https://www.youtube.com/watch?v=other123456")
    assert dup3["is_duplicate"] is False
    assert dup3["existing"] is None

    # List history
    history = mgr.list_history()
    assert len(history) == 1
    assert history[0]["title"] == "Never Gonna Give You Up"
    assert history[0]["file_exists"] is True

    # Search history
    found = mgr.list_history(search="Never")
    assert len(found) == 1
    not_found = mgr.list_history(search="Nonexistent")
    assert len(not_found) == 0

    # Delete record
    deleted = mgr.delete_record(rec_id)
    assert deleted is True
    assert len(mgr.list_history()) == 0


def test_history_api_endpoints(tmp_path: Path):
    from backend.app.history import history_manager
    history_manager.clear_history()

    test_token = "test-history-token"
    app_settings = Settings(
        APP_NAME="Test YT Downloader",
        HOST="127.0.0.1",
        PORT=8000,
        SESSION_TOKEN=test_token,
    )
    app = create_app(
        session_token=test_token,
        app_settings=app_settings,
        allowed_download_roots=[tmp_path],
    )
    client = TestClient(app)

    # 1. Test duplicate check (empty)
    res = client.post(
        "/api/history/check-duplicate",
        headers={"X-App-Token": test_token},
        json={"url": "https://www.youtube.com/watch?v=testvid1234"},
    )
    assert res.status_code == 200
    assert res.json()["is_duplicate"] is False

    # 2. Add item directly via history_manager
    from backend.app.history import history_manager
    rec = history_manager.add_record(
        url="https://www.youtube.com/watch?v=testvid1234",
        video_id="testvid1234",
        title="Test API Title",
        download_format="mp3",
        quality="320",
        file_path=str(tmp_path / "test.mp3"),
        file_size=1024,
    )
    rec_id = rec["id"]

    # 3. Test duplicate check (hit)
    res2 = client.post(
        "/api/history/check-duplicate",
        headers={"X-App-Token": test_token},
        json={"url": "https://youtu.be/testvid1234"},
    )
    assert res2.status_code == 200
    assert res2.json()["is_duplicate"] is True
    assert res2.json()["existing"]["title"] == "Test API Title"

    # 4. GET /api/history
    res3 = client.get("/api/history?search=Test", headers={"X-App-Token": test_token})
    assert res3.status_code == 200
    data = res3.json()
    assert "records" in data
    assert data["count"] >= 1
    assert len(data["records"]) >= 1

    # 5. DELETE /api/history/{id}
    res4 = client.delete(f"/api/history/{rec_id}", headers={"X-App-Token": test_token})
    assert res4.status_code == 200
    assert res4.json()["success"] is True
