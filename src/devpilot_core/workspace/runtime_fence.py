"""Kernel-held shared/exclusive context fence, released on crash without retry.

Shared request readers cannot race a workspace switch in another API process.
This is independent of billing: losing a process never releases an INTENT hold.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
import os

_held=ContextVar('runtime_context_fence',default=None)

@contextmanager
def runtime_fence(root,*,exclusive=False,name='context',independent=False):
    root=Path(root).resolve();key=(str(root),name);current=_held.get() or {}
    if key in current and not independent:
        if exclusive and not current[key]:raise RuntimeError('WORKSPACE_FENCE_UPGRADE_DENIED')
        yield;return
    if not name.replace('-','').replace('_','').isalnum():raise ValueError('INVALID_FENCE_NAME')
    folder=root/'outputs/runtime/fences'
    for p in (folder,*folder.parents):
        if p==root.parent:break
        if p.is_symlink() or getattr(p,'is_junction',lambda:False)():raise RuntimeError('WORKSPACE_FENCE_PATH_DENIED')
    folder.mkdir(parents=True,exist_ok=True);handle=(folder/(name+'.lock')).open('a+b')
    token=None
    try:
        if os.name=='nt':
            import ctypes,msvcrt
            from ctypes import wintypes
            class OVERLAPPED(ctypes.Structure):
                _fields_=[('Internal',ctypes.c_size_t),('InternalHigh',ctypes.c_size_t),('Offset',wintypes.DWORD),('OffsetHigh',wintypes.DWORD),('hEvent',wintypes.HANDLE)]
            kernel=ctypes.WinDLL('kernel32',use_last_error=True)
            kernel.LockFileEx.argtypes=[wintypes.HANDLE,wintypes.DWORD,wintypes.DWORD,wintypes.DWORD,wintypes.DWORD,ctypes.POINTER(OVERLAPPED)]
            kernel.UnlockFileEx.argtypes=[wintypes.HANDLE,wintypes.DWORD,wintypes.DWORD,wintypes.DWORD,ctypes.POINTER(OVERLAPPED)]
            overlapped=OVERLAPPED();native=msvcrt.get_osfhandle(handle.fileno())
            if not kernel.LockFileEx(native,1|(2 if exclusive else 0),0,1,0,ctypes.byref(overlapped)):raise RuntimeError('WORKSPACE_BUSY_CROSS_PROCESS')
        else:
            import fcntl
            try:fcntl.flock(handle.fileno(),(fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)|fcntl.LOCK_NB)
            except BlockingIOError:raise RuntimeError('WORKSPACE_BUSY_CROSS_PROCESS') from None
        token=_held.set({**current,key:exclusive});yield
    finally:
        if token is not None:
            _held.reset(token)
            if os.name=='nt':kernel.UnlockFileEx(native,0,1,0,ctypes.byref(overlapped))
            else:fcntl.flock(handle.fileno(),fcntl.LOCK_UN)
        handle.close()
