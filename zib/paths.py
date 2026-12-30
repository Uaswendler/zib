"""Where Zib keeps things on this PC. Set ZIB_HOME to use another folder."""
import os
import shutil
from pathlib import Path

HOME = Path(os.environ.get("ZIB_HOME", r"C:\AI\zib"))
MEMORY_FILE = HOME / "memory.json"
REMINDERS_FILE = HOME / "reminders.json"
POSTS_FILE = HOME / "posts.json"  # drafted social media posts
ROASTS = HOME / "roasts"  # clips of Zib roasting the user, for them to share
LOG_FILE = HOME / "zib.log"
WORKSHOP = HOME / "projects"  # the only folder Claude Code may change
SCREEN_CONFIG = HOME / "screen_control.json"
USAGE_FILE = HOME / "claude_usage.json"
BROWSER_PROFILE = HOME / "browser"  # Zib's own browser: only the sites the user signed him in to
LOCK_FILE = HOME / "zib.lock"
STOP_FLAG = HOME / "stopped.flag"  # Zib writes this when the user quits, so the watchdog stands down
WATCHDOG_LOG = HOME / "watchdog.log"
# The Kokoro text-to-speech engine runs in its own venv (heavy torch/CUDA deps kept out of the app).
# Set ZIB_KOKORO_VENV to wherever you made it; these derive the interpreter and the CUDA DLLs Whisper borrows.
KOKORO_VENV = Path(os.environ.get("ZIB_KOKORO_VENV", r"C:\AI\kokoro\venv"))
KOKORO_PYTHON = KOKORO_VENV / "Scripts" / "python.exe"
CUDA_LIBRARIES = KOKORO_VENV / "Lib" / "site-packages" / "torch" / "lib"
CLAUDE_DATA = Path(os.environ.get("LOCALAPPDATA", "")) / "Claude-Data"
SPEECH_ON_CPU = os.environ.get("ZIB_SPEECH", "").strip().lower() == "cpu"  # leaves the graphics card to his brain
_USUAL_OLLAMA = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"
OLLAMA_EXE = _USUAL_OLLAMA if _USUAL_OLLAMA.exists() else Path(shutil.which("ollama") or _USUAL_OLLAMA)
