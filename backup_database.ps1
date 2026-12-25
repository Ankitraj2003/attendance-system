param (
    [string]$DatabaseName = ""
)

# PostgreSQL Database Backup for Expandit Attendance System (Localhost)
$ErrorActionPreference = "Stop"

$backupDir = Join-Path $PSScriptRoot "backups"
if (-not (Test-Path $backupDir)) {
    New-Item -ItemType Directory -Path $backupDir | Out-Null
}

$pythonExe = Join-Path $PSScriptRoot "backend\.venv\Scripts\python.exe"
$envFile = Join-Path $PSScriptRoot "backend\.env"

# Parse local DB connection parameters from backend/.env without printing secrets
$dbInfoJson = & $pythonExe -c "import json, os; from urllib.parse import urlparse, unquote; from dotenv import load_dotenv; load_dotenv(r'$envFile'); u = urlparse(os.getenv('DATABASE_URL', '')); print(json.dumps({'host': u.hostname or 'localhost', 'port': str(u.port or 5432), 'user': unquote(u.username or 'attendance_user'), 'password': unquote(u.password or ''), 'db': u.path.lstrip('/') or 'attendance_system'}))"
if ($LASTEXITCODE -ne 0) {
    Write-Host "Failed to parse database configuration from backend/.env" -ForegroundColor Red
    exit 1
}

$dbInfo = $dbInfoJson | ConvertFrom-Json
$targetDb = if ($DatabaseName) { $DatabaseName } else { $dbInfo.db }

if ($dbInfo.host -notin @("localhost", "127.0.0.1", "::1")) {
    Write-Host "Refusing to run local backup script against non-localhost host: $($dbInfo.host)" -ForegroundColor Red
    exit 1
}

$timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
$backupFile = Join-Path $backupDir "backup_${targetDb}_$timestamp.sql"

$pgDump = (Get-Command pg_dump.exe -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty Source)
if (-not $pgDump) {
    $candidates = @(
        "C:\Program Files\PostgreSQL\18\bin\pg_dump.exe",
        "C:\Program Files\PostgreSQL\17\bin\pg_dump.exe",
        "C:\Program Files\PostgreSQL\16\bin\pg_dump.exe"
    )
    $pgDump = $candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
}
if (-not $pgDump) {
    Write-Host "pg_dump.exe not found on PATH or standard PostgreSQL directories." -ForegroundColor Red
    exit 1
}

Write-Host "Creating local backup of '$targetDb' on $($dbInfo.host):$($dbInfo.port) -> $backupFile" -ForegroundColor Cyan

$prevPgPass = $env:PGPASSWORD
try {
    if (-not $env:PGPASSWORD -and $dbInfo.password) {
        $env:PGPASSWORD = $dbInfo.password
    }
    & $pgDump -U $dbInfo.user -h $dbInfo.host -p $dbInfo.port -d $targetDb -F p --no-owner --no-privileges -f $backupFile
    $dumpExit = $LASTEXITCODE
} finally {
    $env:PGPASSWORD = $prevPgPass
}

if ($dumpExit -eq 0 -and (Test-Path $backupFile) -and ((Get-Item $backupFile).Length -gt 0)) {
    $sizeKb = [math]::Round((Get-Item $backupFile).Length / 1KB, 2)
    Write-Host "Backup completed successfully ($sizeKb KB): $backupFile" -ForegroundColor Green
} else {
    Write-Host "Backup failed or produced an empty file." -ForegroundColor Red
    exit 1
}
