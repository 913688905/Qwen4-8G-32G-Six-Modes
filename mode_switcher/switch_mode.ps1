param(
    [Parameter(Position = 0)]
    [string]$Mode = "1_std_strata",
    [int]$Port = 8080,
    [switch]$Eager,
    [int]$IdleUnloadSeconds = 300,
    [string]$Task = "daily",
    [int]$ContextTokens = 0
)

$ErrorActionPreference = "Stop"
$py = (Get-Command python -ErrorAction SilentlyContinue).Source
if (-not $py) { $py = "<STRATA_TERMINAL_DIR>\python\python.exe" }
$script = Join-Path $PSScriptRoot "qwen4_mode_switcher.py"

$argList = @($script, "switch", "--mode", $Mode, "--port", "$Port", "--idle-unload", "$IdleUnloadSeconds", "--task", $Task, "--context-tokens", "$ContextTokens")
if ($Eager) { $argList += "--eager" }

& $py @argList
