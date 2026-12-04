# -*- coding: utf-8 -*-
"""Qt ინტერფეისის ხატვის გაზომვა (qt-gadatana §5) — დროებითი ხელსაწყო, main-ში არ გადადის.

იმავე პროცესში, ცალკე ნაკადში ~20 კადრი/წმ იღებს ეკრანს (StretchBlt, 1/3 ზომა) და ფანჯრის არეში ითვლის:
  black — თითქმის შავი პიქსელების წილი (Tk-ის დაუხატავი ადგილი შავი იყო);
  white — თითქმის თეთრის წილი (ღამის რეჟიმში თეთრი „ციმციმი“ = დაუხატავი ფონი).
ეტაპები: გაშვება, ჩაკეცვა→აკეცვა (PostMessage WM_SYSCOMMAND), ეკრანის გადართვა ×4, რეჟიმის გადართვა ×2.
გამოძახება:  pythonw tools\\qtmeasure.py L|D [probe]   → qtm_<ვ>.txt + _qtrec\\<ვ>_<ეტაპი>\\*.png
ვერდიქტი: black=0.000 ყველა კადრზე; ღამის რეჟიმში white ≤ 0.05 (მხოლოდ ტექსტი).
"""
import os
import platform
import sys
import threading
import time
import traceback

T0 = time.perf_counter()
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))     # Brdzaneba_qt
sys.path.insert(0, os.path.join(HERE, "app"))
VARIANT = sys.argv[1] if len(sys.argv) > 1 else "L"
OUT = os.path.join(HERE, f"qtm_{VARIANT}.txt")
LOG = []
BAD = []


def log(s):
    LOG.append(s)
    with open(OUT, "w", encoding="utf-8") as fh:
        fh.write("\n".join(LOG) + "\n")


try:
    import ctypes
    from ctypes import wintypes
    u, g = ctypes.windll.user32, ctypes.windll.gdi32
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)     # Qt-იც ასე აყენებს; ზომები ფიზიკურ პიქსელებში
    except Exception:
        pass
    u.GetDC.restype = wintypes.HDC
    u.GetDC.argtypes = [wintypes.HWND]
    g.CreateCompatibleDC.argtypes = [wintypes.HDC]
    g.CreateCompatibleDC.restype = wintypes.HDC
    g.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
    g.CreateCompatibleBitmap.restype = wintypes.HBITMAP
    g.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
    g.SelectObject.restype = wintypes.HGDIOBJ
    g.StretchBlt.argtypes = [wintypes.HDC] + [ctypes.c_int] * 4 + [wintypes.HDC] + [ctypes.c_int] * 4 + [wintypes.DWORD]
    g.GetDIBits.argtypes = [wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT, ctypes.c_void_p,
                            ctypes.c_void_p, wintypes.UINT]
    u.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    u.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    u.IsIconic.argtypes = [wintypes.HWND]

    class BIH(ctypes.Structure):
        _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                    ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                    ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                    ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
                    ("biClrImportant", wintypes.DWORD)]

    HWND = [0]
    K = 3

    class Cap:
        def __init__(self, tag, secs):
            self.tag, self.secs, self.frames, self.t0 = tag, secs, [], time.perf_counter()
            threading.Thread(target=self.run, daemon=True).start()

        def run(self):
            W, H = u.GetSystemMetrics(0), u.GetSystemMetrics(1)
            w3, h3 = W // K, H // K
            dc = u.GetDC(None)
            mdc = g.CreateCompatibleDC(dc)
            bmp = g.CreateCompatibleBitmap(dc, w3, h3)
            g.SelectObject(mdc, bmp)
            g.SetStretchBltMode(mdc, 3)
            bi = BIH()
            bi.biSize = ctypes.sizeof(BIH)
            bi.biWidth, bi.biHeight, bi.biPlanes, bi.biBitCount = w3, -h3, 1, 32
            buf = ctypes.create_string_buffer(w3 * h3 * 4)
            self.size = (w3, h3)
            while time.perf_counter() - self.t0 < self.secs:
                t = time.perf_counter() - self.t0
                g.StretchBlt(mdc, 0, 0, w3, h3, dc, 0, 0, W, H, 0x00CC0020)
                g.GetDIBits(mdc, bmp, 0, h3, buf, ctypes.byref(bi), 0)
                rc = None
                if HWND[0] and not u.IsIconic(HWND[0]):
                    r = wintypes.RECT()
                    u.GetWindowRect(HWND[0], ctypes.byref(r))
                    rc = (max(0, r.left // K), max(0, r.top // K), min(w3, r.right // K), min(h3, r.bottom // K))
                self.frames.append((t, buf.raw, rc))
                time.sleep(0.05)

        def save(self, dark):
            from PIL import Image
            d = os.path.join(HERE, "_qtrec", f"{VARIANT}_{self.tag}")
            os.makedirs(d, exist_ok=True)
            prev = None
            out = []
            worst = 0.0
            for t, raw, rc in self.frames:
                if raw == prev:
                    continue
                prev = raw
                im = Image.frombuffer("RGB", self.size, raw, "raw", "BGRX", 0, 1)
                im.save(os.path.join(d, f"{int(t * 1000):04d}.png"))
                if not rc or rc[2] - rc[0] < 20 or rc[3] - rc[1] < 20:
                    out.append(f"{t * 1000:6.0f}ms (ფანჯარა არ ჩანს)")
                    continue
                hist = im.crop(rc).convert("L").histogram()
                n = float(sum(hist))
                black = sum(hist[:8]) / n
                white = sum(hist[246:]) / n
                flag = ""
                if black > 0.0005:
                    flag = "  <-- შავი"
                if dark and white > 0.05:
                    flag += "  <-- თეთრი"
                if flag:
                    BAD.append(f"{self.tag} {t * 1000:.0f}ms")
                worst = max(worst, black)
                out.append(f"{t * 1000:6.0f}ms black={black:.3f} white={white:.3f}{flag}")
            log(f"== {self.tag}: frames={len(self.frames)} unique={len(out)} worst_black={worst:.3f}")
            for line in out:
                log("   " + line)

    from PySide6 import __version__ as PSV
    from PySide6.QtCore import QTimer, qVersion
    from qtui import probe
    from qtui.palette import C

    log(f"Python {platform.python_version()} | PySide6 {PSV} | Qt {qVersion()} | Windows {platform.version()}")
    caps = {"start": Cap("start", 2.5)}
    t_imp = time.perf_counter() - T0
    app = probe.make_app([sys.argv[0]])
    if VARIANT == "D":
        C.set_mode("dark")
    w = probe.ProbeWindow()
    t_build = time.perf_counter() - T0
    w.showMaximized()
    HWND[0] = int(w.winId())
    t_show = time.perf_counter() - T0
    scr = app.primaryScreen()
    log(f"ეკრანი {scr.size().width()}x{scr.size().height()} ლოგ., DPR={scr.devicePixelRatio()} | "
        f"იმპორტი {t_imp * 1000:.0f}ms, აგება {t_build * 1000:.0f}ms, show {t_show * 1000:.0f}ms")

    def timed(label, fn):
        t = time.perf_counter()
        fn()
        w.repaint()                       # სინქრონული სრული დახატვა — ზედა ზღვარი
        log(f"{label}: {1000 * (time.perf_counter() - t):.0f}ms")

    def step_min():
        caps["start"].save(C.is_dark())
        u.PostMessageW(HWND[0], 0x0112, 0xF020, 0)            # SC_MINIMIZE
        QTimer.singleShot(1500, step_restore)

    def step_restore():
        caps["restore"] = Cap("restore", 1.3)
        u.SetForegroundWindow(HWND[0])
        u.PostMessageW(HWND[0], 0x0112, 0xF120, 0)            # SC_RESTORE
        QTimer.singleShot(1800, step_switch)

    seq = [1, 0, 1, 0]

    def step_switch(i=0):
        if i == 0:
            caps["restore"].save(C.is_dark())
        if i >= len(seq):
            QTimer.singleShot(100, step_theme)
            return
        c = Cap(f"switch{i}", 0.8)
        QTimer.singleShot(150, lambda: timed(f"გადართვა → {seq[i]}", lambda: w.show_page(seq[i])))
        QTimer.singleShot(1000, lambda: (c.save(C.is_dark()), step_switch(i + 1)))

    def step_theme(i=0):
        if i >= 2:
            QTimer.singleShot(200, finish)
            return
        c = Cap(f"theme{i}", 0.8)
        QTimer.singleShot(150, lambda: timed("რეჟიმი", w.toggle_theme))
        QTimer.singleShot(1000, lambda: (c.save(False), step_theme(i + 1)))   # შერეული კადრები — მხოლოდ შავი

    def finish():
        log("ვერდიქტი: " + ("OK — შავი/ცარიელი კადრი არ არის" if not BAD else "პრობლემა: " + ", ".join(BAD)))
        app.quit()

    QTimer.singleShot(3000, step_min)
    app.exec()
except Exception:
    log(traceback.format_exc())
