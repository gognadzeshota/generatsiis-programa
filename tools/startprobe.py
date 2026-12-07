# -*- coding: utf-8 -*-
"""დროებითი (main-ში არ გადადის): გაშვებისას ფანჯარა თეთრად ხომ არ გაიელვებს?

კადრებს მშობელი პროცესი იღებს, პროგრამა ცალკე პროცესად ეშვება (mainwin.run-ის თანმიმდევრობით) შავი ფონის თავზე,
ღამის რეჟიმში. კადრის საშუალო სიკაშკაშე არცერთ კადრში არ უნდა აღემატებოდეს საბოლოოს (~30).
pythonw tools\\startprobe.py → _startprobe.txt, ყველაზე ნათელი კადრი _qtrec\\start\\."""
import os
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(HERE, "_startprobe.txt")
VARIANTS = ["base"]


def child(variant):
    sys.path.insert(0, os.path.join(HERE, "app"))
    sys.path.insert(0, os.path.join(HERE, "tools"))
    import qt_test
    os.makedirs(qt_test.TEST, exist_ok=True)
    qt_test.prepare_data()
    sys.modules["docflow"] = qt_test.fake_docflow()
    import userdata as ud
    from PySide6.QtCore import QTimer
    from qtui import mainwin
    mainwin.make_app()
    st = ud.load_settings()
    st["theme"] = "dark"
    ud.save_settings(st)
    # აქედან — mainwin.run()-ის ზუსტი თანმიმდევრობა
    app, win = mainwin.create("60", True)
    t0 = time.perf_counter()
    win.showMaximized()
    t1 = time.perf_counter()
    if variant == "events":
        app.processEvents()
    if variant == "topmost":                       # ასე აკეთებს qtmeasure.py
        import ctypes
        from ctypes import wintypes
        f = ctypes.windll.user32.SetWindowPos
        f.argtypes = [wintypes.HWND, wintypes.HWND] + [ctypes.c_int] * 4 + [wintypes.UINT]
        f(int(win.winId()), wintypes.HWND(-1), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)
    t2 = time.perf_counter()
    QTimer.singleShot(600, win.startup_checks)
    win.start_updates()
    QTimer.singleShot(0, lambda: print(f"show={(t1 - t0) * 1000:.0f}ms +{(t2 - t1) * 1000:.0f}ms "
                                       f"loop={(time.perf_counter() - t0) * 1000:.0f}ms", flush=True))
    def front():
        import ctypes
        f = ctypes.windll.user32.GetForegroundWindow
        f.restype = ctypes.c_void_p
        print(f"fg={int(f() == int(win.winId()))}", flush=True)
    QTimer.singleShot(1500, front)
    QTimer.singleShot(1800, app.quit)
    app.exec()


def parent():
    import ctypes
    from ctypes import wintypes
    u, g = ctypes.windll.user32, ctypes.windll.gdi32
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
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
    g.SetStretchBltMode.argtypes = [wintypes.HDC, ctypes.c_int]

    class BIH(ctypes.Structure):
        _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                    ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                    ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                    ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
                    ("biClrImportant", wintypes.DWORD)]

    sys.path.insert(0, os.path.join(HERE, "app"))
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QWidget
    from PIL import Image, ImageStat
    app = QApplication(sys.argv)
    back = QWidget(None, Qt.FramelessWindowHint)
    back.setStyleSheet("background:#000000")
    back.setAttribute(Qt.WA_StyledBackground)
    back.setGeometry(app.primaryScreen().availableGeometry())
    back.show()
    back.activateWindow()

    frames, stop = [], [False]

    def record():
        W, H = u.GetSystemMetrics(0), u.GetSystemMetrics(1)
        w3, h3 = W // 4, H // 4
        dc = u.GetDC(None)
        mdc = g.CreateCompatibleDC(dc)
        bmp = g.CreateCompatibleBitmap(dc, w3, h3)
        g.SelectObject(mdc, bmp)
        g.SetStretchBltMode(mdc, 3)
        bi = BIH()
        bi.biSize = ctypes.sizeof(BIH)
        bi.biWidth, bi.biHeight, bi.biPlanes, bi.biBitCount = w3, -h3, 1, 32
        buf = ctypes.create_string_buffer(w3 * h3 * 4)
        prev = None
        while not stop[0]:
            t = time.perf_counter()
            g.StretchBlt(mdc, 0, 0, w3, h3, dc, 0, 0, W, H, 0x00CC0020)
            g.GetDIBits(mdc, bmp, 0, h3, buf, ctypes.byref(bi), 0)
            raw = buf.raw
            if raw != prev:
                frames.append((t, raw, (w3, h3)))
                prev = raw
            time.sleep(0.012)

    def pump(sec):
        end = time.perf_counter() + sec
        while time.perf_counter() < end:
            app.processEvents()
            time.sleep(0.01)

    pump(0.8)
    d = os.path.join(HERE, "_qtrec", "start")
    os.makedirs(d, exist_ok=True)
    open(OUT, "w").close()
    for rep in range(6):
        for v in VARIANTS:
            back.raise_()
            back.activateWindow()
            pump(0.6)
            frames.clear()
            stop[0] = False
            th = threading.Thread(target=record, daemon=True)
            th.start()
            pump(0.2)
            pr = subprocess.Popen([sys.executable, os.path.abspath(__file__), v], stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
            end = time.perf_counter() + 40
            while pr.poll() is None and time.perf_counter() < end:
                pump(0.05)
            if pr.poll() is None:
                pr.kill()
            stop[0] = True
            th.join()
            out, err = pr.communicate()

            def mean(raw, size):
                im = Image.frombuffer("RGB", size, raw, "raw", "BGRX", 0, 1)
                crop = im.crop((4, 14, int(size[0] * 0.55), size[1] - 24)).convert("L")  # მარჯვნივ Claude-ის ფანჯარაა
                return ImageStat.Stat(crop).mean[0], im

            series, t0, worst, worst_im = [], None, 0.0, None
            base = mean(frames[0][1], frames[0][2])[0] if frames else 0.0
            for t, raw, size in frames:
                m, im = mean(raw, size)
                if t0 is None:
                    if abs(m - base) < 4:
                        continue
                    t0 = t                            # ფანჯარა გამოჩნდა
                if t - t0 > 0.9:
                    break
                series.append(f"{(t - t0) * 1000:.0f}:{m:.0f}")
                if m > worst:
                    worst, worst_im = m, im
            if worst_im is not None:
                worst_im.save(os.path.join(d, f"{v}_{rep}_worst.png"))
            with open(OUT, "a", encoding="utf-8") as fh:
                fh.write(f"{v}: ფონი={base:.0f} max={worst:.0f} | {' '.join(out.split())} | {' '.join(series[:14])}\n")
                if err.strip() and worst_im is None:
                    fh.write(err[-1500:] + "\n")
    with open(OUT, "a", encoding="utf-8") as fh:
        fh.write("END\n")


if len(sys.argv) > 1:
    child(sys.argv[1])
else:
    parent()
