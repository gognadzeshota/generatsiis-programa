# -*- coding: utf-8 -*-
"""Qt ინტერფეისის ხატვის გაზომვა (qt-gadatana §5) — დროებითი ხელსაწყო, main-ში არ გადადის.

იმავე პროცესში ერთი უწყვეტი ნაკადი ~20 კადრი/წმ იღებს ეკრანს (StretchBlt, 1/3 ზომა) — QApplication-ის
შექმნამდე იწყება და ბოლომდე მუშაობს; ინახება მხოლოდ შეცვლილი კადრები. ფანჯრის **შიდა არეში** (სათაურის ზოლის
გარეშე — Windows 10-ის მუქი სათაურის ზოლი თავად შავია) ითვლება:
  black — თითქმის შავი პიქსელების წილი (Tk-ის დაუხატავი ადგილი შავი იყო);
  white — ღამის რეჟიმში თითქმის თეთრის წილი (დაუხატავი ფონი).
კადრებს შორის დიდი ხარვეზი (gap) = ნაკადმა დრო ვერ მიიღო — ეს ეტაპი არასანდოდ ითვლება.
აკეცვის ანიმაციის დროს (~250 მწმ) ფანჯრის არეში სამუშაო მაგიდაც ჩანს — ეს კადრები მხოლოდ ინფორმაციაა.
გამოძახება:  pythonw tools\\qtmeasure.py L|D   → qtm_<ვ>.txt + _qtrec\\<ვ>\\*.png
"""
import os
import platform
import sys
import threading
import time
import traceback

T0 = time.perf_counter()
sys.setswitchinterval(0.001)            # ნაკადმა GIL ხშირად მიიღოს
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))     # Brdzaneba_qt
sys.path.insert(0, os.path.join(HERE, "app"))
VARIANT = sys.argv[1] if len(sys.argv) > 1 else "L"
OUT = os.path.join(HERE, f"qtm_{VARIANT}.txt")
LOG = []


def log(s):
    LOG.append(s)
    with open(OUT, "w", encoding="utf-8") as fh:
        fh.write("\n".join(LOG) + "\n")


def now():
    return time.perf_counter() - T0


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
    # ყველა ფუნქციას argtypes — თორემ ctypes 64-ბიტიან ჰენდლს int-ად აქცევს და დიდ მნიშვნელობაზე ვარდება
    # (ასე ჩავარდა SetStretchBltMode: „int too long to convert“ — ჩამწერი საერთოდ არ ჩაირთო)
    g.SetStretchBltMode.argtypes = [wintypes.HDC, ctypes.c_int]
    u.SetForegroundWindow.argtypes = [wintypes.HWND]
    u.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    u.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
    u.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    u.IsIconic.argtypes = [wintypes.HWND]
    u.IsWindowVisible.argtypes = [wintypes.HWND]

    class BIH(ctypes.Structure):
        _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                    ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                    ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                    ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
                    ("biClrImportant", wintypes.DWORD)]

    HWND = [0]
    K = 3
    FRAMES = []          # (t, raw | None (= წინას მსგავსი), შიდა არე 1/3-ში | None)
    STOP = [False]
    READY = threading.Event()
    SIZE = [None]

    def client_rect():
        h = HWND[0]
        if not h or u.IsIconic(h) or not u.IsWindowVisible(h):
            return None
        r = wintypes.RECT()
        u.GetClientRect(h, ctypes.byref(r))
        p = wintypes.POINT(0, 0)
        u.ClientToScreen(h, ctypes.byref(p))
        W, H = u.GetSystemMetrics(0), u.GetSystemMetrics(1)
        x0, y0 = max(0, p.x), max(0, p.y)
        x1, y1 = min(W, p.x + r.right), min(H, p.y + r.bottom)
        if x1 - x0 < 60 or y1 - y0 < 60:
            return None
        return (x0 // K + 1, y0 // K + 1, x1 // K - 1, y1 // K - 1)

    def recorder():
        try:
            _recorder()
        except Exception:
            log("ჩამწერის შეცდომა:\n" + traceback.format_exc())
            READY.set()

    def _recorder():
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
        SIZE[0] = (w3, h3)
        prev = None
        READY.set()
        while not STOP[0]:
            t = now()
            g.StretchBlt(mdc, 0, 0, w3, h3, dc, 0, 0, W, H, 0x00CC0020)
            g.GetDIBits(mdc, bmp, 0, h3, buf, ctypes.byref(bi), 0)
            raw = buf.raw
            rc = client_rect()
            FRAMES.append((t, None if raw == prev else raw, rc))
            prev = raw
            time.sleep(0.04)

    EVENTS = []          # (t, სახელი, ანალიზის ფანჯარა წმ)

    def mark(name, span):
        EVENTS.append((now(), name, span))

    threading.Thread(target=recorder, daemon=True).start()
    if not READY.wait(5):
        log("ჩამწერი 5 წმ-ში არ დაიწყო")

    from PySide6 import __version__ as PSV
    from PySide6.QtCore import QTimer, qVersion
    from qtui import probe
    from qtui.palette import C

    log(f"Python {platform.python_version()} | PySide6 {PSV} | Qt {qVersion()} | Windows {platform.version()}")
    t_imp = now()
    app = probe.make_app([sys.argv[0]])
    if VARIANT == "D":
        C.set_mode("dark")
    w = probe.ProbeWindow()
    t_build = now()
    mark("start", 2.0)
    w.showMaximized()
    HWND[0] = int(w.winId())
    t_show = now()
    scr = app.primaryScreen()
    log(f"ეკრანი {scr.size().width()}x{scr.size().height()} ლოგ., DPR={scr.devicePixelRatio()} | "
        f"იმპორტი {t_imp * 1000:.0f}ms, აგება {t_build * 1000:.0f}ms, show {t_show * 1000:.0f}ms")

    def timed(label, fn, span=0.7):
        mark(label, span)
        t = time.perf_counter()
        fn()
        w.repaint()                       # სინქრონული სრული დახატვა — ზედა ზღვარი
        log(f"{label}: {1000 * (time.perf_counter() - t):.0f}ms")

    def step_min():
        mark("minimize", 0.6)
        u.PostMessageW(HWND[0], 0x0112, 0xF020, 0)            # SC_MINIMIZE
        QTimer.singleShot(1500, step_restore)

    def step_restore():
        mark("restore", 1.2)
        u.SetForegroundWindow(HWND[0])
        u.PostMessageW(HWND[0], 0x0112, 0xF120, 0)            # SC_RESTORE
        QTimer.singleShot(1500, lambda: step_switch(0))

    seq = [1, 0, 1, 0]

    def step_switch(i):
        if i >= len(seq):
            QTimer.singleShot(200, lambda: step_theme(0))
            return
        timed(f"switch{i}-{seq[i]}", lambda: w.show_page(seq[i]))
        QTimer.singleShot(900, lambda: step_switch(i + 1))

    def step_theme(i):
        if i >= 2:
            QTimer.singleShot(600, app.quit)
            return
        timed(f"theme{i}", w.toggle_theme)
        QTimer.singleShot(900, lambda: step_theme(i + 1))

    QTimer.singleShot(2500, step_min)
    app.exec()
    STOP[0] = True
    time.sleep(0.1)

    # ---------------------------------------------------------------- ანალიზი
    from PIL import Image
    size = SIZE[0]
    frames = list(FRAMES)
    d = os.path.join(HERE, "_qtrec", VARIANT)
    os.makedirs(d, exist_ok=True)
    bad = []
    log(f"სულ კადრი {len(frames)}, შეცვლილი {sum(1 for f in frames if f[1] is not None)}")
    for te, name, span in EVENTS:
        # თეთრი მოწმდება მხოლოდ ღამის რეჟიმის ეტაპებზე (რეჟიმის გადართვისას კადრები შერეულია)
        dark = VARIANT == "D" and not name.startswith("theme")
        sel = [f for f in frames if te - 0.05 <= f[0] <= te + span]
        gaps = [b[0] - a[0] for a, b in zip(sel, sel[1:])]
        gap = max(gaps) if gaps else 9.9
        unreliable = gap > 0.15 or len(sel) < 3
        if unreliable:
            bad.append(f"{name}: არ გაიზომა")      # გაუზომავი ეტაპი „OK“-ად აღარ ითვლება
        log(f"== {name} (t={te * 1000:.0f}ms): კადრი {len(sel)}, max gap {gap * 1000:.0f}ms"
            + ("  <-- არასანდო (ნაკადი შეჩერდა)" if unreliable else ""))
        for t, raw, rc in sel:
            if raw is None:
                continue
            im = Image.frombuffer("RGB", size, raw, "raw", "BGRX", 0, 1)
            im.save(os.path.join(d, f"{name}_{max(0, int((t - te) * 1000)):04d}.png"))
            if rc is None:
                log(f"   {(t - te) * 1000:6.0f}ms (ფანჯარა არ ჩანს)")
                continue
            hist = im.crop(rc).convert("L").histogram()
            n = float(sum(hist))
            black = sum(hist[:8]) / n
            white = sum(hist[246:]) / n
            flag = ""
            anim = name == "restore" and t - te < 0.35
            if black > 0.0005:
                flag += "  <-- შავი"
            if dark and white > 0.05:
                flag += "  <-- თეთრი"
            if flag and anim:
                flag += " (ანიმაცია — სამუშაო მაგიდაც ჩანს, სურათით შესამოწმებელი)"
            elif flag:
                bad.append(f"{name} +{(t - te) * 1000:.0f}ms")
            log(f"   {(t - te) * 1000:6.0f}ms black={black:.4f} white={white:.3f}{flag}")
    log("ვერდიქტი: " + ("OK — შავი/ცარიელი კადრი არ არის" if not bad else "პრობლემა: " + ", ".join(bad)))
except Exception:
    log(traceback.format_exc())
