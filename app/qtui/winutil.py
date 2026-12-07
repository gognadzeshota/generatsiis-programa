# -*- coding: utf-8 -*-
"""Windows-ის ფანჯრის საქმეები docflow-ისთვის: ფოკუსი, დავალებების ზოლის ციმციმი, ხმა.

საკუთარი WinDLL ეგზემპლარი: აქ დაყენებული argtypes სხვა მოდულების (docflow.py) გამოძახებებს არ ცვლის."""
import ctypes
import os
import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

import userdata as ud

IS_WIN = sys.platform == "win32"
_u = None


def _user32():
    global _u
    if _u is None:
        from ctypes import wintypes as wt
        u = ctypes.WinDLL("user32")
        u.GetForegroundWindow.restype = wt.HWND
        u.SetForegroundWindow.argtypes = [wt.HWND]
        u.AllowSetForegroundWindow.argtypes = [wt.DWORD]
        u.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
        u.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
        u.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
        _u = u
    return _u


def foreground():
    """წინა პლანზე მყოფი ფანჯარა (0 — არცერთი)."""
    return int(_user32().GetForegroundWindow() or 0)


def allow_any_foreground():
    """Windows აქტიურ პროგრამას სხვისთვის ფოკუსის გადაცემის უფლებას თავად არ აძლევს — Chrome-ის გამოსაჩენად
    საჭიროა, თორემ ის პროგრამის უკან რჩება."""
    if IS_WIN:
        try:
            _user32().AllowSetForegroundWindow(0xFFFFFFFF)       # ASFW_ANY
        except Exception:
            pass


def far_offscreen_foreground():
    """წინა პლანზე ეკრანს ძალიან მიღმა მყოფი ფანჯარაა? (უხილავი Chrome დავალებების ზოლიდან გააქტიურდა)"""
    from ctypes import wintypes as wt
    u = _user32()
    h = u.GetForegroundWindow()
    r = wt.RECT()
    return bool(h and u.GetWindowRect(h, ctypes.byref(r)) and r.left < -20000 and r.top < -20000)


def chrome_has_focus():
    """ფოკუსი docflow-ის Chrome-მა წაიღო? (წინა პლანზე ის არის, ან — მისი დამალვის შემდეგ — არაფერი)"""
    try:
        from ctypes import wintypes as wt
        import docflow
        u = _user32()
        h = u.GetForegroundWindow()
        if not h:
            return True
        buf = ctypes.create_unicode_buffer(64)
        u.GetClassNameW(h, buf, 64)
        if buf.value in ("Progman", "WorkerW"):          # სამუშაო მაგიდა — იგივე
            return True
        pid = wt.DWORD()
        u.GetWindowThreadProcessId(h, ctypes.byref(pid))
        chrome = docflow._read_pid(os.path.join(ud.DATA_DIR, "docflow_chrome"))
        return bool(chrome) and int(pid.value) == int(chrome)
    except Exception:
        return False


def refocus_app(win):
    """უხილავმა Chrome-მა ფოკუსი წაიღო → პროგრამას ვუბრუნებთ (თორემ აკრეფილი ტექსტი უხილავ ფანჯარაში წავა).
    სხვა პროგრამაში მომუშავე მომხმარებელს ხელს არ ვუშლით (და ხატულაც ტყუილად არ ციმციმებს)."""
    try:
        if win.isMinimized() or not IS_WIN or not chrome_has_focus():
            return
        win.activateWindow()
        _user32().SetForegroundWindow(int(win.winId()))
    except Exception:
        pass


def user_here(win):
    """მომხმარებელი ახლა პროგრამას უყურებს? (ჩაკეცილი ან სხვა ფანჯარა წინ — არა)"""
    try:
        if win.isMinimized():
            return False
        if IS_WIN:
            return foreground() == int(win.winId())
        return win.isActiveWindow()
    except Exception:
        return True


def bring_up(win):
    """ჩაკეცილი პროგრამა ამოდის და წინ დგება."""
    try:
        if win.isMinimized():
            win.setWindowState((win.windowState() & ~Qt.WindowMinimized) | Qt.WindowActive)
        win.show()
        win.raise_()
        win.activateWindow()
    except Exception:
        pass


def erase_background(message, color):
    """WM_ERASEBKGND-ზე ფანჯარას მოცემული ფერით ავსებს (message — nativeEvent-ის MSG). True — დამუშავდა.

    Windows გახსნის ანიმაციას Qt-ის პირველ დახატვამდე იწყებს და მანამდე ფანჯრის ზედაპირი თეთრია: ღამის
    რეჟიმში გაშვება თეთრად „გაიელვებდა“ (ნოუთბუქზე 6 გაშვებიდან 5-ში), ამ შევსებით — არცერთში."""
    from ctypes import wintypes as wt
    m = wt.MSG.from_address(int(message))
    if m.message != 0x0014:                               # WM_ERASEBKGND
        return False
    u = _user32()
    u.GetClientRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
    u.FillRect.argtypes = [wt.HDC, ctypes.POINTER(wt.RECT), wt.HBRUSH]
    g = ctypes.WinDLL("gdi32")
    g.CreateSolidBrush.argtypes = [wt.DWORD]
    g.CreateSolidBrush.restype = wt.HBRUSH
    g.DeleteObject.argtypes = [wt.HGDIOBJ]
    rc = wt.RECT()
    u.GetClientRect(m.hWnd, ctypes.byref(rc))
    r, gr, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    brush = g.CreateSolidBrush(b << 16 | gr << 8 | r)     # COLORREF — BGR
    u.FillRect(m.wParam, ctypes.byref(rc), brush)
    g.DeleteObject(brush)
    return True


def flash(win):
    """დავალებების ზოლში პროგრამის ხატულა ანათებს, სანამ პროგრამას არ გახსნით."""
    try:
        QApplication.alert(win, 0)                        # Windows: FlashWindowEx გააქტიურებამდე
    except Exception:
        pass


def beep():
    try:
        import winsound
        winsound.MessageBeep(0x40)
    except Exception:
        QApplication.beep()
