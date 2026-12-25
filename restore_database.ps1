param (
    [Parameter(Mandatory=$true)]
    [string]$BackupFile,
    [string]$DatabaseName = "",
    [switch]$Force
)

# PostgreSQL Database Restore for Expandit Attendance System (Localhost Only)
$ErrorActionPreference = "Stop"

if (-not (Test-Path $BackupFile)) {
    Write-Host "Specified backup file does not exist: $BackupFile" -ForegroundColor Red
    exit 1
}

$pythonExe = Join-Path $PSScriptRoot "backend\.venv\Scripts\python.exe"
$envFile = Join-Path $PSScriptRoot "backend\.env"

$dbInfoJson = & $pythonExe -c "import json, os; from urllib.parse import urlparse, unquote; from dotenv import load_dotenv; load_dotenv(r'$envFile'); u = urlparse(os.getenv('DATABASE_URL', '')); print(json.dumps({'host': u.hostname or 'localhost', 'port': str(u.port or 5432), 'user': unquote(u.username or 'attendance_user'), 'password': unquote(u.password or ''), 'db': u.path.lstrip('/') or 'attendance_system'}))"
if ($LASTEXITCODE -ne 0) {
    Write-Host "Failed to parse database configuration from backend/.env" -ForegroundColor Red
    exit 1
}

$dbInfo = $dbInfoJson | ConvertFrom-Json
$targetDb = if ($DatabaseName) { $DatabaseName } else { $dbInfo.db }

if ($dbInfo.host -notin @("localhost", "127.0.0.1", "::1")) {
    Write-Host "Refusing to restore against non-localhost host: $($dbInfo.host)" -ForegroundColor Red
    exit 1
}

if ($targetDb -eq $dbInfo.db -and -not $Force) {
    $confirm = Read-Host "Type RESTORE to confirm restoring into '$targetDb' on $($dbInfo.host)"
    if ($confirm -ne "RESTORE") {
        Write-Host "Restore cancelled." -ForegroundColor Yellow
        exit 0
    }
}

$psql = (Get-Command psql.exe -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty Source)
if (-not $psql) {
    $candidates = @(
        "C:\Program Files\PostgreSQL\18\bin\psql.exe",
        "C:\Program Files\PostgreSQL\17\bin\psql.exe",
        "C:\Program Files\PostgreSQL\16\bin\psql.exe"
    )
    $psql = $candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
}
if (-not $psql) {
    Write-Host "psql.exe not found on PATH or standard PostgreSQL directories." -ForegroundColor Red
    exit 1
}

Write-Host "Restoring '$targetDb' on $($dbInfo.host):$($dbInfo.port) from: $BackupFile" -ForegroundColor Cyan

$prevPgPass = $env:PGPASSWORD
try {
    if (-not $env:PGPASSWORD -and $dbInfo.password) {
        $env:PGPASSWORD = $dbInfo.password
    }
    & $psql -v ON_ERROR_STOP=1 -U $dbInfo.user -h $dbInfo.host -p $dbInfo.port -d $targetDb -f $BackupFile
    $restoreExit = $LASTEXITCODE
} finally {
    $env:PGPASSWORD = $prevPgPass
}

if ($restoreExit -eq 0) {
    Write-Host "Database '$targetDb' restored successfully!" -ForegroundColor Green
} else {
    Write-Host "Restore encountered an error." -ForegroundColor Red
    exit 1
}
