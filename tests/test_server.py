"""Server Integration and Protocol Security Tests (OWASP ASVS v4.0.3).

Verifies:
- ASVS V1 & V13: X-App-Token enforcement on REST & WebSockets
- ASVS V14: Strict loopback binding and dynamic port allocation
- Security Headers: Content-Security-Policy, X-Content-Type-Options, X-Frame-Options
- CORS Preflight behavior
"""

from pathlib import Path

import pytest
from starlette.testclient import TestClient

from backend.app.config import Settings
from backend.app.security import SecurityError, generate_session_token
from backend.app.server import (
    create_app,
    find_free_loopback_port,
    validate_loopback_host,
)


@pytest.fixture
def test_token() -> str:
    """Fixture providing a test session token."""
    return generate_session_token(32)


@pytest.fixture
def client(test_token: str, tmp_path: Path) -> TestClient:
    """Fixture providing a test client configured with allowed roots."""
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
    return TestClient(app)


class TestNetworkBinding:
    """ASVS V14: Network Interface Exposure Limitation."""

    def test_validate_loopback_host_success(self) -> None:
        """Loopback interfaces must be accepted."""
        assert validate_loopback_host("127.0.0.1") == "127.0.0.1"
        assert validate_loopback_host("localhost") == "localhost"
        assert validate_loopback_host("::1") == "::1"

    def test_validate_loopback_host_rejects_external_interfaces(self) -> None:
        """Binding to external interfaces (e.g. 0.0.0.0, LAN IP) must raise SecurityError."""
        with pytest.raises(SecurityError, match="Prohibited host binding"):
            validate_loopback_host("0.0.0.0")

        with pytest.raises(SecurityError, match="Prohibited host binding"):
            validate_loopback_host("192.168.1.50")

    def test_find_free_loopback_port(self) -> None:
        """Dynamic port allocation must return a positive open port."""
        port = find_free_loopback_port("127.0.0.1")
        assert isinstance(port, int)
        assert port > 1024


class TestTokenAuthAndHeaders:
    """ASVS V1 & V13: X-App-Token Header Enforcement & Security Headers."""

    def test_health_check_with_valid_token(self, client: TestClient, test_token: str) -> None:
        """Request with valid X-App-Token must succeed (HTTP 200)."""
        response = client.get("/api/v1/health", headers={"X-App-Token": test_token})
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ok"
        assert "version" in data

    def test_health_check_without_token_rejected(self, client: TestClient) -> None:
        """Request missing X-App-Token must be rejected with HTTP 403."""
        response = client.get("/api/v1/health")
        assert response.status_code == 403
        assert "Invalid or missing X-App-Token" in response.json()["detail"]

    def test_health_check_with_invalid_token_rejected(self, client: TestClient) -> None:
        """Request with counterfeit X-App-Token must be rejected with HTTP 403."""
        response = client.get("/api/v1/health", headers={"X-App-Token": "tampered_token_xyz"})
        assert response.status_code == 403
        assert "Invalid or missing X-App-Token" in response.json()["detail"]

    def test_security_headers_present(self, client: TestClient, test_token: str) -> None:
        """Responses must contain OWASP ASVS defensive headers."""
        response = client.get("/api/v1/health", headers={"X-App-Token": test_token})
        headers = response.headers

        assert headers.get("x-content-type-options") == "nosniff"
        assert headers.get("x-frame-options") == "DENY"
        assert "default-src 'self'" in headers.get("content-security-policy", "")
        assert headers.get("cross-origin-opener-policy") == "same-origin"
        assert headers.get("cross-origin-resource-policy") == "same-origin"

    def test_cors_preflight_options_allowed_without_token(self, client: TestClient) -> None:
        """OPTIONS preflight must pass through so browsers can establish CORS headers."""
        response = client.options(
            "/api/v1/health",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "X-App-Token",
            },
        )
        assert response.status_code == 200
        assert "http://localhost:5173" in response.headers.get("access-control-allow-origin", "")


class TestWebSocketAuth:
    """ASVS V13: Cross-Site WebSocket Hijacking Mitigation."""

    def test_websocket_authorized_with_token(self, client: TestClient, test_token: str) -> None:
        """WebSocket connection with valid token header connects and receives messages."""
        with client.websocket_connect(f"/ws?token={test_token}") as ws:
            snapshot = ws.receive_json()
            assert snapshot.get("event") == "snapshot"
            ws.send_json({"type": "ping"})
            reply = ws.receive_json()
            assert reply["type"] == "pong"
            assert "timestamp" in reply

    def test_websocket_unauthorized_rejected(self, client: TestClient) -> None:
        """WebSocket connection with invalid token is closed with Policy Violation (1008)."""
        with pytest.raises(Exception):
            with client.websocket_connect("/ws?token=invalid_forged_token") as ws:
                ws.send_json({"type": "ping"})

