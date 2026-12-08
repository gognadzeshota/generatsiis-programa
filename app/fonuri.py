# -*- coding: utf-8 -*-
"""ხელმოწერის შემოწმება პროგრამის დახურვის შემდეგ (v39).

Windows-ის „დაგეგმილი ამოცანა“ (Task Scheduler) ამ სკრიპტს ყოველ 30 წუთში უშვებს, სანამ ხელმოწერის მოლოდინის
სია (settings.json → docflow_pending) ცარიელი არ გახდება. ამოცანას პროგრამა ქმნის დახურვისას (install_task).

  • პროგრამა ღიაა → სკრიპტი მაშინვე სრულდება (პროგრამა თავად ამოწმებს ყოველ 1.5 წუთში);
  • სია ცარიელია / მეორე წრე გამორთულია → ამოცანა თავს შლის;
  • თორემ: docflow-ს ამოწმებს უხილავ Chrome-ში (იგივე docflow.check_signed, რასაც პროგრამა იყენებს);
    ხელმოწერილია → პროგრამა იხსნება და მეორე წრეს ჩვეულებრივად სთავაზობს. Chrome იხურება.

დატვირთვა: შემოწმებას 10–30 წამი სჭირდება (უხილავი Chrome), შემოწმებებს შორის არაფერი მუშაობს."""
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import userdata as ud  # noqa: E402

TASK = "Generacia - xelmoweris shemowmeba"
MUTEX = "Local\\Generacia_Brdzaneba_App"
EXPIRE_DAYS = 14
LOG = os.path.join(ud.DATA_DIR, "fonuri.log")


def _log(msg):
    try:
        lines = []
        if os.path.exists(LOG):
            with open(LOG, encoding="utf-8") as f:
                lines = f.read().splitlines()[-200:]
        lines.append(time.strftime("%Y-%m-%d %H:%M:%S  ") + msg)
        with open(LOG, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
    except Exception:
        pass


# ---------------------------------------------------------------- პროგრამა ღიაა?
def app_running():
    if not ud.IS_WIN:
        return False
    import ctypes
    k = ctypes.WinDLL("kernel32")
    k.OpenMutexW.restype = ctypes.c_void_p
    h = k.OpenMutexW(0x00100000, False, MUTEX)          # SYNCHRONIZE
    if h:
        k.CloseHandle(ctypes.c_void_p(h))
        return True
    return False


_mutex = None


def hold_mutex():
    """პროგრამა გაშვებისას ქმნის — ფონური სკრიპტი ამით იგებს, რომ პროგრამა ღიაა (გათიშვისას თავისით ქრება)."""
    global _mutex
    if not ud.IS_WIN or _mutex:        # მეორე ჰენდლი release_mutex-ის შემდეგაც „ღიად“ ტოვებდა პროგრამას
        return
    try:
        import ctypes
        k = ctypes.WinDLL("kernel32")
        k.CreateMutexW.restype = ctypes.c_void_p
        _mutex = k.CreateMutexW(None, False, MUTEX)
    except Exception:
        pass


def release_mutex():
    """დახურვისას: ნიშანი „პროგრამა ღიაა“ ვხსნით — განახლების დაყენება ამოწმებს, სხვა ასლი ხომ არ არის ღია."""
    global _mutex
    if _mutex:
        try:
            import ctypes
            ctypes.WinDLL("kernel32").CloseHandle(ctypes.c_void_p(_mutex))
        except Exception:
            pass
        _mutex = None


# ---------------------------------------------------------------- დაგეგმილი ამოცანა
def _pythonw():
    exe = sys.executable or ""
    w = os.path.join(os.path.dirname(exe), "pythonw.exe")
    return w if os.path.exists(w) else exe


def _run(args):
    import subprocess
    try:
        r = subprocess.run(args, capture_output=True, timeout=30, creationflags=0x08000000)   # CREATE_NO_WINDOW
        return r.returncode
    except Exception as e:
        _log(f"schtasks: {e}")
        return -1


def install_task(minutes=30):
    """ამოცანის შექმნა/განახლება (XML — ბატარეაზეც მუშაობს, 10 წუთზე მეტს არ გაგრძელდება, ერთდროულად ერთი)."""
    if not ud.IS_WIN:
        return False
    from xml.sax.saxutils import escape
    start = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(time.time() + minutes * 60))
    xml = f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>გენერაცია: docflow-ში ხელმოწერის შემოწმება, როცა პროგრამა დახურულია. თავისით იშლება, როცა შესამოწმებელი აღარაფერია.</Description></RegistrationInfo>
  <Triggers><TimeTrigger><StartBoundary>{start}</StartBoundary><Enabled>true</Enabled>
    <Repetition><Interval>PT{int(minutes)}M</Interval><StopAtDurationEnd>false</StopAtDurationEnd></Repetition>
  </TimeTrigger></Triggers>
  <Principals><Principal id="Author"><LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel></Principal></Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>true</RunOnlyIfNetworkAvailable>
    <IdleSettings><StopOnIdleEnd>false</StopOnIdleEnd><RestartOnIdle>false</RestartOnIdle></IdleSettings>
    <Enabled>true</Enabled><Hidden>false</Hidden>
    <ExecutionTimeLimit>PT10M</ExecutionTimeLimit>
    <Priority>7</Priority>
  </Settings>
  <Actions Context="Author"><Exec>
    <Command>{escape(_pythonw())}</Command>
    <Arguments>"{escape(os.path.abspath(__file__))}"</Arguments>
    <WorkingDirectory>{escape(HERE)}</WorkingDirectory>
  </Exec></Actions>
</Task>"""
    path = os.path.join(ud.DATA_DIR, "fonuri_task.xml")
    try:
        with open(path, "w", encoding="utf-16") as f:
            f.write(xml)
    except OSError as e:
        _log(f"xml: {e}")
        return False
    ok = _run(["schtasks", "/Create", "/F", "/TN", TASK, "/XML", path]) == 0
    _log("ამოცანა შეიქმნა" if ok else "ამოცანა ვერ შეიქმნა")
    return ok


def remove_task():
    if ud.IS_WIN:
        if _run(["schtasks", "/Delete", "/F", "/TN", TASK]) == 0:
            _log("ამოცანა წაიშალა (შესამოწმებელი აღარაფერია)")


def pending(settings):
    it = settings.get("docflow_pending")
    now = time.time()
    return [x for x in (it if isinstance(it, list) else [])
            if isinstance(x, dict) and x.get("n") and now - float(x.get("t", now)) < EXPIRE_DAYS * 86400]


# ---------------------------------------------------------------- შემოწმება
def main():
    if app_running():
        return
    s = ud.load_settings()
    items = pending(s)
    if not items or s.get("docflow_round2", True) is False:
        remove_task()
        return
    import docflow
    profile = os.path.join(ud.DATA_DIR, "docflow_chrome")
    had_chrome = bool(docflow._port_from(profile))
    nums = [x["n"] for x in items]
    t0 = time.time()
    try:
        res = docflow.check_signed(profile, nums)
    finally:
        if not had_chrome:
            try:
                docflow.shutdown_hidden(profile)
            except Exception:
                pass
    s = ud.load_settings()                              # (შეიძლება შუალედში შეიცვალა)
    s["docflow_bg_last"] = {"t": time.time(), "ok": res is not None,
                            "signed": [n for n, ok in (res or {}).items() if ok]}
    ud.save_settings(s)
    _log(f"შემოწმდა {len(nums)} ({time.time() - t0:.0f} წმ): " + ("docflow მიუწვდომელია" if res is None else
                                                               ", ".join(f"{n}={'✔' if ok else '…'}" for n, ok in res.items())))
    if res and any(res.values()) and not app_running():
        import subprocess
        subprocess.Popen([_pythonw(), os.path.join(HERE, "app.py"), "--signed"], cwd=HERE, close_fds=True)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback
        _log(traceback.format_exc())
