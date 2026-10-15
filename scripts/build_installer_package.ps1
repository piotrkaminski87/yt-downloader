<#
.SYNOPSIS
    Automated Inno Setup Package Build and Authenticode Signing Pipeline
.DESCRIPTION
    Builds frontend, verifies PyInstaller executable, compiles Inno Setup installer,
    signs YouTubeDownloader-Setup.exe via Authenticode SHA-256, and outputs SHA-256 checksum.
#>

[CmdletBinding()]
param(
    [switch]$SkipFrontend = $false,
    [switch]$SkipBinary = $false
)

$ErrorActionPreference = "Stop"

$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $ProjectRoot

Write-Host "=================================================================" -ForegroundColor Cyan
Write-Host "  YouTube Downloader - Inno Setup Package and Signing Pipeline" -ForegroundColor Cyan
Write-Host "  Author: Piotr Kaminski" -ForegroundColor Cyan
Write-Host "=================================================================" -ForegroundColor Cyan

# Step A: Verify/build frontend
if (-not $SkipFrontend) {
    Write-Host "`n==> [1/5] Compiling frontend distribution bundle..." -ForegroundColor Yellow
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
    Write-Host "`n==> [1/5] Skipping frontend compilation as requested." -ForegroundColor DarkYellow
}

# Step B: Build main application executable using PyInstaller
$ExePath = Join-Path $ProjectRoot "dist\YouTubeDownloader.exe"
if (-not $SkipBinary -or -not (Test-Path $ExePath)) {
    Write-Host "`n==> [2/5] Compiling main application binary via PyInstaller..." -ForegroundColor Yellow
    pyinstaller --clean -y build_installer.spec
    if ($LASTEXITCODE -ne 0) {
        throw "PyInstaller compilation failed with exit code $LASTEXITCODE"
    }
} else {
    Write-Host "`n==> [2/5] Main binary dist\YouTubeDownloader.exe already exists." -ForegroundColor Green
}

if (-not (Test-Path $ExePath)) {
    throw "Target executable not found at: $ExePath"
}

# Step C: Locate ISCC.exe and compile installer
Write-Host "`n==> [3/5] Compiling Inno Setup installer..." -ForegroundColor Yellow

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
    if ($cmd) {
        $isccPath = $cmd.Source
    }
}

if (-not $isccPath) {
    throw "Inno Setup compiler (ISCC.exe) was not found on this system."
}

Write-Host "Using Inno Setup compiler: $isccPath" -ForegroundColor Green
$SetupExe = Join-Path $ProjectRoot "dist\YouTubeDownloader-Setup.exe"
Remove-Item (Join-Path $ProjectRoot "dist\YouTubeDownloader-Setup*") -Force -ErrorAction SilentlyContinue
$IssFile = Join-Path $ProjectRoot "installer\setup.iss"
& $isccPath $IssFile

if ($LASTEXITCODE -ne 0) {
    throw "Inno Setup compilation failed with exit code $LASTEXITCODE"
}

$SetupExe = Join-Path $ProjectRoot "dist\YouTubeDownloader-Setup.exe"
if (-not (Test-Path $SetupExe)) {
    throw "Target installer executable not found at: $SetupExe"
}
Write-Host "[3/5] Installer generated: $SetupExe" -ForegroundColor Green

# Step D: Sign the generated installer via Authenticode SHA-256
Write-Host "`n==> [4/5] Signing installer with Authenticode SHA-256..." -ForegroundColor Yellow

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

if ($signtool) {
    Write-Host "Signing via signtool.exe ($signtool)..."
    & $signtool sign /fd SHA256 /sha1 $cert.Thumbprint /tr $TimestampUrl /td SHA256 /d "YouTube Downloader Setup" $SetupExe
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Retrying signtool without remote timestamp..."
        & $signtool sign /fd SHA256 /sha1 $cert.Thumbprint /d "YouTube Downloader Setup" $SetupExe
    }
    Write-Host "Verifying signature via signtool..."
    & $signtool verify /pa /v $SetupExe
} else {
    Write-Host "Signing via Set-AuthenticodeSignature..."
    try {
        Set-AuthenticodeSignature -FilePath $SetupExe -Certificate $cert -HashAlgorithm SHA256 -TimestampServer $TimestampUrl -ErrorAction Stop | Out-Null
    } catch {
        Write-Host "Timestamp server unavailable, signing locally with SHA-256..."
        Set-AuthenticodeSignature -FilePath $SetupExe -Certificate $cert -HashAlgorithm SHA256 | Out-Null
    }
}

$sig = Get-AuthenticodeSignature -FilePath $SetupExe
Write-Host "Signer Certificate: $($sig.SignerCertificate.Subject)"
Write-Host "Signature Status:   $($sig.Status)"

# Step E: Generate SHA-256 hash manifest
Write-Host "`n==> [5/5] Generating SHA-256 checksum manifest..." -ForegroundColor Yellow
$ShaFile = "$SetupExe.sha256"
Get-FileHash $SetupExe -Algorithm SHA256 | Out-File $ShaFile -Force
$hash = (Get-FileHash $SetupExe -Algorithm SHA256).Hash.ToLower()
Write-Host "SHA-256 Digest: $hash" -ForegroundColor Cyan
Write-Host "Checksum saved: $ShaFile" -ForegroundColor Green

Write-Host "`n=================================================================" -ForegroundColor Cyan
Write-Host "  Installer Build and Signing Completed Successfully!" -ForegroundColor Green
Write-Host "  Target: $SetupExe" -ForegroundColor White
Write-Host "=================================================================" -ForegroundColor Cyan
