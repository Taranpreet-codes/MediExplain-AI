$ErrorActionPreference = "Stop"

Write-Host "=== MediExplain AI Setup ==="

if (-not (Test-Path ".venv")) {
    Write-Host "Creating virtual environment (.venv) with Python 3.12..."
    $py312 = Get-Command py -ErrorAction SilentlyContinue
    if ($py312) {
        $ver = & py -3.12 --version 2>&1
        if ($LASTEXITCODE -eq 0 -and ($ver | Out-String) -match "Python 3\.12\.") {
            & py -3.12 -m venv .venv
            if ($LASTEXITCODE -ne 0) { throw "Failed to create .venv with 'py -3.12'." }
        } else {
            throw "Python 3.12 was not found via 'py -3.12'. Install Python 3.12 (https://www.python.org/downloads/) and retry."
        }
    } else {
        $pyCmd = Get-Command python -ErrorAction SilentlyContinue
        if (-not $pyCmd) {
            throw "Python 3.12 is not installed or not on PATH. Install Python 3.12 (https://www.python.org/downloads/) and retry."
        }
        $ver = & python --version 2>&1
        if ($LASTEXITCODE -ne 0 -or ($ver | Out-String) -notmatch "Python 3\.12\.") {
            throw "Found '$ver', but MediExplain AI requires Python 3.12. Install Python 3.12 (https://www.python.org/downloads/) and retry."
        }
        & python -m venv .venv
        if ($LASTEXITCODE -ne 0) { throw "Failed to create .venv with Python 3.12." }
    }
}

Write-Host "Installing pinned dependencies from requirements.txt..."
.\.venv\Scripts\python.exe -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { throw "pip upgrade failed." }
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw "pip install -r requirements.txt failed." }

if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "Copied .env.example to .env (add your Langfuse keys if using cloud tracing)."
}

Write-Host "Checking Ollama server and models..."
try {
    Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/tags" -TimeoutSec 3 -ErrorAction Stop | Out-Null
} catch {
    throw "Ollama server is not running on http://127.0.0.1:11434. Start it in a separate terminal with 'ollama serve' (or launch the Ollama desktop app) and re-run setup.ps1."
}

$ollamaList = ollama list 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "ollama list failed. Ensure Ollama is installed and 'ollama serve' is running."
}

$ollamaText = $ollamaList | Out-String

if ($ollamaText -notmatch "qwen3:4b") {
    Write-Host "Pulling qwen3:4b..."
    ollama pull qwen3:4b
    if ($LASTEXITCODE -ne 0) { throw "Failed to pull qwen3:4b." }
}

if ($ollamaText -notmatch "nomic-embed-text") {
    Write-Host "Pulling nomic-embed-text..."
    ollama pull nomic-embed-text
    if ($LASTEXITCODE -ne 0) { throw "Failed to pull nomic-embed-text." }
}

Write-Host "Running Phase 0 smoke test..."
.\.venv\Scripts\python.exe -m scripts.smoke_test
if ($LASTEXITCODE -ne 0) { throw "Smoke test failed." }

Write-Host "Setup complete. Next: python scripts\build_index.py"
