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


# ---------------------------------------------------------------- აკეცვა შავი ფანჯრების გარეშე
# მიზეზი (Tk-ს წყაროდან, win/tkWinX.c): Tk WM_PAINT-ზე არაფერს ხატავს — BeginPaint/EndPaint-ით ადგილს
# „დახატულად“ აცხადებს და ხატვას მოგვიანებით, თავისუფალ დროს (idle) აკეთებს; WM_ERASEBKGND-ზეც არაფერს
# აკეთებს (ფონის ფუნჯი არ აქვს). ჩაკეცვისას Windows (DWM) ფანჯრის სურათს ათავისუფლებს, აკეცვისას კი
# ფანჯარას მაშინვე აჩვენებს — Tk-ს დაუხატავი ელემენტები ამ დროს შავ მართკუთხედებად ჩანს.
# ადრე (v24–v27) ამას ჩაკეცვისას გადაღებული ფოტოთი ვფარავდით — ფოტო არაბუნებრივად სწრაფად ჩნდებოდა.
# ახლა მიზეზს ვაშორებთ: აკეცვის დაწყებისთანავე (WM_QUERYOPEN — ფანჯარა ჯერ ეკრანზე არ არის) ფანჯარა
# DWM-ისთვის გამჭვირვალე ხდება (layered, alpha 0); Tk ჩვეულებრივ ხატავს, მაგრამ შუალედური (შავი)
# მდგომარეობა ეკრანზე არასოდეს გამოდის. დახატვის დასრულებისას ფანჯარა რბილად ჩნდება (fade-in).
# ფოტო აღარ არსებობს — ჩანს თვით პროგრამა, უკვე დახატული. აქ მხოლოდ სუფთა Windows API — Tk-ს არ
# ვეხებით (Windows-ის შეტყობინების დამუშავებისას Tk-ს გამოძახება საშიშია).
WM_QUERYOPEN, WM_TIMER = 0x0013, 0x0113
GWLP_WNDPROC, GWL_EXSTYLE = -4, -20
WS_EX_LAYERED = 0x80000
LWA_ALPHA = 2
SAFETY_TIMER, SAFETY_MS = 0x5A17, 2500      # თუ პროგრამა რატომღაც ვერ ჩართავს — Windows თავად გამოაჩენს
LRESULT = ctypes.c_ssize_t
WNDPROC = getattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE)(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

_api2 = None


def _load2():
    global _api2
    if _api2:
        return _api2
    u, _g = _load()
    u.IsIconic.argtypes = [wintypes.HWND]; u.IsIconic.restype = wintypes.BOOL
    u.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]; u.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    u.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_void_p]; u.SetWindowLongPtrW.restype = ctypes.c_void_p
    u.SetLayeredWindowAttributes.argtypes = [wintypes.HWND, wintypes.COLORREF, ctypes.c_ubyte, wintypes.DWORD]
    u.SetLayeredWindowAttributes.restype = wintypes.BOOL
    u.CallWindowProcW.argtypes = [ctypes.c_void_p, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    u.CallWindowProcW.restype = LRESULT
    u.SetTimer.argtypes = [wintypes.HWND, ctypes.c_size_t, wintypes.UINT, ctypes.c_void_p]; u.SetTimer.restype = ctypes.c_size_t
    u.KillTimer.argtypes = [wintypes.HWND, ctypes.c_size_t]; u.KillTimer.restype = wintypes.BOOL
    try:
        d = ctypes.WinDLL("dwmapi")
        d.DwmFlush.restype = ctypes.c_long
    except Exception:
        d = None
    _api2 = (u, d)
    return _api2


class RestoreGuard:
    """აკეცვისას: ფანჯარა უხილავია, სანამ Tk ბოლომდე არ დახატავს; შემდეგ — reveal()-ით რბილად ჩნდება."""

    def __init__(self, top_hwnd):
        self.top = top_hwnd
        self._hidden = False
        self._proc = WNDPROC(self._wndproc)    # ბმული უნდა დარჩეს, თორემ გამოძახება ჩავარდება
        u, _d = _load2()
        self._old = u.SetWindowLongPtrW(top_hwnd, GWLP_WNDPROC, ctypes.cast(self._proc, ctypes.c_void_p))

    def _wndproc(self, h, msg, wp, lp):
        u = _api2[0]
        try:
            if msg == WM_QUERYOPEN and u.IsIconic(h):
                self._hide()
            elif msg == WM_TIMER and wp == SAFETY_TIMER:
                self.alpha(255)              # სათადარიგო: ფანჯარა უხილავი არასოდეს უნდა დარჩეს
                return 0
        except Exception:
            pass
        return u.CallWindowProcW(self._old, h, msg, wp, lp)

    def _hide(self):
        u = _api2[0]
        ex = u.GetWindowLongPtrW(self.top, GWL_EXSTYLE)
        if not ex & WS_EX_LAYERED:
            # ერთხელ ემატება და რჩება (alpha 255 = ჩვეულებრივი ფანჯარა); მოხსნა ფანჯარას თავიდან
            # დახატვას აიძულებდა — ანუ ისევ შავ კადრს.
            u.SetWindowLongPtrW(self.top, GWL_EXSTYLE, ctypes.c_void_p(ex | WS_EX_LAYERED))
        u.SetLayeredWindowAttributes(self.top, 0, 0, LWA_ALPHA)
        self._hidden = True
        u.SetTimer(self.top, SAFETY_TIMER, SAFETY_MS, None)

    def hidden(self):
        return self._hidden

    def flush(self):
        """დახატულმა კადრმა ეკრანამდე (DWM-მდე) რომ მიაღწიოს, სანამ ფანჯარა გამოჩნდება."""
        d = _load2()[1]
        if d:
            try:
                d.DwmFlush()
            except Exception:
                pass

    def alpha(self, a):
        u = _load2()[0]
        a = max(0, min(255, int(a)))
        u.SetLayeredWindowAttributes(self.top, 0, a, LWA_ALPHA)
        if a >= 255 and self._hidden:
            self._hidden = False
            u.KillTimer(self.top, SAFETY_TIMER)
