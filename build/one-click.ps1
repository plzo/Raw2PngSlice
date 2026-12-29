param([ValidateSet('portable', 'installer')][string]$Kind)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
Set-Location -LiteralPath $root
$env:PYTHONUTF8 = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
try {
    $candidates = @()
    $venvPython = Join-Path $root 'local-only\venv\Scripts\python.exe'
    if (Test-Path -LiteralPath $venvPython) { $candidates += $venvPython }
    $candidates += @(Get-Command python.exe -All -ErrorAction SilentlyContinue | ForEach-Object { $_.Source })
    $py = Get-Command py.exe -ErrorAction SilentlyContinue
    if ($py) {
        $fromLauncher = & $py.Source -3 -c 'import sys; print(sys.executable)' 2>$null
        if ($LASTEXITCODE -eq 0) { $candidates += $fromLauncher }
    }
    $python = $null
    $fallback = $null
    # A rejected candidate can write a Python traceback to stderr; this is expected.
    $ErrorActionPreference = 'Continue'
    foreach ($candidate in ($candidates | Select-Object -Unique)) {
        if ($candidate -like '*\WindowsApps\*') { continue }
        & $candidate (Join-Path $PSScriptRoot 'check_environment.py') 2>$null
        if ($LASTEXITCODE -ne 0) { continue }
        if (-not $fallback) { $fallback = $candidate }
        & $candidate (Join-Path $PSScriptRoot 'check_environment.py') dependencies 2>$null
        if ($LASTEXITCODE -eq 0) { $python = $candidate; break }
    }
    $ErrorActionPreference = 'Stop'
    if (-not $python) {
        if (-not $fallback) { throw 'Build requires 64-bit Python 3.10+ with Tkinter. End users do NOT need Python.' }
        if (-not (Test-Path -LiteralPath $venvPython)) {
            & $fallback -m venv (Join-Path $root 'local-only\venv')
            if ($LASTEXITCODE -ne 0) { throw 'Could not create the isolated build environment.' }
        }
        $python = $venvPython
        & $python -m pip install -r (Join-Path $PSScriptRoot 'requirements.txt')
        if ($LASTEXITCODE -ne 0) { throw 'Build dependency installation failed.' }
    }
    & $python (Join-Path $PSScriptRoot 'package.py') $Kind --reuse
    if ($LASTEXITCODE -ne 0) { throw 'Packaging failed. See the output and local-only/validation.' }
    Write-Host 'Done: local-only/release'
} catch {
    Write-Host $_ -ForegroundColor Red
    exit 1
}
