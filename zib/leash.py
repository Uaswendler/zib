"""Makes Windows end helper programs whenever Zib ends, even after a crash."""
import ctypes
import subprocess
from ctypes import wintypes

_KILL_ON_CLOSE, _EXTENDED_LIMITS = 0x2000, 9
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_kernel32.CreateJobObjectW.restype = wintypes.HANDLE
_kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
_kernel32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
_kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
_kernel32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]


class _BasicLimits(ctypes.Structure):
    _fields_ = [("process_time", ctypes.c_int64), ("job_time", ctypes.c_int64), ("flags", wintypes.DWORD),
                ("min_set", ctypes.c_size_t), ("max_set", ctypes.c_size_t), ("process_limit", wintypes.DWORD),
                ("affinity", ctypes.c_size_t), ("priority", wintypes.DWORD), ("scheduling", wintypes.DWORD)]


class _ExtendedLimits(ctypes.Structure):
    _fields_ = [("basic", _BasicLimits), ("io", ctypes.c_uint64 * 6), ("process_memory", ctypes.c_size_t),
                ("job_memory", ctypes.c_size_t), ("peak_process", ctypes.c_size_t), ("peak_job", ctypes.c_size_t)]


class Leash:
    """Holds one program and everything it starts."""

    def __init__(self, process: subprocess.Popen) -> None:
        self._job = _kernel32.CreateJobObjectW(None, None)
        limits = _ExtendedLimits()
        limits.basic.flags = _KILL_ON_CLOSE
        is_held = (self._job
                   and _kernel32.SetInformationJobObject(self._job, _EXTENDED_LIMITS, ctypes.byref(limits), ctypes.sizeof(limits))
                   and _kernel32.AssignProcessToJobObject(self._job, wintypes.HANDLE(int(process._handle))))
        if not is_held:
            process.kill()
            raise OSError(ctypes.get_last_error(), "could not keep control of a helper program")

    def kill(self) -> None:
        """End the program and all its children. Safe to call twice."""
        job, self._job = self._job, None
        if job:
            _kernel32.TerminateJobObject(job, 1)
            _kernel32.CloseHandle(job)
