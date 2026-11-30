"""docflow-ში წერილის მომზადება — Chrome-ის მართვა DevTools პროტოკოლით (CDP).

რას აკეთებს: ხსნის ცალკე Chrome-ის ფანჯარას პროგრამის საკუთარი პროფილით, შედის docflow-ში
(Chrome-ში შენახული პაროლით — პროგრამა პაროლს ვერც ხედავს და ვერც ინახავს), ეძებს განცხადებას
ნომრით, ხსნის მას, ირჩევს რეზოლუციას „თანხმობა“, კომენტარში წერს წერილის ტექსტს და კომენტარის
ფაილად ურთავს ხელმოწერილ ბრძანებას.

რას არ აკეთებს — არასოდეს: საბოლოო გაგზავნის / გაუქმების ღილაკს არ აჭერს. ამას მომხმარებელი
თავად აკეთებს მონაცემების შემოწმების შემდეგ. დაცვა ორმაგია: კოდი მხოლოდ „შესვლა“-ს, „ძებნა“-ს და
ცხრილის სტრიქონს აწკაპუნებს, ხოლო `_click` ყოველ დაწკაპუნებამდე ამოწმებს, რა დევს იმ წერტილში —
თუ აკრძალული ღილაკია, დაწკაპუნება არ ხდება (DocflowError).

ცალკე დრაივერი (Selenium/chromedriver) საჭირო არ არის: Chrome-ს `--remote-debugging-port`-ით
ვუშვებთ და websocket-ით ვესაუბრებით (მცირე საკუთარი კლიენტი ქვემოთ — დამატებითი ბიბლიოთეკა
თანამშრომლების კომპიუტერზე არ ყენდება)."""
import base64
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import threading
import time
import urllib.request

LOGIN_URL = "https://docs.tbilisi.gov.ge/docflow/login.html"
HOST = "docs.tbilisi.gov.ge"
# დაწკაპუნების შავი სია (ღილაკის ტექსტის ნაწილი, ჰარების გარეშე) — იხ. _click
FORBIDDEN = ("დაფიქს", "გაუქმ", "წაშლ")
OFF = -32000                         # ეკრანს მიღმა (Chrome მუშაობს, მაგრამ არ ჩანს)
_LOCK = threading.Lock()             # წინასწარი შესვლა (prewarm) და შევსება (fill) ერთდროულად არ მუშაობს
# შევსება იწყება → ფონური წინასწარი მომზადება მაშინვე წყდება. ადრე შევსება მის დასრულებას ელოდებოდა
# ვადის გარეშე („ველოდები წინასწარ მომზადებას…“) — ჩარჩენილი Chrome-ის დროს პროცესი არ მთავრდებოდა
_ABORT_WARM = threading.Event()


# ---------------------------------------------------------------- Windows: Chrome-ის ფანჯრის დამალვა
# ეკრანს მიღმა გატანილ ფანჯარასაც აქვს ხატულა taskbar-ზე. დამალული (SW_HIDE) ფანჯარა კი არსად ჩანს —
# არც taskbar-ზე, არც Alt+Tab-ში. ასე Chrome მუშაობს ისე, რომ მომხმარებელმა ამის შესახებ არ იცის,
# სანამ თავად არ გახსნის (`reveal`).
def _pid_path(profile):
    return os.path.join(profile, "gen_chrome.pid")


def _read_pid(profile):
    try:
        with open(_pid_path(profile), encoding="utf-8") as fh:
            return int(fh.read().strip())
    except Exception:
        return None


def _windows(pid, visible=None):
    """Chrome-ის (ამ პროცესის) მთავარი ფანჯრები. visible: True/False/None (ყველა)."""
    if sys.platform != "win32" or not pid:
        return []
    import ctypes
    from ctypes import wintypes
    u = ctypes.windll.user32
    out = []
    buf = ctypes.create_unicode_buffer(64)

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(h, _l):
        p = wintypes.DWORD()
        u.GetWindowThreadProcessId(h, ctypes.byref(p))
        if p.value == pid:
            u.GetClassNameW(h, buf, 64)
            if buf.value.startswith("Chrome_WidgetWin") and not u.GetWindow(h, 4):     # GW_OWNER
                vis = bool(u.IsWindowVisible(h))
                if visible is None or vis == visible:
                    out.append(h)
        return True
    u.EnumWindows(cb, 0)
    return out


def _fg_lock(on):
    """LockSetForegroundWindow: სხვა პროცესს (Chrome) არ შეუძლია ფოკუსის აღება, სანამ ჩაკეტილია."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.user32.LockSetForegroundWindow(1 if on else 2)
    except Exception:
        pass


def _hide_windows(pid):
    import ctypes
    for h in _windows(pid, visible=True):
        ctypes.windll.user32.ShowWindow(h, 0)          # SW_HIDE


def _show_windows(pid):
    if sys.platform != "win32" or not pid:
        return
    import ctypes
    u = ctypes.windll.user32
    for h in _windows(pid, visible=False):
        if u.GetWindowTextLengthW(h) > 0:               # ბრაუზერის ფანჯარა (სათაურით), არა დამხმარე
            u.ShowWindow(h, 5)                          # SW_SHOW


def is_hidden(profile):
    """Chrome გაშვებულია, მაგრამ მისი არცერთი ფანჯარა არ ჩანს."""
    pid = _read_pid(profile)
    return bool(pid and _port_from(profile) and not _windows(pid, visible=True))


_SHOWN = threading.Event()         # reveal-ის შემდეგ „დამმალავი“ ნაკადი ჩერდება


def _hider(pid, seconds=25):
    """გაშვებიდან პირველ წამებში Chrome ფანჯრებს ქმნის (მთავარი, შეტყობინებები) — მაშინვე ვმალავთ,
    რომ taskbar-ზე ხატულა არც კი გაკრთეს."""
    t0 = time.time()
    while time.time() - t0 < seconds and not _SHOWN.is_set():
        try:
            _hide_windows(pid)
        except Exception:
            pass
        time.sleep(0.02)
# ეტაპები პროგრამის მიმდინარეობის ფანჯრისთვის (fill(step=…))
STEPS = ("Chrome-ის გახსნა", "docflow-ში შესვლა", "განცხადების ძებნა", "განცხადების გახსნა",
         "რეზოლუცია და კომენტარი", "ბრძანების მიმაგრება")


class DocflowError(Exception):
    """მომხმარებლისთვის გასაგები (ქართული) შეცდომა."""


# ---------------------------------------------------------------- მინიმალური websocket კლიენტი
class _WS:
    def __init__(self, url, timeout=30):
        assert url.startswith("ws://")
        hostport, _, path = url[5:].partition("/")
        host, _, port = hostport.partition(":")
        self.sock = socket.create_connection((host, int(port or 80)), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        req = (f"GET /{path} HTTP/1.1\r\nHost: {hostport}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
               f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n")
        self.sock.sendall(req.encode())
        head = b""
        while b"\r\n\r\n" not in head:
            ch = self.sock.recv(4096)
            if not ch:
                raise DocflowError("Chrome-მა კავშირი დახურა")
            head += ch
        head, _, self.buf = head.partition(b"\r\n\r\n")
        if b" 101 " not in head.split(b"\r\n", 1)[0]:
            raise DocflowError("Chrome-თან კავშირი ვერ დამყარდა: " + head.split(b"\r\n", 1)[0].decode("latin-1"))

    def _read(self, n):
        while len(self.buf) < n:
            ch = self.sock.recv(65536)
            if not ch:
                raise DocflowError("Chrome-თან კავშირი გაწყდა (ფანჯარა დაიხურა?)")
            self.buf += ch
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def _frame(self, op, data):
        mask = os.urandom(4)
        n = len(data)
        hdr = bytes([0x80 | op])
        if n < 126:
            hdr += bytes([0x80 | n])
        elif n < 65536:
            hdr += bytes([0xFE]) + struct.pack(">H", n)
        else:
            hdr += bytes([0xFF]) + struct.pack(">Q", n)
        body = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
        self.sock.sendall(hdr + mask + body)

    def send(self, text):
        self._frame(0x1, text.encode("utf-8"))

    def recv(self):
        msg = b""
        while True:
            b1, b2 = self._read(2)
            fin, op, n = b1 & 0x80, b1 & 0x0F, b2 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._read(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._read(8))[0]
            mask = self._read(4) if b2 & 0x80 else None
            data = self._read(n)
            if mask:
                data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
            if op == 0x9:                       # ping → pong
                self._frame(0xA, data); continue
            if op == 0x8:
                raise DocflowError("Chrome-მა კავშირი დახურა")
            if op in (0x0, 0x1, 0x2):
                msg += data
                if fin:
                    return msg.decode("utf-8", "replace")

    def settimeout(self, t):
        self.sock.settimeout(t)

    def close(self):
        try:
            self.sock.close()
        except Exception:
            pass


# ---------------------------------------------------------------- Chrome-ის პოვნა და გაშვება
def find_browser():
    """chrome.exe (ან, თუ არ არის, Edge) — Windows-ის სტანდარტული ადგილები და რეესტრი."""
    if sys.platform != "win32":
        for n in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge"):
            p = shutil.which(n)
            if p:
                return p
        return None
    cands = []
    for env in ("ProgramFiles", "ProgramFiles(x86)", "LocalAppData", "ProgramW6432"):
        base = os.environ.get(env)
        if base:
            cands.append(os.path.join(base, "Google", "Chrome", "Application", "chrome.exe"))
    try:
        import winreg
        for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            for exe in ("chrome.exe", "msedge.exe"):
                try:
                    with winreg.OpenKey(root, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths" + "\\" + exe) as k:
                        cands.append(winreg.QueryValue(k, None))
                except OSError:
                    pass
    except Exception:
        pass
    for env in ("ProgramFiles(x86)", "ProgramFiles"):
        base = os.environ.get(env)
        if base:
            cands.append(os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe"))
    # Chrome პირველ რიგში (Edge რეესტრიდან შეიძლება chrome-ზე ადრე მოხვდეს)
    cands.sort(key=lambda p: 0 if p and p.lower().endswith("chrome.exe") else 1)
    return next((p for p in cands if p and os.path.isfile(p)), None)


def _http_json(port, path, method="GET"):
    # proxy-ს გვერდის ავლით: 127.0.0.1-ზე მიმართვა კორპორატიულ proxy-ზე არ უნდა გავიდეს
    op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method)
    with op.open(req, timeout=5) as r:
        return json.loads(r.read().decode("utf-8"))


def _port_from(profile):
    try:
        with open(os.path.join(profile, "DevToolsActivePort"), encoding="utf-8") as fh:
            port = int(fh.readline().strip())
        _http_json(port, "/json/version")
        return port
    except Exception:
        return None


def launch(profile, log=print):
    """პროგრამის Chrome-ის ფანჯარა (ცალკე პროფილი). უკვე ღიაა → იმავეს ვიყენებთ."""
    port = _port_from(profile)
    if port:
        return port
    exe = find_browser()
    if not exe:
        raise DocflowError("Google Chrome ვერ ვიპოვე ამ კომპიუტერზე. დააყენეთ Chrome და სცადეთ თავიდან.")
    os.makedirs(profile, exist_ok=True)
    try:
        os.remove(os.path.join(profile, "DevToolsActivePort"))
    except OSError:
        pass
    log("ვხსნი Chrome-ის ფანჯარას…")
    # ფანჯარა ეკრანს მიღმა იხსნება: მუშაობისას მომხმარებელს არ ეფარება (ბოლოს `reveal` აჩენს).
    # ფონური ფანჯრის „დაძინება“ (ტაიმერების შენელება) გამორთულია, თორემ docflow ნელა იმუშავებდა.
    args = [exe, f"--user-data-dir={profile}", "--remote-debugging-port=0", "--no-first-run",
            "--no-default-browser-check", f"--window-position={OFF},{OFF}", "--window-size=1366,860",
            "--disable-background-timer-throttling", "--disable-backgrounding-occluded-windows",
            "--disable-renderer-backgrounding",
            "--disable-features=Translate"]                           # ქართულ გვერდზე „თარგმნის“ შეთავაზება ხელს უშლის
    args += os.environ.get("GEN_CHROME_ARGS", "").split()     # მხოლოდ ტესტებისთვის (მაგ. --headless=new)
    args.append(LOGIN_URL)
    flags, si = 0, None
    if sys.platform == "win32":
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        si = subprocess.STARTUPINFO()                   # „დამალული“ დაწყება (თუ Chrome პატივს სცემს)
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = 0
    _SHOWN.clear()
    _fg_lock(True)          # Chrome-მა გაშვებისას ფოკუსი არ „მოიპაროს“ (უხილავ ფანჯარაში აკრეფა წავიდოდა)
    proc = subprocess.Popen(args, creationflags=flags, close_fds=True, startupinfo=si,
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        with open(_pid_path(profile), "w", encoding="utf-8") as fh:
            fh.write(str(proc.pid))
    except OSError:
        pass
    if sys.platform == "win32":
        threading.Thread(target=_hider, args=(proc.pid,), daemon=True).start()
    t0 = time.time()
    try:
        while time.time() - t0 < 30:
            port = _port_from(profile)
            if port:
                time.sleep(0.3)                     # ადრე 0.8 — DevTools პორტი უკვე პასუხობს
                return port
            time.sleep(0.3)
    finally:
        _fg_lock(False)
    raise DocflowError("Chrome გაიხსნა, მაგრამ პროგრამა ვერ დაუკავშირდა. დახურეთ პროგრამის Chrome-ის ფანჯარა და სცადეთ თავიდან.")


# ---------------------------------------------------------------- CDP სესია ერთ ჩანართზე
class Page:
    def __init__(self, port):
        self.port = port
        tabs = [t for t in _http_json(port, "/json/list") if t.get("type") == "page"]
        tab = next((t for t in tabs if HOST in t.get("url", "")), None)
        self.fresh = tab is None
        if tab is None:
            tab = tabs[0] if tabs else _http_json(port, "/json/new?about:blank", method="PUT")
        self.ws = _WS(tab["webSocketDebuggerUrl"])
        self.tab_id = tab["id"]
        self.pid = None
        self.n = 0
        self.dialogs = []                       # docflow-ის შეტყობინებები („… says“) — ანგარიშისთვის
        self._urls = {}
        self.events = []                        # დიაგნოსტიკა: JS შეცდომები, ჩავარდნილი მოთხოვნები (მისამართი/სტატუსი)
        self.call("Page.enable")
        for d in ("Runtime.enable", "Network.enable"):
            try:
                self.call(d)
            except DocflowError:
                pass

    def _on_event(self, msg):
        """გვერდის alert/confirm ფანჯარა ბლოკავს ყველაფერს. alert — ვხურავთ (OK), confirm/prompt —
        ყოველთვის უარი (Cancel): პროგრამა საიტის არცერთ კითხვაზე „დიახს“ არ პასუხობს."""
        m, p = msg.get("method"), msg.get("params", {})
        t = time.strftime("%H:%M:%S")
        if m == "Runtime.exceptionThrown":
            d = p.get("exceptionDetails", {})
            self.events.append(f"{t} JS: {((d.get('exception') or {}).get('description') or d.get('text') or '')[:300]}")
        elif m == "Runtime.consoleAPICalled" and p.get("type") in ("error", "warning", "assert"):
            self.events.append(f"{t} console.{p.get('type')}: " + " ".join(str(a.get('value', a.get('description', '')))[:150] for a in p.get("args", []))[:300])
        elif m == "Network.loadingFailed":
            self.events.append(f"{t} NET fail: {p.get('errorText')} {self._urls.get(p.get('requestId'), '')}")
        elif m == "Network.requestWillBeSent":
            self._urls[p.get("requestId")] = (p.get("request", {}).get("url", "").split("?")[0])[-120:]
            if len(self._urls) > 500:
                self._urls.clear()
        elif m == "Network.responseReceived":
            st = p.get("response", {}).get("status", 0)
            if st >= 400:
                self.events.append(f"{t} HTTP {st}: {p.get('response', {}).get('url', '').split('?')[0][-120:]}")
        elif m == "Page.javascriptDialogOpening":
            self.dialogs.append(str(p.get("message", "")).strip())
            self.n += 1
            self.ws.send(json.dumps({"id": self.n, "method": "Page.handleJavaScriptDialog",
                                     "params": {"accept": p.get("type") == "alert"}}))

    def call(self, method, params=None, timeout=30):
        self.n += 1
        mid = self.n
        self.ws.settimeout(timeout)
        self.ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
        t0 = time.time()
        while True:
            # ვადა ყოველ ჯერზე მოწმდება. ადრე შემოწმება მხოლოდ „არა-მოვლენის“ შეტყობინებაზე ხდებოდა:
            # როცა Chrome გვერდის ფონურ მოვლენებს (ქსელი, კონსოლი) გამუდმებით აგზავნიდა, პასუხის
            # მოლოდინი არასოდეს მთავრდებოდა — პროცესი „იჭედებოდა“ და მხოლოდ პროგრამის გადატვირთვა შველოდა
            if time.time() - t0 > timeout:
                raise DocflowError(f"Chrome არ პასუხობს ({method})")
            try:
                msg = json.loads(self.ws.recv())
            except socket.timeout:
                raise DocflowError(f"Chrome არ პასუხობს ({method})")
            if "method" in msg:
                self._on_event(msg)
                continue
            if msg.get("id") == mid:
                if "error" in msg:
                    raise DocflowError(f"Chrome-ის შეცდომა ({method}): {msg['error'].get('message')}")
                return msg.get("result", {})

    def js(self, expr, by_value=True):
        r = self.call("Runtime.evaluate", {"expression": expr, "returnByValue": by_value, "awaitPromise": True})
        if "exceptionDetails" in r:
            d = r["exceptionDetails"]
            raise DocflowError("გვერდზე სკრიპტის შეცდომა: " + str((d.get("exception") or {}).get("description") or d.get("text"))[:300])
        res = r.get("result", {})
        return res.get("value") if by_value else res.get("objectId")

    def wait(self, expr, timeout, what, step=0.15, stop=None, dialog_fails=False):
        """dialog_fails — docflow-ის შეტყობინება (alert) ლოდინის დროს = შეცდომა, მაშინვე (ადრე ასეთ
        დროს ბოლომდე — 60 წამი — ველოდებოდით, თუმცა შედეგი აღარ მოვიდოდა)."""
        t0 = time.time()
        nd = len(self.dialogs)
        while time.time() - t0 < timeout:
            if stop and stop():
                raise DocflowError("შეჩერებულია.")
            if dialog_fails and len(self.dialogs) > nd:
                time.sleep(0.3)
                try:
                    if self.js(expr):
                        return True
                except DocflowError:
                    pass
                raise DocflowError(f"docflow-მა შეცდომა გამოიტანა ({what}).")
            try:
                v = self.js(expr)
            except DocflowError:
                v = None                       # გვერდი გადაიტვირთა — ვცდით ისევ
            if v:
                return v
            time.sleep(step)
        raise DocflowError(f"ვერ დაველოდე: {what}")

    def idle(self, timeout=30, stop=None):
        """docflow-ის „გთხოვთ დაელოდოთ“ (ExtJS-ის ნიღაბი) გაქრა? True/False."""
        try:
            self.wait("""(function(){var m=[].slice.call(document.querySelectorAll('.x-mask,.x-mask-msg'))
                .filter(function(e){return e.offsetWidth && getComputedStyle(e).display!=='none' && getComputedStyle(e).visibility!=='hidden';});
                return m.length===0;})()""", timeout, "ჩატვირთვა", step=0.2, stop=stop)
            return True
        except DocflowError as e:
            if "შეჩერებულია" in str(e):
                raise
            return False

    def url(self):
        try:
            return self.js("location.href") or ""
        except DocflowError:
            return ""

    def _window(self):
        return self.call("Browser.getWindowForTarget", {"targetId": self.tab_id}).get("windowId")

    def hide(self):
        """Chrome-ის ფანჯარა ეკრანს მიღმა და დამალული (taskbar-ზეც არ ჩანს) — მუშაობა ფონურად."""
        try:
            w = self._window()
            self.call("Browser.setWindowBounds", {"windowId": w, "bounds": {"windowState": "normal"}})
            self.call("Browser.setWindowBounds", {"windowId": w, "bounds": {"left": OFF, "top": OFF, "width": 1366, "height": 860}})
        except Exception:
            pass
        try:
            _hide_windows(self.pid)
        except Exception:
            pass

    def reveal(self):
        """ფანჯარა ეკრანზე (გაშლილი) და წინ."""
        _SHOWN.set()
        try:
            _show_windows(self.pid)
        except Exception:
            pass
        try:
            w = self._window()
            self.call("Browser.setWindowBounds", {"windowId": w, "bounds": {"windowState": "normal"}})
            self.call("Browser.setWindowBounds", {"windowId": w, "bounds": {"left": 30, "top": 20, "width": 1300, "height": 800}})
            self.call("Browser.setWindowBounds", {"windowId": w, "bounds": {"windowState": "maximized"}})
        except Exception:
            pass
        self.front()

    def front(self):
        try:
            self.call("Page.bringToFront")
            _http_json(self.port, f"/json/activate/{self.tab_id}")
        except Exception:
            pass

    def _click(self, x, y):
        """ნამდვილი (trusted) დაწკაპუნება — Chrome-ისთვის ეს მომხმარებლის მოქმედებაა, ამიტომ
        Chrome-ში შენახული პაროლიც გამოიყენება. დაწკაპუნებამდე: რა დევს ამ წერტილში?"""
        # მხოლოდ მოკლე წარწერები (ღილაკის ტექსტი): დიდ კონტეინერებში მთელი ფორმის ტექსტია,
        # მათ შორის აკრძალული ღილაკისაც — ისინი შემოწმებაში არ უნდა მოხვდეს
        label = self.js(f"""(function(){{var e=document.elementFromPoint({x},{y});var s='';
            for(var i=0;e&&i<8;i++,e=e.parentElement){{var t=(e.innerText||e.value||'').replace(/\\s+/g,'');
               if(t.length<40) s+='|'+t;}}
            return s;}})()""") or ""
        if any(w in label for w in FORBIDDEN):
            raise DocflowError("უსაფრთხოება: დაწკაპუნება შეჩერდა — იმ ადგილას გაგზავნის/გაუქმების ღილაკია.")
        for t in ("mouseMoved", "mousePressed", "mouseReleased"):
            self.call("Input.dispatchMouseEvent", {"type": t, "x": x, "y": y, "button": "left", "clickCount": 1})

    def click_js(self, expr):
        """expr → DOM ელემენტი; მის ცენტრზე ნამდვილი დაწკაპუნება."""
        pos = self.js(f"""(function(){{var e=({expr}); if(!e) return null; e.scrollIntoView&&e.scrollIntoView({{block:'center'}});
            var r=e.getBoundingClientRect(); if(!r.width) return null; return [r.left+r.width/2, r.top+r.height/2];}})()""")
        if not pos:
            return False
        self._click(pos[0], pos[1])
        return True

    def close(self):
        self.ws.close()


# ---------------------------------------------------------------- docflow-ის ნაბიჯები (ExtJS 4)
_ACTIVE_TAB = """(function(){
  var cs = Ext.ComponentQuery.query('combobox[name=documentStateId]');
  for (var i=0;i<cs.length;i++){ var c=cs[i];
    var p=c; while(p.ownerCt && !(p.ownerCt.isXType && p.ownerCt.isXType('tabpanel'))) p=p.ownerCt;
    if (String(p.title||'').indexOf(DOCID)===0) { if(p.ownerCt && !p.isVisible(true)) p.ownerCt.setActiveTab(p); return p; } }
  return null; })()"""


_DIAG_JS = r"""(function(){
  var o={url:location.pathname, title:document.title, ext:(window.Ext&&Ext.version)||(window.Ext&&Ext.getVersion&&Ext.getVersion().version)||'?'};
  o.masks=[].slice.call(document.querySelectorAll('[class*=mask],[class*=loading],[class*=x-window]')).filter(function(e){return e.offsetWidth;})
     .slice(0,15).map(function(e){return e.tagName+'.'+String(e.className).slice(0,80)+' «'+String(e.innerText||'').replace(/\s+/g,' ').slice(0,60)+'»';});
  try{ o.tabs=Ext.ComponentQuery.query('tabpanel').map(function(t){return t.items.items.map(function(i){return (i.title||'?')+(i.isVisible()?'*':'');}).join(' | ');}); }catch(e){o.tabs=String(e);}
  try{ var g=__GRID__; o.grid=g.store.getCount(); o.row=g.store.getAt(0)&&[g.store.getAt(0).get('documentNo'),g.store.getAt(0).get('documentId')];
       o.listeners=Object.keys((g.events||{})).filter(function(k){return /click|select/.test(k);}).join(',');
       o.view=Object.keys((g.getView().events||{})).filter(function(k){return /click/.test(k);}).join(','); }catch(e){o.grid=String(e);}
  o.windows=(function(){try{return Ext.ComponentQuery.query('window').filter(function(w){return w.isVisible();}).map(function(w){return w.title;});}catch(e){return String(e);}})();
  return JSON.stringify(o); })()""".replace("__GRID__", "(Ext.ComponentQuery.query('gridpanel').filter(function(x){return x.store && x.store.$className=='App.data.doc.MotionStore';})[0]||Ext.ComponentQuery.query('gridpanel')[0])")


def write_diag(pg, path, err):
    """შეცდომისას — docflow-ის მდგომარეობა ფაილში (შემდგომი გასწორებისთვის). პაროლი/cookie არ იწერება."""
    try:
        try:
            state = pg.js(_DIAG_JS)
        except Exception as e:
            state = f"(ვერ წავიკითხე: {e})"
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(f"\n===== {time.strftime('%Y-%m-%d %H:%M:%S')}  {err}\n{state}\n")
            fh.write("dialogs: " + " / ".join(pg.dialogs) + "\n")
            fh.write("\n".join(pg.events[-60:]) + "\n")
    except Exception:
        pass


# განცხადებების მთავარი ცხრილი. ადრე ყველგან `query('gridpanel')[0]` იყო — გვერდზე სხვა ცხრილიც არის
# (შეტყობინებები), გახსნილ განცხადებაშიც შეიძლება იყოს; რიგზე დაყრდნობა სარისკოა
_GRID = ("(Ext.ComponentQuery.query('gridpanel').filter(function(x){return x.store && x.store.$className=='App.data.doc.MotionStore';})[0]"
         "||Ext.ComponentQuery.query('gridpanel')[0])")
# ცხრილის ჩანართი წინ (გახსნილი განცხადების ჩანართი მას ფარავს — ადრე ამის გამო მეორე განცხადებაზე სტრიქონი
# „ვერ დავაწკაპუნე“ და Chrome მთლიანად ითიშებოდა: +8–10 წამი)
_GRID_FRONT = ("(function(){var g=" + _GRID + ", p=g; if(!g) return false; while(p.ownerCt){ if(p.ownerCt.isXType && "
               "p.ownerCt.isXType('tabpanel') && p.ownerCt.getActiveTab()!==p) p.ownerCt.setActiveTab(p); p=p.ownerCt; } return true;})()")
_YELLOW = "document-yellow-row"     # docflow-ის საკუთარი კლასი: უფროსმა ხელი მოაწერა, პასუხი ჯერ არ გაგზავნილა


def _dlg(pg):
    return ("\n\ndocflow-ის შეტყობინება: „" + " / ".join(pg.dialogs)[:400] + "“") if pg.dialogs else ""


def _norm(s):
    return "".join(str(s or "").split()).upper()


def _page(profile, port):
    pg = Page(port)
    pg.pid = _read_pid(profile)
    return pg


def reveal(profile):
    """პროგრამის Chrome-ის ფანჯრის გამოჩენა (დავალების დასრულების შემდეგ)."""
    port = _port_from(profile)
    if not port:
        raise DocflowError("Chrome-ის ფანჯარა დახურულია.")
    pg = _page(profile, port)
    try:
        pg.reveal()
    finally:
        pg.close()


def restart_chrome(profile):
    """პროგრამის Chrome-ის დახურვა (ახალი გაშვებისთვის). იგივე ეფექტი აქვს, რაც პროგრამის დახურვა-
    გახსნას: ჩარჩენილი/გაჭედილი Chrome-ის სესია ქრება და შემდეგი მომზადება სუფთად იწყება.
    docflow-ში შესვლა (cookie) პროფილში რჩება — ხელახლა შესვლა არ სჭირდება."""
    port = _port_from(profile)
    if port:
        try:
            pg = Page(port)
            try:
                pg.call("Browser.close", timeout=3)
            finally:
                pg.close()
        except Exception:
            pass
    pid = _read_pid(profile)
    if sys.platform == "win32" and pid:
        try:
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, timeout=10,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except Exception:
            pass
    t0 = time.time()
    while _port_from(profile) and time.time() - t0 < 8:
        time.sleep(0.2)
    for f in ("DevToolsActivePort", "gen_chrome.pid"):
        try:
            os.remove(os.path.join(profile, f))
        except OSError:
            pass


# შეცდომები, რომლებზეც ხელახალი ცდა აზრს არ აქვს (მომხმარებლის გადაწყვეტილება ან მონაცემის პრობლემა)
_NO_RETRY = ("შეჩერებულია", "ვერ მოიძებნა", "ფაილი ვერ ვიპოვე", "Chrome ვერ ვიპოვე", "უსაფრთხოება",
             "შესვლა (5 წუთი)", "აგებულება შეიცვალა", "პასუხგაცემული", "ყვითელი")


def fill(profile, number, text, pdf_path, log=print, stop=None, attach=True, step=None, refocus=None, fresh=False,
         round2=False):
    """მთავარი ფუნქცია (ფონურ ნაკადში). წარმატებისას აბრუნებს მოკლე ანგარიშს.
    number — განცხადების ნომერი (QN… ან …-61), text — კომენტარი, pdf_path — ხელმოწერილი ბრძანება.
    fresh — Chrome ჯერ ითიშება და თავიდან ირთვება („თავიდან“ ღილაკი).
    round2 — მეორე წრე: უფროსმა ხელი მოაწერა → იხსნება ამ ნომრის ყვითელი სტრიქონი (იხ. check_signed)
    და იგივე ივსება (თანხმობა, ტექსტი, ბრძანება). „დაფიქსირება“ — ისევ მხოლოდ მომხმარებელი.
    შეფერხებისას (Chrome არ პასუხობს, გვერდი ჩაიჭედა…) Chrome ავტომატურად ირთვება თავიდან და ერთხელ
    კიდევ ვცდით — ადრე ამისთვის მომხმარებელს მთელი პროგრამის დახურვა-გახსნა უწევდა."""
    if not os.path.isfile(pdf_path):
        raise DocflowError("ბრძანების ფაილი ვერ ვიპოვე: " + pdf_path)
    step = step or (lambda i: None)
    step(0)
    _ABORT_WARM.set()                              # ფონური მომზადება წყდება
    if not _LOCK.acquire(timeout=0.3):
        log("ვაჩერებ ფონურ მომზადებას…")
        if not _LOCK.acquire(timeout=20):
            log("ფონური მომზადება არ ჩერდება — Chrome-ს თავიდან ვრთავ…")
            restart_chrome(profile)
            fresh = False
            if not _LOCK.acquire(timeout=30):
                _ABORT_WARM.clear()
                raise DocflowError("Chrome დაკავებულია და არ თავისუფლდება. დააჭირეთ „თავიდან“.")
    _ABORT_WARM.clear()
    try:
        if fresh:
            log("Chrome-ს თავიდან ვრთავ…")
            restart_chrome(profile)
        try:
            return _fill_locked(profile, number, text, pdf_path, log, stop, attach, step, refocus, round2)
        except DocflowError as e:
            if any(w in str(e) for w in _NO_RETRY) or (stop and stop()):
                raise
            log(f"შეფერხება ({str(e)[:80]}) — Chrome-ს თავიდან ვრთავ და ვცდი ხელახლა…")
            restart_chrome(profile)
            step(0)
            return _fill_locked(profile, number, text, pdf_path, log, stop, attach, step, refocus, round2)
    finally:
        _LOCK.release()


def _fill_locked(profile, number, text, pdf_path, log, stop, attach, step, refocus, round2=False):
    t0 = time.time()
    marks = []                                     # (ეტაპი, დრო) — ანგარიშში წამებით (სად იხარჯება დრო)

    def step_t(i):
        marks.append((i, time.time()))
        step(i)
    port = launch(profile, log)
    pg = _page(profile, port)
    pg.log, pg.step = log, step_t
    pg.t0, pg.marks = t0, marks
    pg.refocus = refocus or (lambda: None)
    pg.hide()
    pg.refocus()               # Chrome-ის გაშვება ფოკუსს „იტაცებს“ — კლავიატურა პროგრამას უბრუნდება
    try:
        rep = _fill(pg, number, text, pdf_path, log, stop, attach, round2)
        tm = _timings(t0, marks)
        try:
            with open(os.path.join(os.path.dirname(profile), "docflow_times.txt"), "a", encoding="utf-8") as fh:
                fh.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {number}{' (II)' if round2 else ''}  {tm}\n")
        except OSError:
            pass
        return rep + "\n⏱ " + tm
    except DocflowError as e:
        write_diag(pg, os.path.join(os.path.dirname(profile), "docflow_diag.txt"), e)
        raise
    finally:
        pg.close()


def _timings(t0, marks):
    names = ("Chrome", "შესვლა", "ძებნა", "გახსნა", "შევსება", "მიმაგრება")
    pts = [(0, t0)] + [m for m in marks if m[0] > 0] + [(len(names), time.time())]
    parts = []
    for (i, a), (_j, b) in zip(pts, pts[1:]):
        if i < len(names) and b - a >= 0.05:
            parts.append(f"{names[i]} {b - a:.1f}")
    return f"სულ {time.time() - t0:.1f} წმ ({' · '.join(parts)})"


_LOGIN_BTN = """(function(){var b=[].slice.call(document.querySelectorAll('button,input[type=submit],input[type=button],a,span,div'))
    .filter(function(e){return /შესვლა/.test(e.innerText||e.value||'') && e.children.length<3 && e.offsetWidth;});
    return b.length? b[b.length-1] : document.querySelector('button[type=submit],input[type=submit]');})()"""
_READY = "!!(window.Ext && Ext.ComponentQuery && Ext.ComponentQuery.query('gridpanel').length)"


def _auto_login(pg):
    """„შესვლა“ Chrome-ში შენახული პაროლით. True — შევიდა.
    ადრე ყოველთვის 1.2 წმ ვიცდიდით; ახლა ველოდებით, სანამ Chrome პაროლს ჩასვამს (:-webkit-autofill — JS
    მნიშვნელობას ვერ ხედავს, მაგრამ ჩასმის ფაქტს ხედავს), მაქსიმუმ 2 წმ."""
    t0 = time.time()
    while time.time() - t0 < 2:
        try:
            if pg.js("!!document.querySelector('input[type=password]:-webkit-autofill')"):
                break
        except DocflowError:
            pass
        time.sleep(0.1)
    time.sleep(0.15)
    pg.click_js(_LOGIN_BTN)
    t0 = time.time()
    while "login" in pg.url() and time.time() - t0 < 8:
        time.sleep(0.2)
    return "login" not in pg.url()


def prewarm(profile, refocus=None, number=None):
    """წინასწარი მომზადება (ბრძანების ჩაგდებისთანავე): Chrome-ი უხილავად იხსნება და docflow-ში შედის,
    რომ „docflow-ში მომზადებისას“ მხოლოდ ძებნა-შევსება დარჩეს. სრულიად ჩუმად: არაფერს აჩენს და
    არაფერს ეკითხება — თუ შესვლა ვერ მოხერხდა (პაროლი არ არის შენახული), უბრალოდ ჩერდება.
    number — თუ ცნობილია, განცხადებასაც წინასწარ ვეძებთ (მხოლოდ ძებნა — არაფერს ვხსნით და ვცვლით):
    „docflow-ში მომზადებისას“ ძებნის ეტაპი (ყველაზე ნელი — docflow-ის სერვერი) უკვე შესრულებულია.
    True — docflow-ის მთავარი გვერდი მზადაა."""
    pid = _read_pid(profile)
    if _port_from(profile) and _windows(pid, visible=True):
        return True                 # Chrome ეკრანზეა (მომხმარებელი docflow-ს ათვალიერებს) — არ ვეხებით
    if not _LOCK.acquire(blocking=False):
        return False
    try:
        _ABORT_WARM.clear()
        stop = _ABORT_WARM.is_set
        port = launch(profile, lambda m: None)
        pg = _page(profile, port)
        try:
            pg.hide()
            if refocus:
                refocus()
            if HOST not in pg.url():
                pg.call("Page.navigate", {"url": LOGIN_URL})
                time.sleep(0.6)
            pg.wait("document.readyState==='complete'", 30, "docflow", stop=stop)
            if "login" in pg.url() and not _auto_login(pg):
                return False
            pg.wait(_READY, 60, "docflow", stop=stop)
            pg.idle(30, stop)
            if number and not _grid_hits(pg, number)["hits"]:
                pg.log, pg.step = (lambda m: None), (lambda i: None)
                try:
                    _search(pg, number, stop)
                except DocflowError:
                    pass                               # ვერ მოიძებნა/შეწყდა — შევსებისას თავიდან ვეძებთ
            _loader_idle(pg, stop)                     # ფონურად: შევსებისას განცხადება მაშინვე გაიხსნება
            pg.hide()
            return True
        finally:
            pg.close()
    except Exception:
        return False
    finally:
        _LOCK.release()


def shutdown_hidden(profile):
    """პროგრამის დახურვისას: თუ Chrome დამალულია (მომხმარებელს არ უნახავს) — ვხურავთ, რომ ფონში
    უხილავი პროცესი არ დარჩეს. ეკრანზე ღია Chrome-ს არ ვეხებით."""
    try:
        if sys.platform == "win32" and is_hidden(profile):
            pg = _page(profile, _port_from(profile))
            try:
                pg.call("Browser.close", timeout=3)
            finally:
                pg.close()
    except Exception:
        pass


def _fill(pg, number, text, pdf_path, log, stop, attach, round2=False):
    if True:
        # ---- 1. შესვლა
        u = pg.url()
        if HOST not in u:
            log("ვხსნი docflow-ს…")
            pg.call("Page.navigate", {"url": LOGIN_URL})
            time.sleep(0.6)
        pg.wait("document.readyState==='complete'", 30, "docflow-ის გვერდის ჩატვირთვა", stop=stop)
        pg.step(1)
        if "login" not in pg.url():
            log("docflow-ში უკვე შესულია.")
        else:
            log("შევდივარ docflow-ში…")
            if not _auto_login(pg) and "login" in pg.url():
                pg.reveal()                            # პაროლი ჯერ არ არის შენახული — მომხმარებელი თავად შედის
                log("LOGIN:შედით docflow-ში გამოჩენილ Chrome-ის ფანჯარაში და პაროლის დამახსოვრება დაადასტურეთ.")
                pg.wait("location.href.indexOf('login')<0", 300, "docflow-ში შესვლა (5 წუთი)", step=1, stop=stop)
                time.sleep(1.5)
                pg.hide()
                pg.refocus()
                log("შესვლა შედგა — ვაგრძელებ ფონურად…")
        ready = _READY
        pg.wait(ready, 60, "docflow-ის მთავარი გვერდი", stop=stop)
        if not pg.idle(25, stop):                      # ჩარჩენილი „გთხოვთ დაელოდოთ“ → გვერდს ერთხელ ვანახლებთ
            log("docflow-ის გვერდი ჩაიჭედა — ვანახლებ…")
            pg.call("Page.reload", {"ignoreCache": False})
            time.sleep(2)
            pg.wait(ready, 60, "docflow-ის მთავარი გვერდი", stop=stop)
            if not pg.idle(40, stop):
                raise DocflowError("docflow-ის გვერდი იტვირთება და არ მთავრდება („გთხოვთ დაელოდოთ“)." + _dlg(pg))

        # ---- 2. ძებნა: ნომერი + სტატუსი „ყველა“ (თუ ეს განცხადება უკვე ღიაა — პირდაპირ მასზე)
        doc_id, more = None, 0
        if not round2:
            opened = pg.js("""(function(){var cs=Ext.ComponentQuery.query('combobox[name=documentStateId]');
              for(var i=0;i<cs.length;i++){var p=cs[i]; while(p.ownerCt && !(p.ownerCt.isXType && p.ownerCt.isXType('tabpanel'))) p=p.ownerCt;
                var t=p.getEl&&p.getEl()&&p.getEl().dom; if(t && t.innerText && t.innerText.replace(/\\s+/g,'').toUpperCase().indexOf(__QN__)>=0)
                  return String(p.title||'').split(' ')[0];} return null;})()""".replace("__QN__", json.dumps(_norm(number))))
            if opened:
                doc_id = opened
        if doc_id is None:
            pre = None if round2 else _pick(_grid_hits(pg, number), round2)   # წინასწარ (ფონურად) უკვე მოძებნილია?
            if pre:
                pg.step(2)
                log(f"განცხადება {number} უკვე მოძებნილია (წინასწარ).")
                pg.js(f"window.__gen_idx={int(pre[0][2])}")
                doc_id, more = pre[0][1], len(pre) - 1
            else:
                doc_id, more = _search(pg, number, stop, round2)
        act = _ACTIVE_TAB.replace("DOCID", json.dumps(str(doc_id)))
        if round2:
            # პირველი წრის ჩანართი (იგივე დოკუმენტი) შეიძლება ჯერ კიდევ ღია იყოს — ის დაფიქსირებულია, მისი
            # შევსება არ შეიძლება. ვხურავთ, რომ ახლა გახსნილი (ყვითელი) ჩანართი აირიოს
            pg.js("""(function(){var id=__ID__; Ext.ComponentQuery.query('tabpanel').forEach(function(tp){
                tp.items.items.slice().forEach(function(i){ if(String(i.title||'').indexOf(id)===0){ try{ tp.remove(i); }catch(e){} } }); });
                return 1;})()""".replace("__ID__", json.dumps(str(doc_id))))
        if round2 or not pg.js(f"!!{act}"):
            pg.step(3)
            log("ვხსნი განცხადებას…")
            pg.idle(30, stop)
            # ახლახან ჩატვირთულ გვერდს docflow ჯერ კიდევ ტვირთავს თავის ნაწილებს (Ext.Loader). თუ განცხადებას
            # მანამდე გავხსნით, docflow-ში ხდება შეცდომა „c is not a constructor“, გვერდზე „იტვირთება“ ნიღაბი
            # რჩება და გახსნა აღარ ხდება. ადრე ამის თავიდან ასაცილებლად ფიქსირებული (≤2.5 წმ) პაუზა იყო —
            # ხან ზედმეტი, ხან არასაკმარისი (გაზომვით: ჩატვირთვა გვერდის გახსნიდან ~6.5 წმ-ში მთავრდება) —
            # შეცდომისას კი Chrome მთლიანად ითიშებოდა (+10–60 წმ). ახლა ველოდებით ზუსტად ჩატვირთვის დასრულებას
            tab_only = ("(function(){var id=" + json.dumps(str(doc_id)) + ";return Ext.ComponentQuery.query('tabpanel').some("
                        "function(tp){return tp.items.items.some(function(i){return String(i.title||'').indexOf(id)===0;});});})()")
            r = None
            for attempt in range(3):
                _loader_idle(pg, stop)
                pg.js(_GRID_FRONT)
                if not pg.click_js(f"{_GRID}.getView().getNode(window.__gen_idx)"):
                    if attempt == 0:                    # წინასწარი შედეგი მოძველდა — ვეძებთ თავიდან
                        doc_id, more = _search(pg, number, stop, round2)
                        act = _ACTIVE_TAB.replace("DOCID", json.dumps(str(doc_id)))
                        continue
                    raise DocflowError("ცხრილში სტრიქონი ვერ დავაწკაპუნე.")
                # ჩანართი გაიხსნა, მაგრამ რეზოლუციის ველი არ აქვს (უკვე პასუხგაცემული განცხადება)
                try:
                    r = pg.wait(f"(!!{act}) ? 'ok' : ({tab_only} ? 'nores' : false)", 60, "განცხადების ფანჯრის გახსნა",
                                stop=stop, dialog_fails=True)
                    break
                except DocflowError as e:
                    if "შეჩერებულია" in str(e) or attempt == 2 or "შეცდომა გამოიტანა" not in str(e):
                        raise DocflowError(str(e) + _dlg(pg))
                    # docflow-ის შეცდომის შემდეგ გვერდი „იტვირთება“ ნიღაბით რჩება — ვანახლებთ (Chrome-ის
                    # გადატვირთვა და ხელახლა შესვლა საჭირო არ არის) და ვეძებთ თავიდან
                    log("docflow-მა შეცდომა გამოიტანა — გვერდს ვანახლებ და ვცდი ხელახლა…")
                    pg.call("Page.reload", {"ignoreCache": False})
                    time.sleep(1)
                    pg.wait(_READY, 60, "docflow-ის მთავარი გვერდი", stop=stop)
                    pg.idle(30, stop)
                    _loader_idle(pg, stop)
                    doc_id, more = _search(pg, number, stop, round2)
                    act = _ACTIVE_TAB.replace("DOCID", json.dumps(str(doc_id)))
                    tab_only = ("(function(){var id=" + json.dumps(str(doc_id)) + ";return Ext.ComponentQuery.query('tabpanel').some("
                                "function(tp){return tp.items.items.some(function(i){return String(i.title||'').indexOf(id)===0;});});})()")
            if r == "nores":
                time.sleep(1.5)                          # ფორმა შეიძლება ჯერ კიდევ იხატება
                if not pg.js(f"!!{act}"):
                    raise DocflowError(f"განცხადება {number} გაიხსნა, მაგრამ რეზოლუციის ველი არ აქვს — "
                                       "სავარაუდოდ უკვე პასუხგაცემულია.")
        pg.idle(30, stop)
        return _fill_tab(pg, act, number, text, pdf_path, more, stop, attach, round2)


def _loader_idle(pg, stop=None, timeout=20):
    """docflow-მა თავისი ნაწილები ჩატვირთა (Ext.Loader)? ვადის გასვლისას — ვაგრძელებთ (არ ვჩერდებით)."""
    try:
        pg.wait("!!(window.Ext && (!Ext.Loader || !Ext.Loader.isLoading))", timeout, "docflow-ის ჩატვირთვა", step=0.1, stop=stop)
    except DocflowError as e:
        if "შეჩერებულია" in str(e):
            raise


def _search(pg, number, stop, round2=False):
        log = pg.log
        pg.step(2)
        log(f"ვეძებ განცხადებას {number}…")
        q = json.dumps(number)
        pg.js(_GRID_FRONT)
        ok = pg.js(f"""(function(){{
          var g={_GRID};
          var t=Ext.ComponentQuery.query('textfield[name=documentNo]')[0]; if(!t) return 'no-field';
          t.setValue({q});
          var c=Ext.ComponentQuery.query('[name=documentStatusId]')[0];
          if(c && c.store){{ var r=c.store.findRecord(c.displayField,'ყველა',0,false,false,true); if(r) c.setValue(r.get(c.valueField)); }}
          window.__gen_n = g.store.getCount(); window.__gen_t = Date.now(); window.__gen_loaded = 0;
          g.store.on('load', function(){{ window.__gen_loaded = Date.now(); }}, null, {{single:true}});
          return 'ok'; }})()""")
        if ok != "ok":
            raise DocflowError("docflow-ში ძებნის ველი ვერ ვიპოვე — გვერდის აგებულება შეიცვალა?")
        pg.idle(20, stop)
        if not pg.click_js("""(function(){var b=Ext.ComponentQuery.query('button[text=ძებნა]').filter(function(x){return x.isVisible(true);})[0];
                               return b? b.getEl().dom : null;})()"""):
            raise DocflowError("„ძებნა“ ღილაკი ვერ ვიპოვე.")
        pg.js("window.__gen_t=Date.now()")
        # ველოდებით ცხრილის ჩატვირთვის მოვლენას (load) — შედეგი მოსვლისთანავე ვაგრძელებთ
        pg.wait(f"(function(){{var s={_GRID}.store; return window.__gen_loaded>0 || "
                "(Date.now()-window.__gen_t>1500 && !s.loading && !(s.isLoading&&s.isLoading()));})()",
                40, "ძებნის შედეგი", step=0.1, stop=stop)
        found = _grid_hits(pg, number)
        if not found or not found["hits"]:
            raise DocflowError(f"docflow-ში {number} ვერ მოიძებნა (ნაპოვნია {found and found['n']} სხვა ჩანაწერი). "
                               "გადაამოწმეთ ნომერი.")
        hits = _pick(found, round2)
        if not hits:
            raise DocflowError(f"{number}: ხელმოწერილი (ყვითელი) სტრიქონი docflow-ში არ ჩანს — უფროსს ჯერ ხელი "
                               "არ მოუწერია, ან მეორე წრე უკვე დაფიქსირებულია.")
        pg.js(f"window.__gen_idx={int(hits[0][2])}")
        return hits[0][1], len(hits) - 1


def _grid_hits(pg, number):
    """ცხრილში ზუსტად ამ ნომრის სტრიქონები: {n: სულ, hits: [[i, documentId, index, კლასი, motionTypeId, docStatusId], …]}.
    კლასი — docflow-ის საკუთარი getRowClass (ყვითელი = _YELLOW)."""
    try:
        return pg.js(f"""(function(){{var g={_GRID}, out=[]; if(!g) return {{n:0,hits:[]}}; var v=g.getView();
          g.store.each(function(r,i){{ var n=String(r.get('documentNo')||'').replace(/\\s+/g,'').toUpperCase();
             var c=''; try{{ c=String(v.getRowClass? v.getRowClass(r,i,{{}},g.store)||'' : ''); }}catch(e){{}}
             if(n==={json.dumps(_norm(number))}) out.push([i, r.get('documentId'), g.store.indexOf(r), c, r.get('motionTypeId'), r.get('docStatusId')]); }});
          return {{n:g.store.getCount(), hits:out}}; }})()""") or {"n": 0, "hits": []}
    except DocflowError:
        return {"n": 0, "hits": []}


def _pick(found, round2):
    """რომელი სტრიქონი გავხსნათ. მეორე წრე — მხოლოდ ყვითელი. პირველი — ჯერ დაუსრულებელი, არა-ყვითელი
    (ადრე ყოველთვის პირველი სტრიქონი იხსნებოდა — წინა ციკლის ჩანაწერიც შეიძლება ყოფილიყო)."""
    hits = (found or {}).get("hits") or []
    if round2:
        return [h for h in hits if _YELLOW in str(h[3] if len(h) > 3 else "")]
    good = [h for h in hits if len(h) < 6 or (_YELLOW not in str(h[3]) and h[5] not in (1, 2))]
    return good or hits


# ---------------------------------------------------------------- მეორე წრე: ხელმოწერის შემოწმება (ფონურად)
# docflow-ის ცხრილი მონაცემებს DWR-ით იღებს (DocumentManager.getMotions). იგივე ფუნქციას პირდაპირ ვიძახებთ —
# ცხრილი, ჩანართები, ველები ეკრანზე არ იცვლება (მომხმარებელი docflow-ში რომც მუშაობდეს, ვერაფერს
# შეამჩნევს), ~0.05 წმ ერთ ნომერზე. ყვითელი სტრიქონი — docflow-ის საკუთარი getRowClass-ით (ზუსტად ისე, როგორც
# ეკრანზე იღებება): უფროსმა ხელი მოაწერა, პასუხი ჯერ არ გაგზავნილა.
_CHECK_JS = r"""new Promise(function(ok){
  var g=__GRID__; if(!g || !g.store.proxy || !g.store.proxy.dwrFn) { ok({err:'no-grid'}); return; }
  var s=g.store, p=s.proxy, v=g.getView();
  var t=Ext.ComponentQuery.query('textfield[name=documentNo]')[0], c=Ext.ComponentQuery.query('[name=documentStatusId]')[0];
  if(!t){ ok({err:'no-field'}); return; }
  var keepT=t.getValue(), keepC=c&&c.getValue(), a;
  try{ t.suspendEvents(); c&&c.suspendEvents(); t.setValue(__QN__); c&&c.setValue(0);
       a=p.getDwrArgs.call(p.getDwrArgsScope(), Ext.create('Ext.data.Operation',{action:'read',page:1,start:0,limit:50}), s);
  } finally { t.setValue(keepT); c&&c.setValue(keepC); t.resumeEvents(); c&&c.resumeEvents(); }
  var args=(a instanceof Array)? a.slice() : [a], done=false;
  args.push({timeout:20000, callback:function(r){ if(done) return; done=true;
      var src=(r&&r.source)||[], out={n:0, yellow:0};
      src.forEach(function(x,i){ var rec=Ext.create(s.model, x);
        if(String(rec.get('documentNo')||'').replace(/\s+/g,'').toUpperCase()!==__QN__) return;
        out.n++; var cls=''; try{ cls=String(v.getRowClass(rec,i,{},s)||''); }catch(e){}
        if(cls.indexOf('__Y__')>=0) out.yellow++; });
      ok(out); },
    errorHandler:function(m){ if(done) return; done=true; ok({err:String(m).slice(0,200)}); }});
  p.dwrFn.apply(Object, args);
  setTimeout(function(){ if(!done){ done=true; ok({err:'timeout'}); } }, 22000);
})"""


def _ensure_main(pg, stop=None, can_login=True):
    """docflow-ის მთავარი გვერდი მზადაა (საჭიროებისას — შესვლა შენახული პაროლით). True/False, არაფერს აჩენს."""
    if HOST not in pg.url():
        pg.call("Page.navigate", {"url": LOGIN_URL})
        time.sleep(0.6)
    pg.wait("document.readyState==='complete'", 30, "docflow", stop=stop)
    if "login" in pg.url():
        if not can_login or not _auto_login(pg):
            return False
    pg.wait(_READY, 60, "docflow", stop=stop)
    pg.idle(30, stop)
    return True


def check_signed(profile, numbers, refocus=None):
    """მეორე წრე: რომელ განცხადებაზე მოაწერა უფროსმა ხელი? → {ნომერი: True/False} (ვერ შემოწმდა → None).
    სრულიად ჩუმად: Chrome-ი თუ არ არის — უხილავად იხსნება (როგორც prewarm); თუ ეკრანზეა — ეკრანზე
    არაფერი იცვლება (DWR გამოძახება). დაკავებულია (შევსება/მომზადება მიმდინარეობს) → None, მერე ვცდით."""
    if not numbers or not _LOCK.acquire(blocking=False):
        return None
    try:
        port = _port_from(profile)
        visible = bool(port and _windows(_read_pid(profile), visible=True))
        if not port:
            port = launch(profile, lambda m: None)
        pg = _page(profile, port)
        try:
            if visible:
                # მომხმარებელი docflow-ს ათვალიერებს: გვერდს არ ვეხებით — მხოლოდ თუ უკვე მთავარ გვერდზეა
                if HOST not in pg.url() or "login" in pg.url() or not pg.js(_READY):
                    return None
            else:
                pg.hide()
                if refocus:
                    refocus()
                if not _ensure_main(pg):
                    return None
            out = {}
            for n in numbers:
                r = pg.js(_CHECK_JS.replace("__GRID__", _GRID).replace("__QN__", json.dumps(_norm(n)))
                          .replace("__Y__", _YELLOW)) or {}
                out[n] = None if r.get("err") else bool(r.get("yellow"))
            if not visible:
                pg.hide()
            return out
        finally:
            pg.close()
    except Exception:
        return None
    finally:
        _LOCK.release()


def _fill_tab(pg, act, number, text, pdf_path, more, stop, attach=True, round2=False):
        log = pg.log
        # ---- 4. რეზოლუცია „თანხმობა“ + კომენტარი
        pg.step(4)
        log("ვავსებ რეზოლუციას და კომენტარს…")
        res = pg.js(f"""(function(){{var tab={act}; if(!tab) return 'no-tab';
          var c=tab.down('combobox[name=documentStateId]');
          var r=c.store.findRecord(c.displayField,'თანხმობა',0,false,false,true);
          if(!r) return 'no-option';
          c.setValue(r.get(c.valueField)); c.fireEvent('select', c, [r]);
          var n=tab.down('textareafield[name=note]') || tab.down('textarea[name=note]'); if(!n) return 'no-note';
          n.setValue({json.dumps(text)});
          return 'ok'; }})()""")
        msgs = {"no-tab": "განცხადების ფანჯარა დაიხურა.", "no-option": "რეზოლუციაში „თანხმობა“ ვერ ვიპოვე.",
                "no-note": "კომენტარის ველი ვერ ვიპოვე."}
        if res != "ok":
            raise DocflowError(msgs.get(res, str(res)))

        # ---- 5. კომენტარის ფაილი — ხელმოწერილი ბრძანება
        pg.step(5)
        log("ვურთავ ბრძანებას…")
        oid = pg.js(f"""(function(){{var tab={act};
          var f=tab.query('filefield').filter(function(x){{return /კომენტარის/.test(x.fieldLabel||'');}})[0] || tab.query('filefield')[0];
          return f && f.fileInputEl ? f.fileInputEl.dom : null; }})()""", by_value=False)
        if not oid:
            raise DocflowError("„კომენტარის ფაილი“ ველი ვერ ვიპოვე.")
        base = os.path.basename(pdf_path)
        stem = os.path.splitext(base)[0][:20]
        # ფაილის სახელი შეიძლება ჩანდეს ტექსტად ან ველში (input-ის value — innerText-ში არ ხვდება;
        # ადრე ამის გამო ატვირთული ფაილიც „ვერ დავინახე“ იწერებოდა)
        has = f"""(function(){{var tab={act}; if(!tab) return false; var d=tab.getEl().dom, q={json.dumps(stem)};
            if((d.innerText||'').indexOf(q)>=0) return true;
            var ins=d.querySelectorAll('input,textarea'); for(var i=0;i<ins.length;i++){{ if(String(ins[i].value||'').indexOf(q)>=0) return true; }}
            var as=d.querySelectorAll('a,[title]'); for(var j=0;j<as.length;j++){{ if(String(as[j].title||'').indexOf(q)>=0) return true; }}
            return false;}})()"""
        if not attach:                                 # სატესტო რეჟიმი (settings.json: "docflow_attach": false)
            log("სატესტო რეჟიმი — ფაილს არ ვტვირთავ.")
        elif not round2 and pg.js(has):                # ხელახალი გაშვება: ფაილი ორჯერ არ აიტვირთოს
            # (მეორე წრეზე ეს შემოწმება არ გამოდგება: ჩანართი ახალია, მაგრამ მის ისტორიაში პირველი წრის
            # იგივე ფაილი ჩანს — „უკვე დართულია“ შეცდომით დაიწერებოდა და ბრძანება არ აიტვირთებოდა)
            log("ბრძანება უკვე დართულია — მეორედ არ ვტვირთავ.")
        else:
            pg.call("DOM.enable")
            pg.call("DOM.setFileInputFiles", {"files": [os.path.abspath(pdf_path)], "objectId": oid})
            time.sleep(0.25)
        try:                                           # ატვირთვა: ველოდებით ჩატვირთვის ნიღბის გაქრობას
            # ადრე: 0.5 წმ პაუზა + შემოწმება ყოველ 0.6 წამში + 0.3 წმ პაუზა — ახლა მოკლე ბიჯით
            pg.wait("""(function(){var m=[].slice.call(document.querySelectorAll('.x-mask'))
                .filter(function(e){return e.offsetWidth && getComputedStyle(e).display!=='none' && getComputedStyle(e).visibility!=='hidden';});
                return m.length===0;})()""", 90, "ფაილის ატვირთვა", step=0.2, stop=stop)
        except DocflowError as e:
            if "შეჩერებულია" in str(e):
                raise
        try:                                           # ფაილის სახელი გამოჩნდა? (მაქს. 4 წმ)
            seen = pg.wait(has, 4, "ფაილის სახელი", step=0.15, stop=stop)
        except DocflowError as e:
            if "შეჩერებულია" in str(e):
                raise
            seen = False

        # ---- 6. მომხმარებელს გადავცემთ
        pg.js(f"""(function(){{var tab={act}; var n=tab && tab.down('textareafield[name=note]'); if(n) n.getEl().dom.scrollIntoView({{block:'center'}});}})()""")
        rep = [f"✔ {number}{' — მეორე წრე' if round2 else ''}: რეზოლუცია „თანხმობა“, კომენტარი ჩაწერილია, ბრძანება დართულია."]
        if not attach:
            rep[0] = f"✔ {number}: რეზოლუცია „თანხმობა“, კომენტარი ჩაწერილია. სატესტო რეჟიმი: ფაილი არ აიტვირთა (ველი ნაპოვნია)."
        elif not seen:
            rep.append(f"⚠ ფაილის სახელი („{base}“) გვერდზე ვერ დავინახე — ატვირთვა თვალით გადაამოწმეთ.")
        if pg.dialogs:
            rep.append("ℹ docflow-ის შეტყობინება: „" + " / ".join(pg.dialogs)[:300] + "“")
        if more:
            rep.append(f"⚠ ამ ნომრით {more + 1} ჩანაწერი მოიძებნა — გავხსენი პირველი.")
        return "\n".join(rep)
