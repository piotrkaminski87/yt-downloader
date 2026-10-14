"""Unit Tests for Bulk URL Sanitizer (OWASP ASVS v4.0.3 V5.1).

Verifies:
- Linear-time extraction from messy multi-line text (chat logs, emojis, HTML, markdown)
- Canonical normalization and tracking query parameter stripping
- Deduplication with preservation of first-seen order
- Strict SSRF defense rejecting private IPs, local file URIs, embedded credentials, and forged domains
"""

from __future__ import annotations

import pytest

from backend.app.url_sanitizer import (
    extract_and_sanitize_youtube_urls,
    sanitize_youtube_url,
)


class TestBulkUrlSanitizer:
    """Test suite for URL extraction, normalization, and SSRF prevention."""

    def test_extract_valid_youtube_urls_from_messy_text(self) -> None:
        """Extract valid YouTube links across all standard domains and formats amidst messy text."""
        messy_input = """
        🔥 Check out these awesome tracks! 🚀
        [12:30:15] Piotr: Hey team, check this tutorial:
        https://www.youtube.com/watch?v=dQw4w9WgXcQ&si=tracking123&feature=share
        <div>Here is an embedded short: <a href="https://youtube.com/shorts/kJQP7kiw5Fk?feature=shared">Watch Short</a></div>
        Also look at this youtu.be shortlink: https://youtu.be/9bZkp7q19f0?t=42
        And mobile link: https://m.youtube.com/watch?v=L_LUpnjgPso
        Music YouTube link: https://music.youtube.com/watch?v=3JZ_D3ELwOQ
        Standard embed link: https://www.youtube.com/embed/fJ9rUzIMcZQ
        A random sentence with numbers 12345 and words.
        """
        result = extract_and_sanitize_youtube_urls(messy_input)
        valid = result["valid_urls"]

        expected = [
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            "https://www.youtube.com/watch?v=kJQP7kiw5Fk",
            "https://www.youtube.com/watch?v=9bZkp7q19f0",
            "https://www.youtube.com/watch?v=L_LUpnjgPso",
            "https://www.youtube.com/watch?v=3JZ_D3ELwOQ",
            "https://www.youtube.com/watch?v=fJ9rUzIMcZQ",
        ]
        assert valid == expected
        assert result["discarded_count"] == 0

    def test_deduplication_and_tracking_parameter_removal(self) -> None:
        """Deduplicate URLs pointing to the same video and strip tracking parameters."""
        input_text = """
        https://www.youtube.com/watch?v=dQw4w9WgXcQ&si=tracker_abc&fbclid=12345
        https://youtu.be/dQw4w9WgXcQ?feature=share
        https://m.youtube.com/watch?v=dQw4w9WgXcQ
        https://www.youtube.com/watch?v=L_LUpnjgPso&utm_source=twitter
        https://youtu.be/dQw4w9WgXcQ
        """
        result = extract_and_sanitize_youtube_urls(input_text)
        valid = result["valid_urls"]

        # Only 2 distinct videos, canonicalized, deduplicated, order preserved
        assert valid == [
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            "https://www.youtube.com/watch?v=L_LUpnjgPso",
        ]

    def test_ssrf_and_prohibited_urls_rejected(self) -> None:
        """Reject SSRF vectors, non-HTTPS protocols, local file URIs, and domain spoofing."""
        malicious_input = """
        http://127.0.0.1/watch?v=dQw4w9WgXcQ
        http://localhost:8000/api/tasks
        file:///C:/Windows/win.ini
        file:///etc/passwd
        https://169.254.169.254/latest/meta-data/
        https://10.0.0.1/admin/config
        https://192.168.1.1/router
        https://[::1]/watch?v=dQw4w9WgXcQ
        https://evil-youtube.com/watch?v=dQw4w9WgXcQ
        https://youtube.com.attacker.org/watch?v=dQw4w9WgXcQ
        https://admin:password@youtube.com/watch?v=dQw4w9WgXcQ
        http://www.youtube.com/watch?v=dQw4w9WgXcQ
        gopher://youtube.com/watch?v=dQw4w9WgXcQ
        ftp://youtube.com/file.mp4
        https://youtube.com/
        https://youtu.be/
        """
        result = extract_and_sanitize_youtube_urls(malicious_input)
        assert result["valid_urls"] == []
        assert result["discarded_count"] >= 10

    def test_empty_and_whitespace_only(self) -> None:
        """Handle empty, whitespace, and non-URL text gracefully without errors."""
        assert extract_and_sanitize_youtube_urls("") == {"valid_urls": [], "discarded_count": 0}
        assert extract_and_sanitize_youtube_urls("   \n\t\r  ") == {"valid_urls": [], "discarded_count": 0}
        assert extract_and_sanitize_youtube_urls("Hello world, this is just plain text.") == {
            "valid_urls": [],
            "discarded_count": 0,
        }

    def test_linear_time_redos_resistance(self) -> None:
        """Verify sanitizer handles large inputs linearly without exponential backtracking."""
        import time

        # Generate large repeating text designed to trigger catastrophic backtracking in naive regexes
        pathological = "https://youtube.com/watch?v=" + "a" * 5000 + "!"
        padding = "random text without links " * 2000
        full_text = f"{padding}\n{pathological}\n{padding}"

        start = time.perf_counter()
        result = extract_and_sanitize_youtube_urls(full_text)
        duration = time.perf_counter() - start

        # Must execute within 0.25 seconds
        assert duration < 0.25
        assert isinstance(result["valid_urls"], list)

    def test_sanitize_single_url_helper(self) -> None:
        """Test individual URL sanitization helper function."""
        valid, err = sanitize_youtube_url("https://youtu.be/dQw4w9WgXcQ?si=test")
        assert valid == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
        assert err is None

        invalid, err = sanitize_youtube_url("http://youtube.com/watch?v=dQw4w9WgXcQ")
        assert invalid is None
        assert err is not None
        assert "https://" in err
