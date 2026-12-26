# Use the prepared Windows CPU environment and isolated dashboard build.
# Run "api" and "dashboard" in separate foreground terminals. Ctrl+C stops each one.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidateSet('api','dashboard','check')][string]$Service,
    [Parameter(Mandatory)][string]$PreparedDirectory
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$work = (Resolve-Path -LiteralPath $PreparedDirectory).Path
$python = Join-Path $work 'localcpu\Scripts\python.exe'
$dashboard = Join-Path $work 'ui'
$models = Join-Path $root 'outputs\social-v2\runtime'
$entry = 'node_modules\vinext\dist\cli.js'
foreach ($path in @($python, "$work\nativepkg", "$dashboard\$entry", "$dashboard\dist", "$models\social.joblib", "$models\report-1.9.1\model.joblib")) {
    if (-not (Test-Path -LiteralPath $path)) { throw "Prepared file or directory missing at $path" }
}
if ($Service -eq 'check') {
    $response = Invoke-WebRequest -Uri 'http://127.0.0.1:5175/' -UseBasicParsing -TimeoutSec 15
    if ($response.StatusCode -ne 200) { throw 'Dashboard unavailable' }
    & $python "$PSScriptRoot\test_inference.py" --port 8201
    if ($LASTEXITCODE -ne 0) { throw 'Inference check failed' }
    return
}
if ($Service -eq 'dashboard') {
    Push-Location -LiteralPath $dashboard
    try { & node $entry start -p 5175 -H 127.0.0.1 }
    finally { Pop-Location }
} else {
    $values = @{
        PYTHONPATH="$work\nativepkg;$root\redtraces-core"
        CTI_SOCIAL_DIRECTORY=$models
        OMP_NUM_THREADS='3'
        OPENBLAS_NUM_THREADS='1'
        HF_HUB_OFFLINE='1'
        HF_HOME="$work\hf"
        PYTHONUTF8='1'
        TEMP=$work
        TMP=$work
    }
    $original = @{}
    Push-Location -LiteralPath "$root\redtraces-core"
    try {
        foreach ($name in $values.Keys) {
            $original[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
            [Environment]::SetEnvironmentVariable($name, $values[$name], 'Process')
        }
        & $python -m api.local_inference
    } finally {
        foreach ($name in $original.Keys) {
            [Environment]::SetEnvironmentVariable($name, $original[$name], 'Process')
        }
        Pop-Location
    }
}
if ($LASTEXITCODE -ne 0) { throw "Could not run $Service" }
