# -*- coding: utf-8 -*-
"""მთავარი ფანჯარა და პროგრამის სიცოცხლის ციკლი (გაშვება → დახურვა)."""
import os
import sys
import threading
import traceback

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QStackedWidget, QVBoxLayout, QWidget

import userdata as ud
import workdays

from . import palette as P
from . import winutil, work
from .docs import ProgressHub, apply_edit
from .findbar import FindBar
from .holidays import HolidaysDialog
from .home import HomeScreen
from .letter import LetterScreen
from .lexadd import refresh_address
from .lexicon_win import LexiconDialog
from .order import OrderScreen
from .pages import PageEditor
from .panel import ControlPanel
from .reminders_win import RemindersWindow
from .round2 import Round2
from .send import SendScreen
from .swap import SwapScreen
from .widgets import font, install_tooltips, retheme_tree
from .windows import ModernWindow, PopMenu, Toast, ask_yes_no, show_error, show_info
from .work import Worker, log_error

SCREEN_KEYS = ("letter", "order", "send", "swap")
SCREEN_CLASSES = {"letter": LetterScreen, "order": OrderScreen, "send": SendScreen, "swap": SwapScreen}


def title_bar(win):
    """Windows-ის სათაურის ზოლი მუქი/ღია, რეჟიმის მიხედვით."""
    if not ud.IS_WIN:
        return
    try:
        import ctypes
        from ctypes import wintypes
        hwnd = wintypes.HWND(int(win.winId()))
        val = ctypes.c_int(1 if P.is_dark() else 0)
        for attr in (20, 19):                 # DWMWA_USE_IMMERSIVE_DARK_MODE (Windows 10 20H1+ / ძველი 1809)
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(val), ctypes.sizeof(val)) == 0:
                break
        u = ctypes.windll.user32
        u.SetWindowPos(hwnd, None, 0, 0, 0, 0, 0x0020 | 0x0002 | 0x0001 | 0x0004 | 0x0010)
        # Windows 10 ზოლს ზოგჯერ მხოლოდ გააქტიურებისას ხატავს თავიდან
        u.GetForegroundWindow.restype = wintypes.HWND
        active = 1 if u.GetForegroundWindow() == hwnd.value else 0
        u.SendMessageW(hwnd, 0x0086, wintypes.WPARAM(1 - active), wintypes.LPARAM(0))
        u.SendMessageW(hwnd, 0x0086, wintypes.WPARAM(active), wintypes.LPARAM(0))
    except Exception:
        pass


class _Dispatcher(QObject):
    """ფონური ნაკადიდან მთავარ ნაკადში: after(ms, fn). ვიჯეტს ფონური ნაკადი პირდაპირ არასოდეს ეხება."""
    call = Signal(int, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.call.connect(self._run, Qt.QueuedConnection)

    def _run(self, ms, fn):
        QTimer.singleShot(ms, fn)


class MainWindow(QWidget):
    def __init__(self, version, test_copy=False):
        super().__init__()
        self._blank = winutil.IS_WIN        # ჯერ არ დახატულა — იხ. nativeEvent
        self.version, self.test_copy = version, test_copy
        self.restart = False
        self.panel = None
        self.rem_win = None
        self.lex_win = None
        self.editor = None
        self._closed = False
        self.used_docflow = False           # ამ სესიაში docflow-ის Chrome გამოვიყენეთ (დახურვისას ითიშება)
        self.round2 = None
        ud.ensure()
        self.settings = ud.load_settings()
        P.set_mode(self.settings.get("theme", "light"))
        workdays.apply(self.settings)          # ამოშლილი/დამატებული მუდმივი უქმე დღეები — ვადის დათვლამდე
        self._dispatch = _Dispatcher(self)
        work.VERSION[0] = version
        self.worker = Worker()                # ერთადერთი ფონური ნაკადი (OCR) — ყველა ეკრანისთვის
        self.progress = ProgressHub(self)
        self.lex_done = set()                 # ლექსიკონის შეთავაზებები, რომლებიც ამ სესიაში აღარ გამოჩნდება
        self.setWindowTitle("გენერაცია — Qt (საცდელი)" if test_copy else "გენერაცია")
        if os.path.exists(ud.ICON):
            self.setWindowIcon(QIcon(ud.ICON))
        self.setMinimumSize(1100, 640)
        self.resize(1360, 780)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        self.stack = QStackedWidget()
        v.addWidget(self.stack)
        self.home = HomeScreen(self)
        self.screens = {"home": self.home}
        for key in SCREEN_KEYS:
            self.screens[key] = SCREEN_CLASSES[key](self, key)
        for s in self.screens.values():
            self.stack.addWidget(s)
        self._stale = []                    # ეკრანები, რომლებიც რეჟიმის გადართვის შემდეგ ჯერ არ გადაღებილა
        self.findbar = FindBar(self)
        self.round2 = Round2(self)
        self.screens["send"].r2_show()
        self.home.refresh_reminders()
        self._minute = QTimer(self)
        self._minute.timeout.connect(self.home.refresh_reminders)     # შუაღამისას დღეები იცვლება
        self._minute.start(60000)
        title_bar(self)

    # ------------------------------------------------ პირველი კადრი
    def nativeEvent(self, kind, message):
        # მხოლოდ პირველ დახატვამდე: მერე უკვე დახატული ფანჯრის ფონით გადავსება თავად „ააციმციმებდა“
        if getattr(self, "_blank", False) and winutil.erase_background(message, P.bg(P.BG)):
            return True, 1
        return False, 0

    def showEvent(self, e):
        super().showEvent(e)
        if self._blank:
            QTimer.singleShot(500, lambda: setattr(self, "_blank", False))

    # ------------------------------------------------ საერთო
    def after(self, ms, fn):
        self._dispatch.call.emit(int(ms), fn)

    def show_screen(self, key):
        if key == "swap_send":
            show_info(self, "კორესპონდენცია — ბრძანების გაგზავნა",
                      "ეს ეკრანი მომდევნო განახლებაში დაემატება.\n\n"
                      "ამჟამად მზადაა „ბრძანება — მხარის ჩანაცვლების თაობაზე“.")
            return
        self.findbar.close_bar()
        self._retheme_screen(self.screens[key])
        self.stack.setCurrentWidget(self.screens[key])

    def toggle_theme(self):
        mode = "light" if P.is_dark() else "dark"
        self.settings["theme"] = mode
        ud.save_settings(self.settings)
        # ხილული ნაწილი ერთად იცვლება და ფანჯარა ერთ კადრში იხატება; დამალული ეკრანები — შემდეგ, სათითაოდ
        # (ყველა ერთად შევსებულ ქეისზე 100 მწმ-ს სცდებოდა)
        current = self.stack.currentWidget()
        self._stale = [s for s in self.screens.values() if s is not current]
        self.setUpdatesEnabled(False)
        try:
            P.set_mode(mode)
            self.home.theme_changed()
            retheme_tree(self, skip=self._stale)
        finally:
            self.setUpdatesEnabled(True)
        title_bar(self)
        QTimer.singleShot(120, self._retheme_next)

    def _retheme_screen(self, screen):
        if screen in self._stale:
            self._stale.remove(screen)
            retheme_tree(screen)

    def _retheme_next(self):
        if self._stale:
            self._retheme_screen(self._stale[0])
            QTimer.singleShot(40, self._retheme_next)

    def lexicon_changed(self):
        """ლექსიკონი შეიცვალა — მისამართიც და პირების ცოცხალი გადახედვაც მაშინვე ახლდება."""
        for s in self.screens.values():
            for form in getattr(s, "slots", None) or [s]:
                refresh_address(form)
            fn = getattr(s, "preview_persons", None)
            if fn is not None:
                fn()

    # ------------------------------------------------ მართვის პანელი / შეხსენებები
    def open_panel(self):
        if self.panel is not None and self.panel in ModernWindow.open_windows:
            self.panel.close_window()
            return
        self.panel = ControlPanel(self, self.home.panel_btn)

    def open_editor(self):
        """მთავარი ეკრანის „დოკუმენტის ცვლილება“ — ცარიელი რედაქტორი (ფაილები ჩაიგდება ან აირჩევა)."""
        if self.editor is None or self.editor not in ModernWindow.open_windows:
            self.editor = PageEditor(self, on_done=lambda out, origs, folder: apply_edit(self, out, origs, folder),
                                     in_case=False)

    def open_reminders(self):
        if self.rem_win is not None and self.rem_win in ModernWindow.open_windows:
            self.rem_win.close_window()
            return
        self.rem_win = RemindersWindow(self)

    def open_lexicon(self):
        if self.lex_win is None or self.lex_win not in ModernWindow.open_windows:
            self.lex_win = LexiconDialog(self)

    def holidays_dialog(self):
        HolidaysDialog(self)

    def holidays_changed(self):
        self.screens["letter"].recalc()

    def reminders_changed(self, skip=None):
        """შეხსენებები შეიცვალა — ზარის რიცხვი, „დღეს“ და (თუ ღიაა) შეხსენებების ფანჯარა."""
        self.home.refresh_reminders()
        w = self.rem_win
        if w is not None and w is not skip and w in ModernWindow.open_windows:
            w.refresh()

    def open_pending(self):
        self.round2.toggle_popup(self.home.panel_btn, "right")

    def pending_docflow(self):
        it = self.settings.get("docflow_pending")
        return [x for x in it if isinstance(x, dict) and x.get("n")] if isinstance(it, list) else []

    # ------------------------------------------------ შაბლონები
    def template_menu(self, keys):
        menu = PopMenu(self)
        for k in keys:
            menu.add_command(f"რედაქტირება: {ud.TEMPLATES[k][1]}", lambda k=k: self.edit_template(k), "edit", P.BLUE)
        menu.add_command("შაბლონების საქაღალდის გახსნა", lambda: ud.open_path(ud.DATA_DIR), "folder")
        menu.add_separator()
        for k in keys:
            menu.add_command(f"საწყისის აღდგენა: {ud.TEMPLATES[k][1]}…", lambda k=k: self.restore_template(k),
                             "undo", P.MUTED)
        menu.add_separator()
        menu.add_command("ბრუნვების ლექსიკონი…", self.open_lexicon, "lexicon")
        return menu

    def edit_template(self, key="order"):
        if not self.settings.get("tpl_help_shown"):
            show_info(self, "შაბლონის რედაქტირება",
                      "შაბლონი Word-ში გაიხსნება.\n\n"
                      "• ჩვეულებრივი ტექსტი შეცვალეთ თავისუფლად.\n"
                      "• {{ ორმაგ ფრჩხილებში }} ჩაწერილი სიტყვები ცვლადებია — ნუ შეცვლით.\n"
                      "  {%p … %} ხაზები (მაგ. მე-2 პუნქტი, წერილში — კონფიგურაციების ჩამონათვალი) ნუ წაშლით.\n"
                      "• შეინახეთ (Ctrl+S) და დახურეთ Word.\n\n"
                      "ამის შემდეგ ყველა ახალი დოკუმენტი შეცვლილი შაბლონით შეიქმნება.\n"
                      "თუ რამე აირია: შაბლონის მენიუ ▾ → „საწყისის აღდგენა“.")
            self.settings["tpl_help_shown"] = True
            ud.save_settings(self.settings)
        ud.open_path(ud.user_tpl(key))

    def restore_template(self, key="order"):
        if ask_yes_no(self, "საწყისი შაბლონი", f"დავაბრუნო საწყისი შაბლონი ({ud.TEMPLATES[key][1]})?\n\n"
                      "თქვენი ამჟამინდელი შაბლონის ასლი შეინახება შაბლონის საქაღალდეში."):
            try:
                b = ud.restore_default(key)
                show_info(self, "მზადაა", "საწყისი შაბლონი აღდგენილია.\nძველი ასლი: " + b)
            except OSError:
                show_error(self, "შეცდომა", "შაბლონი Word-შია ღია. დახურეთ და სცადეთ თავიდან.")

    # ------------------------------------------------ გაშვების შემოწმებები
    def startup_checks(self):
        if self.test_copy:
            return            # საცდელი ასლი: არც ხატულას ცვლის, არც ძირითადი პროგრამის პარამეტრებს
        try:
            if self.settings.get("tpl_checked_v") != self.version:
                import render
                for key in ud.TEMPLATES:
                    new = render.template_variables(ud.default_tpl(key)) or set()
                    mine = render.template_variables(ud.user_tpl(key))
                    if mine is not None and new - mine:
                        miss = ", ".join(sorted(new - mine))
                        if ask_yes_no(self, "შაბლონი", f"„{ud.TEMPLATES[key][1]}“ — პროგრამის ახალ ვერსიაში "
                                      "დაემატა ველ(ებ)ი:\n" + miss + "\n\nგამოვიყენო ახალი შაბლონი? (თქვენი "
                                      "შაბლონის ასლი შეინახება — საჭიროების შემთხვევაში თქვენი ცვლილებები მასში "
                                      "ხელახლა შეიტანეთ.)"):
                            try:
                                ud.restore_default(key)
                            except OSError:
                                show_error(self, "შაბლონი", "შაბლონი ვერ განახლდა — სავარაუდოდ Word-შია ღია.\n"
                                           "დახურეთ Word და გამოიყენეთ „საწყისის აღდგენა“ შაბლონის მენიუდან.")
                self.settings["tpl_checked_v"] = self.version
                ud.save_settings(self.settings)
            exe = ud._pythonw() if ud.IS_WIN else None
            no_lnk = ud.IS_WIN and not os.path.exists(os.path.join(ud.desktop_dir(), ud.SHORTCUT_NAME))
            if ud.IS_WIN and (no_lnk or self.settings.get("shortcut_v") != self.version
                              or self.settings.get("shortcut_exe") != exe):
                threading.Thread(target=lambda: ud.create_shortcut(force=True), daemon=True).start()
                self.settings["shortcut_v"] = self.version
                self.settings["shortcut_exe"] = exe
                ud.save_settings(self.settings)
        except Exception:
            log_error(traceback.format_exc())

    def start_updates(self):
        if self.test_copy:
            return
        try:
            import updater
            QTimer.singleShot(0, updater.booted)          # ფანჯარა გამოჩნდა და ციკლი მუშაობს
            QTimer.singleShot(4000, updater.mark_ok)

            def ready(v):
                def restart():
                    self.restart = True
                    self.close()
                Toast("✔  განახლება მზადაა", f"ვერსია {v} ჩამოიტვირთა და დაყენდება პროგრამის დახურვისას.\n"
                      "ახლავე გადატვირთვისას ეკრანზე შევსებული მონაცემები გასუფთავდება.", P.GREEN,
                      "გადატვირთვა ახლავე", restart, auto_close=25)
            updater.start_background(self, ready)
        except Exception:
            log_error(traceback.format_exc())

    # ------------------------------------------------ დახურვა
    def closeEvent(self, e):
        if self._closed:
            e.accept()
            return
        self._closed = True
        self.hide()
        for t in list(Toast.alive):
            t.hide()
        e.accept()
        QApplication.instance().quit()

    def shutdown(self):
        """ფანჯარა უკვე დამალულია — დახურვის საქმეები."""
        # დამალული (მომხმარებლისთვის უხილავი) Chrome ფონში არ უნდა დარჩეს. საცდელი ასლი მხოლოდ იმას თიშავს,
        # რაც თვითონ გამოიყენა — ძირითადი პროგრამის Chrome-ს არ ეხება
        if self.used_docflow or not self.test_copy:
            try:
                import docflow
                prof = os.path.join(ud.DATA_DIR, "docflow_chrome")
                t = threading.Thread(target=docflow.shutdown_hidden, args=(prof,), daemon=True)
                t.start()
                t.join(3)
            except Exception:
                log_error(traceback.format_exc())
        if not self.test_copy:
            # ხელმოწერის მოლოდინში მყოფი განცხადებები დახურვის შემდეგაც მოწმდება (fonuri.py)
            try:
                import fonuri
                s = ud.load_settings()
                if s.get("docflow_round2", True) is not False and self.pending_docflow():
                    fonuri.install_task(30)
                elif ud.IS_WIN:
                    fonuri.remove_task()
            except Exception:
                log_error(traceback.format_exc())
        try:
            if ud.edited_paths():
                import engine
                for p in ud.edited_paths():
                    engine.forget(p)
            ud.cleanup_edited()
        except Exception:
            log_error(traceback.format_exc())
        try:
            import fonuri
            fonuri.release_mutex()
            if not self.test_copy:
                import updater
                updater.apply_staged()
                if self.restart:
                    updater.relaunch()
        except Exception:
            log_error(traceback.format_exc())


def make_app():
    ud.set_app_id()                       # ამოცანების ზოლის ხატულა — ფანჯრის შექმნამდე
    app = QApplication.instance() or QApplication(sys.argv)
    app.setFont(font(10))
    app.setQuitOnLastWindowClosed(False)  # ბოლო შეტყობინების (Toast) დახურვამ პროგრამა არ უნდა გათიშოს
    install_tooltips(app)
    return app


def install_excepthook(win):
    previous = sys.excepthook
    busy = [False]

    def hook(et, ev, tb):
        text = "".join(traceback.format_exception(et, ev, tb))
        log_error(text)
        if busy[0] or not win.isVisible():
            previous(et, ev, tb)
            return
        busy[0] = True

        def tell():
            try:
                show_error(win, "შეცდომა", "მოხდა შეცდომა (დეტალები ჩაიწერა errors.log-ში):\n\n" + text[-700:])
            finally:
                busy[0] = False
        QTimer.singleShot(0, tell)
    sys.excepthook = hook


def create(version, test_copy=False):
    """აპი + ფანჯარა (გაზომვის ხელსაწყოც ამით ქმნის)."""
    app = make_app()
    try:
        import fonuri
        fonuri.hold_mutex()
    except Exception:
        pass
    win = MainWindow(version, test_copy)
    install_excepthook(win)
    return app, win


def run(version, test_copy=False):
    app, win = create(version, test_copy)
    win.showMaximized()
    QTimer.singleShot(600, win.startup_checks)
    win.start_updates()
    code = app.exec()
    win.shutdown()
    return code
