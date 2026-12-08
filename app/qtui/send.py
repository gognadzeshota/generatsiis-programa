# -*- coding: utf-8 -*-
"""წერილი განმცხადებელს — ხელმოწერილი ბრძანების გაგზავნა (ბრძანება წერილის დანართია) და docflow-ში მომზადება.
ყველა მონაცემი ბრძანების PDF-იდან აიღება; თავფურცელი — არასავალდებულო. ლოგიკა v60-ის Tk ინტერფეისის ზუსტი
ასლია — engine/render/docflow უცვლელია."""
import os
import re
import threading
import time
import traceback

from PySide6.QtCore import QRectF, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import QColor, QFontMetrics, QPainter
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

import engine
import georgian
import render
import userdata as ud
from georgian import fix_symbols, parse_date

from . import icons
from . import palette as P
from . import winutil
from .case import MANUAL, CaseScreen, FormCard, PreviewBox, ask_docx_path
from .docflow_ui import DocflowProgress
from .docs import DocsPanel
from .extras import BottomBanner
from .fields import Chip, LineField, TextArea, set_status
from .stages import LETTER_COLOR, SEND_COLOR
from .widgets import Button, Label, Line, ScrollArea, Surface, font, rrect
from .windows import ask_yes_no, show_error, show_info, show_warning
from .work import log_error

SEND_FIELDS = {
    "order": ("ხელმოწერილი ბრძანება", SEND_COLOR, [("order_date", "ბრძანების თარიღი"),
                                                     ("order_num", "ბრძანების ნომერი  (ბ61.…)")]),
    "app": ("განცხადება", LETTER_COLOR, [("cover_date", "განცხადების თარიღი"),
                                          ("qn", "განცხადების ნომერი  (QN… ან …-61)")]),
}
DROP_COLORS = ("#FBEAF1", "#F7DCE8", "#EBB3CB", SEND_COLOR)
NO_ADDRESSEE = "—"


class _TimerBadge(QWidget):
    """docflow-ის დრო: რამდენ ხანში მოამზადა პროგრამამ. ადგილი დაჯავშნულია — გამოჩენა სხვა ღილაკებს არ ძრავს."""
    RUN = ("#EEF3FB", P.BLUE, "timer")
    OK = ("#E8F6EE", "#1E7A45", "check")
    FAIL = ("#FDECEC", "#B42318", "x")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(250, 40)
        self.text, self.style, self.alpha, self.tip = "", self.RUN, 0.0, ""
        self.f = font(9, True)
        self.an = None

    def _pill(self):
        w = QFontMetrics(self.f).horizontalAdvance(self.text) + 10 + 16 + 8 + 12
        h = QFontMetrics(self.f).height() + 10
        return QRectF(0, (self.height() - h) / 2, min(self.width(), w), h)

    def tip_at(self, pos):
        return self.tip if self.alpha > 0 and self._pill().contains(pos) else ""

    def fade(self, to, ms):
        if self.an is not None:
            self.an.stop()
        an = QVariantAnimation(self)
        an.setDuration(ms)
        an.setStartValue(float(self.alpha))
        an.setEndValue(float(to))
        an.valueChanged.connect(self._set_alpha)
        an.start()
        self.an = an

    def _set_alpha(self, v):
        self.alpha = v
        self.update()

    def paintEvent(self, e):
        if self.alpha <= 0 or not self.text:
            return
        bg, fg, icon = self.style
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setOpacity(self.alpha)
        r = self._pill()
        p.fillPath(rrect(r, 9), QColor(P.bg(bg)))
        color = P.fg(fg, bg)
        icons.draw(p, icon, 10, r.center().y() - 8, 16, color)
        p.setFont(self.f)
        p.setPen(QColor(color))
        p.drawText(r.adjusted(10 + 16 + 8, 0, 0, 0), Qt.AlignVCenter | Qt.AlignLeft, self.text)
        p.end()


def fmt_secs(sec):
    sec = int(round(sec))
    if sec < 60:
        return f"{sec} წამში"
    return f"{sec // 60} წთ {sec % 60:02d} წმ-ში"


class SendScreen(CaseScreen):
    def __init__(self, win, key="send"):
        self.result = None
        self.extra = {}
        self.gen = 0
        self.jobs = 0
        self.filling = False
        self.more_manual = False
        self.restore_manual = None
        self.restore_more = None
        self.tm = None                   # {"t0": დაწყება, "state": "run"|"done"|"fail", "secs": …}
        self.df_busy = False
        self.df_restart = False
        self.df_ready = None             # განცხადების ნომერი — docflow მზადაა, Chrome ეკრანს მიღმაა
        self.df_profile = None
        self.df_card = None
        self._revealing = False
        self._warming = False
        self._want = None
        self._searched = None
        self._warm_at = 0.0
        self._r2_on = False
        self._r2_an = None
        super().__init__(win, key)
        self.proc_timer = QTimer(self)
        self.proc_timer.setSingleShot(True)
        self.proc_timer.timeout.connect(self.process)
        self.tm_timer = QTimer(self)
        self.tm_timer.timeout.connect(self._tm_paint)
        self.watch_timer = QTimer(self)
        self.watch_timer.timeout.connect(self._df_watch)
        self.clear_fields()

    # ================================================================ აგება
    def build_content(self, v, color):
        body = QHBoxLayout()
        body.setContentsMargins(14, 12, 14, 12)
        body.setSpacing(14)
        v.addLayout(body, 1)
        self.docs = DocsPanel(self.win, "ხელმოწერილი ბრძანება, თავფურცელი", "ხელმოწერილი ბრძანება",
                              self.schedule, color=SEND_COLOR, drop_colors=DROP_COLORS)
        self.docs.on_classified = lambda kind: self._prewarm() if kind == "order" else None
        self.docs.on_edit = self._df_reset
        self.docs.setFixedWidth(350)
        body.addWidget(self.docs)

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        form = QWidget()
        grid = QGridLayout(form)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(10)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        self.fields, self.chips = {}, {}
        for col, key in enumerate(("order", "app")):
            title, ccolor, fields = SEND_FIELDS[key]
            card = FormCard(title, ccolor)
            card.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            for k, label in fields:
                card.v.addSpacing(8)
                card.v.addWidget(Label(label, P.MUTED, pt=9))
                card.v.addSpacing(1)
                row = QHBoxLayout()
                row.setSpacing(8)
                e = LineField()
                chip = Chip()
                row.addWidget(e)
                row.addWidget(chip)
                row.addStretch(1)
                e.edited.connect(lambda kk=k: self._edited(kk))
                e.textChanged.connect(lambda _t: self._preview())
                card.v.addLayout(row)
                self.fields[k], self.chips[k] = e, chip
            if key == "app":
                card.v.addSpacing(10)
                card.v.addWidget(Label("სხვა განცხადებები  (თარიღი ; ნომერი — თითო ხაზზე)", P.MUTED, pt=9,
                                       wrap=True))
                card.v.addSpacing(1)
                self.more = TextArea(3)
                self.more.setFixedWidth(QFontMetrics(self.more.font()).horizontalAdvance("0") * 34 + 16)
                self.more.textChanged.connect(self._more_changed)
                card.v.addWidget(self.more)
            card.v.addStretch(1)
            grid.addWidget(card, 0, col)
        # ადრესატი — ბრძანებიდან (ინფორმაციისთვის: წერილის რეგისტრაციისას ადრესატად მიეთითება)
        card = FormCard("ადრესატი", "#D9822B")
        card.v.addSpacing(6)
        self.addressee = Label(NO_ADDRESSEE, wrap=True)
        card.v.addWidget(self.addressee)
        grid.addWidget(card, 1, 0, 1, 2)
        card = FormCard("წერილის ტექსტი", P.NAVY)
        card.v.addSpacing(6)
        self.preview_box = PreviewBox()
        card.v.addWidget(self.preview_box)
        grid.addWidget(card, 2, 0, 1, 2)
        grid.setRowStretch(3, 1)
        self.scroll = ScrollArea(form, P.BG)
        rl.addWidget(self.scroll)
        self.banner = BottomBanner(right, rl)
        body.addWidget(right, 1)

        # ---------- ქვედა ზოლი
        v.addWidget(Line())
        bottom = Surface(P.CARD)
        b = QHBoxLayout(bottom)
        b.setContentsMargins(14, 10, 16, 10)
        b.setSpacing(0)
        self.tm_badge = _TimerBadge()
        b.addWidget(self.tm_badge)
        b.addSpacing(8)
        # ხელმოწერის მოლოდინში მყოფი განცხადებები — ჩანს მხოლოდ მაშინ, როცა სიაში რამეა
        self.r2_btn = Button("", self._r2_toggle, "clock", bg="#EAF1FD", active="#DCE6F6", fg=P.BLUE, pt=9,
                             bold=True, padx=12, pady=8)
        self.r2_btn.tip = "ხელმოწერის მოლოდინში მყოფი განცხადებები"
        self.r2_btn.hide()
        b.addWidget(self.r2_btn)
        b.addStretch(1)
        self.df_btn = Button("docflow-ში მომზადება", self.docflow, "upload", pt=12, bold=True, padx=20, pady=10)
        self.df_btn.tip = ("ხსნის docflow-ს ცალკე Chrome-ის ფანჯარაში, პოულობს განცხადებას, ირჩევს „თანხმობას“,\n"
                           "კომენტარში წერს წერილის ტექსტს და ურთავს ხელმოწერილ ბრძანებას.\n"
                           "გაგზავნას პროგრამა არ აკეთებს — შეამოწმეთ და „დაფიქსირება“ თავად დააჭირეთ.")
        b.addWidget(self.df_btn)
        self.df_again = Button("", self._docflow_again, "reset", bg="#2C4D78", active="#36598A", pt=12, bold=True,
                               padx=12, pady=10)
        self.df_again.tip = ("docflow-ში თავიდან მომზადება: Chrome ითიშება და თავიდან ირთვება\n"
                             "(იგივე, რაც პროგრამის დახურვა და ხელახლა გახსნა)")
        self.df_gap = QWidget()
        self.df_gap.setFixedWidth(12)
        self.df_gap.hide()
        self.df_again.hide()
        b.addWidget(self.df_gap)
        b.addWidget(self.df_again)
        b.addSpacing(16)
        self.btn_gen = Button("წერილის შექმნა", self.generate, bg=P.GREEN, active=P.GREEN_D, pt=12, bold=True,
                              padx=26, pady=10)
        b.addWidget(self.btn_gen)
        v.addWidget(bottom)

    def showEvent(self, e):
        super().showEvent(e)
        self.r2_show()

    # ================================================================ მეორე წრის ღილაკი
    def r2_show(self):
        """ღილაკი ჩანს მხოლოდ მაშინ, როცა სიაში რამე არის; გამოჩენა/გაქრობა — რბილად."""
        r2 = getattr(self.win, "round2", None)
        if r2 is None:
            return
        items = r2.items()
        pop = r2.popup if (r2.popup is not None and not r2.popup.closing) else None
        if not items and pop is not None and pop.stopped:
            return               # „დაბრუნება“ ჯერ შესაძლებელია — ღილაკი (ფანჯრის საყრდენი) რჩება
        if items:
            self.r2_btn.setText(f"ხელმოწერის მოლოდინი  ·  {len(items)}")
            self.r2_btn.updateGeometry()
        want = bool(items)
        if want == self._r2_on:
            return
        self._r2_on = want
        if self._r2_an is not None:
            self._r2_an.stop()
        if want and not self.r2_btn.isVisible():
            self.r2_btn.set_alpha(0.0)
            self.r2_btn.show()
        self.r2_btn.setEnabled(want)
        an = QVariantAnimation(self)
        an.setDuration(360 if want else 300)
        an.setStartValue(float(self.r2_btn.alpha))
        an.setEndValue(1.0 if want else 0.0)
        an.valueChanged.connect(self.r2_btn.set_alpha)
        if not want:
            an.finished.connect(lambda: None if self._r2_on else self.r2_btn.hide())
        an.start()
        self._r2_an = an

    def _r2_toggle(self):
        self.win.round2.toggle_popup(self.r2_btn)

    # ================================================================ docflow-ის დრო
    def _tm_start(self):
        self.tm = {"t0": time.perf_counter(), "state": "run"}
        self.tm_badge.style = _TimerBadge.RUN
        self.tm_badge.tip = "docflow-ის მომზადება მიმდინარეობს — დრო ითვლება ღილაკზე დაჭერიდან"
        self._tm_paint()
        self.tm_badge.fade(1.0, 360)
        self.tm_timer.start(1000)

    def _tm_paint(self):
        t = self.tm
        if not t:
            return
        sec = (t.get("secs") if t["state"] != "run" else time.perf_counter() - t["t0"]) or 0
        if t["state"] == "run":
            text = f"მზადდება  ·  {int(sec) // 60}:{int(sec) % 60:02d}"
        elif t["state"] == "done":
            text = f"მზადაა  ·  {fmt_secs(sec)}"
        else:
            text = f"შეწყდა  ·  {fmt_secs(sec)}"
        self.tm_badge.text = text
        self.tm_badge.update()

    def _tm_stop(self, ok):
        t = self.tm
        if not t or t["state"] != "run":
            return
        self.tm_timer.stop()
        t["secs"] = time.perf_counter() - t["t0"]
        t["state"] = "done" if ok else "fail"
        self.tm_badge.style = _TimerBadge.OK if ok else _TimerBadge.FAIL
        self.tm_badge.tip = (f"docflow-ში მომზადებას დასჭირდა {fmt_secs(t['secs'])[:-2]}\n"
                             "(„docflow-ში მომზადება“ ღილაკზე დაჭერიდან)") if ok else \
            "docflow-ის მომზადება ვერ დასრულდა"
        self._tm_paint()

    def _tm_hide(self):
        if not self.tm:
            return
        self.tm = None
        self.tm_timer.stop()
        self.tm_badge.fade(0.0, 300)

    # ================================================================ „ახალი ქეისი“ / „დაბრუნება“
    def _manual_values(self):
        return {k: e.text() for k, e in self.fields.items() if self.chips[k].text == MANUAL}

    def snapshot(self):
        files = [(f["path"], f["kind"]) for f in self.docs.files]
        return {"files": files, "has_files": bool(files), "manual": self._manual_values(),
                "more": self.more.toPlainText().strip() if self.more_manual else None}

    def before_clear(self):
        self.banner.hide_banner()

    def fade_items(self):
        labels = [self.addressee, self.preview_box.label, self.more]
        return list(self.fields.values()), list(self.chips.values()), labels, self.docs.fade_effects()

    def _new_case(self):
        self._df_reset()
        if self.tm and self.tm.get("state") != "run":
            self._tm_hide()                      # ახალ ქეისზე ძველი დრო აღარ ეკუთვნის
        self.gen += 1
        self.proc_timer.stop()
        self.docs.clear()
        self.result, self.extra = None, {}
        self.restore_manual = self.restore_more = None
        self.clear_fields()

    def _restore_case(self, snap):
        self._new_case()
        self.restore_manual = dict(snap["manual"])
        self.restore_more = snap["more"]
        self.docs.show_added(snap["files"])
        for p, k in snap["files"]:
            if k == "pending":
                self.docs._classify(p, 0)
        self.schedule(150)

    # ================================================================ დამუშავება
    def schedule(self, delay=900):
        self.proc_timer.stop()
        self.gen += 1
        if self.docs.pending():
            return
        self.proc_timer.start(delay)

    def process(self):
        self.proc_timer.stop()
        if not self.docs.files:
            self.result, self.extra = None, {}
            self.clear_fields()
            return
        gen = self.gen
        paths = self.docs.paths()
        kinds = {f["path"]: f["kind"] for f in self.docs.files}
        win = self.win
        self.jobs += 1

        def work():
            if gen != self.gen:
                win.after(0, self._job_finished)
                return
            try:
                fld, extra = engine.process_send(paths, kinds, log=lambda m: None)
            except Exception:
                tb = traceback.format_exc()
                log_error(tb)
                win.after(0, lambda: self._failed(tb, gen))
                return
            win.after(0, lambda: self._done(fld, extra, gen))
        win.worker.submit(work)

    def _job_finished(self):
        self.jobs = max(0, self.jobs - 1)

    def _done(self, fld, extra, gen):
        self._job_finished()
        if gen == self.gen:
            self.fill(fld, extra)

    def _failed(self, tb, gen):
        self._job_finished()
        if gen == self.gen:
            show_error(self.win, "შეცდომა", tb[-800:])

    def busy(self):
        return bool(self.jobs or self.proc_timer.isActive() or self.docs.pending())

    # ================================================================ ფორმა
    def _status(self, k, st, tip, n=0):
        txt = {"ok": f"✔ {n} წყარო", "single": "⚠ 1 წყარო", "conflict": "⚠ განსხვავება",
               "missing": "✖ შეავსეთ", "manual": MANUAL, "empty": ""}[st]
        set_status(self.fields[k], self.chips[k], st, txt)
        self.chips[k].tip = tip

    def _set_more(self, text):
        self.filling = True
        self.more.setPlainText(text)
        self.filling = False

    def clear_fields(self):
        for k, e in self.fields.items():
            e.set_value("")
            self._status(k, "empty", "")
        self._set_more("")
        self.more_manual = False
        self.addressee.setText(NO_ADDRESSEE)
        self.banner.hide_banner()
        self._preview()

    def fill(self, fld, extra):
        self.result, self.extra = fld, extra
        manual = self._manual_values()                 # ხელით შეცვლილი ველი არ იკარგება
        manual.update(self.restore_manual or {})       # „დაბრუნება“ (ახალი ქეისის გაუქმება)
        self.restore_manual = None
        more_manual = self.more.toPlainText().strip() if self.more_manual else None
        if more_manual is None:
            more_manual = self.restore_more
        self.restore_more = None
        for k, e in self.fields.items():
            f = fld[k]
            e.set_value(fix_symbols(f.best() or ""))
            tip = "\n".join(f"{s}:  {v}" for v, s in f.cands) or "ვერცერთ დოკუმენტში ვერ მოიძებნა"
            self._status(k, f.status(), tip, len(f.cands))
        self._set_more("\n".join(f"{d} ; {q}" for d, q in extra.get("apps", [])[1:]))
        self.more_manual = False
        for k, val in manual.items():
            self.fields[k].set_value(val)
            self._status(k, "manual", "შეცვლილია ხელით (ხელახალი დამუშავებისას შენარჩუნდა)")
        if more_manual is not None:
            self._set_more(more_manual)
            self.more_manual = True
        ap, code = extra.get("applicant"), extra.get("code")
        self.addressee.setText((ap or "ბრძანებაში ვერ ვიპოვე — ადრესატი მიუთითეთ რეგისტრაციისას.")
                               + (f"\nქონება: ს.კ.: {code}" if code else ""))
        warnings = extra.get("warnings", [])
        if warnings:
            self.banner.show_lines(warnings)
        else:
            self.banner.hide_banner()
        self._preview()
        self.scroll.to_top()
        num = render.num(self.fields["qn"].text()).replace(" ", "")
        if num and any(f["kind"] == "order" for f in self.docs.files):
            self._prewarm(num)                   # docflow-ში განცხადება ფონურად წინასწარ მოიძებნოს

    def _edited(self, key):
        self._status(key, "manual", "შეცვლილია ხელით")

    def _more_changed(self):
        if not self.filling:
            self.more_manual = True
        self._preview()

    # ================================================================ მნიშვნელობები / გადახედვა
    def apps(self):
        """[(თარიღი, QN)] — პირველი ძირითადი ველებიდან, დანარჩენი „სხვა განცხადებებიდან“."""
        out = [(self.fields["cover_date"].text().strip(), self.fields["qn"].text().strip())]
        for line in self.more.toPlainText().splitlines():
            if not line.strip():
                continue
            parts = [x.strip() for x in re.split(r"[;,\t]", line, maxsplit=1)]
            if len(parts) == 1:
                m = engine.APP_NUM_RE.search(line)
                parts = [line.replace(m.group(0), "").strip(), m.group(0)] if m else [line.strip(), ""]
            d, q = parts[0], parts[1]
            if parse_date(q) and not parse_date(d):          # „QN… ; თარიღი“ — შებრუნებული რიგი
                d, q = q, d
            out.append((d, q))
        return out

    def values(self):
        return {"apps": self.apps(), "order_date": self.fields["order_date"].text(),
                "order_num": self.fields["order_num"].text()}

    def _preview(self):
        if not hasattr(self, "preview_box") or not hasattr(self, "more") or len(self.fields) < 4:
            return                                   # ფორმა ჯერ შენდება
        try:
            c = render.build_send_context(self.values())
        except Exception:
            return
        others = c["სხვა_განცხადებები"]
        apps = f"{c['განცხადების_თარიღი'] or '…'} №{c['განცხადების_ნომერი'] or '…'}"
        for i, g in enumerate(others):
            apps += (" და " if i == len(others) - 1 else ", ") + f"{g['თარიღი']} №{g['ნომერი']}"
        word = "განცხადებების" if others else "განცხადების"
        self.preview_box.label.setText(
            f"თქვენი {apps} {word} შესაბამისად, გიგზავნით ქალაქ თბილისის მუნიციპალიტეტის სსიპ - "
            f"ქონების მართვის სააგენტოს {c['ბრძანების_თარიღი'] or '…'} №{c['ბრძანების_ნომერი'] or '…'} ბრძანებას.")

    # ================================================================ შექმნა
    def validate(self, v):
        probs = []
        od = parse_date(v["order_date"])
        if not od:
            probs.append("ბრძანების თარიღი ცარიელია ან არასწორია")
        on = render.num(v["order_num"])
        if not on:
            probs.append("ბრძანების ნომერი ცარიელია")
        elif not re.fullmatch(r"[ა-ჰ]\s*\d{1,3}\s*\.\s*\d{5,}", on):
            probs.append(f"ბრძანების ნომერი „{on}“ უჩვეულო ფორმატისაა (მოსალოდნელია მაგ. ბ61.01263234)")
        for i, (d, q) in enumerate(v["apps"], 1):
            nm = "განცხადების" if i == 1 else f"{georgian.ordinal(i)} განცხადების"
            if not parse_date(d):
                probs.append(f"{nm} თარიღი ცარიელია ან არასწორია")
            elif od and parse_date(d) > od:
                probs.append(f"{nm} თარიღი ბრძანების თარიღზე გვიანია — გადაამოწმეთ")
            qq = render.num(q).replace(" ", "")
            if not qq or engine.app_num(qq) != qq:
                probs.append(f"{nm} ნომერი ცარიელია ან უჩვეულო ფორმატისაა (მოსალოდნელია QN… ან …-61)")
        return probs

    def _order_path(self):
        return next((f["path"] for f in self.docs.files if f["kind"] == "order"), None)

    def _out_dir(self):
        """ბრძანების PDF-ის ქეისის საქაღალდე: თუ იქ არის „გაგზავნ…“/„განმცხადებ…“ ქვესაქაღალდე — ის,
        თორემ ბრძანების საქაღალდე; ბრძანების გარეშე — ბოლოს გამოყენებული/Documents."""
        order = self._order_path()
        if order:
            odir = os.path.dirname(ud.original_of(order))
            parent = os.path.dirname(odir)
            for base in (parent, odir):
                try:
                    subs = sorted(e for e in os.listdir(base) if os.path.isdir(os.path.join(base, e)))
                except Exception:
                    continue
                for e in subs:
                    if "გაგზავნ" in e or "განმცხადებ" in e:
                        return os.path.join(base, e)
            return odir
        return self.win.settings.get("send_out_dir") or os.path.join(os.path.expanduser("~"), "Documents")

    def generate(self):
        if self.busy():
            show_info(self.win, "წერილი", "დოკუმენტები ჯერ კიდევ მუშავდება — მოიცადეთ რამდენიმე წამი.")
            return
        v = self.values()
        probs = self.validate(v)
        if probs and not ask_yes_no(self.win, "გადაამოწმეთ",
                                    "ყურადღება:\n\n• " + "\n• ".join(probs) + "\n\nმაინც შევქმნა წერილი?"):
            return
        code = self.extra.get("code") or render.num(v["order_num"]) or "ბრძანება"
        safe = re.sub(r'[\\/:*?"<>|]', "_", f"წერილი განმცხადებელს - {code}")
        path = ask_docx_path(self.win, "წერილის შენახვა", os.path.join(self._out_dir(), safe + ".docx"))
        if not path:
            return
        self.win.settings["send_out_dir"] = os.path.dirname(path)
        ud.save_settings(self.win.settings)
        try:
            render.render_send(ud.user_tpl("send"), path, v)
        except render.TemplateError as e:
            show_error(self.win, "შაბლონის შეცდომა", "შაბლონში {{ }} ან {% %} ჩანაწერი დაზიანებულია.\n\n"
                       f"დეტალები: {e}\n\nგაასწორეთ შაბლონი ან აღადგინეთ საწყისი.")
            return
        except PermissionError:
            show_error(self.win, "შეცდომა", "ფაილი ვერ შეინახა — შესაძლოა Word-ში უკვე ღიაა. დახურეთ და სცადეთ თავიდან.")
            return
        except Exception:
            log_error(traceback.format_exc())
            show_error(self.win, "შეცდომა", traceback.format_exc()[-800:])
            return
        ud.open_path(path)

    # ================================================================ docflow
    def docflow(self, fresh=False):
        """docflow-ში მომზადება: რეზოლუცია „თანხმობა“ + კომენტარი (წერილის ტექსტი) + ბრძანება ფაილად.
        საბოლოო გაგზავნა („დაფიქსირება“) — მხოლოდ მომხმარებლის ხელით (იხ. docflow.py).
        fresh — Chrome ჯერ ითიშება და თავიდან ირთვება."""
        win = self.win
        if self.df_busy:
            show_info(win, "docflow", "docflow-ის მომზადება უკვე მიმდინარეობს — მოიცადეთ.")
            return
        if win.round2.busy:
            show_info(win, "docflow", "ახლა მეორე წრე მზადდება (უფროსმა ხელი მოაწერა) — მოიცადეთ რამდენიმე წამი.")
            return
        if self.df_ready:                      # უკვე მზადაა → ღილაკი Chrome-ს აჩენს (ხელახლა არ ავსებს)
            self._df_show()
            return
        if self.busy():
            show_info(win, "docflow", "დოკუმენტები ჯერ კიდევ მუშავდება — მოიცადეთ რამდენიმე წამი.")
            return
        order = self._order_path()
        if not order:
            show_warning(win, "docflow", "ხელმოწერილი ბრძანება (PDF) არ არის ჩაგდებული — ის კომენტარის ფაილად უნდა დაერთოს.")
            return
        if not order.lower().endswith(".pdf"):
            if not ask_yes_no(win, "docflow", f"ბრძანების ფაილი PDF არ არის:\n{os.path.basename(order)}\n\nმაინც დავურთო?"):
                return
        v = self.values()
        probs = self.validate(v)
        number = render.num(v["apps"][0][1]).replace(" ", "")
        if not number:
            show_warning(win, "docflow", "განცხადების ნომერი ცარიელია — docflow-ში ძებნა მის მიხედვით ხდება.")
            return
        try:
            text = render.send_text(ud.user_tpl("send"), v)
        except render.TemplateError as e:
            show_error(win, "შაბლონის შეცდომა", f"წერილის შაბლონი დაზიანებულია:\n\n{e}")
            return
        msg = (f"docflow-ში მოვამზადებ განცხადებას {number}:\n\n"
               f"•  რეზოლუცია: „თანხმობა“\n•  კომენტარი — წერილის ტექსტი:\n     „{text[:300]}{'…' if len(text) > 300 else ''}“\n"
               f"•  კომენტარის ფაილი: {os.path.basename(order)}\n\n")
        if len(v["apps"]) > 1:
            msg += f"⚠ წერილში {len(v['apps'])} განცხადებაა — docflow-ში ვავსებ მხოლოდ პირველს ({number}).\n\n"
        if probs:
            msg += "ყურადღება:\n•  " + "\n•  ".join(probs) + "\n\n"
        msg += ("ბრძანების ფაილი docflow-ზე მაშინვე აიტვირთება, მაგრამ განმცხადებელს არაფერი გაეგზავნება, "
                "სანამ თქვენ თავად არ დააჭერთ „დაფიქსირებას“.\n\n")
        if win.round2.enabled():
            msg += ("მეორე წრე: დაფიქსირების შემდეგ პროგრამა თავად შეამოწმებს, მოაწერა თუ არა უფროსმა ხელი "
                    "(ყვითელი სტრიქონი), და იგივეს მეორედ მოამზადებს — „დაფიქსირებას“ ისევ თქვენ დააჭერთ.\n\n")
        msg += ("Chrome ფონურად იმუშავებს — შეგიძლიათ პროგრამა ჩაკეცოთ. დასრულებისას შეგატყობინებთ "
                "და Chrome თავად გამოჩნდება.\n\nგავაგრძელო?")
        if not ask_yes_no(win, "docflow-ში მომზადება", msg):
            return
        self._df_start(number, text, order, bool(fresh))

    def _df_start(self, number, text, order, fresh=False):
        import docflow
        win = self.win
        profile = os.path.join(ud.DATA_DIR, "docflow_chrome")
        self.df_profile = profile
        win.used_docflow = True
        self.df_busy = True
        self.df_restart = False
        self._df_paint_button("docflow…", "clock", P.BLUE, P.BLUE_D)
        if not fresh or not self.tm or self.tm.get("state") != "run":
            self._tm_start()                     # („თავიდან“ — დრო გრძელდება, ახლიდან არ იწყება)
        if self.df_card is not None:
            self.df_card.close_card()
        card = self.df_card = DocflowProgress(win, number, docflow.STEPS)
        stop = threading.Event()
        card.on_stop = stop.set

        def restart():
            """„თავიდან“: მიმდინარე ცდა წყდება, Chrome ითიშება და მომზადება სუფთად იწყება."""
            if self.df_busy:
                self.df_restart = True
                stop.set()
                card.message("Chrome-ს თავიდან ვრთავ…")
                threading.Thread(target=lambda: docflow.restart_chrome(profile), daemon=True).start()
            else:
                card.close_card()
                self._df_start(number, text, order, fresh=True)
        card.on_restart = restart

        def done(rep):
            self._tm_stop(True)
            self.df_ready = number
            win.round2.add(number, text, order)
            card.done(rep, lambda: docflow.reveal(profile))

        def failed(err):
            self._tm_stop(False)
            card.failed(err, lambda: docflow.reveal(profile))

        def finished():
            self.df_busy = False
            self._df_button()
            win.round2.changed()
            if self.df_restart:                  # „თავიდან“ — ახალი, სუფთა ცდა
                self.df_restart = False
                card.close_card()
                self._df_start(number, text, order, fresh=True)

        def job():
            try:
                rep = docflow.fill(profile, number, text, order,
                                   log=lambda m: win.after(0, lambda m=m: card.message(m)),
                                   step=lambda i: win.after(0, lambda i=i: card.step(i)), stop=stop.is_set,
                                   refocus=lambda: win.after(0, lambda: winutil.refocus_app(win)), fresh=fresh,
                                   attach=win.settings.get("docflow_attach", True) is not False)
                win.after(0, lambda: done(rep))
            except docflow.DocflowError as e:
                if not self.df_restart:
                    win.after(0, lambda e=e: failed(str(e)))
            except Exception:
                tb = traceback.format_exc()
                log_error(tb)
                if not self.df_restart:
                    win.after(0, lambda: failed("მოულოდნელი შეცდომა (დეტალები errors.log-ში):\n" + tb[-500:]))
            finally:
                win.after(0, finished)
        threading.Thread(target=job, daemon=True).start()
        if not self.watch_timer.isActive():
            self.watch_timer.start(600)

    def _df_paint_button(self, text, icon, bg, active):
        b = self.df_btn
        b.setText(text)
        b.bg, b.active = bg, active
        b.set_icon_name(icon)

    def _df_button(self):
        """ძირითადი ღილაკი: მზადაა → „docflow-ის ნახვა“ (+ „↻“ ხელახლა), თორემ — „docflow-ში მომზადება“."""
        if self.df_busy:
            return
        ready = bool(self.df_ready)
        if ready:
            self._df_paint_button("docflow-ის ნახვა (მზადაა)", "open", P.GREEN, P.GREEN_D)
        else:
            self._df_paint_button("docflow-ში მომზადება", "upload", P.BLUE, P.BLUE_D)
        self.df_gap.setVisible(ready)
        self.df_again.setVisible(ready)

    def _df_reset(self):
        """ქეისი შეიცვალა (ახალი/წაშლილი ფაილი, ახალი ქეისი) — „ნახვა“ აღარ შეესაბამება."""
        if self.df_ready:
            self.df_ready = None
            self._df_button()

    def _docflow_again(self):
        self.df_ready = None
        self._df_button()
        self.docflow(fresh=True)

    def _df_show(self):
        """Chrome-ის ფანჯრის გამოჩენა (ეკრანს მიღმიდან) — ფონურ ნაკადში, რომ პროგრამა არ გაიყინოს."""
        import docflow
        prof, win = self.df_profile, self.win
        if not prof:
            return
        winutil.allow_any_foreground()

        def run():
            try:
                docflow.reveal(prof)
            except Exception:
                log_error(traceback.format_exc())
                win.after(0, self._df_reset)         # ფანჯარა დახურულია — ღილაკი ისევ „მომზადებაა“
        threading.Thread(target=run, daemon=True).start()

    def _df_watch(self):
        """ეკრანს მიღმა მყოფი Chrome-ის ხატულაზე (taskbar, Alt+Tab) დაჭერისას ფანჯარა უხილავად აქტიურდებოდა —
        ასეთ შემთხვევაში მას ეკრანზე გადმოვიტანთ. მუშაობის დროს არა."""
        try:
            if winutil.IS_WIN and not self.df_busy and self.df_profile and not self._revealing \
                    and winutil.far_offscreen_foreground():
                self._revealing = True
                self._df_show()
                QTimer.singleShot(3000, lambda: setattr(self, "_revealing", False))
        except Exception:
            pass

    def _prewarm(self, number=None):
        """ხელმოწერილი ბრძანება ჩაგდებულია → docflow-ს წინასწარ, ჩუმად ვამზადებთ (Chrome უხილავად იხსნება და
        შედის), რომ „docflow-ში მომზადება“ რამდენიმე წამში დასრულდეს. გამორთვა: "docflow_prewarm": false."""
        win = self.win
        if not ud.IS_WIN or self.df_busy or win.settings.get("docflow_prewarm", True) is False:
            return
        if number:
            self._want = number                  # ველების შევსების შემდეგ: განცხადებაც წინასწარ მოიძებნოს
        if self._warming:
            return                               # მიმდინარე მომზადება დასრულებისას ამ ნომერსაც მოძებნის
        want = self._want
        recent = time.time() - self._warm_at < 120
        if recent and (not want or want == self._searched):
            return
        import docflow
        prof = os.path.join(ud.DATA_DIR, "docflow_chrome")
        self.df_profile = prof
        win.used_docflow = True
        self._warming = True

        def run():
            ok = False
            try:
                for _ in range(2):               # ამასობაში ნომერი გამოჩნდა/შეიცვალა → კიდევ ერთხელ (მხოლოდ ძებნა)
                    num = self._want
                    ok = docflow.prewarm(prof, refocus=lambda: win.after(0, lambda: winutil.refocus_app(win)),
                                         number=num)
                    if ok and num:
                        self._searched = num
                    if not ok or self._want == num or self.df_busy:
                        break
            except Exception:
                log_error(traceback.format_exc())
            finally:
                self._warming = False
                if ok:
                    self._warm_at = time.time()
        threading.Thread(target=run, daemon=True).start()
