# Finite Reddit API poll. Run from a checkout with the RedTraces stack running.
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
Push-Location $repo
try {
    if (-not (Test-Path -LiteralPath '.\outputs\reddit-runtime\praw\__init__.py')) {
        python -m pip install --target .\outputs\reddit-runtime --no-compile --no-deps --only-binary=:all: praw==7.8.2 prawcore==2.4.0 update-checker==0.18.0 websocket-client==1.9.2
        if ($LASTEXITCODE -ne 0) {throw 'Could not install isolated Reddit dependencies.'}
    }
    $options = @('--env-file', '.env')
    if (Test-Path -LiteralPath '.env.reddit') {
        $options += @('--env-file', '.env.reddit')
    }
    docker compose @options -f compose.yaml -f compose.reddit.yaml run --rm --no-deps -T reddit
    $code = $LASTEXITCODE
} finally {
    Pop-Location
}
exit $code
