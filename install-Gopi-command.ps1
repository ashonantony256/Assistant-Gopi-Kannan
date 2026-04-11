$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$shimDirs = @(
    (Join-Path $env:USERPROFILE ".jarvis\bin"),
    (Join-Path $env:USERPROFILE ".Gopi\bin")
)
$shimContent = @"
@echo off
set "Gopi_ROOT=$repoRoot"
if exist "%Gopi_ROOT%\Gopi.py" (
    py -3 "%Gopi_ROOT%\Gopi.py" %*
) else (
    echo Gopi installation is broken. Could not find: %Gopi_ROOT%\Gopi.py
    exit /b 1
)
"@

foreach ($shimDir in $shimDirs) {
    New-Item -ItemType Directory -Force -Path $shimDir | Out-Null
    $shimPath = Join-Path $shimDir "Gopi.cmd"
    Set-Content -Path $shimPath -Value $shimContent -Encoding ASCII
}

$currentUserPath = [Environment]::GetEnvironmentVariable("Path", "User")
if (-not $currentUserPath) {
    $currentUserPath = ""
}

$pathEntries = $currentUserPath -split ";" | Where-Object { $_ -ne "" }
$updatedPath = $currentUserPath

foreach ($shimDir in $shimDirs) {
    $alreadyPresent = $pathEntries | Where-Object { $_.TrimEnd("\\") -ieq $shimDir.TrimEnd("\\") }
    if (-not $alreadyPresent) {
        $updatedPath = if ($updatedPath.Trim()) { "$updatedPath;$shimDir" } else { $shimDir }
        Write-Host "Added to user PATH: $shimDir"
    } else {
        Write-Host "Already in user PATH: $shimDir"
    }
}

if ($updatedPath -ne $currentUserPath) {
    [Environment]::SetEnvironmentVariable("Path", $updatedPath, "User")
}

$env:Path = if ($env:Path.Trim()) { "$updatedPath;$env:Path" } else { $updatedPath }

Write-Host "Installed command: Gopi"
Write-Host "Open a new terminal and run: Gopi"
