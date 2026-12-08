# -*- coding: utf-8 -*-
"""გენერაცია — გამშვები.

ინტერფეისი Qt-ზეა (qtui/). თუ PySide6 ვერ ჩაიტვირთა ახლახან განახლებულ კომპიუტერზე — ბრუნდება წინა
ვერსია. ეს ფაილი ყოველთვის „app.py“ რჩება: დესკტოპის ხატულა, ინსტალერი, განახლება და ფონური
შემოწმება მას უშვებს, განახლება კი ვერსიას აქედან კითხულობს."""
import json
import os
import sys

APP_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, APP_DIR)

import userdata as ud  # noqa: E402

VERSION = "64"


def test_copy():
    """საცდელი ასლი (update.json → სხვა შტო): არ ახლდება, არ ცვლის ხატულებს და დაგეგმილ ამოცანას —
    ძირითად პროგრამას, რომელსაც იგივე %APPDATA% აქვს, არ უნდა შეეხოს."""
    try:
        with open(os.path.join(APP_DIR, "update.json"), encoding="utf-8") as f:
            return (json.load(f).get("branch") or "main") != "main"
    except Exception:
        return False


ud.set_app_id()
if __name__ == "__main__":
    # ავტომატური განახლება: ჩამოტვირთული ახალი ვერსია, რომელიც დახურვისას ვერ დაყენდა — ახლა
    if not test_copy():
        try:
            import updater
            if updater.apply_staged():
                updater.relaunch()
                sys.exit(0)
            updater.install_crash_guard()      # ახალი ვერსია გაშვებისას ჩავარდა → ძველი ბრუნდება
        except Exception:
            pass
    # საჭირო ბიბლიოთეკები აკლია → თავად ინსტალირდება
    try:
        import installer
        installer.ensure()
    except Exception:
        pass


def _qt_failed(error):
    """PySide6 ვერ ჩაიტვირთა. ახლახან განახლებულ კომპიუტერზე ძველი ვერსია ბრუნდება (მუშაობა არ უნდა
    შეჩერდეს); სხვა შემთხვევაში — გასაგები შეტყობინება, რომ პროგრამა „უხმოდ“ არ გაითიშოს."""
    try:
        import updater
        updater._log(f"ინტერფეისი ვერ ჩაიტვირთა: {type(error).__name__}: {error}")
        if not test_copy() and updater.rollback_if_failed():
            updater.relaunch()
            return
    except Exception:
        pass
    if ud.IS_WIN:
        import ctypes
        ctypes.windll.user32.MessageBoxW(
            None, "პროგრამის ინტერფეისი ვერ ჩაიტვირთა. გადატვირთეთ კომპიუტერი; თუ განმეორდა, საჭიროა "
            "Windows 10 (1809 ან ახალი) და 64-ბიტიანი Python.\n\n" + f"{type(error).__name__}: {error}"[:300],
            "გენერაცია", 0x10)


def main():
    try:
        import faulthandler
        os.makedirs(ud.DATA_DIR, exist_ok=True)
        faulthandler.enable(open(os.path.join(ud.DATA_DIR, "crash.log"), "a"))   # „უხმო“ გათიშვის მიზეზი
    except Exception:
        pass
    try:
        import PySide6.QtWidgets  # noqa: F401
    except Exception as e:
        _qt_failed(e)
        return
    if not test_copy():
        try:
            import updater
            if updater.boot_guard():      # წინა გაშვება ფანჯრის გამოჩენამდე „უხმოდ“ გაითიშა
                updater.relaunch()
                return
        except Exception:
            pass
    for fn in (lambda: ud.cleanup_edited(min_age=86400), ud.prune_backups):
        try:
            fn()
        except Exception:
            pass
    from qtui import mainwin
    sys.exit(mainwin.run(VERSION, test_copy()))


if __name__ == "__main__":
    main()
