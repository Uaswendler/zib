<#
  Zib setup — Windows, Python 3.11, an NVIDIA GPU recommended.

  Creates the two virtual environments Zib needs, installs everything, pulls the model,
  caches the speech-to-text model, and writes START-ZIB.bat. Re-runnable: it skips what
  already exists. Run it from the repo folder:

      powershell -ExecutionPolicy Bypass -File .\setup.ps1

  Options:
      -ZibHome     C:\AI\zib       where Zib keeps memory, logs, reminders (the app venv goes here)
      -KokoroHome  C:\AI\kokoro    where the separate text-to-speech venv goes
      -Model       qwen3.6:35b-a3b the Ollama model (use a smaller VISION model on weaker GPUs)
      -Cuda        cu128           PyTorch CUDA build; pass "cpu" for no GPU (slower)
#>
param(
  [string]$ZibHome    = "C:\AI\zib",
  [string]$KokoroHome = "C:\AI\kokoro",
  [string]$Model      = "qwen3.6:35b-a3b",
  [string]$Cuda       = "cu128"
)
$ErrorActionPreference = "Stop"
$repo = $PSScriptRoot
function Say($m) { Write-Host "`n>> $m" -ForegroundColor Cyan }

# --- prerequisites -------------------------------------------------------------------------------
Say "Checking prerequisites"
$py = (Get-Command python -ErrorAction SilentlyContinue)
if (-not $py) { throw "Python 3.11 not found on PATH. Install it from python.org, tick 'Add to PATH', and re-run." }
if (-not (Get-Command ollama -ErrorAction SilentlyContinue)) {
  Write-Warning "Ollama not found on PATH. Install it from https://ollama.com, then re-run (or pull the model yourself)."
}

# --- app venv ------------------------------------------------------------------------------------
Say "Setting up the app environment at $ZibHome"
New-Item -ItemType Directory -Force -Path $ZibHome | Out-Null
$appVenv = Join-Path $ZibHome "venv"
if (-not (Test-Path (Join-Path $appVenv "Scripts\python.exe"))) { python -m venv $appVenv }
$appPy = Join-Path $appVenv "Scripts\python.exe"
& $appPy -m pip install --upgrade pip
& $appPy -m pip install -r (Join-Path $repo "requirements.txt")
& $appPy -m playwright install chromium   # the browser Zib uses to read web pages for you

# --- text-to-speech venv (torch lives here, apart from the app) ----------------------------------
Say "Setting up the Kokoro text-to-speech environment at $KokoroHome"
New-Item -ItemType Directory -Force -Path $KokoroHome | Out-Null
$ttsVenv = Join-Path $KokoroHome "venv"
if (-not (Test-Path (Join-Path $ttsVenv "Scripts\python.exe"))) { python -m venv $ttsVenv }
$ttsPy = Join-Path $ttsVenv "Scripts\python.exe"
& $ttsPy -m pip install --upgrade pip
if ($Cuda -eq "cpu") {
  & $ttsPy -m pip install torch
} else {
  & $ttsPy -m pip install "torch==2.11.0+$Cuda" --index-url "https://download.pytorch.org/whl/$Cuda"
}
& $ttsPy -m pip install -r (Join-Path $repo "requirements-tts.txt")

# --- models --------------------------------------------------------------------------------------
if (Get-Command ollama -ErrorAction SilentlyContinue) {
  Say "Pulling the Ollama model: $Model  (this is the big download)"
  ollama pull $Model
}
Say "Caching the speech-to-text model (faster-whisper small.en)"
& $appPy -c "from faster_whisper import WhisperModel; WhisperModel('small.en'); WhisperModel('base.en')"

# --- launcher ------------------------------------------------------------------------------------
Say "Writing START-ZIB.bat"
$bat = "@echo off`r`ncd /d `"%~dp0`"`r`nset ZIB_HOME=$ZibHome`r`nset ZIB_KOKORO_VENV=$ttsVenv`r`nset ZIB_MODEL=$Model`r`nstart `"`" `"$appVenv\Scripts\pythonw.exe`" -m zib.watchdog"
Set-Content -Path (Join-Path $repo "START-ZIB.bat") -Value $bat -Encoding ASCII

Say "Done. Start Zib by double-clicking START-ZIB.bat (or run it from this folder)."
Write-Host "   First launch warms the models and can take a minute." -ForegroundColor DarkGray
