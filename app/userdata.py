# -*- coding: utf-8 -*-
"""მომხმარებლის მონაცემები (შაბლონი, პარამეტრები) — პროგრამის საქაღალდის გარეთ,
რომ განახლებისას არაფერი დაიკარგოს. გზები ყველა კომპიუტერზე ავტომატურად განისაზღვრება."""
import datetime
import json
import os
import shutil
import subprocess
import sys
import tempfile

APP_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(APP_DIR)                      # Brdzaneba საქაღალდე
DATA_DIR = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~/.config"), "Brdzaneba")
# შაბლონები: გასაღები → (ფაილის სახელი, აღწერა)
TEMPLATES = {
    "order": ("shabloni.docx", "კონფიგურაციის ბრძანების შაბლონი"),
    "letter1": ("werili_1.docx", "წერილი — ერთი კონფიგურაცია"),
    "letterN": ("werili_N.docx", "წერილი — რამდენიმე კონფიგურაცია"),
    "send": ("werili_mxare.docx", "წერილი განმცხადებელს — ბრძანების გაგზავნა"),
    "swap": ("brdzaneba_chanacvleba.docx", "ბრძანება — მხარის ჩანაცვლება (სარგებლობა)"),
}


def default_tpl(key):
    return os.path.join(APP_DIR, TEMPLATES[key][0])


def user_tpl(key):
    return os.path.join(DATA_DIR, TEMPLATES[key][0])


DEFAULT_TEMPLATE = default_tpl("order")
USER_TEMPLATE = user_tpl("order")
SETTINGS = os.path.join(DATA_DIR, "settings.json")
ICON = os.path.join(APP_DIR, "brdzaneba.ico")
IS_WIN = sys.platform.startswith("win")
# პროგრამის საკუთარი „სახელი“ Windows-ისთვის (AppUserModelID). ადრე არ იყო — ამოცანების ზოლი პროგრამას
# pythonw.exe-სთან აჯგუფებდა და Python-ის ხატულას აჩვენებდა. იგივე ID იწერება ხატულებშიც (.lnk)
APP_ID = "Brdzaneba.Generacia"
SHORTCUT_NAME = "გენერაცია.lnk"


def set_app_id():
    """ამოცანების ზოლი: ფანჯარა ჩვენი ხატულით, ცალკე ჯგუფად (და არა Python-ის ხატულით)."""
    if IS_WIN:
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
        except Exception:
            pass


def ensure():
    os.makedirs(DATA_DIR, exist_ok=True)
    for k in TEMPLATES:
        if not os.path.exists(user_tpl(k)):
            shutil.copyfile(default_tpl(k), user_tpl(k))


def backup_user_template(key="order"):
    stamp = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")   # წამებით — ერთ წუთში ორი ასლი ერთმანეთს აღარ გადაეწერება
    base = os.path.splitext(TEMPLATES[key][0])[0]
    dst = os.path.join(DATA_DIR, f"{base}_asli_{stamp}.docx")
    shutil.copyfile(user_tpl(key), dst)
    return dst


def restore_default(key="order"):
    b = backup_user_template(key)
    shutil.copyfile(default_tpl(key), user_tpl(key))
    return b


def load_settings():
    try:
        with open(SETTINGS, encoding="utf-8") as f:
            s = json.load(f)
        return s if isinstance(s, dict) else {}
    except Exception:
        return {}


def save_settings(s):
    """ჯერ დროებით ფაილში ვწერთ, მერე ვანაცვლებთ — პროგრამის/კომპიუტერის უეცარი გათიშვისას
    settings.json ნახევრად ჩაწერილი (დაზიანებული) აღარ დარჩება."""
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        tmp = SETTINGS + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(s, f, ensure_ascii=False, indent=1)
        os.replace(tmp, SETTINGS)
    except Exception:
        pass


def open_path(path):
    if IS_WIN:
        os.startfile(path)  # noqa
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])


def _pythonw():
    """pythonw.exe — Python-ის ხელმოწერილი გამშვები, კონსოლის შავი ფანჯრის და უსაფრთხოების გაფრთხილების გარეშე."""
    d = os.path.dirname(sys.executable)
    for n in ("pythonw.exe", "pyw.exe"):
        p = os.path.join(d, n)
        if os.path.exists(p):
            return p
    return None


def _known_folder(guid):
    """Windows-ის საქაღალდე (Desktop, Start-ის „Programs“) — OneDrive-ზე გადატანილის ჩათვლით."""
    import ctypes
    from ctypes import wintypes

    class GUID(ctypes.Structure):
        _fields_ = [("a", ctypes.c_ulong), ("b", ctypes.c_ushort), ("c", ctypes.c_ushort), ("d", ctypes.c_ubyte * 8)]
    g = GUID()
    ctypes.oledll.ole32.CLSIDFromString(ctypes.c_wchar_p(guid), ctypes.byref(g))
    p = ctypes.c_wchar_p()
    ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(p))
    try:
        return p.value
    finally:
        ctypes.windll.ole32.CoTaskMemFree(p)


def desktop_dir():
    try:
        d = _known_folder("{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}")
        if d and os.path.isdir(d):
            return d
    except Exception:
        pass
    return os.path.join(os.path.expanduser("~"), "Desktop")


def _programs_dir():
    try:
        return _known_folder("{A77F5D77-2E2B-44C3-A6A2-ABA601054A51}")
    except Exception:
        return None


def _lnk_com(path, target, args, workdir, icon, desc):
    """ხატულის (.lnk) შექმნა პირდაპირ Windows-ის Shell-ით (ctypes, დამატებითი პაკეტის გარეშე).
    ადრე მხოლოდ PowerShell-ით ვქმნიდით — სამსახურის კომპიუტერებზე PowerShell ხშირად შეზღუდულია და ხატულა
    ან არ იქმნებოდა, ან Python-ის ხატულით რჩებოდა. ხატულაში იწერება APP_ID-ც, რომ ამოცანების ზოლმა
    გაშვებული პროგრამა ამ ხატულას დაუკავშიროს."""
    import ctypes
    from ctypes import POINTER, byref, c_void_p, c_wchar_p, HRESULT, WINFUNCTYPE

    ole32 = ctypes.oledll.ole32

    class GUID(ctypes.Structure):
        _fields_ = [("a", ctypes.c_ulong), ("b", ctypes.c_ushort), ("c", ctypes.c_ushort), ("d", ctypes.c_ubyte * 8)]

    class PROPERTYKEY(ctypes.Structure):
        _fields_ = [("fmtid", GUID), ("pid", ctypes.c_ulong)]

    class _PV(ctypes.Union):
        _fields_ = [("pwsz", c_wchar_p), ("pad", ctypes.c_ulonglong * 2)]

    class PROPVARIANT(ctypes.Structure):
        _fields_ = [("vt", ctypes.c_ushort), ("r1", ctypes.c_ushort), ("r2", ctypes.c_ushort),
                    ("r3", ctypes.c_ushort), ("u", _PV)]

    def guid(t):
        g = GUID()
        ole32.CLSIDFromString(c_wchar_p(t), byref(g))
        return g

    def meth(ptr, idx, *types):
        vt = ctypes.cast(ptr, POINTER(POINTER(c_void_p))).contents
        f = WINFUNCTYPE(HRESULT, c_void_p, *types)(vt[idx])
        return lambda *a: f(ptr, *a)

    def release(ptr):
        if ptr:
            vt = ctypes.cast(ptr, POINTER(POINTER(c_void_p))).contents
            WINFUNCTYPE(ctypes.c_ulong, c_void_p)(vt[2])(ptr)

    inited = False
    try:
        ole32.CoInitialize(None)
        inited = True
    except OSError:
        pass                      # ნაკადი უკვე სხვა რეჟიმშია ინიციალიზებული — ესეც საკმარისია
    link = c_void_p(); pf = c_void_p(); ps = c_void_p()
    try:
        ole32.CoCreateInstance(byref(guid("{00021401-0000-0000-C000-000000000046}")), None, 1,
                               byref(guid("{000214F9-0000-0000-C000-000000000046}")), byref(link))
        L = link.value
        meth(L, 20, c_wchar_p)(target)                      # SetPath
        meth(L, 11, c_wchar_p)(args)                        # SetArguments
        meth(L, 9, c_wchar_p)(workdir)                      # SetWorkingDirectory
        meth(L, 17, c_wchar_p, ctypes.c_int)(icon, 0)       # SetIconLocation
        meth(L, 7, c_wchar_p)(desc)                         # SetDescription
        try:                                                # IPropertyStore → AppUserModel.ID
            meth(L, 0, POINTER(GUID), POINTER(c_void_p))(byref(guid("{886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99}")), byref(ps))
            key = PROPERTYKEY(guid("{9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3}"), 5)
            pv = PROPVARIANT(); pv.vt = 31; pv.u.pwsz = APP_ID      # VT_LPWSTR
            meth(ps.value, 6, POINTER(PROPERTYKEY), POINTER(PROPVARIANT))(byref(key), byref(pv))
            meth(ps.value, 7)()                                     # Commit
        except OSError:
            pass
        meth(L, 0, POINTER(GUID), POINTER(c_void_p))(byref(guid("{0000010B-0000-0000-C000-000000000046}")), byref(pf))
        meth(pf.value, 6, c_wchar_p, ctypes.c_int)(path, 1)          # IPersistFile.Save
    finally:
        for p in (ps, pf, link):
            release(p.value)
        if inited:
            ole32.CoUninitialize()
    return os.path.exists(path)


def _lnk_powershell(path, target, args, workdir, icon, desc):
    """სათადარიგო გზა (ძველი მეთოდი), თუ Shell-ით ვერ შეიქმნა."""
    q = lambda p: p.replace("'", "''")
    ps = (
        f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut('{q(path)}')\n"
        f"$s.TargetPath='{q(target)}'\n"
        f"$s.Arguments='{q(args)}'\n"
        f"$s.WorkingDirectory='{q(workdir)}'\n"
        f"$s.IconLocation='{q(icon)},0'\n"
        f"$s.Description='{q(desc)}'\n"
        "$s.Save()\n"
    )
    fd, tmp = tempfile.mkstemp(suffix=".ps1")
    with os.fdopen(fd, "w", encoding="utf-8-sig") as f:
        f.write(ps)
    try:
        subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", tmp],
                       creationflags=0x08000000, capture_output=True, timeout=90)
        return os.path.exists(path)
    except Exception:
        return False
    finally:
        try:
            os.remove(tmp)
        except Exception:
            pass


def unblock_files():
    """ინტერნეტიდან ჩამოტვირთული ფაილების ბლოკის მოხსნა (Zone.Identifier ნაკადის წაშლა) — PowerShell-ის გარეშე."""
    for d, _dirs, files in os.walk(ROOT_DIR):
        for n in files:
            try:
                os.remove(os.path.join(d, n) + ":Zone.Identifier")
            except OSError:
                pass


def _refresh_icons(paths):
    """Explorer-ს ვატყობინებთ, რომ ხატულა შეიცვალა — თორემ ძველ (Python-ის) სურათს ქეშიდან აჩვენებს."""
    try:
        import ctypes
        sh = ctypes.windll.shell32
        for p in paths:
            sh.SHChangeNotify(0x00002000, 0x0005, ctypes.c_wchar_p(p), None)     # SHCNE_UPDATEITEM, SHCNF_PATHW
        sh.SHChangeNotify(0x08000000, 0, None, None)                             # SHCNE_ASSOCCHANGED
    except Exception:
        pass


def create_shortcut(force=False):
    """სამუშაო მაგიდაზე და Start მენიუში ხატულა „გენერაცია“ → პირდაპირ pythonw.exe app.py (bat ფაილის
    გარეშე), პროგრამის საკუთარი ხატულით და APP_ID-ით. ძველი სახელის ხატულა („ბრძანება“) იშლება.
    ამავდროულად ვხსნით ინტერნეტიდან ჩამოტვირთული ფაილების ბლოკს."""
    if not IS_WIN:
        return False
    try:
        unblock_files()
    except Exception:
        pass
    exe = _pythonw()
    target, args = (exe, f'"{os.path.join(APP_DIR, "app.py")}"') if exe else (os.path.join(ROOT_DIR, "start.bat"), "")
    desk = desktop_dir()
    try:
        old = os.path.join(desk, "ბრძანება.lnk")
        if os.path.exists(old):
            os.remove(old)
    except Exception:
        pass
    places = [desk]
    prog = _programs_dir()
    if prog and os.path.isdir(prog):
        places.append(prog)              # Start მენიუ: ძებნაში ჩანს, ამოცანების ზოლი აქედან იღებს ხატულას
    ok, made = False, []
    for d in places:
        path = os.path.join(d, SHORTCUT_NAME)
        if os.path.exists(path) and not force:
            ok = ok or d == desk
            continue
        try:
            if os.path.exists(path):
                os.remove(path)          # ძველი (შეიძლება Python-ის ხატულიანი) — თავიდან ვქმნით
        except Exception:
            pass
        done = False
        try:
            done = _lnk_com(path, target, args, APP_DIR, ICON, "გენერაცია")
        except Exception:
            done = False
        if not done:
            done = _lnk_powershell(path, target, args, APP_DIR, ICON, "გენერაცია")
        if done:
            made.append(path)
            ok = ok or d == desk
    _refresh_icons(made)
    return ok


if __name__ == "__main__":          # ხელით: python userdata.py
    ensure()
    ok = create_shortcut(force=True)
    print("Shortcut OK" if ok else "Shortcut could not be created (you can start the program with start.bat)")


# ---------------------------------------------------------------- „მხოლოდ პროგრამაში“ შეცვლილი დოკუმენტები
# გვერდების რედაქტორში საქაღალდეში შენახვა თუ არ არის მონიშნული, შეცვლილი ფაილი **ერთჯერადია**: დროებით აქ იწერება
# (იმავე სახელით — docflow-ში და სიაში სახელი არ იცვლება) და პროგრამის დახურვისას იშლება. ერთადერთი გამონაკლისი —
# docflow-ის ხელმოწერის მოლოდინში მყოფი ბრძანება: მეორე წრეს ის ფაილი ისევ სჭირდება.
EDITED_DIR = os.path.join(DATA_DIR, "edited_pages")
_EDITED = {}                      # ასლი → საწყისი ფაილი (მხოლოდ მეხსიერებაში)


def _norm(path):
    return os.path.normcase(os.path.abspath(path))


def original_of(path):
    """ასლის საწყისი ფაილი (შესანახი საქაღალდე მისგან გამოითვლება); ჩვეულებრივი ფაილისთვის — თვითონ."""
    return _EDITED.get(_norm(path), path) if path else path


def edited_paths():
    return list(_EDITED)


def new_edited_path(path):
    """შეცვლილი ფაილის დროებითი ადგილი. უკვე დროებითი → იგივე."""
    if _norm(path) in _EDITED:
        return path
    import tempfile
    os.makedirs(EDITED_DIR, exist_ok=True)
    out = os.path.join(tempfile.mkdtemp(dir=EDITED_DIR), os.path.basename(path))
    _EDITED[_norm(out)] = os.path.abspath(path)
    return out


def cleanup_edited(min_age=0):
    """დროებითი ფაილების წაშლა. min_age (წამი) — გაშვებისას: მხოლოდ ძველი ნარჩენები (პროგრამა თუ გაითიშა)."""
    import shutil
    import time
    if not os.path.isdir(EDITED_DIR):
        return
    pending = load_settings().get("docflow_pending")
    keep = {_norm(os.path.dirname(x["order"])) for x in (pending if isinstance(pending, list) else [])
            if isinstance(x, dict) and x.get("order")}
    for nm in os.listdir(EDITED_DIR):
        d = os.path.join(EDITED_DIR, nm)
        try:
            if _norm(d) not in keep and time.time() - os.path.getmtime(d) >= min_age:
                shutil.rmtree(d, ignore_errors=True)
        except OSError:
            pass


# ---------------------------------------------------------------- გადაწერილი ფაილების სარეზერვო ასლები
BACKUP_DIR = os.path.join(DATA_DIR, "backup_pages")
BACKUP_KEEP = 30                  # არაუმეტეს ამდენი ფაილი
BACKUP_DAYS = 30                  # და არაუმეტეს ამდენი დღე


def prune_backups():
    """ძველი ასლების წაშლა — გაშვებისას და ყოველი ახალი ასლის შემდეგ. სახელი თარიღით იწყება, ამიტომ
    დალაგება ძველიდან ახლისკენაა."""
    import time
    if not os.path.isdir(BACKUP_DIR):
        return
    names = sorted(os.listdir(BACKUP_DIR))
    extra = set(names[:-BACKUP_KEEP])
    for nm in names:
        p = os.path.join(BACKUP_DIR, nm)
        try:
            if nm in extra or time.time() - os.path.getmtime(p) > BACKUP_DAYS * 86400:
                os.remove(p)
        except OSError:
            pass
