$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$ollamaExecutable = Join-Path $projectRoot '.tools\ollama\ollama.exe'
if (!(Test-Path -LiteralPath $ollamaExecutable -PathType Leaf)) {
    throw "Portable Ollama executable not found at $ollamaExecutable."
}

$env:OLLAMA_HOST = '127.0.0.1:11434'
$env:OLLAMA_MODELS = Join-Path $projectRoot 'data\ollama-models'
$env:OLLAMA_NO_CLOUD = '1'
New-Item -ItemType Directory -Path $env:OLLAMA_MODELS -Force | Out-Null
& $ollamaExecutable serve
exit $LASTEXITCODE
