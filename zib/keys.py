"""Keeps secrets in Windows Credential Manager, encrypted for this Windows user, never in Zib's folder."""
import ctypes
import time
from ctypes import wintypes

_GENERIC, _THIS_PC, _NOT_FOUND = 1, 2, 1168
_LOOKS, _PAUSE_SECONDS = 4, 0.05  # Windows can briefly say "not found" while another program is saving


class _Credential(ctypes.Structure):
    _fields_ = [("Flags", wintypes.DWORD), ("Type", wintypes.DWORD), ("TargetName", wintypes.LPWSTR), ("Comment", wintypes.LPWSTR),
                ("LastWritten", wintypes.FILETIME), ("CredentialBlobSize", wintypes.DWORD), ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
                ("Persist", wintypes.DWORD), ("AttributeCount", wintypes.DWORD), ("Attributes", ctypes.c_void_p),
                ("TargetAlias", wintypes.LPWSTR), ("UserName", wintypes.LPWSTR)]


_api = ctypes.WinDLL("advapi32", use_last_error=True)
_api.CredWriteW.argtypes = [ctypes.POINTER(_Credential), wintypes.DWORD]
_api.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(ctypes.POINTER(_Credential))]
_api.CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
_api.CredFree.argtypes = [ctypes.c_void_p]
_api.CredFree.restype = None


def save(name: str, secret: str) -> None:
    data = secret.encode("utf-8")
    blob = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
    entry = _Credential(Type=_GENERIC, TargetName=name, CredentialBlobSize=len(data), CredentialBlob=blob, Persist=_THIS_PC, UserName="Zib")
    if not _api.CredWriteW(ctypes.byref(entry), 0):
        raise ctypes.WinError(ctypes.get_last_error())
    if load(name) != secret:
        raise OSError("Windows did not keep the secret")


def load(name: str) -> str:
    """The secret kept under this name, or "" if there is none."""
    for _ in range(_LOOKS - 1):
        if secret := _look(name):
            return secret
        time.sleep(_PAUSE_SECONDS)
    return _look(name)


def _look(name: str) -> str:
    found = ctypes.POINTER(_Credential)()
    if not _api.CredReadW(name, _GENERIC, 0, ctypes.byref(found)):
        if ctypes.get_last_error() == _NOT_FOUND:
            return ""
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(found.contents.CredentialBlob, found.contents.CredentialBlobSize).decode("utf-8")
    finally:
        _api.CredFree(found)


def delete(name: str) -> None:
    if not _api.CredDeleteW(name, _GENERIC, 0) and ctypes.get_last_error() != _NOT_FOUND:
        raise ctypes.WinError(ctypes.get_last_error())
