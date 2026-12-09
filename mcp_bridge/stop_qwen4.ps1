param([int]$Port = 8080)

$ErrorActionPreference = "Stop"
$stopper = "<BENCH_DATA_ROOT>\08_總結報告與模式切換配置包\stop_all.ps1"
if (-not (Test-Path $stopper)) {
    throw "Mode stopper not found: $stopper"
}
& $stopper -Port $Port
