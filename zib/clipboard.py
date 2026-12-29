"""Reading the Windows clipboard, on demand only. Zib never logs or watches it in the background;
he reads it just when the user asks him about what they copied."""
import ctypes
import logging
from ctypes import wintypes

CF_UNICODETEXT = 13
CF_HDROP = 15
ALL_FILES = 0xFFFFFFFF  # asks Windows how many files there are
MAX_CHARS = 4000  # cap what goes to the model; clipboards can hold whole documents
log = logging.getLogger(__name__)


def tidy(text: str, limit: int = MAX_CHARS) -> str:
    """Trim the copied text to something worth handing the model."""
    text = (text or "").strip()
    return text if len(text) <= limit else text[:limit].rstrip() + " …"


def read_text() -> str:
    """The clipboard's text right now, or '' if it holds no text (or can't be read)."""
    try:
        user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
        user32.GetClipboardData.restype = wintypes.HANDLE
        user32.GetClipboardData.argtypes = [wintypes.UINT]
        kernel32.GlobalLock.restype = ctypes.c_void_p          # a 64-bit pointer, not an int
        kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
        kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
        if not user32.OpenClipboard(0):
            return ""
        try:
            if not user32.IsClipboardFormatAvailable(CF_UNICODETEXT):
                return ""
            handle = user32.GetClipboardData(CF_UNICODETEXT)
            if not handle:
                return ""
            pointer = kernel32.GlobalLock(handle)
            if not pointer:
                return ""
            try:
                return ctypes.c_wchar_p(pointer).value or ""
            finally:
                kernel32.GlobalUnlock(handle)
        finally:
            user32.CloseClipboard()
    except Exception:
        log.warning("clipboard read failed", exc_info=True)
        return ""


def read_files() -> list[str]:
    """Paths of the files copied in Explorer right now, or [] if none (or they can't be read)."""
    try:
        user32, shell32 = ctypes.windll.user32, ctypes.windll.shell32
        user32.GetClipboardData.restype = wintypes.HANDLE
        user32.GetClipboardData.argtypes = [wintypes.UINT]
        shell32.DragQueryFileW.argtypes = [wintypes.HANDLE, wintypes.UINT, wintypes.LPWSTR, wintypes.UINT]
        shell32.DragQueryFileW.restype = wintypes.UINT
        if not user32.OpenClipboard(0):
            return []
        try:
            handle = user32.GetClipboardData(CF_HDROP)
            if not handle:
                return []
            paths = []
            for index in range(shell32.DragQueryFileW(handle, ALL_FILES, None, 0)):
                size = shell32.DragQueryFileW(handle, index, None, 0) + 1
                buffer = ctypes.create_unicode_buffer(size)
                shell32.DragQueryFileW(handle, index, buffer, size)
                paths.append(buffer.value)
            return paths
        finally:
            user32.CloseClipboard()
    except Exception:
        log.warning("could not read the copied files", exc_info=True)
        return []
