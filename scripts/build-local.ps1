$ErrorActionPreference = "Stop"

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    Write-Error "Docker CLI not found. Please install and start Docker Desktop."
    exit 1
}

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$ImageName = "crypto-exchange-icons-builder"
$Dockerfile = Join-Path $RepoRoot "scripts\Dockerfile"

docker build -q -t $ImageName -f $Dockerfile $RepoRoot | Out-Null
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}

docker run --rm -v "${RepoRoot}:/workspace" $ImageName @args
exit $LASTEXITCODE
