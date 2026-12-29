"""Bring the receiving app's window forward after a hand-off (Windows only).

Windows only lets the app in front give the front away, so the sender allows the
receiver's process and the receiver then raises its own window.
"""
import os
import sys


def allow(pid):
    if sys.platform != 'win32' or not pid:
        return
    import ctypes
    ctypes.windll.user32.AllowSetForegroundWindow(ctypes.c_uint32(int(pid)))


def raise_own_window():
    if sys.platform != 'win32':
        return
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.WinDLL('user32')
    user32.GetWindow.restype = wintypes.HWND
    user32.GetWindow.argtypes = (wintypes.HWND, wintypes.UINT)
    for name in ('IsWindowVisible', 'IsIconic', 'SetForegroundWindow'):
        getattr(user32, name).argtypes = (wintypes.HWND,)
    user32.ShowWindow.argtypes = (wintypes.HWND, ctypes.c_int)
    user32.GetClassNameW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
    user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    found = []
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = (callback_type, wintypes.LPARAM)

    def visit(window, _param):
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(window, ctypes.byref(pid))
        if pid.value == os.getpid() and user32.IsWindowVisible(window) and not user32.GetWindow(window, 4):
            name = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(window, name, 64)
            # Skip the system console, which belongs to the same process.
            if name.value == 'GHOST_WindowClass':
                found.append(window)
                return False
        return True

    user32.EnumWindows(callback_type(visit), 0)
    if found:
        if user32.IsIconic(found[0]):
            user32.ShowWindow(found[0], 9)  # SW_RESTORE
        user32.SetForegroundWindow(found[0])
