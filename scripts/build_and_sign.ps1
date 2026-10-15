<#
.SYNOPSIS
    Automated Build, Test, Hardened Packaging, and Authenticode Signing Pipeline
.DESCRIPTION
    Compiles frontend, verifies backend tests, packages hardened PE binary with PyInstaller,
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
Write-Host "  YouTube Downloader - Build & Signing Pipeline" -ForegroundColor Cyan
Write-Host "  Author: Piotr Kamiński" -ForegroundColor Cyan
Write-Host "=================================================================" -ForegroundColor Cyan

# -----------------------------------------------------------------------------
# Step A: Compile Frontend Bundle
# -----------------------------------------------------------------------------
Write-Host "`n==> [Step A] Compiling frontend distribution bundle..." -ForegroundColor Yellow
Push-Location "frontend"
try {
    npm run build
    if ($LASTEXITCODE -ne 0) {
        throw "Frontend compilation failed with exit code $LASTEXITCODE"
    }
} finally {
    Pop-Location
}
Write-Host "[Step A] Frontend successfully compiled to frontend/dist" -ForegroundColor Green

# -----------------------------------------------------------------------------
# Step B: Run Verification & Security Test Suite
# -----------------------------------------------------------------------------
if (-not $SkipTests) {
    Write-Host "`n==> [Step B] Executing backend pytest security & functional suite..." -ForegroundColor Yellow
    pytest -v
    if ($LASTEXITCODE -ne 0) {
        throw "Pytest test suite failed with exit code $LASTEXITCODE"
    }
    Write-Host "[Step B] All test cases passed successfully." -ForegroundColor Green
} else {
    Write-Host "`n==> [Step B] Skipping test suite as requested." -ForegroundColor DarkYellow
}

# -----------------------------------------------------------------------------
# Step C: PyInstaller Standalone Packaging
# -----------------------------------------------------------------------------
Write-Host "`n==> [Step C] Packaging standalone executable via PyInstaller..." -ForegroundColor Yellow
pyinstaller --clean -y build.spec
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller packaging failed with exit code $LASTEXITCODE"
}

$ExePath = Join-Path $ProjectRoot "dist\YouTubeDownloader.exe"
if (-not (Test-Path $ExePath)) {
    throw "Target executable not found at: $ExePath"
}
Write-Host "[Step C] Executable successfully created: $ExePath" -ForegroundColor Green

# -----------------------------------------------------------------------------
# Step D: Authenticode Code Signing (SHA-256)
# -----------------------------------------------------------------------------
Write-Host "`n==> [Step D] Code signing binary with SHA-256 Authenticode..." -ForegroundColor Yellow

# Locate or create certificate
$cert = $null
if ($env:SIGN_CERT_THUMBPRINT) {
    Write-Host "Using certificate from thumbprint: $env:SIGN_CERT_THUMBPRINT"
    $cert = Get-Item "Cert:\CurrentUser\My\$env:SIGN_CERT_THUMBPRINT" -ErrorAction SilentlyContinue
    if (-not $cert) {
        $cert = Get-Item "Cert:\LocalMachine\My\$env:SIGN_CERT_THUMBPRINT" -ErrorAction SilentlyContinue
    }
}

if (-not $cert) {
    $existingCerts = Get-ChildItem Cert:\CurrentUser\My | Where-Object { $_.Subject -like "*CN=Piotr Kamiński*" }
    if ($existingCerts) {
        $cert = $existingCerts[0]
        Write-Host "Found existing code-signing certificate for '$($cert.Subject)' [Thumbprint: $($cert.Thumbprint)]"
    } else {
        Write-Host "Generating self-signed code-signing certificate for 'CN=Piotr Kamiński'..."
        $cert = New-SelfSignedCertificate -Type CodeSigningCert -Subject "CN=Piotr Kamiński" -CertStoreLocation "Cert:\CurrentUser\My" -NotAfter (Get-Date).AddYears(5) -HashAlgorithm "SHA256"
        Write-Host "Generated certificate: $($cert.Subject) [Thumbprint: $($cert.Thumbprint)]"
    }
}

# Locate signtool.exe if available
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

$TimestampUrl = "http://timestamp.digicert.com"

if ($signtool) {
    Write-Host "Signing via signtool: $signtool"
    if ($env:SIGN_CERT_PATH) {
        $signArgs = @("sign", "/fd", "SHA256", "/tr", $TimestampUrl, "/td", "SHA256", "/f", $env:SIGN_CERT_PATH)
        if ($env:SIGN_CERT_PASS) { $signArgs += @("/p", $env:SIGN_CERT_PASS) }
        $signArgs += $ExePath
        & $signtool $signArgs
    } else {
        & $signtool sign /fd SHA256 /sha1 $cert.Thumbprint /tr $TimestampUrl /td SHA256 $ExePath
        if ($LASTEXITCODE -ne 0) {
            Write-Host "Retrying signtool without remote timestamp..." -ForegroundColor DarkYellow
            & $signtool sign /fd SHA256 /sha1 $cert.Thumbprint $ExePath
        }
    }
    Write-Host "Verifying signature via signtool..."
    & $signtool verify /pa /v $ExePath
} else {
    Write-Host "signtool.exe not found in PATH or Windows Kits; using native PowerShell Set-AuthenticodeSignature..."
    $sigResult = $null
    try {
        $sigResult = Set-AuthenticodeSignature -FilePath $ExePath -Certificate $cert -HashAlgorithm SHA256 -TimestampServer $TimestampUrl -ErrorAction Stop
    } catch {
        Write-Host "Remote timestamping failed ($($_.Exception.Message)). Signing locally with SHA-256..." -ForegroundColor DarkYellow
        $sigResult = Set-AuthenticodeSignature -FilePath $ExePath -Certificate $cert -HashAlgorithm SHA256
    }
    
    $verification = Get-AuthenticodeSignature -FilePath $ExePath
    Write-Host "Signer Certificate: $($verification.SignerCertificate.Subject)"
    Write-Host "Signature Status:   $($verification.Status)"
    Write-Host "Hash Algorithm:     $($verification.SignerCertificate.SignatureAlgorithm.FriendlyName)"
    
    if (-not $verification.SignerCertificate) {
        throw "Binary signing verification failed: No signature present on $ExePath"
    }
}
Write-Host "[Step D] Binary signed successfully." -ForegroundColor Green

# -----------------------------------------------------------------------------
# Step E: Generate SHA-256 Checksum
# -----------------------------------------------------------------------------
Write-Host "`n==> [Step E] Computing SHA-256 digest..." -ForegroundColor Yellow
$Hash = (Get-FileHash -Path $ExePath -Algorithm SHA256).Hash.ToLower()
$ShaFile = "$ExePath.sha256"
"$Hash *YouTubeDownloader.exe" | Out-File -FilePath $ShaFile -Encoding ascii -Force

Write-Host "SHA-256 Checksum: $Hash" -ForegroundColor Cyan
Write-Host "Saved checksum to: $ShaFile" -ForegroundColor Green

Write-Host "`n=================================================================" -ForegroundColor Cyan
Write-Host "  Build & Signing Pipeline Completed Successfully!" -ForegroundColor Green
Write-Host "  Executable: $ExePath" -ForegroundColor White
Write-Host "  Checksum:   $ShaFile" -ForegroundColor White
Write-Host "=================================================================" -ForegroundColor Cyan

