param(
    [switch]$UseDockerPgLoader
)

$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
$EnvFile = Join-Path $RepoRoot ".env"

if (-not (Test-Path $EnvFile)) {
    throw "Missing .env file at $EnvFile. Copy .env.example to .env and set your credentials first."
}

Get-Content $EnvFile | ForEach-Object {
    $line = $_.Trim()
    if ($line -and -not $line.StartsWith("#") -and $line.Contains("=")) {
        $parts = $line.Split("=", 2)
        [Environment]::SetEnvironmentVariable($parts[0].Trim(), $parts[1].Trim(), "Process")
    }
}

$env:PGPASSWORD = $env:PG_PASSWORD
$PythonExe = Join-Path $RepoRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $PythonExe)) {
    throw "Virtual environment Python not found at $PythonExe"
}

Write-Host "=== Step 1: Rebuild Target PostgreSQL 16 Database ($($env:PG_DB)) ===" -ForegroundColor Cyan
psql -h $env:PG_HOST -p $env:PG_PORT -U $env:PG_USER -d postgres -v ON_ERROR_STOP=1 -c "DROP DATABASE IF EXISTS `"$($env:PG_DB)`" WITH (FORCE);"
if ($LASTEXITCODE -ne 0) { throw "Failed to drop database $($env:PG_DB)" }

psql -h $env:PG_HOST -p $env:PG_PORT -U $env:PG_USER -d postgres -v ON_ERROR_STOP=1 -c "CREATE DATABASE `"$($env:PG_DB)`";"
if ($LASTEXITCODE -ne 0) { throw "Failed to create database $($env:PG_DB)" }

Write-Host "=== Step 2: Deploy PostgreSQL 16 Schemas, Extensions & DDL ===" -ForegroundColor Cyan
psql -h $env:PG_HOST -p $env:PG_PORT -U $env:PG_USER -d $env:PG_DB -v ON_ERROR_STOP=1 -f "$RepoRoot\02_pg_ddl\01_salesops_tables.sql"
if ($LASTEXITCODE -ne 0) { throw "Failed to apply 01_salesops_tables.sql" }

Write-Host "=== Step 3: Stream Historical Data ===" -ForegroundColor Cyan
$LoadedViaPgLoader = $false
if ($UseDockerPgLoader -and (Get-Command docker -ErrorAction SilentlyContinue) -and (Test-Path "\\.\pipe\dockerDesktopLinuxEngine")) {
    docker run --rm --add-host=host.docker.internal:host-gateway `
        -e "MSSQL_USER=$($env:MSSQL_USER)" `
        -e "MSSQL_PASSWORD=$($env:MSSQL_PASSWORD)" `
        -e "MSSQL_SERVER=host.docker.internal" `
        -e "MSSQL_DB=$($env:MSSQL_DB)" `
        -e "PG_USER=$($env:PG_USER)" `
        -e "PG_PASSWORD=$($env:PG_PASSWORD)" `
        -e "PG_HOST=host.docker.internal" `
        -e "PG_PORT=$($env:PG_PORT)" `
        -e "PG_DB=$($env:PG_DB)" `
        -v "${RepoRoot}\03_data_load:/data" `
        dimitri/pgloader:latest pgloader --on-error-stop /data/01_salesops.load

    $PgLoaderExit = $LASTEXITCODE
    $LoadedCount = (psql -h $env:PG_HOST -p $env:PG_PORT -U $env:PG_USER -d $env:PG_DB -t -A -c "SELECT COUNT(*) FROM sales.customers;").Trim()
    if ($PgLoaderExit -eq 0 -and [int]$LoadedCount -gt 0) {
        $LoadedViaPgLoader = $true
    } else {
        Write-Warning "pgloader imported 0 rows or failed (exit=$PgLoaderExit); falling back to load_via_python.py..."
    }
}

if (-not $LoadedViaPgLoader) {
    & $PythonExe "$RepoRoot\03_data_load\load_via_python.py"
    if ($LASTEXITCODE -ne 0) { throw "Python data load failed with exit code $LASTEXITCODE" }
}

Write-Host "=== Step 4: Synchronize IDENTITY Sequences ===" -ForegroundColor Cyan
psql -h $env:PG_HOST -p $env:PG_PORT -U $env:PG_USER -d $env:PG_DB -v ON_ERROR_STOP=1 -f "$RepoRoot\03_data_load\02_reset_sequences.sql"
if ($LASTEXITCODE -ne 0) { throw "Failed to reset sequences" }

Write-Host "=== Step 5: Deploy Triggers & PL/pgSQL Routines ===" -ForegroundColor Cyan
Get-ChildItem "$RepoRoot\04_pg_programmability\*.sql" | Sort-Object Name | ForEach-Object {
    Write-Host "Applying $($_.Name)..."
    psql -h $env:PG_HOST -p $env:PG_PORT -U $env:PG_USER -d $env:PG_DB -v ON_ERROR_STOP=1 -f $_.FullName
    if ($LASTEXITCODE -ne 0) { throw "Failed to apply $($_.Name)" }
}

Write-Host "=== Step 6: Execute Automated 6-Gate Python Parity Suite ===" -ForegroundColor Cyan
& $PythonExe "$RepoRoot\05_validation\validate_salesops_parity.py"
if ($LASTEXITCODE -ne 0) { throw "Parity validation failed with exit code $LASTEXITCODE" }