param(
    [int]$Port = 8080
)

$ErrorActionPreference = "Stop"
$py = (Get-Command python -ErrorAction SilentlyContinue).Source
if (-not $py) { $py = "<STRATA_TERMINAL_DIR>\python\python.exe" }
$script = Join-Path $PSScriptRoot "qwen4_mode_switcher.py"
& $py $script stop --port $Port
