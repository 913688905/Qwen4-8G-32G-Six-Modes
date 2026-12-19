# Run in Windows PowerShell or PowerShell 7. Only the start command opens a background worker.
$ErrorActionPreference = 'Stop'
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
$client = Join-Path $PSScriptRoot 'src\qwen.py'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) { throw 'Missing the project Python environment.' }
$previous = $env:PYTHONUTF8
try {
    $env:PYTHONUTF8 = '1'
    if ($args.Count -eq 0) {
        & $python -B $client status
        exit $LASTEXITCODE
    }
    if ($args[0] -ne 'start') {
        if ($MyInvocation.ExpectingInput) {
            # Windows PowerShell can otherwise silently replace notes with question marks.
            $previousPipeEncoding = $OutputEncoding
            try {
                $OutputEncoding = [Text.UTF8Encoding]::new($false, $true)
                $input | & $python -B $client @args
            } finally {
                $OutputEncoding = $previousPipeEncoding
            }
        } else {
            & $python -B $client @args
        }
        exit $LASTEXITCODE
    }
    $flags = @()
    foreach ($flag in ($args | Select-Object -Skip 1)) {
        if ($flag -notmatch '^(--office|--agent|--network|--companion|--dedicated-text|--portable-fast|--(portable-)?idle=[0-9]{1,4})$') {
            throw 'Flags available: --office --agent --network --companion --dedicated-text --portable-fast --idle=240 --portable-idle=30'
        }
        $flags += $flag
    }
    $listener = [Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners()
    if ($listener | Where-Object { $_.Port -eq 18081 }) {
        throw 'Port 18081 is occupied. Check Qwen4.ps1 status.'
    }
    $runtime = Join-Path $PSScriptRoot 'runtime'
    [void][IO.Directory]::CreateDirectory($runtime)
    $log = Join-Path $runtime ('start-' + [Guid]::NewGuid().ToString('N'))
    $cli = @('-B','src\gateway.py') + $flags
    $process = Start-Process -FilePath $python -ArgumentList $cli -WorkingDirectory $PSScriptRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput "$log.out.log" -RedirectStandardError "$log.err.log"
    for ($attempt=0; $attempt -lt 60; $attempt++) {
        Start-Sleep -Milliseconds 250
        if ($process.HasExited) { throw "Gateway exited. See $log.err.log" }
        $listenersNow = [Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners()
        if ($listenersNow | Where-Object { $_.Port -eq 18081 }) {
            & $python -B $client status
            exit $LASTEXITCODE
        }
    }
    throw "Startup still pending. See $log.err.log"
} finally {
    $env:PYTHONUTF8 = $previous
}
