@echo off
rem Starts the Zib that setup.ps1 installed.
if exist "%LOCALAPPDATA%\Zib\start-zib.cmd" (
  call "%LOCALAPPDATA%\Zib\start-zib.cmd"
) else if exist "C:\AI\zib\venv\Scripts\pythonw.exe" (
  cd /d "%~dp0"
  start "" "C:\AI\zib\venv\Scripts\pythonw.exe" -m zib
) else (
  echo Zib is not installed yet. Run setup.ps1 first; the README shows how.
  pause
)
