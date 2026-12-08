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
    for _ in range(20):           # ანტივირუსი ახლად ჩაწერილ ფაილს წამით კეტავს (PermissionError)
        try:
            with open(OUT, "w", encoding="utf-8") as fh:
                fh.write("\n".join(LOG) + "\n")
            return
        except PermissionError:
            time.sleep(0.05)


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
    u.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND] + [ctypes.c_int] * 4 + [wintypes.UINT]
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
    PAUSE = [False]      # გადახვევის დროის გაზომვისას ჩამწერი ჩერდება — თორემ თავად ანელებს კადრებს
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
            if PAUSE[0]:
                time.sleep(0.02)
                continue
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
    from PySide6.QtCore import QPoint, QPointF, Qt, QTimer, qVersion
    from PySide6.QtGui import QCursor, QImage, QWheelEvent
    from PySide6.QtWidgets import QApplication
    sys.path.insert(0, os.path.join(HERE, "tools"))
    import qt_test                                   # ცალკე სატესტო მონაცემები და ყალბი docflow
    os.makedirs(qt_test.TEST, exist_ok=True)
    qt_test.prepare_data()
    sys.modules["docflow"] = qt_test.fake_docflow()
    import userdata as ud
    from qtui import home, mainwin, widgets
    from qtui import palette as P

    log(f"Python {platform.python_version()} | PySide6 {PSV} | Qt {qVersion()} | Windows {platform.version()}")
    from PIL import Image, ImageChops
    t_imp = now()
    saved_theme = ud.load_settings().get("theme", "light")     # გაზომვის შემდეგ ბრუნდება
    app = mainwin.make_app()
    settings = ud.load_settings()
    settings["theme"] = "dark" if VARIANT == "D" else "light"
    ud.save_settings(settings)
    app, w = mainwin.create("60", True)
    t_build = now()
    mark("start", 2.0)
    w.showMaximized()
    HWND[0] = int(w.winId())
    t_show = now()
    # ყველა ფანჯარაზე მაღლა: სხვისი ღია ფანჯარა (მაგ. თეთრი პანელი მარჯვნივ) კადრში ხვდებოდა და
    # ღამის რეჟიმში „დაუხატავ თეთრ ფონად“ ითვლებოდა
    u.SetWindowPos(HWND[0], wintypes.HWND(-1), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)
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

    seq = ["letter", "order", "home", "swap", "send", "home"]

    def step_switch(i):
        if i >= len(seq):
            QTimer.singleShot(200, step_case)
            return
        timed(f"switch{i}-{seq[i]}", lambda: w.show_screen(seq[i]))
        QTimer.singleShot(900, lambda: step_switch(i + 1))

    # შევსებული ბრძანების ეკრანი: qtm_case.txt-ში სატესტო ქეისის საქაღალდის გზა (საცავში არ ინახება)
    def step_case():
        ref = os.path.join(HERE, "qtm_case.txt")
        if not os.path.exists(ref):
            log("qtm_case.txt არ არის — შევსებული ეკრანი არ გაიზომა")
            step_theme(0)
            return
        with open(ref, encoding="utf-8-sig") as fh:
            folder = fh.read().strip()
        scr_o = w.screens["order"]
        w.show_screen("order")
        t0 = time.perf_counter()
        scr_o.docs.add([folder])

        def poll():
            filled = scr_o.fields["address"].text() if "address" in scr_o.fields else ""
            if (scr_o.busy() or time.perf_counter() - t0 < 3) and time.perf_counter() - t0 < 90:
                QTimer.singleShot(500, poll)
                return
            log(f"ქეისი: ფაილი {len(scr_o.docs.files)}, დამუშავება {time.perf_counter() - t0:.1f}წმ, "
                f"დასრულდა: {not scr_o.busy()}, მისამართი ამოღებულია: {bool(filled) or 'ველი სხვა სახელითაა'}")
            QTimer.singleShot(2500, lambda: case_step(0))
        poll()

    def case_step(i):
        steps = [("case-home", lambda: w.show_screen("home")), ("case-order", lambda: w.show_screen("order")),
                 ("theme-order0", w.toggle_theme), ("theme-order1", w.toggle_theme),
                 ("s5-find", lambda: (w.findbar.open_bar(), w.findbar.entry.set_value("01."), w.findbar.search())),
                 ("s5-find-next", lambda: w.findbar.step(1)), ("s5-find-close", w.findbar.close_bar)]
        if i < len(steps):
            timed(*steps[i])
            QTimer.singleShot(900, lambda: case_step(i + 1))
            return
        mark("minimize-order", 0.6)
        u.PostMessageW(HWND[0], 0x0112, 0xF020, 0)
        QTimer.singleShot(1500, case_restore)

    def case_restore():
        mark("restore-order", 1.2)
        u.SetForegroundWindow(HWND[0])
        u.PostMessageW(HWND[0], 0x0112, 0xF120, 0)
        QTimer.singleShot(1500, case_scroll)

    def case_scroll():
        sa = w.screens["order"].scroll
        PAUSE[0] = True                      # დრო სუფთად (ჩამწერი კადრებს ანელებს)
        times = []
        for _ in range(5):
            t = time.perf_counter()
            sa._layer_on()
            times.append((time.perf_counter() - t) * 1000)
            sa._layer_off()
        log(f"ბრძანების ფორმა: გადასახვევი {sa.verticalScrollBar().maximum()}px, სურათის დახატვა "
            f"{min(times):.1f}…{max(times):.1f}ms")
        sa.last_stats = None
        for k in range(5):
            QTimer.singleShot(k * 40, lambda: wheel(sa, -120))

        def back():
            st = sa.last_stats
            if st:
                log(f"ბრძანების გადახვევა: კადრი {st[0]}, ინტერვალი საშ. {st[1]:.1f} მაქს. {st[2]:.1f}ms, "
                    f"ხატვა {st[3]:.1f}ms")
            PAUSE[0] = False
            mark("scroll-order", 1.0)        # ახლა შავი კადრის შემოწმება, ჩაწერით
            for k in range(5):
                QTimer.singleShot(k * 40, lambda: wheel(sa, 120))
            QTimer.singleShot(1200, lambda: (w.show_screen("home"), step_s3()))
        QTimer.singleShot(2500, back)

    # წერილების ეკრანები: qtm_s3.txt — ორი ხაზი (ურბანულის ქეისის საქაღალდე, ხელმოწერილი ბრძანების PDF)
    def step_s3():
        ref = os.path.join(HERE, "qtm_s3.txt")
        if not os.path.exists(ref):
            log("qtm_s3.txt არ არის — წერილების ეკრანები შევსებული არ გაიზომა")
            step_theme(0)
            return
        with open(ref, encoding="utf-8-sig") as fh:
            folder, order = [x.strip() for x in fh.read().splitlines() if x.strip()][:2]
        L, S = w.screens["letter"], w.screens["send"]
        w.show_screen("letter")
        t0 = time.perf_counter()
        L.slots[0].docs.add([folder])
        S.docs.add([order])

        def poll():
            if (L.slots[0].busy() or S.busy() or time.perf_counter() - t0 < 3) and time.perf_counter() - t0 < 90:
                QTimer.singleShot(500, poll)
                return
            log(f"წერილები: დამუშავება {time.perf_counter() - t0:.1f}წმ, ფაილი {len(L.slots[0].docs.files)}"
                f"+{len(S.docs.files)}")
            QTimer.singleShot(2500, lambda: s3_step(0))
        poll()

    def s3_step(i):
        steps = [("s3-home", lambda: w.show_screen("home")), ("s3-letter", lambda: w.show_screen("letter")),
                 ("theme-letter0", w.toggle_theme), ("theme-letter1", w.toggle_theme),
                 ("s3-send", lambda: w.show_screen("send")),
                 ("theme-send0", w.toggle_theme), ("theme-send1", w.toggle_theme),
                 ("s3-letter2", lambda: w.show_screen("letter")), ("s3-holidays", w.holidays_dialog)]
        if i < len(steps):
            timed(*steps[i])
            QTimer.singleShot(900, lambda: s3_step(i + 1))
            return
        for x in list(mainwin.ModernWindow.open_windows):
            x.close_window()
        mark("minimize-letter", 0.6)
        u.PostMessageW(HWND[0], 0x0112, 0xF020, 0)
        QTimer.singleShot(1500, s3_restore)

    def s3_restore():
        mark("restore-letter", 1.2)
        u.SetForegroundWindow(HWND[0])
        u.PostMessageW(HWND[0], 0x0112, 0xF120, 0)
        QTimer.singleShot(1500, s3_scroll)

    def s3_scroll():
        sa = w.screens["letter"].scroll
        PAUSE[0] = True
        times = []
        for _ in range(5):
            t = time.perf_counter()
            sa._layer_on()
            times.append((time.perf_counter() - t) * 1000)
            sa._layer_off()
        log(f"წერილის ფორმა: გადასახვევი {sa.verticalScrollBar().maximum()}px, სურათის დახატვა "
            f"{min(times):.1f}…{max(times):.1f}ms")
        sa.last_stats = None
        for k in range(5):
            QTimer.singleShot(k * 40, lambda: wheel(sa, -120))

        def back():
            st = sa.last_stats
            if st:
                log(f"წერილის გადახვევა: კადრი {st[0]}, ინტერვალი საშ. {st[1]:.1f} მაქს. {st[2]:.1f}ms, "
                    f"ხატვა {st[3]:.1f}ms")
            PAUSE[0] = False
            mark("scroll-letter", 1.0)
            for k in range(5):
                QTimer.singleShot(k * 40, lambda: wheel(sa, 120))
            QTimer.singleShot(1200, lambda: (w.show_screen("home"), step_theme(0)))
        QTimer.singleShot(2500, back)

    def step_theme(i):
        if i >= 2:
            QTimer.singleShot(200, step_panel)
            return
        timed(f"theme{i}", w.toggle_theme)
        QTimer.singleShot(900, lambda: step_theme(i + 1))

    def step_panel():
        timed("panel-open", w.open_panel)
        QTimer.singleShot(900, step_panel_close)

    def step_panel_close():
        timed("panel-close", lambda: w.panel.close_window())
        QTimer.singleShot(900, lambda: s4_step(0))

    # ეტაპი 4: მხარის ჩანაცვლება, შეხსენებები, ლექსიკონი
    def close_all():
        for x in list(mainwin.ModernWindow.open_windows):
            x.close_window()

    def s4_step(i):
        steps = [("s4-swap", lambda: w.show_screen("swap")), ("theme-swap0", w.toggle_theme),
                 ("theme-swap1", w.toggle_theme), ("s4-home", lambda: w.show_screen("home")),
                 ("s4-reminders", w.open_reminders), ("s4-reminders-close", close_all),
                 ("s4-lexicon", w.open_lexicon), ("s4-lexicon-close", close_all)]
        if i < len(steps):
            timed(*steps[i])
            QTimer.singleShot(900, lambda: s4_step(i + 1))
            return
        QTimer.singleShot(200, lambda: step_scroll(0))

    # გადახვევა: (სახელი, delta, რამდენჯერ, ინტერვალი მწმ) — რგოლი 120-ით, თაჩპადი მცირე ნაწილებით
    scrolls = [("wheel-down1", -120, 1, 0), ("wheel-up1", 120, 1, 0), ("wheel-down5", -120, 5, 40),
               ("wheel-up5", 120, 5, 40), ("touch-down", -7, 25, 10), ("touch-up", 7, 40, 10)]
    TRACE = []

    def wheel(sa, dy):
        vp = sa.viewport()
        pos = QPointF(vp.width() / 2, vp.height() / 2)
        ev = QWheelEvent(pos, vp.mapToGlobal(pos), QPoint(0, 0), QPoint(0, dy), Qt.NoButton, Qt.NoModifier,
                         Qt.NoScrollPhase, False)
        QApplication.sendEvent(vp, ev)

    def step_scroll(i):
        sa = w.home.scroll
        if i == 0:
            orig = sa._place

            def traced():
                orig()
                TRACE.append(sa.p)
            sa._place = traced
            log(f"გადახვევა: მაქს. {sa.verticalScrollBar().maximum()}px, რგოლის ნაბიჯი {sa.line_px():.0f}px")
        if i >= len(scrolls):
            vp = sa.viewport()
            t = time.perf_counter()
            for _ in range(20):
                vp.repaint()
            log(f"ხილული არის სრული დახატვა: {(time.perf_counter() - t) / 20 * 1000:.1f}ms")
            QTimer.singleShot(200, step_pixels)
            return
        name, dy, n, every = scrolls[i]
        PAUSE[0] = name != "wheel-down5"      # ერთი სცენარი კადრების ჩაწერით (შავი კადრის შემოწმება), სხვები — სუფთა დრო
        if not PAUSE[0]:
            mark(name, 1.0)
        TRACE.clear()
        sa._fine_t = 0.0
        sa.last_stats = None
        for k in range(n):
            QTimer.singleShot(k * every, lambda: wheel(sa, dy))

        def done():
            tr = TRACE or [sa.p]
            steps = [abs(b - a) for a, b in zip([tr[0]] + tr, tr)]
            st = sa.last_stats
            log(f"{name}: ბოლო {sa.p:.1f}, დიაპაზონი {min(tr):.1f}…{max(tr):.1f}, მაქს. ნახტომი {max(steps):.1f}px"
                + (f" | კადრი {st[0]}, ინტერვალი საშ. {st[1]:.1f} მაქს. {st[2]:.1f}ms, ხატვა {st[3]:.1f}ms" if st else ""))
            PAUSE[0] = False
            step_scroll(i + 1)
        QTimer.singleShot(1200, done)

    def grab_view():
        """ეკრანიდან (ფიზიკური პიქსელები) გადასახვევი არე."""
        sa = w.home.scroll
        vp = sa.viewport()
        vp.repaint()
        for _ in range(3):
            widgets.dwm_flush()
        g_ = vp.mapToGlobal(QPoint(0, 0))
        pm = scr.grabWindow(0, g_.x(), g_.y(), vp.width() - 2, vp.height() - 2)
        img = pm.toImage().convertToFormat(QImage.Format_RGB32)
        return Image.frombuffer("RGB", (img.width(), img.height()), bytes(img.constBits()), "raw", "BGRX",
                                img.bytesPerLine(), 1).copy()

    def differing(a, b, shift=0):
        h = a.height - 14
        d_ = ImageChops.difference(a.crop((0, shift, a.width, h)), b.crop((0, 0, b.width, h - shift)))
        r, gr, bl = d_.split()
        m = ImageChops.lighter(ImageChops.lighter(r, gr), bl)
        return sum(m.histogram()[25:])

    def step_pixels():
        """გადახვევისას ელემენტები ერთმანეთის მიმართ „ირხევა“? (ვიჯეტებით და სურათის ფენით)."""
        PAUSE[0] = True
        sa = w.home.scroll
        dpr = sa.devicePixelRatioF()
        QCursor.setPos(2, scr.geometry().height() - 2)           # მაუსი არაფერზე არ „დგას“
        app.processEvents()
        times = []
        for _ in range(5):
            t = time.perf_counter()
            sa._layer_on()
            times.append((time.perf_counter() - t) * 1000)
            sa._layer_off()
        log(f"გადახვევის სურათის დახატვა (ერთხელ, მოძრაობის დასაწყისში): {min(times):.1f}…{max(times):.1f}ms, "
            f"ბადე {sa.grid()}px")
        for use in (False, True):
            widgets.SCROLL_T[0] = time.perf_counter()
            sa.p = 0.0
            sa._place()
            app.processEvents()
            base = grab_view()
            if use:
                sa._layer_on()
                log(f"სურათი vs ვიჯეტები გაჩერებისას (0px): განსხვავებული პიქსელი {differing(base, grab_view())}")
            res = []
            for s_ in range(1, 9):
                widgets.SCROLL_T[0] = time.perf_counter()
                sa.p = float(s_)
                sa._place()
                im = grab_view()
                res.append(f"{s_}px:{differing(base, im, round(s_ * dpr))}")
            log(("სურათის ფენით" if use else "ვიჯეტებით (ძველი)") + " — ფორმის ცვლილება გადაწევისას: " + " ".join(res))
            if use:
                widgets.SCROLL_T[0] = time.perf_counter()
                sa.p = float(sa._mx())
                sa._place()
                a = grab_view()
                sa._layer_off()
                widgets.SCROLL_T[0] = time.perf_counter()
                app.processEvents()
                log(f"სურათი vs ვიჯეტები გაჩერებისას ({sa._mx()}px): განსხვავებული პიქსელი {differing(a, grab_view())}")
        sa.p = 0.0
        sa._place()
        PAUSE[0] = False
        QTimer.singleShot(300, step_drag)

    def step_drag():
        """განყოფილების გადათრევა: მაუსის მოვლენა ყოველ 8 მწმ-ში, უწყვეტად — მეორე უნდა მოძრაობდეს ამ დროსვე."""
        board = w.home.board
        a, b = board.order[0], board.order[1]
        start = board.mapToGlobal(QPoint(0, board.PAD)).y() + board.y[a] + 20
        far = board.y[b]
        path = [start + far * i / 60 for i in range(61)] + [start + far * (60 - i) / 60 for i in range(61)]
        order0 = list(board.order)
        seen, ticks, work, waits = [], [], [], []
        orig = board._tick
        real_flush = home.dwm_flush

        def flush():
            t = time.perf_counter()
            r = real_flush()
            waits.append((time.perf_counter() - t) * 1000)
            return r
        home.dwm_flush = flush

        def traced():
            t = time.perf_counter()
            orig()
            ticks.append(time.perf_counter())
            work.append((ticks[-1] - t) * 1000 - (waits[-1] if waits else 0))
            seen.append(board.y[b])
        board.timer.timeout.disconnect()
        board.timer.timeout.connect(traced)
        board.press(a, start)
        PAUSE[0] = True             # ეკრანის ჩამწერი თავად ანელებს კადრებს (~17 → ~26 მწმ) — დრო სუფთად იზომება

        mouse = QTimer(w)
        mouse.setTimerType(Qt.PreciseTimer)
        todo = list(path)

        def move():
            if todo:
                board.motion(todo.pop(0))
            else:
                mouse.stop()
                moving = [y for y in seen]
                gaps = [(q - p_) * 1000 for p_, q in zip(ticks, ticks[1:])]
                log(f"გადათრევა: კადრი {len(ticks)} (საშ. ინტერვალი {sum(gaps) / max(1, len(gaps)):.1f}ms, "
                    f"მაქს. {max(gaps or [0]):.1f}), მეორე განყოფილება {max(moving):.0f}→{min(moving):.0f}px, "
                    f"სხვადასხვა მდებარეობა {len(set(round(v) for v in moving))}, "
                    f"გამოთვლა+დახატვა საშ. {sum(work) / max(1, len(work)):.1f} მაქს. {max(work or [0]):.1f}ms")
                home.dwm_flush = real_flush
                PAUSE[0] = False
                board.release()
                QTimer.singleShot(600, lambda: (log(f"რიგი უცვლელია: {board.order == order0}"), finish()))
        mouse.timeout.connect(move)
        mouse.start(8)

    def finish():
        st = ud.load_settings()
        st["theme"] = saved_theme
        ud.save_settings(st)
        app.quit()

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
            anim = name.startswith("restore") and t - te < 0.35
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
