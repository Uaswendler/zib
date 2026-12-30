<#
  Installs Zib, or updates him. Paste this into PowerShell:

      irm https://raw.githubusercontent.com/Uaswendler/zib/main/install.ps1 | iex

  To pass options to setup.ps1, such as a smaller brain:

      & ([scriptblock]::Create((irm https://raw.githubusercontent.com/Uaswendler/zib/main/install.ps1))) -Model qwen3.5:4b

  It downloads Zib's code to a temporary folder and runs setup.ps1 from it, which shows what it
  will do and asks before installing anything. Read both files first if you like.
#>
& {
  $ErrorActionPreference = "Stop"
  $ProgressPreference = "SilentlyContinue"   # Windows PowerShell downloads very slowly with the bar on
  [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
  $folder = Join-Path ([IO.Path]::GetTempPath()) ("zib-" + [guid]::NewGuid().ToString("N"))
  New-Item -ItemType Directory -Path $folder | Out-Null
  try {
    Write-Host "Downloading Zib..." -ForegroundColor Cyan
    $zip = Join-Path $folder "zib.zip"
    Invoke-WebRequest "https://github.com/Uaswendler/zib/archive/refs/heads/main.zip" -OutFile $zip -UseBasicParsing
    Expand-Archive $zip $folder
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $folder "zib-main\setup.ps1") @args
  } finally {
    Remove-Item -Recurse -Force $folder -ErrorAction SilentlyContinue
  }
} @args
