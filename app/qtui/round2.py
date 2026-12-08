# -*- coding: utf-8 -*-
"""docflow — მეორე წრე და „ხელმოწერის მოლოდინი“.

პირველი წრის (თანხმობა + ტექსტი + ბრძანება) დაფიქსირების შემდეგ წერილი უფროსთან მიდის; ხელმოწერისას
docflow-ის „დოკუმენტებში“ ამ განცხადების სტრიქონი ყვითლდება და იგივე უნდა გაკეთდეს მეორედ.
პროგრამა განცხადებას „მოლოდინის“ სიაში ამატებს (settings.json → docflow_pending) და ყოველ ~1.5 წუთში
ფონურად ამოწმებს. ყვითელი სტრიქონი გამოჩნდა →
  • Chrome დამალულია/დახურულია → მეორე წრე ჩუმად მზადდება და შეტყობინება ამბობს „მზადაა“;
  • Chrome ეკრანზეა → მის ეკრანს არ ვეხებით: შეტყობინება „მოვამზადო?“.
„დაფიქსირება“ — ორივე წრეზე მხოლოდ მომხმარებელი. გამორთვა: settings.json-ში "docflow_round2": false."""
import os
import sys
import threading
import time
import traceback

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

import userdata as ud

from . import palette as P
from . import winutil
from .extras import UndoRing
from .widgets import Button, Label, Line
from .windows import ModernWindow, Toast, show_info
from .work import log_error

SIGNED_TITLE = "✍  დოკუმენტი ხელმოწერილია"
RED = "#B4232A"


class Round2:
    POLL_SEC = 90
    EXPIRE_DAYS = 14
    ASK_AGAIN_SEC = 900                  # „მოგვიანებით“/შეცდომა → ავტომატურად 15 წუთში ისევ

    def __init__(self, win):
        self.win = win
        self.busy = False                # მეორე წრე ახლა მზადდება
        self.checking = False
        self.asked = {}                  # ნომერი → დრო (ბოლოს ვკითხეთ/ვერ მომზადდა)
        self.last_check = None
        self.last_res = None             # ბოლო შედეგი: {ნომერი: ხელმოწერილია?} ან None (docflow მიუწვდომელი)
        self.popup = None
        self.profile = os.path.join(ud.DATA_DIR, "docflow_chrome")
        self.timer = QTimer(win)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self._tick)
        # საცდელი ასლი თავისით არ ამოწმებს: პარამეტრები ძირითად პროგრამასთან საერთოა და ორივე ერთად
        # დაიწყებდა მეორე წრეს („ახლავე შემოწმება“ მუშაობს)
        if ud.IS_WIN and not win.test_copy:
            # „--signed“ — პროგრამა ფონურმა შემოწმებამ გახსნა (ხელი მოეწერა): მაშინვე ვამოწმებთ
            self.timer.start(3000 if "--signed" in sys.argv else 15000)

    def enabled(self):
        return self.win.settings.get("docflow_round2", True) is not False

    # ------------------------------------------------ სია
    def items(self):
        return self.win.pending_docflow()

    def _save(self, items):
        self.win.settings["docflow_pending"] = items
        ud.save_settings(self.win.settings)
        self.changed()

    def changed(self):
        """სია ან შემოწმების მდგომარეობა შეიცვალა — ღილაკი და ღია ფანჯარა ახლდება."""
        try:
            if self.popup is not None and not self.popup.closing:
                self.popup.refresh()
            send = self.win.screens.get("send")
            if send is not None:
                send.r2_show()
        except Exception:
            log_error(traceback.format_exc())

    def add(self, number, text, order):
        if not self.enabled():
            return
        items = [x for x in self.items() if x["n"] != number]
        items.append({"n": number, "text": text, "order": order, "t": time.time()})
        self.asked.pop(number, None)
        self._save(items)

    def remove(self, number):
        self.asked.pop(number, None)
        self._save([x for x in self.items() if x["n"] != number])

    def restore(self, item):
        """„შეწყვეტის“ გაუქმება — ჩანაწერი ბრუნდება იგივე სახით (დამატების დროც)."""
        if not isinstance(item, dict) or not item.get("n"):
            return
        items = [x for x in self.items() if x["n"] != item["n"]]
        items.append(item)
        items.sort(key=lambda x: float(x.get("t", 0)))
        self._save(items)

    def toggle_popup(self, anchor, align="left"):
        if self.popup is not None and not self.popup.closing:
            self.popup.close_window()
            return
        self.popup = R2Popup(self.win, self, anchor, align)

    # ------------------------------------------------ შემოწმება
    def poll_sec(self):
        sec = self.win.settings.get("docflow_poll_sec", self.POLL_SEC)
        return max(30, sec if isinstance(sec, (int, float)) else self.POLL_SEC)

    def _tick(self):
        try:
            self.check()
        except Exception:
            log_error(traceback.format_exc())
        self.timer.start(int(self.poll_sec() * 1000))

    def _send(self):
        return self.win.screens["send"]

    def check(self, force=False):
        if not ud.IS_WIN or not self.enabled() or self.checking or self.busy or self._send().df_busy:
            return
        now = time.time()
        items = self.items()
        keep = [x for x in items if now - float(x.get("t", now)) < self.EXPIRE_DAYS * 86400]
        if len(keep) != len(items):
            self._save(keep)
        nums = [x["n"] for x in keep if force or now - self.asked.get(x["n"], 0) > self.ASK_AGAIN_SEC]
        if not nums:
            return
        import docflow
        self.checking = True
        self.win.used_docflow = True
        self.changed()                                   # ფანჯარაში „მოწმდება…“
        win = self.win

        def run():
            res = None
            try:
                res = docflow.check_signed(self.profile, nums,
                                           refocus=lambda: win.after(0, lambda: winutil.refocus_app(win)))
            except Exception:
                log_error(traceback.format_exc())
            finally:
                win.after(0, lambda: self._checked(res))
        threading.Thread(target=run, daemon=True).start()

    def _checked(self, res):
        self.checking = False
        self.last_check, self.last_res = time.time(), res
        self.changed()
        if res is None:
            return
        signed = [n for n, ok in res.items() if ok]
        if signed:
            self._signed(signed[0])          # დანარჩენი — შემდეგ შემოწმებაზე (ერთდროულად მხოლოდ ერთი)

    def _signed(self, number):
        import docflow
        it = next((x for x in self.items() if x["n"] == number), None)
        if not it or self.busy:
            return
        if not os.path.isfile(it.get("order", "")):
            self.remove(number)
            Toast(SIGNED_TITLE,
                  f"{number}: ხელმძღვანელმა განმცხადებლისთვის გასაგზავნ წერილს ხელი მოაწერა, თუმცა ბრძანების "
                  f"ფაილი ({os.path.basename(it.get('order', ''))}) აღარ მოიძებნა. მეორე წრე გთხოვთ, ხელით შეასრულოთ.",
                  "#D9822B")
            return
        winutil.flash(self.win)
        if not docflow._port_from(self.profile) or docflow.is_hidden(self.profile):
            Toast(SIGNED_TITLE,
                  f"{number}: ხელმძღვანელმა განმცხადებლისთვის გასაგზავნ წერილს ხელი მოაწერა. პროგრამა იწყებს "
                  "მეორე წრის მომზადებას: თანხმობის მონიშვნას, წერილის ტექსტის ჩასმასა და ბრძანების დართვას.",
                  P.BLUE, auto_close=12)
            self.run(it, interactive=False)
        else:
            self.asked[number] = time.time()
            Toast(SIGNED_TITLE,
                  f"{number}: ხელმძღვანელმა განმცხადებლისთვის გასაგზავნ წერილს ხელი მოაწერა. მოვამზადო მეორე წრე "
                  "(თანხმობის მონიშვნა, წერილის ტექსტის ჩასმა, ბრძანების დართვა)? „დაფიქსირებას“ თქვენ დააჭერთ.",
                  P.BLUE, "მომზადება", lambda: self.run(it, interactive=True))

    # ------------------------------------------------ მომზადება
    def run(self, it, interactive):
        import docflow
        win = self.win
        number = it["n"]
        if self.busy or self._send().df_busy:
            if interactive:
                winutil.bring_up(win)
                show_info(win, "docflow", "docflow ახლა დაკავებულია — სცადეთ რამდენიმე წამში.")
            return
        self.busy = True
        win.used_docflow = True
        self.changed()

        def reveal():
            winutil.allow_any_foreground()

            def go():
                try:
                    docflow.reveal(self.profile)
                except Exception:
                    log_error(traceback.format_exc())
            threading.Thread(target=go, daemon=True).start()

        def ok():
            self.busy = False
            self.remove(number)
            if interactive:
                reveal()
            else:
                Toast("✔  მეორე წრე მომზადებულია",
                      f"{number}: თანხმობა მონიშნულია, წერილის ტექსტი ჩასმულია, ბრძანება დართულია. გთხოვთ, "
                      "გადაამოწმოთ და „დაფიქსირებას“ თავად დააჭიროთ.", P.GREEN, "გახსნა", reveal, action_icon="open")

        def fail(err):
            self.busy = False
            self.asked[number] = time.time()
            self.changed()
            Toast("✖  მეორე წრე ვერ მომზადდა", f"{number}: {err[:160]}", RED, "ხელახლა",
                  lambda: self.run(it, interactive=True))

        def job():
            try:
                docflow.fill(self.profile, number, it.get("text", ""), it["order"], log=lambda m: None,
                             step=lambda i: None, refocus=lambda: win.after(0, lambda: winutil.refocus_app(win)),
                             round2=True, attach=win.settings.get("docflow_attach", True) is not False)
                win.after(0, ok)
            except docflow.DocflowError as e:
                win.after(0, lambda e=e: fail(str(e)))
            except Exception:
                log_error(traceback.format_exc())
                win.after(0, lambda: fail("მოულოდნელი შეცდომა (დეტალები errors.log-ში)"))
        threading.Thread(target=job, daemon=True).start()


class R2Popup(ModernWindow):
    """ხელმოწერის მოლოდინში მყოფი განცხადებები. თითოზე: ნომერი, როდის დაემატა, ბოლო შემოწმების შედეგი და
    „შეწყვეტა“ (10 წამი „დაბრუნება“). ქვემოთ: ბოლო შემოწმების დრო და „ახლავე შემოწმება“."""
    WIDTH = 440
    UNDO_SEC = 10

    def __init__(self, win, round2, anchor, align="left"):
        super().__init__(win, "ხელმოწერის მოლოდინი", "clock", P.BLUE, width=self.WIDTH, anchor=anchor,
                         align=align)
        self.r2 = round2
        self.stopped = {}              # ნომერი → (ჩანაწერი, როდის იწურება „დაბრუნება“)
        self.rows = []
        self.states = {}               # ნომერი → შედეგის წარწერა
        self._key = None
        inner = self.WIDTH - 34
        b = self.body_layout
        intro = Label("ხელმოწერისთანავე პროგრამა მეორე წრეს თავად მოამზადებს. პროგრამის დახურვის შემდეგაც "
                      "ამოწმებს — ყოველ 30 წუთში (ხელმოწერისას პროგრამა თავად გაიხსნება).", P.MUTED, pt=9, wrap=True)
        intro.setFixedWidth(inner)
        b.addWidget(intro)
        b.addSpacing(8)
        self.list = QVBoxLayout()
        self.list.setSpacing(6)
        b.addLayout(self.list)
        b.addSpacing(8)
        b.addWidget(Line())
        b.addSpacing(8)
        foot = QHBoxLayout()
        foot.setSpacing(8)
        self.when = Label("", P.MUTED, pt=9, wrap=True)
        foot.addWidget(self.when, 1)
        self.btn_check = Button("ახლავე შემოწმება", self._check_now, "search", padx=12, pady=6)
        self.btn_check.setFixedWidth(self.btn_check.sizeHint().width())
        self.when.setFixedWidth(inner - self.btn_check.width() - 8)
        foot.addWidget(self.btn_check)
        b.addLayout(foot)
        self.refresh()
        self.show_window()

    def refresh(self):
        if self.closing:
            return
        items = self.r2.items()
        live = {x["n"] for x in items}
        for n in list(self.stopped):                 # სხვა გზით დაბრუნებული ჩანაწერი
            if n in live:
                del self.stopped[n]
        every = items + [it for it, _until in self.stopped.values()]
        every.sort(key=lambda x: float(x.get("t", 0)))               # შეწყვეტილი ადგილზე რჩება
        key = tuple(x["n"] for x in every) + ("|",) + tuple(sorted(self.stopped))
        if key != self._key:                         # სტრიქონები მხოლოდ შემადგენლობის ცვლისას შენდება
            self._key = key
            for w in self.rows:
                w.hide()
                self.list.removeWidget(w)
                w.deleteLater()
            self.rows, self.states = [], {}
            for it in every:
                self._add_row(self._row(it, it["n"] in self.stopped))
            if not every:
                self._add_row(Label("სია ცარიელია — შესამოწმებელი განცხადება აღარ არის.", P.MUTED, pt=9))
        res = self.r2.last_res or {}
        for n, st in self.states.items():
            if self.r2.checking:
                st.set_color(P.MUTED)
                st.setText("მოწმდება…")
            elif n in res:
                st.set_color(P.GREEN if res[n] else P.MUTED)
                st.setText("ხელმოწერილია ✔" if res[n] else "ჯერ ხელმოუწერელია")
        bg = self.win.settings.get("docflow_bg_last")
        bg = bg if isinstance(bg, dict) else {}
        if self.r2.checking:
            t = "docflow-ში მოწმდება…"
        elif not self.r2.last_check and bg.get("t"):
            t = "ბოლო შემოწმება (პროგრამა დახურული იყო): " + time.strftime("%d.%m %H:%M", time.localtime(bg["t"]))
        elif self.r2.last_check:
            t = "ბოლო შემოწმება: " + time.strftime("%H:%M", time.localtime(self.r2.last_check))
            if self.r2.last_res is None:
                t += "\ndocflow მიუწვდომელი იყო — ცოტა ხანში ისევ შევამოწმებ"
        else:
            t = f"მოწმდება ავტომატურად, ყოველ {self.r2.poll_sec() / 60:g} წუთში"
        self.when.setText(t)
        self.btn_check.setEnabled(not (self.r2.checking or self.r2.busy or not items))
        self.btn_check.setText("მოწმდება…" if self.r2.checking else "ახლავე შემოწმება")
        self.btn_check.update()
        if self.isVisible():
            QTimer.singleShot(0, lambda: None if self.closing else self._place())

    def _add_row(self, w):
        self.list.addWidget(w)
        self.rows.append(w)
        w.show()

    def _row(self, item, stopped):
        n = item["n"]
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(8)
        left = QVBoxLayout()
        left.setSpacing(0)
        left.addWidget(Label(n, P.MUTED if stopped else P.TEXT, pt=11))
        if stopped:
            left.addWidget(Label("შემოწმება შეწყდა", "#B42318", pt=9))
            h.addLayout(left, 1)
            remaining = max(0.1, self.stopped[n][1] - time.time())
            ring = UndoRing(row, None, remaining, lambda: self._undo(n), lambda: self._expired(n),
                            tip="შემოწმების დაბრუნება", total=self.UNDO_SEC,
                            colors=(P.bg("#D5DCE6"), P.fg(P.BLUE, P.CARD), P.fg(P.BLUE, P.CARD)))
            ring.set_alpha(1.0)
            h.addWidget(ring, 0)
            return row
        sub = QHBoxLayout()
        sub.setSpacing(0)
        t = item.get("t")
        added = "დაემატა " + time.strftime("%d.%m %H:%M", time.localtime(float(t))) + "  ·  " if t else ""
        sub.addWidget(Label(added, P.MUTED, pt=9))
        state = Label("ჯერ არ შემოწმებულა", P.MUTED, pt=9)
        sub.addWidget(state)
        sub.addStretch(1)
        left.addLayout(sub)
        h.addLayout(left, 1)
        stop = Button("შეწყვეტა", lambda: self._stop(n), "x", bg="#F3F5F9", active="#FBE4E4", fg="#B42318",
                      padx=10, pady=5)
        stop.tip = "ამ განცხადების შემოწმება წყდება — მეორე წრეს ხელით გააკეთებთ"
        h.addWidget(stop)
        self.states[n] = state
        return row

    # ------------------------------------------------ შეწყვეტა / დაბრუნება
    def _stop(self, n):
        item = next((x for x in self.r2.items() if x["n"] == n), None)
        if item is None:
            return
        self.stopped[n] = (item, time.time() + self.UNDO_SEC)
        self.r2.remove(n)                                      # → changed() → refresh()

    def _undo(self, n):
        item = self.stopped.pop(n, (None, 0))[0]
        if item:
            self.r2.restore(item)

    def _expired(self, n):
        if self.closing:
            return
        self.stopped.pop(n, None)
        self.refresh()
        if not self.r2.items() and not self.stopped:           # ბოლო ჩანაწერიც მოიხსნა — ფანჯარა იხურება
            QTimer.singleShot(900, self.close_window)
        self.r2.changed()

    def _check_now(self):
        self.r2.check(force=True)
        self.refresh()

    def close_window(self, result=None, instant=False):
        if self.closing:
            return
        self.stopped.clear()                       # დაბრუნების ვადა ჯერ არ გასულა — შეწყვეტა საბოლოოა
        super().close_window(result, instant)
        self.r2.changed()
