# YouTube Downloader

**Author:** Piotr Kamiński  
**Version:** 1.0.0.0  
**License:** Proprietary / All rights reserved  
**Copyright:** Copyright (C) 2026 Piotr Kamiński. All rights reserved.

---

## Overview

**YouTube Downloader** is a modern, high-performance desktop application for downloading audio and video streams from YouTube and other supported platforms. Built with a responsive React/Vite frontend embedded inside a native Windows desktop shell powered by PyWebView and an asynchronous FastAPI backend, it provides a seamless user experience with enterprise-grade security standards.

---

## Key Features

- **Multithreaded Concurrent Downloads**: High-speed parallel processing with per-worker thread pool isolation.
- **Real-Time Progress Tracking**: WebSocket-driven per-file download indicators and master aggregated progress bars with speed (MB/s) and ETA calculations.
- **Advanced Audio Conversion & MP3 Compression**: High-fidelity MP3 extraction supporting Constant Bitrate (CBR 128k–320k) and Variable Bitrate (VBR V0–V9) via bundled FFmpeg.
- **Bulk URL Auto-Sanitization**: Multi-line batch URL input with automatic playlist expansion, de-duplication, tracking-parameter stripping, and validation.
- **Direct Output Delivery**: Zero-subfolder downloads ensuring all output files are placed directly into the designated target directory without redundant nested folder structures.
- **Native OS Folder Selection**: Embedded native Windows directory picker integration.
- **Bilingual Internationalization (i18n)**: Instant runtime switching between Polish (Polski) and English (US).
- **Responsive Theme Engine**: Fluid dark and light modes with hardware-accelerated transitions.
- **Zero-Trust Settings Storage**: Windows Data Protection API (DPAPI) + AES-256-GCM encrypted persistence for application configuration.

---

## Security Architecture (OWASP ASVS v4.0.3 Level 2)

This application adheres to the OWASP Application Security Verification Standard (ASVS) v4.0.3 Level 2 controls:

| Security Domain | Implementation Details |
| :--- | :--- |
| **Authentication & Tokens** | High-entropy loopback token (`X-App-Token`) validated via constant-time digest comparison (`secrets.compare_digest`) on every REST and WebSocket handshake. |
| **WebSocket Hardening** | Strict origin validation (`http://127.0.0.1` or desktop loopback) preventing Cross-Site WebSocket Hijacking (CSWSH). Non-local origins are rejected with HTTP 403. |
| **Data Protection at Rest** | Sensitive settings encrypted at rest using Windows DPAPI combined with AES-256-GCM. Non-exportable machine- and user-bound key isolation. |
| **Input & Path Traversal Defense** | Strict filename sanitization stripping Windows reserved device names (`CON`, `PRN`, `AUX`, `NUL`, `COM1-9`, `LPT1-9`), control characters, directory traversals (`..`), and trailing periods/spaces. |
| **Engine Self-Updater Integrity** | Automated runtime update checks verify SHA-256 binary digests before applying any `yt-dlp` updates. |
| **Binary Hardening (PE)** | Compiled with Data Execution Prevention (DEP / NX-compatible) and Address Space Layout Randomization (ASLR / DynamicBase enabled). Digitally signed via Authenticode SHA-256. |

---

## Tech Stack

- **Desktop Shell**: [pywebview](https://pywebview.flowrl.com/) (Edge Chromium / WebView2 runtime)
- **Backend**: Python 3.12, [FastAPI](https://fastapi.tiangolo.com/), [Uvicorn](https://www.uvicorn.org/), [yt-dlp](https://github.com/yt-dlp/yt-dlp)
- **Frontend**: [React 19](https://react.dev/), [TypeScript](https://www.typescriptlang.org/), [Vite](https://vitejs.dev/), [Tailwind CSS](https://tailwindcss.com/), [Lucide React](https://lucide.dev/)
- **Media Transcoding**: [FFmpeg](https://ffmpeg.org/) & [FFprobe](https://ffmpeg.org/ffprobe.html)
- **Packaging**: [PyInstaller](https://pyinstaller.org/) with Windows PE metadata and Authenticode code-signing

---

## Getting Started

### Prerequisites

- Windows 10 / 11 (x64)
- Python 3.12+ (64-bit)
- Node.js 20+ & npm

### Development Mode

1. **Install backend dependencies:**
   ```powershell
   pip install -r backend/requirements.txt
   pip install pytest pytest-asyncio
   ```

2. **Install frontend dependencies:**
   ```powershell
   cd frontend
   npm install
   cd ..
   ```

3. **Run development servers:**
   - Terminal 1 (Frontend Vite dev server):
     ```powershell
     cd frontend
     npm run dev
     ```
   - Terminal 2 (Backend with PyWebView desktop window):
     ```powershell
     python backend/main.py --dev --port 8000 --token devtoken123
     ```

---

## Testing & Verification

Run the comprehensive unit, functional, and security test suite:

```powershell
pytest -v
```

All 200+ test cases covering DPAPI encryption, folder pickers, download engines, input sanitization, WebSocket auth, and CORS must pass before release packaging.

---

## Production Build & Code Signing

Run the automated build and Authenticode signing pipeline:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/build_and_sign.ps1
```

The script performs:
1. Compiles production frontend bundle via Vite (`frontend/dist/`).
2. Runs the complete test suite (`pytest -v`).
3. Packages a standalone executable `dist/YouTubeDownloader.exe` via PyInstaller with embedded version metadata.
4. Digitally signs the binary with SHA-256 Authenticode (using a code-signing certificate for **Piotr Kamiński**).
5. Computes and saves the SHA-256 digest in `dist/YouTubeDownloader.exe.sha256`.

---

## Author & Copyright

**Piotr Kamiński**  
Copyright &copy; 2026 Piotr Kamiński. All rights reserved.

