# -*- mode: python ; coding: utf-8 -*-

import os
import sys
from pathlib import Path

block_cipher = None

ROOT_DIR = Path.cwd()

# Binaries: bundle ffmpeg and ffprobe
binaries = []
bin_dir = ROOT_DIR / "bin"
ffmpeg_exe = bin_dir / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")
ffprobe_exe = bin_dir / ("ffprobe.exe" if os.name == "nt" else "ffprobe")

if ffmpeg_exe.is_file():
    binaries.append((str(ffmpeg_exe), "bin"))
if ffprobe_exe.is_file():
    binaries.append((str(ffprobe_exe), "bin"))

# Datas: bundle frontend distribution assets
datas = []
frontend_dist = ROOT_DIR / "frontend" / "dist"
if frontend_dist.is_dir():
    datas.append((str(frontend_dist), "frontend/dist"))
assets_dir = ROOT_DIR / "assets"
if assets_dir.is_dir():
    datas.append((str(assets_dir), "assets"))

hidden_imports = [
    'uvicorn',
    'uvicorn.logging',
    'uvicorn.loops',
    'uvicorn.loops.auto',
    'uvicorn.protocols',
    'uvicorn.protocols.http',
    'uvicorn.protocols.http.auto',
    'uvicorn.protocols.websockets',
    'uvicorn.protocols.websockets.auto',
    'websockets',
    'websockets.legacy',
    'websockets.legacy.server',
    'engineio.async_drivers.asgi',
    'yt_dlp',
    'yt_dlp.extractor',
    'yt_dlp.postprocessor',
    'cryptography',
    'imageio_ffmpeg',
    'webview',
    'win32crypt',
    'clr_loader',
    'pythonnet',
    'pystray',
    'pystray._win32',
    'windows_toasts',
    'winrt',
]

a = Analysis(
    ['backend/main.py'],
    pathex=[str(ROOT_DIR)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hidden_imports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['tkinter', 'Tkinter'],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name='YouTubeDownloader-Portable',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    version='version_info.txt',
    icon='assets/app_icon.ico',
)

