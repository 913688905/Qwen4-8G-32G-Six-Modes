param(
    [string]$Mode = "1_std_strata",
    [int]$Port = 8080,
    [switch]$Eager,
    [int]$IdleUnloadSeconds = 300
)

$ErrorActionPreference = "Stop"
$switcher = "<BENCH_DATA_ROOT>\08_總結報告與模式切換配置包\switch_mode.ps1"
if (-not (Test-Path $switcher)) {
    throw "Mode switcher not found: $switcher"
}
& $switcher -Mode $Mode -Port $Port -Eager:$Eager -IdleUnloadSeconds $IdleUnloadSeconds
