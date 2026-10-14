"""Bulk Input Cleaning & YouTube URL Extractor (OWASP ASVS V5.1).

Defends against:
- ReDoS (Regular Expression Denial of Service) via strictly linear O(N) tokenization and regex.
- SSRF (Server-Side Request Forgery) attacks by verifying HTTPS and allowlisted YouTube domains.
- Link tracking and pollution by stripping extraneous query parameters (si=, feature=, etc.).
"""

from __future__ import annotations

import ipaddress
import re
import urllib.parse
from typing import Any, Dict, List, Set

from backend.app.schemas import ALLOWED_YOUTUBE_DOMAINS, YOUTUBE_VIDEO_ID_REGEX

# Linear-time regex to extract candidate HTTP/HTTPS URLs from arbitrary text without nested quantifiers (ReDoS immune)
URL_TOKEN_REGEX = re.compile(
    r"https?://[^\s<>\"'()\[\]{}]+",
    re.IGNORECASE,
)

# Punctuation characters to strip from URL boundaries (common in chats/notes like "watch?v=123.")
TRAILING_PUNCTUATION = ".,;:!?)>]'\""


def extract_candidate_urls(raw_text: str) -> List[str]:
    """Extract candidate URL strings from freeform unstructured text in linear time O(N).

    Args:
        raw_text: Arbitrary messy text containing links, chat notes, or markdown.

    Returns:
        List of cleaned candidate URL strings.
    """
    if not raw_text or not raw_text.strip():
        return []

    candidates: List[str] = []
    for match in URL_TOKEN_REGEX.finditer(raw_text):
        url_candidate = match.group(0).rstrip(TRAILING_PUNCTUATION)
        if url_candidate:
            candidates.append(url_candidate)
    return candidates


def parse_youtube_video_id(parsed_url: urllib.parse.SplitResult) -> str | None:
    """Extract standard 11-character YouTube video ID from a parsed URL.

    Handles:
    - https://www.youtube.com/watch?v=VIDEO_ID
    - https://youtu.be/VIDEO_ID
    - https://www.youtube.com/shorts/VIDEO_ID
    - https://www.youtube.com/embed/VIDEO_ID
    - https://www.youtube.com/v/VIDEO_ID
    - https://music.youtube.com/watch?v=VIDEO_ID

    Args:
        parsed_url: urllib.parse.SplitResult instance.

    Returns:
        11-character video ID string if valid, None otherwise.
    """
    hostname = (parsed_url.hostname or "").lower()
    path = parsed_url.path

    candidate_id: str | None = None

    if hostname == "youtu.be":
        # Format: youtu.be/<video_id>
        parts = [p for p in path.strip("/").split("/") if p]
        if parts:
            candidate_id = parts[0]
    elif hostname in ALLOWED_YOUTUBE_DOMAINS:
        if path.startswith("/watch"):
            # Format: youtube.com/watch?v=<video_id>
            query_params = urllib.parse.parse_qs(parsed_url.query)
            v_param = query_params.get("v")
            if v_param and v_param[0]:
                candidate_id = v_param[0]
        elif path.startswith(("/shorts/", "/embed/", "/v/")):
            # Format: youtube.com/shorts/<video_id>, /embed/<video_id>, /v/<video_id>
            parts = [p for p in path.strip("/").split("/") if p]
            if len(parts) >= 2:
                candidate_id = parts[1]

    if candidate_id and YOUTUBE_VIDEO_ID_REGEX.match(candidate_id):
        return candidate_id

    return None


def extract_and_sanitize_youtube_urls(raw_text: str) -> Dict[str, Any]:
    """Extract, validate, normalize, and deduplicate YouTube URLs from arbitrary text.

    Security & Normalization guarantees:
    - Enforces strictly https:// scheme (rejects http://, file://, custom schemes).
    - Checks hostname against ALLOWED_YOUTUBE_DOMAINS.
    - Prohibits IP addresses, localhost, private subnets, and user credentials in URLs.
    - Normalizes valid videos to canonical form: https://www.youtube.com/watch?v=<11_CHAR_ID>.
    - Strips all tracking/referral parameters (e.g. si=, feature=, pp=, ab_channel=).
    - Preserves first-seen order while removing duplicate video references.

    Args:
        raw_text: Raw messy user input (chat logs, multiline notes, emails, markdown).

    Returns:
        Dictionary with:
        - "valid_urls": List of canonical, deduplicated YouTube HTTPS URLs.
        - "discarded_count": Number of candidate URLs rejected during validation.
    """
    candidates = extract_candidate_urls(raw_text)

    valid_urls: List[str] = []
    seen_ids: Set[str] = set()
    discarded_count = 0

    for candidate in candidates:
        try:
            parsed = urllib.parse.urlsplit(candidate)
        except Exception:
            discarded_count += 1
            continue

        # 1. Scheme enforcement: strictly HTTPS
        if parsed.scheme.lower() != "https":
            discarded_count += 1
            continue

        # 2. Block userinfo (@ symbol in netloc)
        if "@" in parsed.netloc:
            discarded_count += 1
            continue

        # 3. Hostname extraction & IP address prohibition (SSRF mitigation)
        hostname = (parsed.hostname or "").lower()
        if not hostname:
            discarded_count += 1
            continue

        try:
            ipaddress.ip_address(hostname)
            # Direct numeric IP address -> reject immediately
            discarded_count += 1
            continue
        except ValueError:
            # Expected: not an IP address
            pass

        # 4. Domain allowlist check
        if hostname not in ALLOWED_YOUTUBE_DOMAINS:
            discarded_count += 1
            continue

        # 5. Extract 11-char video ID and construct canonical URL
        video_id = parse_youtube_video_id(parsed)
        if not video_id:
            discarded_count += 1
            continue

        # 6. Deduplication preserving order
        if video_id in seen_ids:
            # Duplicate URL in same input
            continue

        seen_ids.add(video_id)
        canonical_url = f"https://www.youtube.com/watch?v={video_id}"
        valid_urls.append(canonical_url)

    return {
        "valid_urls": valid_urls,
        "discarded_count": discarded_count,
    }


def sanitize_youtube_url(raw_url: str) -> tuple[str | None, str | None]:
    """Validate and sanitize a single candidate YouTube URL.

    Returns:
        (canonical_url, None) on success, or (None, error_description) on failure.
    """
    if not raw_url or not raw_url.strip():
        return None, "URL cannot be empty."

    if not raw_url.strip().lower().startswith("https://"):
        return None, "Prohibited scheme. Only 'https://' is allowed to prevent SSRF."

    res = extract_and_sanitize_youtube_urls(raw_url)
    if res["valid_urls"]:
        return res["valid_urls"][0], None

    return None, "Invalid or prohibited YouTube domain/structure."


