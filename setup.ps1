<#
  Sets up Zib on Windows, or updates him. No Python, Git or admin rights needed.

      powershell -ExecutionPolicy Bypass -File .\setup.ps1

  Everything goes in one folder except Ollama, its models, the speech models and Zib's browser,
  which go where those programs normally keep them. Running it again updates Zib, and keeps his
  memory, his folder and the options you chose.

  Options:
      -ZibHome  <folder>   where Zib lives (default: %LOCALAPPDATA%\Zib)
      -Model    <name>     an Ollama model that can read pictures (default: chosen for your graphics card)
      -Speech   cpu|gpu    where he hears and talks. gpu needs an NVIDIA card and a much bigger download
      -Yes                 do not ask before starting
      -PlanOnly            show what would be chosen, as JSON, and stop
      -DryRun              print every step without doing any of it
#>
param(
  [string]$ZibHome = "",
  [string]$Model = "",
  [ValidateSet("", "cpu", "gpu")][string]$Speech = "",
  [switch]$Yes,
  [switch]$PlanOnly,
  [switch]$DryRun,
  [string]$PretendCard = ""   # for the tests: "name,memory in MB"
)
# Keep this file plain ASCII: Windows PowerShell misreads anything else.
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

$OLLAMA_URL = "http://127.0.0.1:11434"
$TORCH = "torch==2.11.0"
$OLLAMA_SIGNER = '(^|, )O="?Ollama Inc\.?"?(,|$)'
$OTHER_DOWNLOADS_GB = @{ cpu = 5; gpu = 9 }   # Ollama, Python, his voice, his ears and his browser
# Smallest card memory (MB, a little under the advertised size), model, download in GB
$BRAINS = @(
  @{ From = 22000; Model = "qwen3.6:35b-a3b"; GB = 24 },
  @{ From = 7500; Model = "qwen3.5:9b"; GB = 7 },   # uses 5.4 GB
  @{ From = 0; Model = "qwen3.5:4b"; GB = 4 }       # uses 3 GB. The 2b version often says nothing at all
)
$BIG_BRAIN = $BRAINS[0].Model   # anything else gets extra checks before it acts: see zib/careful.py

function Say($text) { Write-Host "`n>> $text" -ForegroundColor Cyan }

function Find-OldHome {
  # An update goes where Zib already is: his Start menu shortcut knows
  $link = Join-Path ([Environment]::GetFolderPath("Programs")) "Zib.lnk"
  if (Test-Path $link) {
    $target = (New-Object -ComObject WScript.Shell).CreateShortcut($link).TargetPath
    if ($target -like "*\start-zib.cmd" -and (Test-Path $target)) { return Split-Path $target }
  }
  return Join-Path $env:LOCALAPPDATA "Zib"
}

function Get-OldChoice([string]$name) {
  $launcher = Join-Path $ZibHome "start-zib.cmd"
  if ((Test-Path $launcher) -and ((Get-Content $launcher -Raw) -match "$name=([\w./:-]+)")) { return $Matches[1] }
  return ""
}

function Get-Card {
  if ($PretendCard) { $name, $mb = $PretendCard -split ","; return @{ Name = $name; MB = [int]$mb } }
  $cards = @()
  $smi = Get-Command nvidia-smi.exe -ErrorAction SilentlyContinue
  if ($smi) {
    foreach ($line in @(& $smi.Source "--query-gpu=name,memory.total" "--format=csv,noheader,nounits")) {
      if ($line -match '^(.+),\s*(\d+)\s*$') { $cards += @{ Name = $Matches[1]; MB = [int]$Matches[2] } }
    }
  }
  # Ollama also runs on AMD cards. Windows' own memory figure stops at 4 GB, so read the driver's.
  $drivers = "HKLM:\SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}\0*"
  foreach ($driver in @(Get-ItemProperty $drivers -ErrorAction SilentlyContinue)) {
    $bytes = $driver."HardwareInformation.qwMemorySize"
    if ($driver.DriverDesc -match "AMD|Radeon" -and $bytes) { $cards += @{ Name = $driver.DriverDesc; MB = [int]($bytes / 1MB) } }
  }
  if (-not $cards) { return @{ Name = "none that Zib can use"; MB = 0 } }
  return $cards | Sort-Object { $_.MB } -Descending | Select-Object -First 1
}

function Get-Plan {
  $card = Get-Card
  $brain = $BRAINS | Where-Object { $card.MB -ge $_.From } | Select-Object -First 1
  $chosen = $brain.Model; $size = $brain.GB
  if ($Model) {
    $known = $BRAINS | Where-Object { $_.Model -eq $Model } | Select-Object -First 1
    $chosen = $Model; $size = if ($known) { $known.GB } else { 0 }
  }
  return [ordered]@{ home = $ZibHome; card = $card.Name; card_mb = $card.MB; model = $chosen
                     model_gb = $size; speech = $Speech; download_gb = $size + $OTHER_DOWNLOADS_GB[$Speech] }
}

function Run([string]$program, [string[]]$arguments) {
  if ($DryRun) { Write-Output "RUN $program $($arguments -join ' ')"; return }
  & $program @arguments | Out-Host
  if ($LASTEXITCODE -ne 0) { throw "This step failed (code $LASTEXITCODE): $program $($arguments -join ' ')" }
}

function Assert-Folder {
  # Updating removes old files from his code folder, so be certain it is his
  $code = Join-Path $ZibHome "zib"
  if (-not (Test-Path $code)) { return }
  $isHis = (Test-Path (Join-Path $code "watchdog.py")) -and (Test-Path (Join-Path $code "paths.py")) -and -not (Test-Path (Join-Path $code ".git"))
  $isEmpty = -not (Get-ChildItem $code -Force | Select-Object -First 1)
  $holdsThis = "$PSScriptRoot\".StartsWith("$code\", [StringComparison]::OrdinalIgnoreCase)
  $isSource = $code -eq (Join-Path $PSScriptRoot "zib")
  if ($holdsThis -or $isSource -or -not ($isHis -or $isEmpty)) { throw "$code already has something else in it. Pick another folder with -ZibHome." }
}

function Assert-Ready($plan) {
  if ($env:PROCESSOR_ARCHITECTURE -ne "AMD64") { throw "Zib needs 64-bit Windows on an Intel or AMD processor." }
  if ($plan.model -notmatch '^[\w./:-]+$') { throw "That does not look like a model name: $($plan.model)" }
  $running = Get-CimInstance Win32_Process -Filter "Name='pythonw.exe'" | Where-Object { $_.CommandLine -match '-m zib' }
  if ($running) { throw "Zib is running. Right-click him, choose Quit, then run this again." }
  if (Test-Path (Join-Path $ZibHome "venv")) { return }   # an update or a second try downloads far less
  $needed = [math]::Ceiling($plan.download_gb * 1.5)   # things take more room once unpacked
  foreach ($place in @($ZibHome, $env:LOCALAPPDATA) | Select-Object -Unique) {
    $drive = [IO.Path]::GetPathRoot([IO.Path]::GetFullPath($place)).TrimEnd(":\")
    $free = [math]::Floor((Get-PSDrive $drive).Free / 1GB)
    if ($free -lt $needed) { throw "Drive ${drive}: has $free GB free and Zib needs about $needed GB. Free some space, or pick a smaller model with -Model." }
  }
}

function Install-Uv {
  # uv brings the right Python with it, so whatever Python is on this PC does not matter
  if ($DryRun) { Write-Output "RUN uv installer into $ZibHome\tools"; return }
  $uv = Join-Path $ZibHome "tools\uv.exe"
  if (Test-Path $uv) { return }
  $env:UV_UNMANAGED_INSTALL = Join-Path $ZibHome "tools"   # its own folder, and no changes to PATH
  Invoke-RestMethod "https://astral.sh/uv/install.ps1" | Invoke-Expression
  if (-not (Test-Path $uv)) { throw "uv did not install. Check your internet connection and run this again." }
}

function Copy-Code {
  # Zib runs from his own folder, so the folder this script is in can be deleted afterwards
  $from = Join-Path $PSScriptRoot "zib"; $to = Join-Path $ZibHome "zib"
  if ($DryRun) { Write-Output "RUN copy $from to $to"; return }
  & robocopy.exe $from $to /MIR /XD __pycache__ /NJH /NJS /NDL /NFL /NP | Out-Null
  if ($LASTEXITCODE -ge 8) { throw "Could not copy Zib's code to $to" }
}

function New-Python([string]$folder) {
  if (-not $DryRun -and (Test-Path (Join-Path $folder "Scripts\python.exe"))) { return }
  Run (Join-Path $ZibHome "tools\uv.exe") @("venv", "--python", "3.11", "--managed-python", "--seed", $folder)
}

function Add-Packages([string]$folder, [string[]]$packages) {
  Run (Join-Path $ZibHome "tools\uv.exe") (@("pip", "install", "--python", (Join-Path $folder "Scripts\python.exe")) + $packages)
}

function Add-Runtime([string]$python) {
  # A fresh Windows lacks Microsoft's C++ files, which his voice and ears need. Their own installer
  # wants an admin, so put the copies that come with his window toolkit beside Python instead.
  if ($DryRun) { Write-Output "RUN put Microsoft's C++ files beside Python"; return }
  $toolkit = Join-Path (Split-Path (Split-Path $python)) "Lib\site-packages\PySide6"
  $files = @(Get-ChildItem $toolkit -Filter *140*.dll | Where-Object { $_.Name -match '^(msvcp|vcruntime|concrt|vcomp)140' })
  if (-not ($files | Where-Object { $_.Name -eq "msvcp140.dll" })) { throw "Microsoft's C++ files are missing from the download." }
  # Look for the folder rather than asking Python: an accent in the path can get garbled on the way back
  $pythons = @(Get-ChildItem (Join-Path $ZibHome "tools\python") -Directory -Filter "cpython-3.11*" | Where-Object { Test-Path (Join-Path $_.FullName "python.exe") })
  if (-not $pythons) { throw "Zib's Python is missing. Delete $ZibHome\tools and run this again." }
  foreach ($beside in $pythons.FullName) {
    foreach ($file in $files) { if (-not (Test-Path (Join-Path $beside $file.Name))) { Copy-Item $file.FullName $beside } }
  }
}

function Install-App {
  $folder = Join-Path $ZibHome "venv"; $python = Join-Path $folder "Scripts\python.exe"
  New-Python $folder
  Add-Packages $folder @("-r", (Join-Path $PSScriptRoot "requirements.txt"))
  Add-Runtime $python
  Run $python @("-m", "playwright", "install", "chromium")
  $ears = if ($Speech -eq "gpu") { "'small.en', 'base.en'" } else { "'base.en'," }
  Run $python @("-c", "from faster_whisper import WhisperModel; [WhisperModel(name, device='cpu', compute_type='int8') for name in ($ears)]")
}

function Install-Voice {
  $folder = Join-Path $ZibHome "speech\venv"
  $build = if ($Speech -eq "gpu") { "cu128" } else { "cpu" }
  New-Python $folder
  Add-Packages $folder @("$TORCH+$build", "--index-url", "https://download.pytorch.org/whl/$build")
  Add-Packages $folder @("-r", (Join-Path $PSScriptRoot "requirements-tts.txt"))
  # He talks offline, so everything his voice needs must be here before he starts
  Run (Join-Path $folder "Scripts\python.exe") @((Join-Path $ZibHome "zib\kokoro_worker.py"), "--download")
}

function Test-Ollama {
  try { Invoke-RestMethod "$OLLAMA_URL/api/version" -TimeoutSec 2 | Out-Null; return $true } catch { return $false }
}

function Find-Ollama {
  $usual = Join-Path $env:LOCALAPPDATA "Programs\Ollama\ollama.exe"
  if (Test-Path $usual) { return $usual }
  $found = Get-Command ollama.exe -ErrorAction SilentlyContinue
  if ($found) { return $found.Source }
}

function Close-OllamaWindow {
  # A fresh Ollama opens a welcome window over everything. Closing it leaves its server running.
  foreach ($try in 1..15) {
    $open = @(Get-Process "ollama app" -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowHandle -ne 0 })
    if ($open) { foreach ($app in $open) { try { $null = $app.CloseMainWindow() } catch { Write-Verbose "Ollama closed first: $_" } }; return }
    Start-Sleep 1
  }
}

function Install-Ollama {
  if ($DryRun) { Write-Output "RUN Ollama installer, if it is missing"; return }
  if (Find-Ollama) { return }
  $setup = Join-Path ([IO.Path]::GetTempPath()) "OllamaSetup-$([guid]::NewGuid().ToString('N')).exe"
  try {
    Invoke-WebRequest "https://ollama.com/download/OllamaSetup.exe" -OutFile $setup -UseBasicParsing
    $signature = Get-AuthenticodeSignature $setup
    if ($signature.Status -ne "Valid" -or $signature.SignerCertificate.Subject -notmatch $OLLAMA_SIGNER) { throw "The Ollama download is not signed by Ollama, so it was not run." }
    # Not -Wait: that also waits for Ollama itself, which the installer starts and which never ends
    $installer = Start-Process $setup -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART" -PassThru
    $null = $installer.Handle   # without this, Windows PowerShell loses the exit code
    $installer.WaitForExit()
    if ($installer.ExitCode -ne 0) { throw "The Ollama installer failed (code $($installer.ExitCode))." }
    foreach ($try in 1..15) { if (Test-Ollama) { break }; Start-Sleep 1 }
  } finally { Remove-Item $setup -ErrorAction SilentlyContinue }
  if (-not (Find-Ollama)) { throw "Ollama did not install. Get it from https://ollama.com, then run this again." }
  Close-OllamaWindow
}

function Wake-Brain($plan) {
  # The first load on a PC can take minutes. Get it over with now, not while someone waits for his first words.
  # Asking through Zib's own code loads it with his settings, and shows that he can really talk to it.
  if ($DryRun) { Write-Output "RUN say hi to $($plan.model)"; return }
  Write-Host "Waking him up for the first time. This can take a few minutes."
  $hello = "import os, sys; os.environ.update(ZIB_HOME=os.getcwd(), ZIB_MODEL=sys.argv[1], ZIB_CAREFUL=sys.argv[2]); " +
           "from zib import brain; from zib.memory import Memory; " +
           "sys.exit(0 if list(brain.reply(Memory(), (dict(role='user', content='hi'),))) else 1)"
  Push-Location $ZibHome
  try { Run (Join-Path $ZibHome "venv\Scripts\python.exe") @("-c", $hello, $plan.model, "$([int]($plan.model -ne $BIG_BRAIN))") }
  catch { Write-Warning "His brain downloaded but did not answer, so he may not work yet. Restart your PC, then start him." }
  finally { Pop-Location }
}

function Install-Brain($plan) {
  if ($DryRun) { Run "ollama" @("pull", $plan.model); Wake-Brain $plan; return }
  $ollama = Find-Ollama; $server = $null
  if (-not (Test-Ollama)) {
    $server = Start-Process $ollama -ArgumentList "serve" -WindowStyle Hidden -PassThru
    foreach ($try in 1..30) { if (Test-Ollama) { break }; Start-Sleep 1 }
  }
  try { Run $ollama @("pull", $plan.model); Wake-Brain $plan }
  catch { throw "Could not download $($plan.model). If you already had Ollama, update it from https://ollama.com, then run this again. ($_)" }
  finally {
    # /T: the loaded brain is a separate program that would otherwise stay in memory
    if ($server -and -not $server.HasExited) { & taskkill.exe /PID $server.Id /T /F | Out-Null }
  }
}

function Write-Launcher($plan) {
  # Paths are relative to the file, so any user name works
  $lines = @("@echo off", "rem Written by setup.ps1", "setlocal", "cd /d `"%~dp0`"", "set `"ZIB_HOME=%~dp0.`"",
             "set `"ZIB_KOKORO_VENV=%~dp0speech\venv`"", "if not defined ZIB_MODEL set `"ZIB_MODEL=$($plan.model)`"",
             "if not defined ZIB_SPEECH set `"ZIB_SPEECH=$($plan.speech)`"",
             "if not defined ZIB_CAREFUL set `"ZIB_CAREFUL=$([int]($plan.model -ne $BIG_BRAIN))`"",
             "start `"`" `"%~dp0venv\Scripts\pythonw.exe`" -m zib.watchdog")
  if ($DryRun) { Write-Output "WRITE start-zib.cmd"; $lines | ForEach-Object { Write-Output "  $_" }; return }
  $launcher = Join-Path $ZibHome "start-zib.cmd"
  Set-Content $launcher $lines -Encoding ASCII
  $shell = New-Object -ComObject WScript.Shell
  foreach ($place in "Desktop", "Programs") {
    try {
      $shortcut = $shell.CreateShortcut((Join-Path ([Environment]::GetFolderPath($place)) "Zib.lnk"))
      $shortcut.TargetPath = $launcher; $shortcut.WorkingDirectory = $ZibHome; $shortcut.WindowStyle = 7; $shortcut.Save()
    } catch { Write-Warning "Could not make a shortcut. Start Zib with $launcher" }   # some user names defeat it
  }
}

function Test-Zib {
  $python = Join-Path $ZibHome "venv\Scripts\python.exe"
  if ($DryRun) { Run $python @("-c", "import zib.app"); return }
  Push-Location $ZibHome
  try { Run $python @("-c", "import zib.app") } finally { Pop-Location }
}

if (-not $ZibHome) { $ZibHome = Find-OldHome }
$ZibHome = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($ZibHome)
if (-not $Model) { $Model = Get-OldChoice "ZIB_MODEL" }
if (-not $Speech) { $Speech = Get-OldChoice "ZIB_SPEECH" }
if (-not $Speech) { $Speech = "cpu" }
$plan = Get-Plan
if ($PlanOnly) { $plan | ConvertTo-Json; return }
Assert-Folder
if (-not $DryRun) { Assert-Ready $plan }

$memory = if ($plan.card_mb) { " ($([math]::Round($plan.card_mb / 1024)) GB)" } else { "" }
$extra = if ($plan.model_gb) { "" } else { " plus the model" }
Write-Host "`nZib will be set up like this:" -ForegroundColor Cyan
Write-Host "  Folder          $($plan.home)"
Write-Host "  Graphics card   $($plan.card)$memory"
Write-Host "  Brain           $($plan.model)"
Write-Host "  Download        about $($plan.download_gb) GB$extra, less if you already have some of it"
Write-Host "  Also installs   Ollama, if you don't have it, and shortcuts on your desktop and Start menu"
if ($plan.card_mb -lt 3500) { Write-Host "  Without a graphics card with 4 GB or more he takes about 10 seconds to answer." -ForegroundColor Yellow }
elseif ($plan.card_mb -lt 7500) { Write-Host "  He'll work, but he's sharper with 8 GB of graphics memory or more." -ForegroundColor Yellow }
if (-not ($Yes -or $DryRun) -and (Read-Host "`nGo ahead? (y/n)") -notmatch '^\s*y') { Write-Host "Nothing was installed."; return }

$env:UV_PYTHON_INSTALL_DIR = Join-Path $ZibHome "tools\python"
if (-not $DryRun) { New-Item -ItemType Directory -Force $ZibHome | Out-Null }
Say "1/6  Getting Python";              Install-Uv
Say "2/6  Setting up Zib";              Copy-Code; Install-App
Say "3/6  Giving him a voice";          Install-Voice
Say "4/6  Getting Ollama";              Install-Ollama
Say "5/6  Downloading his brain (big)"; Install-Brain $plan
Say "6/6  Checking he works";           Test-Zib; Write-Launcher $plan
Say "Done. Double-click Zib on your desktop. The first start can take a minute."
