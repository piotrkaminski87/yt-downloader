<#
.SYNOPSIS
    Automated Unified Build and Signing Pipeline for Portable and Installer Packages
.DESCRIPTION
    Rebuilds icons, frontend, builds YouTubeDownloader-Portable.exe and YouTubeDownloader-Setup.exe,
    signs both binaries with SHA-256 Authenticode, and generates checksum manifests.
#>

[CmdletBinding()]
param(
    [switch]$SkipFrontend = $false,
    [switch]$SkipTests = $false
)

$ErrorActionPreference = "Stop"

$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $ProjectRoot

Write-Host "=================================================================" -ForegroundColor Cyan
Write-Host "  YouTube Downloader - Complete Release Build Pipeline" -ForegroundColor Cyan
Write-Host "  Author: Piotr Kaminski" -ForegroundColor Cyan
Write-Host "=================================================================" -ForegroundColor Cyan

# 1. Clean Stale Build Artifacts
Write-Host "`n==> [1/6] Cleaning stale build artifacts..." -ForegroundColor Yellow
Remove-Item -Recurse -Force (Join-Path $ProjectRoot "build"), (Join-Path $ProjectRoot "dist") -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Path (Join-Path $ProjectRoot "dist") -Force | Out-Null

# 2. Verify and Generate Multi-Resolution Windows Icons
Write-Host "`n==> [2/6] Generating multi-resolution Windows icons..." -ForegroundColor Yellow
python scripts\generate_icons.py
if ($LASTEXITCODE -ne 0) {
    throw "Icon generation failed with exit code $LASTEXITCODE"
}

# 3. Rebuild Frontend
if (-not $SkipFrontend) {
    Write-Host "`n==> [3/6] Compiling frontend distribution bundle..." -ForegroundColor Yellow
    Push-Location "frontend"
    try {
        cmd.exe /c npm run build
        if ($LASTEXITCODE -ne 0) {
            throw "Frontend compilation failed with exit code $LASTEXITCODE"
        }
    } finally {
        Pop-Location
    }
} else {
    Write-Host "`n==> [3/6] Skipping frontend compilation as requested." -ForegroundColor DarkYellow
}

$indexHtml = Join-Path $ProjectRoot "frontend\dist\index.html"
if (-not (Test-Path $indexHtml)) {
    throw "Frontend bundle missing at: $indexHtml"
}

# 4. Certificate & Signtool Discovery
$cert = (Get-ChildItem Cert:\CurrentUser\My | Where-Object { $_.Subject -like "*CN=Piotr Kami*" } | Select-Object -First 1)
if (-not $cert) {
    $cert = New-SelfSignedCertificate -Type CodeSigningCert -Subject "CN=Piotr Kaminski" -CertStoreLocation "Cert:\CurrentUser\My" -NotAfter (Get-Date).AddYears(5) -HashAlgorithm "SHA256"
}
Write-Host "Using certificate: $($cert.Subject) [Thumbprint: $($cert.Thumbprint)]"

$TimestampUrl = "http://timestamp.digicert.com"
$signtool = Get-Command "signtool.exe" -ErrorAction SilentlyContinue
if (-not $signtool) {
    $sdkPaths = @(
        "C:\Program Files (x86)\Windows Kits\10\bin\*\x64\signtool.exe",
        "C:\Program Files\Windows Kits\10\bin\*\x64\signtool.exe"
    )
    foreach ($pathPattern in $sdkPaths) {
        $match = Get-Item $pathPattern -ErrorAction SilentlyContinue | Select-Object -Last 1
        if ($match) {
            $signtool = $match.FullName
            break
        }
    }
}

function Sign-And-Hash {
    param(
        [string]$TargetFile,
        [string]$Description
    )
    if (-not (Test-Path $TargetFile)) {
        throw "File to sign not found: $TargetFile"
    }
    Write-Host "Signing $TargetFile ($Description)..."
    if ($signtool) {
        & $signtool sign /fd SHA256 /sha1 $cert.Thumbprint /tr $TimestampUrl /td SHA256 /d $Description $TargetFile
        if ($LASTEXITCODE -ne 0) {
            Write-Host "Retrying signtool without remote timestamp..."
            & $signtool sign /fd SHA256 /sha1 $cert.Thumbprint /d $Description $TargetFile
        }
        & $signtool verify /pa /v $TargetFile
    } else {
        try {
            Set-AuthenticodeSignature -FilePath $TargetFile -Certificate $cert -HashAlgorithm SHA256 -TimestampServer $TimestampUrl -ErrorAction Stop | Out-Null
        } catch {
            Write-Host "Timestamp server unavailable, signing locally with SHA-256..."
            Set-AuthenticodeSignature -FilePath $TargetFile -Certificate $cert -HashAlgorithm SHA256 | Out-Null
        }
    }

    $sig = Get-AuthenticodeSignature -FilePath $TargetFile
    Write-Host "Signer Certificate: $($sig.SignerCertificate.Subject)"
    Write-Host "Signature Status:   $($sig.Status)"

    $ShaFile = "$TargetFile.sha256"
    Get-FileHash $TargetFile -Algorithm SHA256 | Out-File $ShaFile -Force
    $hash = (Get-FileHash $TargetFile -Algorithm SHA256).Hash.ToLower()
    Write-Host "SHA-256 Checksum:   $hash"
}

# 5. Target 1: Build & Sign Portable Executable
Write-Host "`n==> [4/6] Compiling Target 1: YouTubeDownloader-Portable.exe..." -ForegroundColor Yellow
pyinstaller --clean -y build_portable.spec
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller portable build failed with exit code $LASTEXITCODE"
}

$PortableExe = Join-Path $ProjectRoot "dist\YouTubeDownloader-Portable.exe"
Sign-And-Hash -TargetFile $PortableExe -Description "YouTube Downloader Portable"

# 6. Target 2: Build & Sign Inno Setup Installer Package
Write-Host "`n==> [5/6] Compiling Target 2 base binary: YouTubeDownloader.exe..." -ForegroundColor Yellow
pyinstaller --clean -y build_installer.spec
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller base build failed with exit code $LASTEXITCODE"
}

$BaseExe = Join-Path $ProjectRoot "dist\YouTubeDownloader.exe"
Sign-And-Hash -TargetFile $BaseExe -Description "YouTube Downloader"

Write-Host "`n==> [6/6] Compiling Inno Setup Installer package..." -ForegroundColor Yellow
$isccPath = $null
$candidatePaths = @(
    "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
    "C:\Program Files\Inno Setup 6\ISCC.exe",
    "C:\Users\piotr\AppData\Local\Programs\Inno Setup 6\ISCC.exe",
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
)

foreach ($c in $candidatePaths) {
    if (Test-Path $c) {
        $isccPath = $c
        break
    }
}
if (-not $isccPath) {
    $cmd = Get-Command "iscc.exe" -ErrorAction SilentlyContinue
    if ($cmd) { $isccPath = $cmd.Source }
}
if (-not $isccPath) {
    throw "Inno Setup compiler (ISCC.exe) was not found."
}

Write-Host "Using Inno Setup compiler: $isccPath" -ForegroundColor Green
$SetupExe = Join-Path $ProjectRoot "dist\YouTubeDownloader-Setup.exe"
Remove-Item (Join-Path $ProjectRoot "dist\YouTubeDownloader-Setup*") -Force -ErrorAction SilentlyContinue
$IssFile = Join-Path $ProjectRoot "installer\setup.iss"
& $isccPath $IssFile

if ($LASTEXITCODE -ne 0) {
    throw "Inno Setup compilation failed with exit code $LASTEXITCODE"
}

Sign-And-Hash -TargetFile $SetupExe -Description "YouTube Downloader Setup"

Write-Host "`n=================================================================" -ForegroundColor Cyan
Write-Host "  All Distribution Packages Built and Signed Successfully!" -ForegroundColor Green
Write-Host "  1. Portable:  $PortableExe" -ForegroundColor White
Write-Host "  2. Installer: $SetupExe" -ForegroundColor White
Write-Host "=================================================================" -ForegroundColor Cyan
