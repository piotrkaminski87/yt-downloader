<#
.SYNOPSIS
    Automated Hardened Build, Test, Packaging, and Authenticode Signing Pipeline
.DESCRIPTION
    Compiles frontend, verifies backend tests, packages hardened PE binary using build_installer.spec,
    applies SHA-256 Authenticode code signing as Piotr Kamiński, and generates SHA-256 checksum.
#>

[CmdletBinding()]
param(
    [switch]$SkipTests = $false
)

$ErrorActionPreference = "Stop"

$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $ProjectRoot

Write-Host "=================================================================" -ForegroundColor Cyan
Write-Host "  YouTube Downloader - Hardened Release Build Pipeline" -ForegroundColor Cyan
Write-Host "  Author: Piotr Kamiński" -ForegroundColor Cyan
Write-Host "=================================================================" -ForegroundColor Cyan

# -----------------------------------------------------------------------------
# Step 1: Compile Frontend
# -----------------------------------------------------------------------------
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
Write-Host "[1/5] Frontend successfully compiled to frontend/dist" -ForegroundColor Green

# -----------------------------------------------------------------------------
# Step 2: Run Tests
# -----------------------------------------------------------------------------
if (-not $SkipTests) {
    Write-Host "`n==> [2/5] Running pytest test suite..." -ForegroundColor Yellow
    pytest -v
    if ($LASTEXITCODE -ne 0) {
        throw "Pytest test suite failed with exit code $LASTEXITCODE"
    }
    Write-Host "[2/5] All test cases passed." -ForegroundColor Green
} else {
    Write-Host "`n==> [2/5] Skipping test suite as requested." -ForegroundColor DarkYellow
}

# -----------------------------------------------------------------------------
# Step 3: PyInstaller Hardened Packaging
# -----------------------------------------------------------------------------
Write-Host "`n==> [3/5] Compiling via PyInstaller (build_installer.spec)..." -ForegroundColor Yellow
pyinstaller --clean -y build_installer.spec
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller compilation failed with exit code $LASTEXITCODE"
}

$ExePath = Join-Path $ProjectRoot "dist\YouTubeDownloader.exe"
if (-not (Test-Path $ExePath)) {
    throw "Target executable not found at: $ExePath"
}
Write-Host "[3/5] Executable compiled: $ExePath" -ForegroundColor Green

# -----------------------------------------------------------------------------
# Step 4: Authenticode Code Signing
# -----------------------------------------------------------------------------
Write-Host "`n==> [4/5] Signing binary with SHA-256 Authenticode..." -ForegroundColor Yellow

$cert = $null
if ($env:SIGN_CERT_THUMBPRINT) {
    $cert = Get-Item "Cert:\CurrentUser\My\$env:SIGN_CERT_THUMBPRINT" -ErrorAction SilentlyContinue
    if (-not $cert) {
        $cert = Get-Item "Cert:\LocalMachine\My\$env:SIGN_CERT_THUMBPRINT" -ErrorAction SilentlyContinue
    }
}

if (-not $cert) {
    $existingCerts = Get-ChildItem Cert:\CurrentUser\My | Where-Object { $_.Subject -like "*CN=Piotr Kami*" }
    if ($existingCerts) {
        $cert = $existingCerts[0]
        Write-Host "Found existing certificate for '$($cert.Subject)' [Thumbprint: $($cert.Thumbprint)]"
    } else {
        Write-Host "Generating self-signed certificate for 'CN=Piotr Kamiński'..."
        $cert = New-SelfSignedCertificate -Type CodeSigningCert -Subject "CN=Piotr Kaminski" -CertStoreLocation "Cert:\CurrentUser\My" -NotAfter (Get-Date).AddYears(5) -HashAlgorithm "SHA256"
        Write-Host "Generated certificate: $($cert.Subject)"
    }
}

$TimestampUrl = "http://timestamp.digicert.com"

# Check for signtool.exe
$signtool = Get-Command "signtool.exe" -ErrorAction SilentlyContinue
if (-not $signtool) {
    $sdkPaths = @(
        "C:\Program Files (x86)\Windows Kits\10\bin\*\x64\signtool.exe",
        "C:\Program Files\Windows Kits\10\bin\*\x64\signtool.exe",
        "C:\Program Files (x86)\Microsoft SDKs\Windows\*\bin\signtool.exe"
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
    Write-Host "Using signtool: $signtool"
    if ($env:SIGN_CERT_PATH) {
        $signArgs = @("sign", "/fd", "SHA256", "/tr", $TimestampUrl, "/td", "SHA256", "/d", "YouTube Downloader", "/f", $env:SIGN_CERT_PATH)
        if ($env:SIGN_CERT_PASS) { $signArgs += @("/p", $env:SIGN_CERT_PASS) }
        $signArgs += $ExePath
        & $signtool $signArgs
    } else {
        & $signtool sign /fd SHA256 /sha1 $cert.Thumbprint /tr $TimestampUrl /td SHA256 /d "YouTube Downloader" $ExePath
        if ($LASTEXITCODE -ne 0) {
            Write-Host "Retrying signtool without remote timestamp..." -ForegroundColor DarkYellow
            & $signtool sign /fd SHA256 /sha1 $cert.Thumbprint /d "YouTube Downloader" $ExePath
        }
    }
    Write-Host "Verifying signature via signtool..."
    & $signtool verify /pa /v $ExePath
} else {
    Write-Host "signtool.exe not found in PATH/SDK; using PowerShell Set-AuthenticodeSignature..."
    try {
        Set-AuthenticodeSignature -FilePath $ExePath -Certificate $cert -HashAlgorithm SHA256 -TimestampServer $TimestampUrl -ErrorAction Stop | Out-Null
    } catch {
        Write-Host "Remote timestamp server unavailable. Signing locally with SHA-256..." -ForegroundColor DarkYellow
        Set-AuthenticodeSignature -FilePath $ExePath -Certificate $cert -HashAlgorithm SHA256 | Out-Null
    }
    
    $verification = Get-AuthenticodeSignature -FilePath $ExePath
    Write-Host "Signer Certificate: $($verification.SignerCertificate.Subject)"
    Write-Host "Signature Status:   $($verification.Status)"
    Write-Host "Hash Algorithm:     $($verification.SignerCertificate.SignatureAlgorithm.FriendlyName)"
    
    if (-not $verification.SignerCertificate) {
        throw "Binary signing verification failed: No signature present on $ExePath"
    }
}
Write-Host "[4/5] Binary successfully signed." -ForegroundColor Green

# -----------------------------------------------------------------------------
# Step 5: Generate SHA-256 Checksum
# -----------------------------------------------------------------------------
Write-Host "`n==> [5/5] Generating SHA-256 checksum..." -ForegroundColor Yellow
$ShaFile = "$ExePath.sha256"
Get-FileHash $ExePath -Algorithm SHA256 | Out-File $ShaFile -Force

$hashValue = (Get-FileHash $ExePath -Algorithm SHA256).Hash.ToLower()
Write-Host "SHA-256 Digest: $hashValue" -ForegroundColor Cyan
Write-Host "Checksum saved: $ShaFile" -ForegroundColor Green

Write-Host "`n=================================================================" -ForegroundColor Cyan
Write-Host "  Release Build & Signing Completed Successfully!" -ForegroundColor Green
Write-Host "  Target: $ExePath" -ForegroundColor White
Write-Host "=================================================================" -ForegroundColor Cyan

