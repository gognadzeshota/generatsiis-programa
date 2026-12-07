# -*- coding: utf-8 -*-
"""საცდელი გაშვება ეკრანების შესამოწმებლად (დროებითი — ეტაპ 6-ში tools/ იშლება).

• docflow ყალბია: ნამდვილ საქმეთა სისტემაზე არაფერი იგზავნება და Chrome არ იხსნება; გამოძახებები იწერება
  _testdata\\docflow_calls.log-ში. განცხადების ნომერში „999“ → შეცდომის გზა, „777“ → „შედით docflow-ში“.
  ხელმოწერის შემოწმება: პირველად — ხელმოუწერელი, მეორედან — სიის პირველი ხელმოწერილია.
• მონაცემები — _testdata\\Brdzaneba: ნამდვილი პარამეტრები, შეხსენებები და მოლოდინის სია არ იცვლება;
  შაბლონები და ლექსიკონი ნამდვილი საქაღალდიდან კოპირდება."""
import os
import shutil
import sys
import time
import traceback
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "app"))
TEST = os.path.join(ROOT, "_testdata")


def prepare_data():
    real = os.environ.get("APPDATA", "")
    os.environ["APPDATA"] = TEST
    import userdata as ud
    os.environ["APPDATA"] = real          # Word და სხვა გარე პროგრამები ნამდვილ პარამეტრებს იყენებენ
    os.makedirs(ud.DATA_DIR, exist_ok=True)
    for name in [v[0] for v in ud.TEMPLATES.values()] + ["leksikoni.json"]:
        src, dst = os.path.join(real, "Brdzaneba", name), os.path.join(ud.DATA_DIR, name)
        if os.path.isfile(src) and not os.path.isfile(dst):
            shutil.copy2(src, dst)


def log(text):
    with open(os.path.join(TEST, "docflow_calls.log"), "a", encoding="utf-8") as f:
        f.write(time.strftime("%H:%M:%S  ") + text + "\n")


def fake_docflow():
    m = types.ModuleType("docflow")
    m.STEPS = ("Chrome-ის გახსნა", "docflow-ში შესვლა", "განცხადების ძებნა", "განცხადების გახსნა",
               "რეზოლუცია და კომენტარი", "ბრძანების მიმაგრება")

    class DocflowError(Exception):
        pass
    m.DocflowError = DocflowError
    checks = [0]

    def fill(profile, number, text, pdf_path, log=print, stop=None, attach=True, step=None, refocus=None,
             fresh=False, round2=False):
        globals_log(f"fill number={number} round2={round2} fresh={fresh} attach={attach} file={pdf_path}\n    {text}")
        for i, name in enumerate(m.STEPS):
            if stop and stop():
                raise DocflowError("მომზადება შეწყვეტილია.")
            if step:
                step(i)
            log(f"{name}…")
            if i == 1 and "777" in number:
                log("LOGIN:შედით docflow-ში გამოჩენილ Chrome-ის ფანჯარაში და პაროლის დამახსოვრება დაადასტურეთ.")
                time.sleep(6)
            if i == 2 and "999" in number:
                time.sleep(1.5)
                raise DocflowError(f"განცხადება {number} docflow-ში ვერ მოიძებნა.")
            time.sleep(1.5)
        return ("✔ საცდელი ანგარიში\n⚠ საცდელი გაფრთხილება: კომენტარის ველში უკვე იყო ტექსტი — შეამოწმეთ.\n"
                "⏱ სულ 9.0 წმ")

    def prewarm(profile, refocus=None, number=None):
        globals_log(f"prewarm number={number}")
        time.sleep(1)
        return True

    def check_signed(profile, numbers, refocus=None):
        checks[0] += 1
        globals_log(f"check_signed #{checks[0]} {numbers}")
        time.sleep(3)
        return {n: bool(checks[0] > 1 and i == 0) for i, n in enumerate(numbers)}

    m.fill, m.prewarm, m.check_signed = fill, prewarm, check_signed
    m.reveal = lambda profile: globals_log("reveal")
    m.restart_chrome = lambda profile: globals_log("restart_chrome")
    m.shutdown_hidden = lambda profile: globals_log("shutdown_hidden")
    m.is_hidden = lambda profile: True
    m._port_from = lambda profile: 1
    m._read_pid = lambda profile: None
    return m


globals_log = log

if __name__ == "__main__":
    try:
        os.makedirs(TEST, exist_ok=True)
        prepare_data()
        sys.modules["docflow"] = fake_docflow()      # პროგრამის ყველა „import docflow“ ამას მიიღებს
        from qtui import mainwin
        sys.exit(mainwin.run("60", True))
    except SystemExit:
        raise
    except Exception:
        with open(os.path.join(TEST, "start_error.txt"), "w", encoding="utf-8") as f:
            f.write(traceback.format_exc())
        raise
