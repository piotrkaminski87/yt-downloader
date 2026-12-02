"""Pytest configuration ensuring hermetic test environments."""

import os
from pathlib import Path

# Set up hermetic test storage directory within the workspace
_test_storage = Path(__file__).resolve().parent / ".test_env_data"
_test_storage.mkdir(parents=True, exist_ok=True)

os.environ["LOCALAPPDATA"] = str(_test_storage)
os.environ["YT_DOWNLOADER_SETTINGS_PATH"] = str(_test_storage / "settings.json")
os.environ["YT_DOWNLOADER_KEY_PATH"] = str(_test_storage / "master.key")
os.environ["YT_DOWNLOADER_DATA_DIR"] = str(_test_storage)
os.environ["YT_DOWNLOADER_HISTORY_PATH"] = str(_test_storage / "history.db")
os.environ["DISABLE_STARTUP_UPDATE_CHECK"] = "1"
