$ErrorActionPreference = "Stop"

Write-Host "=== MediExplain AI Setup ==="

if (-not (Test-Path ".venv")) {
    Write-Host "Creating virtual environment (.venv)..."
    python -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw "Failed to create .venv (ensure Python 3.12 is on PATH)." }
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

Write-Host "Checking Ollama models..."
$ollamaList = ollama list 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "ollama list failed. Ensure Ollama is installed and 'ollama serve' is running."
}

if ($ollamaList -notmatch "qwen3:4b") {
    Write-Host "Pulling qwen3:4b..."
    ollama pull qwen3:4b
    if ($LASTEXITCODE -ne 0) { throw "Failed to pull qwen3:4b." }
}

if ($ollamaList -notmatch "nomic-embed-text") {
    Write-Host "Pulling nomic-embed-text..."
    ollama pull nomic-embed-text
    if ($LASTEXITCODE -ne 0) { throw "Failed to pull nomic-embed-text." }
}

Write-Host "Running Phase 0 smoke test..."
.\.venv\Scripts\python.exe -m scripts.smoke_test
if ($LASTEXITCODE -ne 0) { throw "Smoke test failed." }

Write-Host "Setup complete. Next: python scripts\build_index.py"
