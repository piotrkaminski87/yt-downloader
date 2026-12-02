# YouTube Downloader (v1.1.0)

[![Version](https://img.shields.io/badge/version-1.1.0-blue.svg)](#dual-distribution-modes)
[![Platform](https://img.shields.io/badge/platform-Windows%2011%20x64-0078D6.svg)](#prerequisites)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB.svg)](#prerequisites)
[![React](https://img.shields.io/badge/Frontend-React%20%2B%20Tailwind%20CSS-61DAFB.svg)](#system-architecture)
[![Security](https://img.shields.io/badge/Security-OWASP%20ASVS%20%7C%20Authenticode-emerald.svg)](#security--compliance)

Windows 11 desktop application for high-speed video and audio extraction, time-range stream trimming, chapter splitting, and persistent SQLite download history.

---

## Key Features

- **Media Extraction & Formats**:
  - Downloads MP4 video (up to `best` / 4K / 1080p / 720p) and extracts compressed MP3 audio (320 / 192 / 128 kbps CBR and V0 / V2 VBR) with automated FFmpeg stream merging, optional EBU R128 loudness normalization, ID3/cover-art embedding, and SponsorBlock filtering.
  - Uses multi-client extractor fallbacks (`android`, `ios`, `web`) with resilient retry policies to bypass YouTube HTTP 403 throttling.
- **Time-Range Trimming & Chapter Splitting**:
  - Partial stream downloads via `download_ranges` (`--download-sections` equivalent) using validated `HH:MM:SS` or `MM:SS` start/end cuts with keyframe-accurate slicing and non-overwriting section filenames.
  - Automatic multi-file splitting via `FFmpegSplitChapters` (`--split-chapters`) or native chapter embedding via `FFmpegMetadata`.
- **Persistent SQLite History & Duplicate Detection**:
  - Full searchable download registry (`history.db`) tracking video ID, URL, title, format, quality, file path, file size, timestamp, and live disk existence checks (`file_exists`).
  - Pre-download duplicate URL / video ID detection with inline confirmation banner (`Download Anyway` or `Show in Folder`).
- **Windows 11 UX Integration**:
  - Native PyWebView (Edge WebView2) desktop shell with dark/light theme, PL/EN localization, clipboard URL auto-detection, Windows toast notifications, system tray minimization, and `explorer /select` folder reveal.
  - Compact queue cards with real-time WebSocket progress, bounded concurrency limits (1–5), pause/resume, post-queue power actions, tabbed settings, and persistent format defaults.
- **Dual Distribution Modes**:
  - `YouTubeDownloader-Portable.exe`: Self-contained executable storing configuration, SQLite history, and dynamic `yt-dlp` engine binaries locally in `./data/`.
  - `YouTubeDownloader-Setup.exe`: Elevated Inno Setup installer (`PrivilegesRequired=admin`) integrating with `Program Files`, Start Menu shortcuts, optional Desktop shortcut, and Windows Add/Remove Programs (`%LOCALAPPDATA%\YouTubeDownloader` storage).

---

## System Architecture

```mermaid
flowchart TD
    subgraph UI["Frontend (React + Tailwind CSS)"]
        A["WebView2 Native Window"] --> B["Queue & Trim Controls"]
        A --> C["SQLite History & Search"]
        A --> D["Tabbed Settings"]
    end

    subgraph IPC["Local Loopback IPC (127.0.0.1)"]
        E["REST API + X-App-Token"]
        F["WebSocket Progress Stream"]
    end

    subgraph Core["Backend (Python / FastAPI / Uvicorn)"]
        G["Download & Queue Manager"]
        H["SQLite History Repository"]
        I["Dynamic Engine Updater"]
        J["Windows Shell & DPAPI Bridge"]
    end

    subgraph Binaries["Media & Storage Layer"]
        K["yt-dlp Engine"]
        L["FFmpeg / FFprobe"]
        M[("history.db & settings.json")]
    end

    UI <--> IPC
    IPC <--> Core
    G --> K
    G --> L
    H <--> M
    I -.->|"SHA-256 Verified Update"| K
```

---

## Security & Compliance

- **Loopback Isolation & Session Auth**: Strictly binds to `127.0.0.1` with ephemeral TCP port allocation, disables OpenAPI discovery endpoints in desktop mode, enforces strict CSP/CORS security headers, and requires a per-session cryptographic `X-App-Token` across REST and WebSocket handshakes.
- **Encrypted Credential Storage**: Uses Windows DPAPI (`CryptProtectData`) and AES-256-GCM containers to protect sensitive configuration values (such as proxy credentials) and encrypted history backups at rest.
- **SSRF & Path Traversal Defense**: Enforces strict HTTPS YouTube domain allowlisting for URL inputs and validates target output paths against allowlisted filesystem roots with sanitized filenames.
- **Supply-Chain & Binary Integrity**: Verifies official `yt-dlp` GitHub release updates against published `SHA2-256SUMS` manifests before swapping binaries.
- **Authenticode Signing & Checksums**: Distribution binaries (`YouTubeDownloader-Portable.exe` and `YouTubeDownloader-Setup.exe`) are signed with SHA-256 Authenticode, RFC 3161 timestamped, and accompanied by `.sha256` checksum manifests.

---

## Project Structure

```text
yt-downloader/
├── backend/                  # Python FastAPI desktop backend & PyWebView entrypoint
│   ├── main.py               # Application launcher (server + native WebView2 + tray)
│   └── app/                  # Core modules (downloader, history, updater, security, schemas, server)
├── frontend/                 # React 19 + TypeScript + Vite + Tailwind CSS UI
│   └── src/                  # Components, hooks, locales (en/pl), API client, types
├── installer/                # Inno Setup installer definition (setup.iss)
├── scripts/                  # Build, icon generation, and code-signing PowerShell automation
├── assets/                   # Multi-resolution Windows .ico assets (app_icon.ico, setup_icon.ico)
├── tests/                    # Hermetic unit & functional pytest test suites
├── build_portable.spec       # PyInstaller spec for standalone Portable binary
├── build_installer.spec      # PyInstaller spec for Setup base executable
├── requirements.txt          # Python backend dependencies
└── version_info.txt          # Windows PE version resource metadata
```

---

## Development & Build Pipeline

### Prerequisites

- **Python** 3.11+ (tested on 3.12)
- **Node.js** 20+ and `npm`
- **FFmpeg / FFprobe** binaries placed in `bin/` (or available on `PATH`)
- **Inno Setup 6** (`ISCC.exe`) for building the Windows installer
- **Windows SDK** (`signtool.exe`) or PowerShell `Set-AuthenticodeSignature` with a code-signing certificate

### Running in Development

Install dependencies:

```powershell
pip install -r requirements.txt
cd frontend; npm install; cd ..
```

Start the FastAPI backend and Vite dev server in separate terminals:

```powershell
# Terminal 1: Backend desktop runtime
python -m backend.main
```

```powershell
# Terminal 2: Frontend dev server (hot reload)
cd frontend
npm run dev
```

*Alternatively, run the ASGI API directly with `uvicorn` when testing REST/WebSocket endpoints independently.*

### Running Automated Tests

```powershell
pytest -v
```

### Release Build Pipeline (Portable + Setup)

1. **Clean previous build outputs and compile frontend**:
   ```powershell
   Remove-Item -Recurse -Force build, dist -ErrorAction SilentlyContinue
   cd frontend; npm run build; cd ..
   ```
2. **Verify test suite**:
   ```powershell
   pytest -v
   ```
3. **Compile and sign Target 1 — Portable executable**:
   ```powershell
   pyinstaller --clean build_portable.spec
   signtool sign /fd SHA256 /tr http://timestamp.digicert.com /td SHA256 /d "YouTube Downloader Portable" dist/YouTubeDownloader-Portable.exe
   signtool verify /pa /v dist/YouTubeDownloader-Portable.exe
   Get-FileHash dist/YouTubeDownloader-Portable.exe -Algorithm SHA256 | Out-File dist/YouTubeDownloader-Portable.exe.sha256
   ```
4. **Compile and sign Target 2 — Windows Installer**:
   ```powershell
   pyinstaller --clean build_installer.spec
   & "$env:ProgramFiles(x86)\Inno Setup 6\ISCC.exe" installer/setup.iss
   signtool sign /fd SHA256 /tr http://timestamp.digicert.com /td SHA256 /d "YouTube Downloader Setup" dist/YouTubeDownloader-Setup.exe
   signtool verify /pa /v dist/YouTubeDownloader-Setup.exe
   Get-FileHash dist/YouTubeDownloader-Setup.exe -Algorithm SHA256 | Out-File dist/YouTubeDownloader-Setup.exe.sha256
   ```

*Or execute the unified automation script:* `powershell -ExecutionPolicy Bypass -File scripts/build_all.ps1`.
