"""Where Zib keeps things on this PC. Set ZIB_HOME to use another folder."""
import os
from pathlib import Path

HOME = Path(os.environ.get("ZIB_HOME", r"C:\AI\zib"))
MEMORY_FILE = HOME / "memory.json"
REMINDERS_FILE = HOME / "reminders.json"
LOG_FILE = HOME / "zib.log"
WORKSHOP = HOME / "projects"  # the only folder Claude Code may change
SCREEN_CONFIG = HOME / "screen_control.json"
USAGE_FILE = HOME / "claude_usage.json"
LOCK_FILE = HOME / "zib.lock"
STOP_FLAG = HOME / "stopped.flag"  # Zib writes this when the user quits, so the watchdog stands down
WATCHDOG_LOG = HOME / "watchdog.log"
KOKORO_PYTHON = Path(r"C:\AI\kokoro\venv\Scripts\python.exe")
CUDA_LIBRARIES = Path(r"C:\AI\kokoro\venv\Lib\site-packages\torch\lib")
CLAUDE_DATA = Path(os.environ.get("LOCALAPPDATA", "")) / "Claude-Data"
OLLAMA_EXE = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"
