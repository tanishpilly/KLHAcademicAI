<#
.SYNOPSIS
  Securely configures .env for KLH Academic Rules Assistant using hidden terminal input.
  Never prints, logs, or echoes your API key.
#>
$ErrorActionPreference = 'Stop'

$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$EnvPath = Join-Path $ProjectRoot '.env'

$secureKey = Read-Host -Prompt 'Enter your GEMINI_API_KEY (input is hidden)' -AsSecureString
$bstr = [System.Runtime.InteropServices.Marshal]::SecureStringToBSTR($secureKey)
try {
    $plainKey = [System.Runtime.InteropServices.Marshal]::PtrToStringAuto($bstr).Trim()
} finally {
    [System.Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
}

if ([string]::IsNullOrWhiteSpace($plainKey)) {
    Write-Host 'No key entered. .env was not modified.' -ForegroundColor Yellow
    exit 1
}

# Read existing lines if .env already exists, replacing only GEMINI_API_KEY and GEMINI_MODEL
$lines = @()
if (Test-Path $EnvPath) {
    $lines = Get-Content -Path $EnvPath
}

$updated = @()
$foundKey = $false
$foundModel = $false

foreach ($line in $lines) {
    if ($line -match '^\s*GEMINI_API_KEY\s*=') {
        $updated += "GEMINI_API_KEY=$plainKey"
        $foundKey = $true
    } elseif ($line -match '^\s*GEMINI_MODEL\s*=') {
        $updated += 'GEMINI_MODEL=gemini-3.5-flash-lite'
        $foundModel = $true
    } else {
        $updated += $line
    }
}

if (-not $foundKey) {
    $updated += "GEMINI_API_KEY=$plainKey"
}
if (-not $foundModel) {
    $updated += 'GEMINI_MODEL=gemini-3.5-flash-lite'
}

# Write UTF-8 without BOM so python-dotenv loads cleanly
$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
[System.IO.File]::WriteAllLines($EnvPath, $updated, $utf8NoBom)

# Clear plaintext variable from memory
$plainKey = $null

Write-Host '.env updated securely (key was not displayed or logged).' -ForegroundColor Green

# Verify loading via Python without displaying the key value
Set-Location $ProjectRoot
python -c "from backend.config import GEMINI_API_KEY, GEMINI_MODEL; print('GEMINI_API_KEY loaded:', bool(GEMINI_API_KEY and GEMINI_API_KEY != 'your_gemini_api_key_here')); print('GEMINI_MODEL:', GEMINI_MODEL)"
