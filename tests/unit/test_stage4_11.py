"""Automated Unit Tests for Stage 4.11: UI Rebranding, Light/Dark Mode & Polish i18n Localization.

Verifies:
- Complete key parity and placeholder symmetry between en.json and pl.json locales.
- Natural, professional Polish translation terms for desktop workflows.
- Absence of placeholder AI / marketing copy (e.g. 'glassmorphism', 'built with AI').
- Tailwind darkMode: 'class' configuration and theme provider setup.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Set

import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
LOCALES_DIR = ROOT_DIR / "frontend" / "src" / "locales"
EN_LOCALE_PATH = LOCALES_DIR / "en.json"
PL_LOCALE_PATH = LOCALES_DIR / "pl.json"


def get_flattened_keys(data: Dict[str, Any], prefix: str = "") -> Dict[str, str]:
    """Recursively flatten nested dictionary into dot-notated key paths."""
    flattened: Dict[str, str] = {}
    for key, value in data.items():
        full_key = f"{prefix}.{key}" if prefix else key
        if isinstance(value, dict):
            flattened.update(get_flattened_keys(value, full_key))
        elif isinstance(value, str):
            flattened[full_key] = value
        else:
            flattened[full_key] = str(value)
    return flattened


class TestI18nLocalizationAndParity:
    """Verifies complete symmetry, integrity, and Polish language accuracy."""

    @pytest.fixture(autouse=True)
    def load_locales(self) -> None:
        assert EN_LOCALE_PATH.exists(), f"Missing English locale at {EN_LOCALE_PATH}"
        assert PL_LOCALE_PATH.exists(), f"Missing Polish locale at {PL_LOCALE_PATH}"

        with open(EN_LOCALE_PATH, "r", encoding="utf-8") as f:
            self.en_data = json.load(f)
        with open(PL_LOCALE_PATH, "r", encoding="utf-8") as f:
            self.pl_data = json.load(f)

        self.en_keys = get_flattened_keys(self.en_data)
        self.pl_keys = get_flattened_keys(self.pl_data)

    def test_key_parity_between_english_and_polish(self) -> None:
        """Every single key path in en.json must be present in pl.json and vice versa."""
        en_set = set(self.en_keys.keys())
        pl_set = set(self.pl_keys.keys())

        missing_in_pl = en_set - pl_set
        missing_in_en = pl_set - en_set

        assert not missing_in_pl, f"Keys missing in pl.json: {missing_in_pl}"
        assert not missing_in_en, f"Keys missing in en.json: {missing_in_en}"
        assert len(en_set) >= 60, f"Expected comprehensive locale dictionary, found {len(en_set)} keys"

    def test_no_empty_translations(self) -> None:
        """Ensure no translation string in either language is empty or whitespace-only."""
        for key, val in self.en_keys.items():
            assert val.strip(), f"Empty translation in en.json for key: '{key}'"

        for key, val in self.pl_keys.items():
            assert val.strip(), f"Empty translation in pl.json for key: '{key}'"

    def test_placeholder_symmetry(self) -> None:
        """Ensure dynamic template variables (e.g. {{count}}, {{version}}) match across languages."""
        placeholder_regex = re.compile(r"\{\{([a-zA-Z0-9_]+)\}\}")

        for key, en_val in self.en_keys.items():
            pl_val = self.pl_keys[key]
            en_placeholders = set(placeholder_regex.findall(en_val))
            pl_placeholders = set(placeholder_regex.findall(pl_val))

            assert en_placeholders == pl_placeholders, (
                f"Placeholder mismatch for '{key}': EN has {en_placeholders}, PL has {pl_placeholders}"
            )

    def test_polish_terminology_quality(self) -> None:
        """Verify natural Polish desktop application vocabulary."""
        assert "Pobierz" in self.pl_keys["bulkInput.downloadAll"]
        assert "Wyczyść" in self.pl_keys["bulkInput.cleanLinks"]
        assert "Ogólny postęp" in self.pl_keys["masterProgress.title"]
        assert "Folder docelowy" == self.pl_keys["bulkInput.destinationFolder"]
        assert "Pobrane" in self.pl_keys["bulkInput.defaultFolder"]
        assert "W kolejce" == self.pl_keys["taskCard.statusQueued"]
        assert "Ukończono" == self.pl_keys["taskCard.statusCompleted"]
        assert "Przełącz na tryb jasny" == self.pl_keys["header.themeToggleLight"]
        assert "Przełącz na tryb ciemny" == self.pl_keys["header.themeToggleDark"]


class TestBrandingAndCopyCleanup:
    """Verifies that demo/marketing AI placeholders are purged from the UI."""

    FORBIDDEN_PATTERNS = [
        re.compile(r"glassmorphism", re.IGNORECASE),
        re.compile(r"built\s+with\s+ai", re.IGNORECASE),
        re.compile(r"build\s+yours\s+free", re.IGNORECASE),
        re.compile(r"export\s+to\s+github", re.IGNORECASE),
        re.compile(r"landing\s+page", re.IGNORECASE),
    ]

    TARGET_FILES = [
        ROOT_DIR / "frontend" / "index.html",
        ROOT_DIR / "frontend" / "src" / "App.tsx",
        ROOT_DIR / "frontend" / "src" / "components" / "Header.tsx",
        ROOT_DIR / "frontend" / "src" / "components" / "BulkUrlInput.tsx",
        ROOT_DIR / "frontend" / "src" / "components" / "MasterProgressBar.tsx",
        ROOT_DIR / "frontend" / "src" / "components" / "DownloadItemCard.tsx",
        ROOT_DIR / "frontend" / "src" / "components" / "SettingsModal.tsx",
        EN_LOCALE_PATH,
        PL_LOCALE_PATH,
    ]

    def test_no_forbidden_demo_strings_in_ui_files(self) -> None:
        """Ensure no landing page breadcrumbs or AI-demo placeholders remain in source files."""
        for file_path in self.TARGET_FILES:
            assert file_path.exists(), f"Target file does not exist: {file_path}"
            content = file_path.read_text(encoding="utf-8")
            for pattern in self.FORBIDDEN_PATTERNS:
                matches = pattern.findall(content)
                assert not matches, (
                    f"Forbidden pattern '{pattern.pattern}' found in {file_path.name}: {matches}"
                )

    def test_index_html_title_rebranded(self) -> None:
        """Ensure frontend/index.html title has been rebranded to 'YouTube Downloader'."""
        html_content = (ROOT_DIR / "frontend" / "index.html").read_text(encoding="utf-8")
        assert "<title>YouTube Downloader</title>" in html_content
        assert "Glassmorphism" not in html_content


class TestThemeConfiguration:
    """Verifies Tailwind darkMode class strategy and theme providers."""

    def test_tailwind_config_dark_mode_class(self) -> None:
        """Tailwind configuration must have darkMode: 'class'."""
        config_path = ROOT_DIR / "frontend" / "tailwind.config.js"
        assert config_path.exists()
        content = config_path.read_text(encoding="utf-8")
        assert "darkMode: 'class'" in content or 'darkMode: "class"' in content

    def test_theme_and_i18n_hooks_exist(self) -> None:
        """Verify useTheme.tsx and useTranslation.tsx exist with provider exports."""
        theme_path = ROOT_DIR / "frontend" / "src" / "hooks" / "useTheme.tsx"
        i18n_path = ROOT_DIR / "frontend" / "src" / "hooks" / "useTranslation.tsx"
        assert theme_path.exists()
        assert i18n_path.exists()

        theme_content = theme_path.read_text(encoding="utf-8")
        assert "ThemeProvider" in theme_content
        assert "useTheme" in theme_content
        assert "yt_app_theme" in theme_content

        i18n_content = i18n_path.read_text(encoding="utf-8")
        assert "I18nProvider" in i18n_content
        assert "useTranslation" in i18n_content
        assert "yt_app_lang" in i18n_content


class TestFolderEndpoints:
    """Verifies REST endpoints for folder selection dialog and folder opening."""

    @pytest.fixture
    def test_app(self, tmp_path: Path):
        from starlette.testclient import TestClient
        from backend.app.server import create_app
        token = "secret-test-token-411"
        app = create_app(session_token=token, allowed_download_roots=[tmp_path])
        client = TestClient(app)
        return client, token, tmp_path

    def test_select_folder_requires_auth(self, test_app):
        client, _, _ = test_app
        resp = client.post("/api/select-folder")
        assert resp.status_code == 403
        resp_sys = client.post("/api/system/select-folder")
        assert resp_sys.status_code == 403

    def test_select_folder_success(self, test_app, monkeypatch):
        client, token, tmp_path = test_app
        target_dir = tmp_path / "Subfolder"
        target_dir.mkdir(parents=True, exist_ok=True)

        monkeypatch.setattr("backend.app.server.prompt_folder_dialog", lambda initial_dir=None: str(target_dir))

        resp = client.post("/api/select-folder", headers={"X-App-Token": token})
        assert resp.status_code == 200
        data = resp.json()
        assert data["cancelled"] is False
        assert data["selected_folder"] == str(target_dir.resolve())
        assert data["selected_path"] == str(target_dir.resolve())

        # Also verify legacy /api/system/select-folder compatibility
        resp_sys = client.post("/api/system/select-folder", headers={"X-App-Token": token})
        assert resp_sys.status_code == 200
        assert resp_sys.json()["selected_folder"] == str(target_dir.resolve())

    def test_select_folder_cancelled(self, test_app, monkeypatch):
        client, token, _ = test_app
        monkeypatch.setattr("backend.app.server.prompt_folder_dialog", lambda initial_dir=None: None)

        resp = client.post("/api/select-folder", headers={"X-App-Token": token})
        assert resp.status_code == 200
        data = resp.json()
        assert data["cancelled"] is True
        assert data["selected_folder"] is None
        assert data["selected_path"] is None

    def test_open_folder_endpoint(self, test_app, monkeypatch):
        client, token, tmp_path = test_app
        # 1. 403 without token
        resp = client.post("/api/system/open-folder", json={"path": str(tmp_path)})
        assert resp.status_code == 403

        # 2. 404 on non-existent path
        resp = client.post(
            "/api/system/open-folder",
            headers={"X-App-Token": token},
            json={"path": str(tmp_path / "does_not_exist")},
        )
        assert resp.status_code == 404

        # 3. 200 on valid folder
        opened_target = None
        def mock_startfile(p):
            nonlocal opened_target
            opened_target = p
        monkeypatch.setattr("os.startfile", mock_startfile, raising=False)

        resp = client.post(
            "/api/system/open-folder",
            headers={"X-App-Token": token},
            json={"path": str(tmp_path)},
        )
        assert resp.status_code == 200
        assert resp.json()["opened"] is True


