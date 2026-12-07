# -*- coding: utf-8 -*-
"""გენერაცია — გამშვები.

ინტერფეისი Qt-ზეა (qtui/). თუ PySide6 ვერ ჩაიტვირთა — ეშვება ძველი Tk ინტერფეისი (app_tk.py), ერთი
გაფრთხილებით. ეს ფაილი ყოველთვის „app.py“ რჩება: დესკტოპის ხატულა, ინსტალერი, განახლება და ფონური
შემოწმება მას უშვებს, განახლება კი ვერსიას აქედან კითხულობს."""
import json
import os
import sys

APP_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, APP_DIR)

import userdata as ud  # noqa: E402

VERSION = "60"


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


def _tk_fallback(reason):
    """PySide6 ვერ ჩაიტვირთა — ძველი ინტერფეისი. გაფრთხილება ერთხელ თითო ვერსიაზე."""
    try:
        s = ud.load_settings()
        if s.get("qt_fail_v") != VERSION:
            s["qt_fail_v"] = VERSION
            ud.save_settings(s)
            if ud.IS_WIN:
                import ctypes
                ctypes.windll.user32.MessageBoxW(
                    None, "ახალი ინტერფეისი ვერ ჩაიტვირთა — პროგრამა ძველი ინტერფეისით გაიხსნება.\n\n"
                    + reason[:300], "გენერაცია", 0x30)
    except Exception:
        pass
    import app_tk
    app_tk.main()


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
        _tk_fallback(f"{type(e).__name__}: {e}")
        return
    for fn in (lambda: ud.cleanup_edited(min_age=86400), ud.prune_backups):
        try:
            fn()
        except Exception:
            pass
    from qtui import mainwin
    sys.exit(mainwin.run(VERSION, test_copy()))


if __name__ == "__main__":
    main()
