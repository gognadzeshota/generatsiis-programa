# -*- coding: utf-8 -*-
"""პირველი გაშვება: საჭირო ბიბლიოთეკების შემოწმება და ავტომატური ინსტალაცია.

ადრე ამისთვის 1_install.bat-ზე ცალკე დაჭერა იყო საჭირო; ახლა პროგრამა ყოველ გაშვებაზე თავად ამოწმებს
(მხოლოდ find_spec — იმპორტის გარეშე, წამის მეასედები) და რაც აკლია, აყენებს. მიმდინარეობა ჩანს პატარა
ფანჯარაში; დასრულებისას იქმნება დესკტოპის ხატულა და პროგრამა თავიდან ირთვება.
ეს ფაილი მხოლოდ სტანდარტულ ბიბლიოთეკას იყენებს (PIL და სხვ. შეიძლება ჯერ არ იყოს)."""
import json
import os
import re
import subprocess
import sys
import threading
import time
import importlib.util

import userdata as ud

APP_DIR = os.path.dirname(os.path.abspath(__file__))
REQ = os.path.join(APP_DIR, "requirements.txt")
STATE = os.path.join(ud.DATA_DIR, "install.json")
LOG = os.path.join(ud.DATA_DIR, "install.log")
GUARD = "GENERACIA_JUST_INSTALLED"

# მოდული → პაკეტი, აუცილებელია თუ არა (არააუცილებლის გარეშე პროგრამა იხსნება: OCR / ჩაგდება / DjVu არ იმუშავებს)
MODULES = [
    ("fitz", "pymupdf", True),
    ("docxtpl", "docxtpl", True),
    ("PIL", "pillow", True),
    ("PySide6", "PySide6-Essentials", True),   # ინტერფეისი (~80 მბ)
    ("tesserocr", "tesserocr", False),
    ("djvu_rs", "djvu-rs", False),
]

NAVY, BG, TEXT, MUTED, GREEN, RED = "#1F3A5F", "#EEF2F7", "#1E2A38", "#6B7785", "#2E9E5B", "#C0392B"
NO_WINDOW = 0x08000000


def _test_copy():
    try:
        with open(os.path.join(APP_DIR, "update.json"), encoding="utf-8") as f:
            return (json.load(f).get("branch") or "main") != "main"
    except Exception:
        return False


def _missing():
    out = []
    for mod, pkg, need in MODULES:
        try:
            ok = importlib.util.find_spec(mod) is not None
        except Exception:
            ok = False
        if not ok:
            out.append((mod, pkg, need))
    return out


def _load_state():
    try:
        with open(STATE, encoding="utf-8") as f:
            s = json.load(f)
        return s if isinstance(s, dict) else {}
    except Exception:
        return {}


def _save_state(s):
    try:
        os.makedirs(ud.DATA_DIR, exist_ok=True)
        tmp = STATE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(s, f, ensure_ascii=False)
        os.replace(tmp, STATE)
    except Exception:
        pass


def _specs():
    """requirements.txt: პაკეტი → სრული მოთხოვნა (მაგ. „pymupdf>=1.24“)."""
    out = {}
    try:
        with open(REQ, encoding="utf-8") as f:
            for line in f:
                line = line.split("#")[0].strip()
                if line:
                    out[re.split(r"[<>=!~\[; ]", line)[0].lower()] = line
    except Exception:
        pass
    return out


def _exe(name):
    d = os.path.dirname(sys.executable or "")
    p = os.path.join(d, name)
    return p if os.path.exists(p) else sys.executable


def _log(text):
    try:
        os.makedirs(ud.DATA_DIR, exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(text if text.endswith("\n") else text + "\n")
    except Exception:
        pass


def _updating():
    """ახლახან განახლდა და ახალი ვერსია ჯერ არ გახსნილა (წინა ვერსიის ასლი არსებობს)."""
    try:
        import updater
        return not _test_copy() and bool(updater._load(updater.STATE).get("pending_ok"))
    except Exception:
        return False


def _restore_previous():
    """განახლების შემდეგ ბიბლიოთეკა ვერ დაყენდა (მაგ. პროქსი ბლოკავს) — წინა ვერსია ბრუნდება და იხსნება;
    ადრე ასეთ კომპიუტერზე პროგრამა საერთოდ აღარ გაიხსნებოდა."""
    try:
        import updater
        if updater.rollback_if_failed():
            updater.relaunch()
    except Exception as e:
        _log(str(e))


def ensure():
    """აკლია აუცილებელი ბიბლიოთეკა → ინსტალაციის ფანჯარა (ბრუნდება მხოლოდ თუ ყველაფერი რიგზეა)."""
    miss = _missing()
    if not miss:
        return
    need = [m for m in miss if m[2]]
    if not need:
        # მხოლოდ არააუცილებელი აკლია: ვცდით დღეში ერთხელ (ყოველ გაშვებაზე რომ არ შეყოვნდეს, თუ ინტერნეტი არ არის)
        if time.time() - _load_state().get("opt_fail_t", 0) < 86400:
            return
    if os.environ.get(GUARD) and need:
        # ახლახან დავაყენეთ და მაინც არ ჩანს — თავიდან ინსტალაცია უსასრულოდ არ განმეორდეს
        InstallWindow(miss, failed_text="ბიბლიოთეკები დაყენდა, მაგრამ Python მათ ვერ ხედავს.\n"
                                         "გადატვირთეთ კომპიუტერი და ხელახლა გაუშვით პროგრამა.").run()
        sys.exit(0)
    InstallWindow(miss).run()


class InstallWindow:
    def __init__(self, miss, failed_text=None):
        import tkinter as tk
        self.tk = tk
        self.miss = miss
        self.pre_failed = failed_text
        ud.set_app_id()
        self.root = r = tk.Tk()
        r.withdraw()
        r.title("გენერაცია")
        try:
            r.iconbitmap(default=ud.ICON)
        except Exception:
            pass
        r.configure(bg=BG)
        r.resizable(False, False)
        fam = "Sylfaen" if ud.IS_WIN else "DejaVu Sans"
        self.f_title = (fam, 15, "bold")
        self.f_text = (fam, 10)
        self.f_small = (fam, 9)
        W, H = 520, 250
        self.W = W

        head = tk.Frame(r, bg=NAVY, height=64)
        head.pack(fill="x")
        head.pack_propagate(False)
        try:
            self._logo = tk.PhotoImage(file=os.path.join(APP_DIR, "icon_40.png"))
            tk.Label(head, image=self._logo, bg=NAVY).pack(side="left", padx=(18, 10))
        except Exception:
            pass
        tk.Label(head, text="გენერაცია", font=self.f_title, fg="#FFFFFF", bg=NAVY).pack(side="left")

        body = tk.Frame(r, bg=BG)
        body.pack(fill="both", expand=True, padx=26, pady=(20, 18))
        self.title = tk.Label(body, text="პროგრამა მზადდება პირველი გაშვებისთვის", font=(fam, 12, "bold"),
                              fg=TEXT, bg=BG, anchor="w")
        self.title.pack(fill="x")
        self.status = tk.Label(body, text="ერთხელ საჭიროა — რამდენიმე წუთი. შემდეგ პროგრამა თავად გაიხსნება.",
                               font=self.f_text, fg=MUTED, bg=BG, anchor="w", justify="left", wraplength=W - 52)
        self.status.pack(fill="x", pady=(6, 14))
        # პროგრესის ზოლი — Canvas-ზე მომრგვალებული ხაზით (PIL ჯერ შეიძლება არ იყოს)
        self.bar_w = W - 52
        self.cv = tk.Canvas(body, width=self.bar_w, height=10, bg=BG, highlightthickness=0)
        self.cv.pack(anchor="w")
        self.cv.create_line(5, 5, self.bar_w - 5, 5, width=8, capstyle="round", fill="#D5DCE6")
        self.fill = self.cv.create_line(5, 5, 5, 5, width=8, capstyle="round", fill="#2E6BD9")
        self.shown = 0.0
        self.target = 0.02
        self.btns = tk.Frame(body, bg=BG)
        self.btns.pack(fill="x", side="bottom")

        r.update_idletasks()
        x = (r.winfo_screenwidth() - W) // 2
        y = (r.winfo_screenheight() - H) // 3
        r.geometry(f"{W}x{H}+{x}+{y}")
        r.protocol("WM_DELETE_WINDOW", self._close)
        self.result = None
        self.lines = []

    # ---------------------------------------------------------------- ფანჯარა
    def run(self):
        r = self.root
        try:
            r.attributes("-alpha", 0.0)
        except Exception:
            pass
        r.deiconify()
        r.update()
        self._fade(0.0)
        self._tick()
        if self.pre_failed:
            self._fail(self.pre_failed)
        else:
            self._start()
        r.mainloop()

    def _fade(self, a):
        try:
            self.root.attributes("-alpha", min(a, 0.999))
        except Exception:
            return
        if a < 0.999:
            self.root.after(15, self._fade, a + 0.08)

    def _tick(self):
        # ზოლი რბილად მიჰყვება სამიზნეს და მხოლოდ წინ მიდის
        self.shown += (self.target - self.shown) * 0.12
        x = 5 + (self.bar_w - 10) * max(0.0, min(1.0, self.shown))
        self.cv.coords(self.fill, 5, 5, x, 5)
        self.root.after(16, self._tick)

    def _set(self, frac=None, text=None):
        def f():
            if frac is not None:
                self.target = max(self.target, frac)
            if text is not None:
                self.status.configure(text=text)
        self.root.after(0, f)

    def _close(self):
        if self.result != "busy":
            failed = self.result == "fail" and any(n for _m, _p, n in self.miss)
            self.root.destroy()
            if failed and not _test_copy():
                _restore_previous()          # მუშაობს მხოლოდ ახლახან განახლებულზე
            sys.exit(0)

    def _button(self, text, cmd, primary=False):
        tk = self.tk
        b = tk.Button(self.btns, text=text, command=cmd, font=self.f_text, relief="flat", bd=0, highlightthickness=0,
                      padx=14, pady=5, cursor="hand2",
                      bg=GREEN if primary else "#DDE4EE", fg="#FFFFFF" if primary else TEXT,
                      activebackground="#24804A" if primary else "#CDD6E3",
                      activeforeground="#FFFFFF" if primary else TEXT)
        b.pack(side="right", padx=(8, 0))
        return b

    # ---------------------------------------------------------------- ინსტალაცია
    def _start(self):
        for w in self.btns.winfo_children():
            w.destroy()
        self.title.configure(text="ახალი ვერსია მზადდება" if _updating()
                             else "პროგრამა მზადდება პირველი გაშვებისთვის", fg=TEXT)
        self.cv.itemconfigure(self.fill, fill="#2E6BD9")
        self.target = self.shown = 0.02
        self.result = "busy"
        threading.Thread(target=self._work, daemon=True).start()

    def _pip(self, args, base, span):
        """pip-ის გაშვება ფანჯრის გარეშე; გამოსავალი სტრიქონები → პროგრესი/სტატუსი."""
        py = _exe("python.exe") if ud.IS_WIN else sys.executable
        cmd = [py, "-m", "pip"] + args
        _log("> " + " ".join(cmd))
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PIP_DISABLE_PIP_VERSION_CHECK="1", PIP_NO_INPUT="1")
        try:
            p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                 env=env, cwd=APP_DIR, creationflags=NO_WINDOW if ud.IS_WIN else 0)
        except Exception as e:
            _log(str(e))
            self.lines.append(str(e))
            return 1
        n = 0
        for raw in p.stdout:
            line = raw.decode("utf-8", "replace").rstrip()
            if not line:
                continue
            self.lines.append(line)
            _log(line)
            m = re.match(r"\s*Collecting (\S+)", line)
            if m:
                n += 1
                self._set(base + span * 0.6 * (1 - 0.8 ** n), "იტვირთება: " + re.split(r"[<>=!~\[;]", m.group(1))[0])
            elif line.lstrip().startswith("Installing collected packages"):
                self._set(base + span * 0.75, "ინსტალირდება… (შეიძლება ერთი-ორი წუთი დასჭირდეს)")
            elif line.lstrip().startswith("Successfully installed"):
                self._set(base + span, None)
        return p.wait()

    def _work(self):
        _log("\n===== " + time.strftime("%Y-%m-%d %H:%M:%S") + "  Python " + sys.version.split()[0] + "  " + sys.executable)
        self.lines = []
        self._set(0.04, "მოწმდება Python…")
        if self._pip(["--version"], 0.04, 0.02) != 0:
            self._set(0.06, "მზადდება pip…")
            py = _exe("python.exe") if ud.IS_WIN else sys.executable
            try:
                subprocess.run([py, "-m", "ensurepip", "--upgrade", "--default-pip"], capture_output=True,
                               timeout=300, creationflags=NO_WINDOW if ud.IS_WIN else 0)
            except Exception as e:
                _log(str(e))
        specs = _specs()
        pkgs = [specs.get(pkg, pkg) for _m, pkg, _n in self.miss]
        args = ["install", "--upgrade-strategy", "only-if-needed"] + pkgs
        code = self._pip(args, 0.08, 0.8)
        if code != 0 and self._needs_user():
            self._set(None, "ინსტალირდება მომხმარებლის საქაღალდეში…")
            code = self._pip(args[:1] + ["--user"] + args[1:], 0.08, 0.8)
        if code != 0:
            # ერთდროულად ვერ მოხერხდა — სათითაოდ: არააუცილებლის (მაგ. OCR) შეცდომამ დანარჩენი არ ჩაშალოს
            user = self._needs_user()
            for i, pkg in enumerate(pkgs):
                self._set(None, "ინსტალირდება: " + re.split(r"[<>=!~\[;]", pkg)[0])
                self._pip(["install"] + (["--user"] if user else []) + [pkg], 0.08 + 0.8 * i / len(pkgs), 0.8 / len(pkgs))
        importlib.invalidate_caches()
        self.root.after(0, self._finish)

    def _needs_user(self):
        t = "\n".join(self.lines[-40:])
        return "Access is denied" in t or "Permission denied" in t or "--user" in t or "WinError 5" in t

    def _still_missing(self):
        """pip-მა შეიძლება მომხმარებლის საქაღალდეში დააყენოს, რომელიც ამ პროცესის sys.path-ში ჯერ არ არის —
        ამიტომ ცალკე პროცესით ვამოწმებთ."""
        py = _exe("python.exe") if ud.IS_WIN else sys.executable
        code = ("import importlib.util as u;print(','.join(m for m in %r if u.find_spec(m) is None))"
                % [m for m, _p, _n in MODULES])
        try:
            out = subprocess.run([py, "-c", code], capture_output=True, timeout=60,
                                 creationflags=NO_WINDOW if ud.IS_WIN else 0).stdout.decode("utf-8", "replace").strip()
            gone = set(filter(None, out.split(",")))
        except Exception:
            gone = {m for m, _p, _n in _missing()}
        return [x for x in MODULES if x[0] in gone]

    def _finish(self):
        left = self._still_missing()
        st = _load_state()
        if any(n for _m, _p, n in left):
            self.result = "fail"
            t = "\n".join(self.lines[-60:])
            if re.search(r"ConnectionError|Failed to establish|Could not fetch|NewConnectionError|ProxyError|"
                         r"timed out|Temporary failure|getaddrinfo|No matching distribution", t):
                why = ("ინტერნეტიდან ჩამოტვირთვა ვერ მოხერხდა. შეამოწმეთ ინტერნეტი — სამსახურის ქსელში "
                       "შეიძლება ბლოკავდეს firewall/პროქსი.")
            elif "SSL" in t or "CERTIFICATE" in t:
                why = "ქსელი უსაფრთხო კავშირს ბლოკავს (SSL). სცადეთ სხვა ინტერნეტით (მაგ. ტელეფონის ქსელით)."
            else:
                why = "დეტალები ჩაიწერა ფაილში install.log."
            self._fail("ინსტალაცია ვერ დასრულდა. " + why)
            return
        st["opt_fail_t"] = time.time() if left else 0
        _save_state(st)
        if left:
            _log("არააუცილებელი ვერ დაყენდა: " + ", ".join(p for _m, p, _n in left))
        self.target = 1.0
        self.title.configure(text="მზადაა", fg=GREEN)
        self.status.configure(text="სამუშაო მაგიდაზე გაჩნდა ხატულა „გენერაცია“. პროგრამა იხსნება…")
        if not _test_copy():          # საცდელი ასლი ძირითადი პროგრამის ხატულას არ უნდა ცვლიდეს
            threading.Thread(target=lambda: ud.create_shortcut(force=True), daemon=True).start()
        self.root.after(1400, self._relaunch)

    def _relaunch(self):
        env = dict(os.environ)
        env[GUARD] = "1"
        exe = _exe("pythonw.exe") if ud.IS_WIN else sys.executable
        try:
            subprocess.Popen([exe, os.path.join(APP_DIR, "app.py")] + sys.argv[1:], cwd=APP_DIR, env=env,
                             close_fds=True)
        except Exception as e:
            _log(str(e))
        self.result = "done"
        self.root.destroy()
        sys.exit(0)

    def _fail(self, text):
        self.result = "fail"
        self.title.configure(text="ვერ მოხერხდა", fg=RED)
        self.cv.itemconfigure(self.fill, fill=RED)
        if _updating():
            text += "\n„დახურვის“ შემდეგ წინა ვერსია გაიხსნება."
        self.status.configure(text=text)
        self._button("თავიდან ცდა", self._start, primary=True)
        self._button("დახურვა", self._close)
        if os.path.exists(LOG):
            self._button("ჟურნალი", lambda: ud.open_path(LOG))
        # გრძელი შეცდომის ტექსტი ფიქსირებულ სიმაღლეში ღილაკებს აღარ უნდა ჭრიდეს
        r = self.root
        r.update_idletasks()
        r.geometry(f"{self.W}x{max(250, r.winfo_reqheight())}")
