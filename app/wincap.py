# -*- coding: utf-8 -*-
"""Windows: პროგრამის ფანჯრის შიგთავსის „ფოტო“ (PIL სურათი) — ეკრანებს შორის გლუვი გადასვლისთვის.

რატომ: ეკრანის გადართვისას Windows ახალ ეკრანს ნაწილ-ნაწილ ხატავს (ველები წამიერად თეთრდებოდა).
გადასვლამდე ვიღებთ ძველი ეკრანის ფოტოს და ზემოდან ვადებთ — ახალი ეკრანი მის ქვეშ სრულად იხატება,
შემდეგ ფოტო რბილად ქრება (crossfade). მომხმარებელი შუალედურ მდგომარეობას ვერასოდეს ხედავს.

ფოტო იღება ფანჯრის საკუთარი DC-დან (BitBlt) — ზომა ზუსტად ემთხვევა Tk-ს კოორდინატებს (ეკრანის
მასშტაბის — 125%/150% — მიუხედავად). წარუმატებლობისას None — მაშინ გადასვლა ჩვეულებრივად ხდება."""
import ctypes
from ctypes import wintypes

SRCCOPY = 0x00CC0020
DIB_RGB_COLORS = 0
PW_CLIENTONLY, PW_RENDERFULLCONTENT = 0x1, 0x2


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD)]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wintypes.DWORD * 3)]


_api = None


def _load():
    """64-ბიტიან Windows-ზე სახელურები (HWND/HDC) 64-ბიტიანია — ტიპები აუცილებლად უნდა მივუთითოთ."""
    global _api
    if _api:
        return _api
    u, g = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
    u.GetDC.argtypes = [wintypes.HWND]; u.GetDC.restype = wintypes.HDC
    u.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]; u.ReleaseDC.restype = ctypes.c_int
    u.PrintWindow.argtypes = [wintypes.HWND, wintypes.HDC, wintypes.UINT]; u.PrintWindow.restype = wintypes.BOOL
    g.CreateCompatibleDC.argtypes = [wintypes.HDC]; g.CreateCompatibleDC.restype = wintypes.HDC
    g.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
    g.CreateCompatibleBitmap.restype = wintypes.HBITMAP
    g.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]; g.SelectObject.restype = wintypes.HGDIOBJ
    g.BitBlt.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                         wintypes.HDC, ctypes.c_int, ctypes.c_int, wintypes.DWORD]
    g.BitBlt.restype = wintypes.BOOL
    g.GetDIBits.argtypes = [wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT, ctypes.c_void_p,
                            ctypes.POINTER(BITMAPINFO), wintypes.UINT]
    g.GetDIBits.restype = ctypes.c_int
    g.DeleteObject.argtypes = [wintypes.HGDIOBJ]; g.DeleteObject.restype = wintypes.BOOL
    g.DeleteDC.argtypes = [wintypes.HDC]; g.DeleteDC.restype = wintypes.BOOL
    _api = (u, g)
    return _api


def _grab(hwnd, w, h, use_print):
    from PIL import Image
    u, g = _load()
    hdc = u.GetDC(hwnd)
    if not hdc:
        return None
    mdc = g.CreateCompatibleDC(hdc)
    bmp = g.CreateCompatibleBitmap(hdc, w, h)
    old = g.SelectObject(mdc, bmp)
    try:
        if use_print:
            ok = u.PrintWindow(hwnd, mdc, PW_CLIENTONLY | PW_RENDERFULLCONTENT)
        else:
            ok = g.BitBlt(mdc, 0, 0, w, h, hdc, 0, 0, SRCCOPY)
        if not ok:
            return None
        bi = BITMAPINFO()
        bi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bi.bmiHeader.biWidth, bi.bmiHeader.biHeight = w, -h          # უარყოფითი — ზემოდან ქვემოთ
        bi.bmiHeader.biPlanes, bi.bmiHeader.biBitCount = 1, 32
        buf = ctypes.create_string_buffer(w * h * 4)
        if not g.GetDIBits(mdc, bmp, 0, h, buf, ctypes.byref(bi), DIB_RGB_COLORS):
            return None
        return Image.frombuffer("RGB", (w, h), buf.raw, "raw", "BGRX", 0, 1)
    finally:
        g.SelectObject(mdc, old)
        g.DeleteObject(bmp)
        g.DeleteDC(mdc)
        u.ReleaseDC(hwnd, hdc)


def capture(root):
    """root (Tk) ფანჯრის შიდა არე → PIL.Image, ან None."""
    w, h = root.winfo_width(), root.winfo_height()
    if w < 50 or h < 50:
        return None
    hwnd = root.winfo_id()
    for use_print in (False, True):
        try:
            img = _grab(hwnd, w, h, use_print)
        except Exception:
            img = None
        if img is None:
            continue
        lo, hi = zip(*img.getextrema())
        if max(hi) > 8:                  # მთლიანად შავი = ვერ გადაიღო (მაგ. ფანჯარა ჩაკეცილია)
            return img
    return None


class _BLEND(ctypes.Structure):
    _fields_ = [("BlendOp", ctypes.c_ubyte), ("BlendFlags", ctypes.c_ubyte), ("SourceConstantAlpha", ctypes.c_ubyte),
                ("AlphaFormat", ctypes.c_ubyte)]


class Snapshot:
    """პროგრამის შიდა არის კადრი Windows-ის ბიტმაპად (BitBlt) — PIL/PNG/Tk-ის გარეშე, რამდენიმე მილიწამში."""
    def __init__(self, root):
        u, g = _load()
        self.u, self.g = u, g
        self.mdc = None
        w, h = root.winfo_width(), root.winfo_height()
        if w < 50 or h < 50:
            raise OSError("small")
        src = root.winfo_id()
        hdc = u.GetDC(src)
        if not hdc:
            raise OSError("dc")
        try:
            self.mdc = g.CreateCompatibleDC(hdc)
            self.bmp = g.CreateCompatibleBitmap(hdc, w, h)
            self.old = g.SelectObject(self.mdc, self.bmp)
            if not g.BitBlt(self.mdc, 0, 0, w, h, hdc, 0, 0, SRCCOPY):
                self.free()
                raise OSError("blt")
        finally:
            u.ReleaseDC(src, hdc)
        self.w, self.h = w, h

    def free(self):
        try:
            if self.mdc:
                self.g.SelectObject(self.mdc, self.old)
                self.g.DeleteObject(self.bmp)
                self.g.DeleteDC(self.mdc)
        except Exception:
            pass
        self.mdc = None


def _ulw_api(u):
    if getattr(u, "_ulw_ok", False):
        return
    u.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                                  ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND,
                                  wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
    u.CreateWindowExW.restype = wintypes.HWND
    u.UpdateLayeredWindow.argtypes = [wintypes.HWND, wintypes.HDC, ctypes.POINTER(wintypes.POINT),
                                      ctypes.POINTER(wintypes.SIZE), wintypes.HDC, ctypes.POINTER(wintypes.POINT),
                                      wintypes.COLORREF, ctypes.POINTER(_BLEND), wintypes.DWORD]
    u.UpdateLayeredWindow.restype = wintypes.BOOL
    u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    u.DestroyWindow.argtypes = [wintypes.HWND]
    u._ulw_ok = True


class Overlay:
    """კადრი (Snapshot) პროგრამის თავზე, ცალკე „ფენოვან“ ფანჯარაში; გამჭვირვალობა — alpha(0…255).
    დაწკაპუნება მასში გადის (WS_EX_TRANSPARENT), ამოცანების ზოლში არ ჩანს, ფოკუსს არ იღებს."""
    def __init__(self, root, snap):
        u, _g = _load()
        _ulw_api(u)
        self.u, self.snap = u, snap
        self.x, self.y = root.winfo_rootx(), root.winfo_rooty()
        owner = int(root.wm_frame(), 16)
        self.hwnd = u.CreateWindowExW(0x80000 | 0x80 | 0x08000000 | 0x20, "STATIC", None, 0x80000000,
                                      self.x, self.y, snap.w, snap.h, owner, None, None, None)
        if not self.hwnd:
            raise OSError("wnd")
        bl = _BLEND(0, 0, 255, 0)
        sdc = u.GetDC(None)
        try:
            u.UpdateLayeredWindow(self.hwnd, sdc, ctypes.byref(wintypes.POINT(self.x, self.y)),
                                  ctypes.byref(wintypes.SIZE(snap.w, snap.h)), snap.mdc,
                                  ctypes.byref(wintypes.POINT(0, 0)), 0, ctypes.byref(bl), 2)
        finally:
            u.ReleaseDC(None, sdc)
        u.ShowWindow(self.hwnd, 4)                 # SW_SHOWNOACTIVATE

    def alpha(self, a):
        if self.hwnd:
            bl = _BLEND(0, 0, max(0, min(255, int(a))), 0)
            self.u.UpdateLayeredWindow(self.hwnd, None, None, None, None, None, 0, ctypes.byref(bl), 2)

    def close(self):
        try:
            if self.hwnd:
                self.u.DestroyWindow(self.hwnd)
        except Exception:
            pass
        self.hwnd = None


def fade_async(ov, ms, done):
    """ფენის გაქრობა ცალკე ნაკადში — მთავარი ნაკადი ამ დროს ახალ ეკრანს ხატავს (Tk ხატვისას GIL-ს ათავისუფლებს),
    ამიტომ გადასვლა დაჭერისთანავე იწყება. done — სია: დასრულებისას [True] (Tk-ს ნაკადიდან არ ვეხებით)."""
    import threading
    import time

    def run():
        try:
            dwm = ctypes.windll.dwmapi.DwmFlush
        except Exception:
            dwm = None
        t0 = time.perf_counter()
        while True:
            t = min(1.0, (time.perf_counter() - t0) * 1000 / ms)
            e = t * t * (3 - 2 * t)
            try:
                ov.alpha(255 * (1 - e))
            except Exception:
                break
            if t >= 1:
                break
            if dwm:
                try:
                    dwm()
                except Exception:
                    time.sleep(0.008)
            else:
                time.sleep(0.008)
        done.append(True)
    threading.Thread(target=run, daemon=True).start()
