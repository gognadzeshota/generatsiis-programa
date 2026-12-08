# -*- coding: utf-8 -*-
"""ავტომატური განახლება GitHub-იდან — ყველა კომპიუტერზე, სადაც პროგრამა დაყენებულია.

როგორ მუშაობს:
1. პროგრამის მუშაობისას (გაშვებიდან ~20 წამში, შემდეგ ყოველ 3 საათში) ფონურად მოწმდება GitHub-ის
   საცავის (update.json → "repo") ბოლო გამოშვება (Release, ტეგი „v45“, ფაილი Brdzaneba_v45.zip).
2. ვერსია ახალია → zip ჩამოიტვირთება %APPDATA%\\Brdzaneba\\update-ში, იხსნება და მოწმდება
   (app.py-ის VERSION ემთხვევა, ყველა .py-ში სინტაქსის შეცდომა არ არის) → „მზადაა“.
3. დაყენება — პროგრამის დახურვისას (ან „ახლავე გადატვირთვა“): ძველი ვერსიის ასლი → backup\\v44,
   ახალი ფაილები → Brdzaneba საქაღალდეში. ახალი ბიბლიოთეკა თუ სჭირდება, installer.py თავად დააყენებს.
4. ახალი ვერსია გაშვებისას ჩავარდა (შეცდომა ფანჯრის გამოჩენამდე) → ძველი ავტომატურად ბრუნდება და ეს
   ვერსია აღარ ჩამოიტვირთება.
ეს ფაილი მხოლოდ სტანდარტულ ბიბლიოთეკას იყენებს. ჟურნალი: %APPDATA%\\Brdzaneba\\update.log."""
import json
import os
import re
import shutil
import ssl
import sys
import threading
import time
import urllib.error
import urllib.request
import zipfile

import userdata as ud

APP_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(APP_DIR)
STAGE = os.path.join(ud.DATA_DIR, "update")
BACKUP = os.path.join(ud.DATA_DIR, "backup")
STATE = os.path.join(ud.DATA_DIR, "update_state.json")
LOG = os.path.join(ud.DATA_DIR, "update.log")
API = "https://api.github.com"
RAW = "https://raw.githubusercontent.com"
WEB = "https://github.com"
CHECK_EVERY = 3 * 3600
SKIP = {"__pycache__"}


# ---------------------------------------------------------------- დამხმარე
def _log(text):
    try:
        os.makedirs(ud.DATA_DIR, exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S  ") + text.rstrip() + "\n")
    except Exception:
        pass


def _load(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            v = json.load(f)
        return v if isinstance(v, dict) else (default or {})
    except Exception:
        return dict(default or {})


def _save(path, data):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
    except Exception:
        pass


def config():
    """საცავი და გასაღები: პროგრამის update.json; %APPDATA%\\Brdzaneba\\update.json (თუ არის) მას ცვლის —
    მაგ. ერთ კომპიუტერზე გასაღების ხელით შესაცვლელად."""
    c = _load(os.path.join(APP_DIR, "update.json"))
    c.update({k: v for k, v in _load(os.path.join(ud.DATA_DIR, "update.json")).items() if v})
    return (c.get("repo") or "").strip().strip("/"), (c.get("token") or "").strip()


def enabled():
    return bool(config()[0])


def _ver(v):
    m = re.search(r"\d+", str(v or ""))
    return int(m.group()) if m else 0


def version_in(root):
    """VERSION = "NN" ფაილიდან app.py (იმპორტის გარეშე)."""
    try:
        with open(os.path.join(root, "app", "app.py"), encoding="utf-8") as f:
            for line in f:
                m = re.match(r'\s*VERSION\s*=\s*["\'](\d+)', line)
                if m:
                    return m.group(1)
    except Exception:
        pass
    return None


def current_version():
    return version_in(ROOT_DIR) or "0"


def _other_instance():
    """სხვა ასლი ღიაა → ფაილებს ახლა არ ვცვლით (დაიყენება, როცა ბოლო ასლი დაიხურება)."""
    if not ud.IS_WIN:
        return False
    try:
        import ctypes
        import fonuri
        k = ctypes.WinDLL("kernel32")
        k.OpenMutexW.restype = ctypes.c_void_p
        h = k.OpenMutexW(0x00100000, False, fonuri.MUTEX)
        if h:
            k.CloseHandle(ctypes.c_void_p(h))
            return True
    except Exception:
        pass
    return False


# ---------------------------------------------------------------- GitHub
class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def _open(url, token=None, accept="application/vnd.github+json", timeout=30):
    """GitHub API. ფაილის ჩამოტვირთვისას GitHub სხვა სერვერზე გადაგვამისამართებს — იქ გასაღები აღარ უნდა
    გაიგზავნოს (თორემ უარს ამბობს), ამიტომ გადამისამართებას ხელით მივყვებით."""
    ctx = ssl.create_default_context()          # Windows-ზე სისტემის სერტიფიკატებით (სამსახურის ქსელიც)
    h = {"Accept": accept, "User-Agent": "Generacia-Updater", "X-GitHub-Api-Version": "2022-11-28"}
    if token:
        h["Authorization"] = "Bearer " + token
    opener = urllib.request.build_opener(_NoRedirect, urllib.request.HTTPSHandler(context=ctx))
    try:
        return opener.open(urllib.request.Request(url, headers=h), timeout=timeout)
    except urllib.error.HTTPError as e:
        if e.code in (301, 302, 303, 307, 308) and e.headers.get("Location"):
            loc = e.headers["Location"]
            same = loc.startswith(API)
            h2 = {"User-Agent": h["User-Agent"], "Accept": accept}
            if same and token:
                h2["Authorization"] = h["Authorization"]
            return urllib.request.build_opener(urllib.request.HTTPSHandler(context=ctx)).open(
                urllib.request.Request(loc, headers=h2), timeout=timeout)
        raise


def latest():
    """(ვერსია, zip-ის API მისამართი, ზომა) ან None. ჯერ — ბოლო გამოშვება (Release, ტეგი „v45“ + zip);
    თუ გამოშვება არ არის — მთავარი შტოს (main) კოდი: ვერსია app/app.py-დან, zip — შტოს არქივი."""
    repo, token = config()
    if not repo:
        return None
    branch = _load(os.path.join(APP_DIR, "update.json")).get("branch") or "main"
    if not token:
        # ღია საცავი: API-ის გარეშე (მას საათში 60 მოთხოვნის ლიმიტი აქვს ერთ IP-ზე — სამსახურის ყველა კომპიუტერი
        # ერთი IP-თი გადის). raw და არქივის მისამართებს ეს ლიმიტი არ აქვს
        with _open(f"{RAW}/{repo}/{branch}/app/app.py?t={int(time.time())}", accept="*/*") as r:
            m = re.search(r'^VERSION\s*=\s*["\'](\d+)', r.read().decode("utf-8", "replace"), re.M)
        if not m:
            return None
        return m.group(1), f"{WEB}/{repo}/archive/refs/heads/{branch}.zip", 0
    try:
        with _open(f"{API}/repos/{repo}/releases/latest", token) as r:
            rel = json.loads(r.read().decode("utf-8"))
        ver = str(_ver(rel.get("tag_name")))
        for a in rel.get("assets") or []:
            if str(a.get("name", "")).lower().endswith(".zip"):
                return ver, a.get("url"), a.get("size") or 0
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
    with _open(f"{API}/repos/{repo}/contents/app/app.py?ref={branch}", token,
               accept="application/vnd.github.raw+json") as r:
        m = re.search(r'^VERSION\s*=\s*["\'](\d+)', r.read().decode("utf-8", "replace"), re.M)
    if not m:
        return None
    return m.group(1), f"{API}/repos/{repo}/zipball/{branch}", 0


def _check_tree(root, want):
    """გახსნილი ვერსიის შემოწმება: app.py არის, ვერსია ემთხვევა, .py ფაილებში სინტაქსის შეცდომა არ არის."""
    v = version_in(root)
    if v != want:
        return f"ვერსია არ ემთხვევა ({v} ≠ {want})"
    for d, dirs, files in os.walk(os.path.join(root, "app")):
        dirs[:] = [x for x in dirs if x not in SKIP]
        for n in files:
            if n.endswith(".py"):
                p = os.path.join(d, n)
                try:
                    with open(p, encoding="utf-8") as f:
                        compile(f.read(), p, "exec")
                except Exception as e:
                    return f"{n}: {e}"
    return None


def download(ver, url, size=0):
    """ჩამოტვირთვა → STAGE/new/<ვერსია>; შემოწმების შემდეგ ready.json. ბრუნდება True, თუ მზადაა."""
    _repo, token = config()
    shutil.rmtree(STAGE, ignore_errors=True)
    os.makedirs(STAGE, exist_ok=True)
    zp = os.path.join(STAGE, f"v{ver}.zip")
    with _open(url, token, accept="application/octet-stream", timeout=120) as r, open(zp, "wb") as f:
        shutil.copyfileobj(r, f, 1 << 16)
    if size and os.path.getsize(zp) != size:
        raise IOError("ფაილი ბოლომდე ვერ ჩამოიტვირთა")
    out = os.path.join(STAGE, "new")
    with zipfile.ZipFile(zp) as z:
        for m in z.infolist():
            # zip-ში „../“ ან აბსოლუტური გზა — საქაღალდის გარეთ არაფერი ჩაიწეროს
            if m.filename.startswith(("/", "\\")) or ".." in m.filename.replace("\\", "/").split("/"):
                raise IOError("საეჭვო ფაილი zip-ში: " + m.filename)
        z.extractall(out)
    root = out
    if not os.path.exists(os.path.join(root, "app", "app.py")):
        subs = [os.path.join(out, d) for d in os.listdir(out) if os.path.isdir(os.path.join(out, d))]
        root = next((s for s in subs if os.path.exists(os.path.join(s, "app", "app.py"))), None)
        if not root:
            raise IOError("zip-ში პროგრამა ვერ მოიძებნა")
    err = _check_tree(root, ver)
    if err:
        raise IOError("ვერსია დაზიანებულია: " + err)
    os.remove(zp)
    _save(os.path.join(STAGE, "ready.json"), {"version": ver, "root": root, "t": time.time()})
    _log(f"ჩამოიტვირთა v{ver} — დაყენდება დახურვისას")
    return True


def staged():
    """ჩამოტვირთული და დასაყენებელი ვერსია (ან None)."""
    r = _load(os.path.join(STAGE, "ready.json"))
    if r.get("version") and os.path.isdir(r.get("root", "")) and _ver(r["version"]) > _ver(current_version()):
        return r["version"]
    return None


def check(force=False):
    """ერთი შემოწმება (ფონურ ნაკადში). ბრუნდება ახალი მზა ვერსია ან None."""
    if not enabled():
        return None
    st = _load(STATE)
    if not force and time.time() - st.get("last_check", 0) < 15 * 60:
        return staged()
    st["last_check"] = time.time()
    _save(STATE, st)
    try:
        res = latest()
    except Exception as e:
        _log(f"შემოწმება ვერ მოხერხდა: {e}")
        return staged()
    if not res:
        return staged()
    ver, url, size = res
    cur = current_version()
    if _ver(ver) <= _ver(cur) or ver == str(st.get("bad")):
        return staged()
    if staged() == ver:
        return ver
    try:
        download(ver, url, size)
        return ver
    except Exception as e:
        _log(f"v{ver} ვერ ჩამოიტვირთა: {e}")
        shutil.rmtree(STAGE, ignore_errors=True)
        return None


def start_background(tk_root, on_ready):
    """პროგრამაში: პირველი შემოწმება ~20 წამში, შემდეგ ყოველ 3 საათში; მზაა → on_ready(ვერსია) Tk-ის ნაკადში
    (ერთხელ თითო ვერსიაზე)."""
    told = set()

    def run(force):
        def work():
            v = check(force)
            if v and v not in told:
                told.add(v)
                try:
                    tk_root.after(0, lambda: on_ready(v))
                except Exception:
                    pass
        threading.Thread(target=work, daemon=True).start()
        try:
            tk_root.after(CHECK_EVERY * 1000, lambda: run(True))
        except Exception:
            pass

    if enabled():
        tk_root.after(20000, lambda: run(False))


# ---------------------------------------------------------------- დაყენება / დაბრუნება
def _copy_tree(src, dst):
    for d, dirs, files in os.walk(src):
        dirs[:] = [x for x in dirs if x not in SKIP]
        rel = os.path.relpath(d, src)
        td = os.path.join(dst, rel) if rel != "." else dst
        os.makedirs(td, exist_ok=True)
        for n in files:
            shutil.copy2(os.path.join(d, n), os.path.join(td, n))


def apply_staged():
    """ჩამოტვირთული ვერსიის დაყენება (გაშვებისას ან დახურვისას). True → ფაილები შეიცვალა."""
    r = _load(os.path.join(STAGE, "ready.json"))
    new, src = r.get("version"), r.get("root", "")
    if not new:
        return False
    cur = current_version()
    if _ver(new) <= _ver(cur) or not os.path.isdir(src):
        shutil.rmtree(STAGE, ignore_errors=True)
        return False
    if _other_instance():
        return False
    bdir = os.path.join(BACKUP, f"v{cur}")
    try:
        shutil.rmtree(bdir, ignore_errors=True)
        _copy_tree(ROOT_DIR, bdir)
    except Exception as e:
        _log(f"ასლი ვერ შეიქმნა, განახლება გადაიდო: {e}")
        return False
    try:
        _copy_tree(src, ROOT_DIR)
    except Exception as e:
        # მაგ. ფაილი სხვა პროგრამაშია ღია ან საქაღალდე დაცულია — ძველს ვაბრუნებთ, მოგვიანებით ისევ ვცდით
        _log(f"v{new} ვერ დაყენდა ({e}) — ძველი ვერსია დაბრუნდა")
        try:
            _copy_tree(bdir, ROOT_DIR)
        except Exception as e2:
            _log(f"დაბრუნებაც ვერ მოხერხდა: {e2}")
        return False
    st = _load(STATE)
    st.update({"applied": new, "from": cur, "pending_ok": True, "t_applied": time.time()})
    _save(STATE, st)
    shutil.rmtree(STAGE, ignore_errors=True)
    # ძველი ასლებიდან ვინახავთ ბოლო ორს
    try:
        olds = sorted((d for d in os.listdir(BACKUP) if d.startswith("v")), key=_ver)
        for d in olds[:-2]:
            shutil.rmtree(os.path.join(BACKUP, d), ignore_errors=True)
    except Exception:
        pass
    _log(f"დაყენდა v{new} (იყო v{cur})")
    return True


def mark_ok():
    """ახალი ვერსია წარმატებით გაიხსნა — დაბრუნება აღარ საჭიროა."""
    st = _load(STATE)
    if st.get("pending_ok"):
        st["pending_ok"] = False
        st.pop("booting", None)
        _save(STATE, st)


def boot_guard():
    """ფანჯრის შექმნამდე, ახლახან დაყენებულ ვერსიაზე. Qt-ის ფატალური შეცდომა (მაგ. ძველი Windows) პროცესს
    Python-ის გამონაკლისის გარეშე თიშავს — excepthook არ ეშვება და პროგრამა სამუდამოდ ვეღარ გაიხსნებოდა.
    ამიტომ „ვიწყებ“ ნიშანი იწერება და booted() შლის; ნიშანი დარჩა → ძველს ვაბრუნებთ. True → დაბრუნდა."""
    st = _load(STATE)
    if not st.get("pending_ok") or _other_instance():
        return False                  # სხვა ასლი სწორედ ახლა იხსნება/ღიაა — მისი ნიშანი შეცდომა არ არის
    if st.get("booting") and st.get("booting") == st.get("applied"):
        return rollback_if_failed()
    st["booting"] = st.get("applied")
    _save(STATE, st)
    try:
        import fonuri
        fonuri.hold_mutex()           # ორჯერ ზედიზედ გაშვებისას მეორე ასლმა ნიშანი ჩავარდნად არ ჩათვალოს
    except Exception:
        pass
    return False


def booted():
    """ფანჯარა გამოჩნდა — „ვიწყებ“ ნიშანი აღარ საჭიროა."""
    st = _load(STATE)
    if st.pop("booting", None) is not None:
        _save(STATE, st)


def rollback_if_failed():
    """გაშვებისას (ფანჯრის გამოჩენამდე) შეცდომა ახლახან დაყენებულ ვერსიაში → ძველს ვაბრუნებთ.
    True → ძველი დაბრუნდა (საჭიროა თავიდან გაშვება)."""
    st = _load(STATE)
    if not st.get("pending_ok"):
        return False
    bdir = os.path.join(BACKUP, f"v{st.get('from')}")
    if not os.path.isdir(bdir):
        return False
    try:
        _copy_tree(bdir, ROOT_DIR)
    except Exception as e:
        _log(f"დაბრუნება ვერ მოხერხდა: {e}")
        return False
    st.update({"pending_ok": False, "bad": st.get("applied")})
    st.pop("booting", None)
    _save(STATE, st)
    _log(f"v{st.get('applied')} გაშვებისას ჩავარდა — დაბრუნდა v{st.get('from')}")
    return True


def install_crash_guard():
    """გაშვებისას დაუჭერელი შეცდომა (მაგ. ახალ ფაილში) → დაბრუნება და ძველი ვერსიის გაშვება."""
    if not _load(STATE).get("pending_ok"):
        return
    prev = sys.excepthook

    def hook(et, ev, tb):
        try:
            import traceback
            _log("გაშვების შეცდომა:\n" + "".join(traceback.format_exception(et, ev, tb)))
            if rollback_if_failed():
                relaunch()
        except Exception:
            pass
        prev(et, ev, tb)
    sys.excepthook = hook


def relaunch(extra_env=None):
    import subprocess
    exe = ud._pythonw() or sys.executable
    env = dict(os.environ)
    env.update(extra_env or {})
    try:
        subprocess.Popen([exe, os.path.join(APP_DIR, "app.py")] + sys.argv[1:], cwd=APP_DIR, env=env,
                         close_fds=True)
    except Exception as e:
        _log(f"თავიდან გაშვება ვერ მოხერხდა: {e}")
