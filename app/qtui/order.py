# -*- coding: utf-8 -*-
"""ბრძანების ეკრანი (კონფიგურაციის მოხსნა): დოკუმენტები → ავტომატური დამუშავება → შესამოწმებელი ფორმა →
Word-ის შაბლონი. ლოგიკა (შევსება, შემოწმება, შენახვის საქაღალდე) v60-ის Tk ინტერფეისის ზუსტი ასლია —
engine/render უცვლელია, ამიტომ დოკუმენტი იგივე გამოდის."""
import os
import re
import traceback

from PySide6.QtCore import QTimer, QVariantAnimation
from PySide6.QtGui import QColor, QPainter, QPalette
from PySide6.QtWidgets import QFileDialog, QGridLayout, QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

import engine
import render
import userdata as ud
from georgian import date_dmy, fix_symbols, parse_date

from . import palette as P
from .docs import DocsPanel
from .extras import BottomBanner, Picture, SideCrop, UndoRing
from .fields import ST, Check, Chip, ChoiceButton, ComboField, LineField, TextArea, set_status
from .lexadd import LexSlot
from .screens import StageScreen
from .widgets import Button, Card, Label, Line, ScrollArea, Surface, rrect
from .windows import ask_yes_no, show_error, show_info, show_warning
from .work import log_error

GROUPS = {
    "contract": ("ხელშეკრულება და ოქმი", "#2E6BD9", [
        ("contract_date", "ხელშეკრულების თარიღი"),
        ("contract_num", "ხელშეკრულების ნომერი  (ე-…)"),
        ("protocol_date", "ოქმის თარიღი"),
        ("protocol_num", "ოქმის ნომერი  (E-…)")]),
    "property": ("ქონება", "#0E9F8E", [
        ("address", "მისამართი"),
        ("area", "ფართობი, კვ.მ."),
        ("old_code", "თავდაპირველი საკადასტრო კოდი"),
        ("new_code", "ამჟამინდელი საკადასტრო კოდი")]),
    "app": ("განცხადება და წერილი", "#7A4FD6", [
        ("cover_date", "განცხადების თარიღი"),
        ("qn", "განცხადების ნომერი  (QN… ან …-61)"),
        ("letter_date", "ურბანული სააგენტოს წერილის თარიღი"),
        ("letter_num", "წერილის ნომერი")]),
    "registry": ("საჯარო რეესტრი", "#3C6E8F", [
        ("oblig_num", "განცხადების სარეგისტრაციო ნომერი  (88… / 89…)")]),
}
ALL_FIELDS = [(k, lbl) for g in GROUPS.values() for k, lbl in g[2]]
DATE_KEYS = {"contract_date", "protocol_date", "cover_date", "letter_date"}
MANUAL = "✎ ხელით"


class FormCard(Card):
    """ბარათი ფერადი ზოლით და სათაურით; header — სათაურის სტრიქონი, v — შიგთავსი."""

    def __init__(self, title, color, parent=None):
        super().__init__(parent, stripe=color)
        self.v = QVBoxLayout(self)
        self.v.setContentsMargins(15, 13, 15, 13)
        self.v.setSpacing(0)
        self.header = QHBoxLayout()
        self.header.setSpacing(10)
        self.header.addWidget(Label(title, color, pt=12, bold=True))
        self.header.addStretch(1)
        self.v.addLayout(self.header)


class _PreviewBox(QWidget):
    """პირების ცოცხალი გადახედვა — როგორ ჩაიწერება ბრძანებაში."""

    def __init__(self, parent=None):
        super().__init__(parent)
        v = QVBoxLayout(self)
        v.setContentsMargins(10, 6, 10, 6)
        self.label = Label("", P.NAVY, "#F2F6FD", wrap=True)
        v.addWidget(self.label)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillPath(rrect(self.rect(), 8), QColor(P.bg("#F2F6FD")))
        p.end()


class OrderScreen(StageScreen):
    UNDO_SEC = 10
    CLEAR_MS = 380

    def __init__(self, win, key="order"):
        self.extra = {}
        self.sources = {}
        self.filling = False
        self.gen = 0                 # ფაილების ნაკრების „ვერსია“ — მოძველებული შედეგი არ ჩაიწერება
        self.jobs = 0
        self.auto_addr = ""
        self.restore_manual = None
        self.clearing = False
        self.ring = None
        super().__init__(win, key)
        self.proc_timer = QTimer(self)
        self.proc_timer.setSingleShot(True)
        self.proc_timer.timeout.connect(self.process)
        self.reset_form()

    # ================================================================ აგება
    def head_extra(self, layout):
        layout.addSpacing(6)
        self.nc_btn = Button("ახალი ქეისი", self.new_case, "reset", bg=P.HEAD_BTN, active=P.HEAD_BTN_H, padx=12,
                             pady=6, outside=P.NAVY)
        layout.addWidget(self.nc_btn)

    def build_content(self, v, color):
        body = QHBoxLayout()
        body.setContentsMargins(14, 12, 14, 12)
        body.setSpacing(14)
        v.addLayout(body, 1)
        self.docs = DocsPanel(self.win, "ხელშეკრულება, ამონაწერები, თავფურცელი, წერილი, მინდობილობა",
                              "აირჩიეთ ქეისის დოკუმენტები", self.schedule_process)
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
        self.fields, self.chips, self.lex = {}, {}, None
        grid.addWidget(self._build_fee(), 0, 0, 1, 2)
        for card, row, col in ((self._group("contract"), 1, 0), (self._group("property"), 1, 1),
                               (self._group("app"), 2, 0)):
            card.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            grid.addWidget(card, row, col)
        column = QWidget()
        column.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        cl = QVBoxLayout(column)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(10)
        cl.addWidget(self._group("registry"))
        cl.addWidget(self._build_point2())
        cl.addStretch(1)
        grid.addWidget(column, 2, 1)
        grid.addWidget(self._build_persons(), 3, 0, 1, 2)
        grid.setRowStretch(4, 1)
        self.scroll = ScrollArea(form, P.BG)
        rl.addWidget(self.scroll)
        self.banner = BottomBanner(right, rl)           # გაფრთხილებები — ქვემოთ
        body.addWidget(right, 1)

        v.addWidget(Line())
        bottom = Surface(P.CARD)
        b = QHBoxLayout(bottom)
        b.setContentsMargins(16, 10, 16, 10)
        b.addStretch(1)
        self.btn_gen = Button("ბრძანების შექმნა", self.generate, bg=P.GREEN, active=P.GREEN_D, pt=12, bold=True,
                              padx=26, pady=10)
        b.addWidget(self.btn_gen)
        v.addWidget(bottom)

    def _build_fee(self):
        card = FormCard("საფასური", P.NAVY)
        self.fee_warn = Label("", "#B42318", pt=9, bold=True)
        card.header.insertWidget(1, self.fee_warn)
        card.v.addSpacing(8)
        row = QHBoxLayout()
        row.setSpacing(10)
        self.fee_btns = []
        for letter, label in render.FEES:
            b = ChoiceButton(f"{label}\n„{letter}“ ქვეპუნქტი", letter)
            b.clicked.connect(lambda _=False, x=letter: self._fee_clicked(x))
            row.addWidget(b)
            self.fee_btns.append(b)
        card.v.addLayout(row)
        return card

    def _group(self, key):
        title, color, fields = GROUPS[key]
        card = FormCard(title, color)
        for k, label in fields:
            card.v.addSpacing(8)
            card.v.addWidget(Label(label, P.MUTED, pt=9))
            card.v.addSpacing(1)
            holder = QWidget()
            row = QHBoxLayout(holder)
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(8)
            if k == "oblig_num":
                e = ComboField()
            else:
                e = LineField(expand=k == "address")
            chip = Chip()
            row.addWidget(e, 1 if k == "address" else 0)
            row.addWidget(chip)
            if k == "address":                      # ველი | სტატუსი | ლექსიკონის ხატულა
                self.lex = LexSlot(self.win, e, lambda: self.auto_addr)
                row.addWidget(self.lex.btn)
            else:
                row.addStretch(1)
            e.edited.connect(lambda kk=k: self._edited(kk))
            card.v.addWidget(holder)
            self.fields[k], self.chips[k] = e, chip
            if k == "contract_date":                # ხელნაწერი თარიღის სურათი — ველის გვერდით
                self.crop_side = SideCrop(card, holder,
                                          lambda ee=e, cc=chip: ee.width() + 8 + max(cc.width(), 90))
        card.v.addStretch(1)
        return card

    def _build_point2(self):
        card = FormCard("მე-2 პუნქტი  —  მისასვლელის პირობა", "#C2417A")
        card.v.addSpacing(8)
        self.cond_check = Check("ხელშეკრულებაში არის მისასვლელის პირობა")
        self.cond_check.toggled.connect(lambda _on: self._cond_toggle())
        card.v.addWidget(self.cond_check)
        card.v.addSpacing(4)
        row = QHBoxLayout()
        row.setSpacing(6)
        row.addWidget(Label("მისასვლელი ნაკვეთის ს.კ.:", P.MUTED, pt=9))
        self.cond_code = LineField()
        row.addWidget(self.cond_code)
        row.addStretch(1)
        card.v.addLayout(row)
        card.v.addSpacing(4)
        self.cond_info = Label("", P.MUTED, pt=9, wrap=True)
        card.v.addWidget(self.cond_info)
        return card

    def _build_persons(self):
        card = FormCard("განმცხადებელი / მესაკუთრეები / წარმომადგენელი", "#D9822B")
        card.v.addSpacing(8)
        card.v.addWidget(Label("სახელი გვარი ; პირადი ნომერი — თითო ხაზზე", P.MUTED, pt=9))
        card.v.addSpacing(2)
        self.persons = TextArea(3)
        self.persons.textChanged.connect(self.preview_persons)
        card.v.addWidget(self.persons)
        card.v.addSpacing(8)
        self.rep_check = Check("საქმეს ჰყავს წარმომადგენელი (მინდობილი პირი)")
        self.rep_check.clicked.connect(lambda _=False: self._rep_toggle())
        card.v.addWidget(self.rep_check)

        self.rep_row = QWidget()
        h = QHBoxLayout(self.rep_row)
        h.setContentsMargins(0, 4, 0, 0)
        h.setSpacing(6)
        h.addWidget(Label("სახელი გვარი:", P.MUTED, pt=9))
        self.rep_name = LineField(24)
        h.addWidget(self.rep_name)
        h.addSpacing(4)
        h.addWidget(Label("პირადი ნომერი:", P.MUTED, pt=9))
        self.rep_pn = LineField(13)
        h.addWidget(self.rep_pn)
        self.rep_cands = ComboField(27, readonly=True, pt=10)
        self.rep_cands.picked.connect(self._rep_pick)
        h.addWidget(self.rep_cands)
        h.addStretch(1)
        for e in (self.rep_name, self.rep_pn):
            e.textChanged.connect(lambda _t: self.preview_persons())
        card.v.addWidget(self.rep_row)
        self.rep_info = Label("", P.MUTED, pt=9)
        self.rep_info.setContentsMargins(0, 4, 0, 0)
        card.v.addWidget(self.rep_info)
        self.rep_crop = Picture()
        card.v.addWidget(self.rep_crop)
        card.v.addSpacing(10)
        self.preview_box = _PreviewBox()
        card.v.addWidget(self.preview_box)
        self.rep_row.hide()
        self.rep_info.hide()
        self.rep_crop.hide()
        return card

    # ================================================================ საფასური / მე-2 პუნქტი
    def fee(self):
        return next((b.value for b in self.fee_btns if b.isChecked()), "")

    def set_fee(self, value):
        for b in self.fee_btns:
            b.setChecked(b.value == value)

    def _fee_clicked(self, value):
        self.set_fee(value)
        self.fee_warn.setText("")

    def _cond_toggle(self):
        self.cond_code.setEnabled(self.cond_check.isChecked())

    # ================================================================ დამუშავება
    def schedule_process(self, delay=900):
        """ავტომატური დამუშავება: ფაილების დამატებიდან ~1 წამში (რამდენიმე ჩაგდება → ერთი დამუშავება)."""
        self.proc_timer.stop()
        self.gen += 1
        if self.docs.pending():
            return                               # ჯერ ყველა ფაილის ტიპი უნდა დადგინდეს
        if self.docs.files:
            self.proc_timer.start(delay)

    def process(self):
        self.proc_timer.stop()
        if not self.docs.files:
            return
        self.gen += 1
        gen = self.gen
        paths = self.docs.paths()
        kinds = {f["path"]: f["kind"] for f in self.docs.files}
        self.jobs += 1
        win = self.win

        def work():
            # ყოველთვის ვაბრუნებთ პასუხს (თუნდაც „skip“), რომ მთვლელი არ „გაიჭედოს“
            if gen != self.gen:                  # ამასობაში ფაილები შეიცვალა — ეს დამუშავება აღარ გვჭირდება
                win.after(0, self._job_finished)
                return
            try:
                fld, extra = engine.process(paths, kinds, log=lambda m: None)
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
            self._fill(fld, extra)

    def _failed(self, tb, gen):
        self._job_finished()
        if gen == self.gen:
            show_error(self.win, "შეცდომა", tb[-800:])

    def busy(self):
        return bool(self.jobs or self.proc_timer.isActive() or self.docs.pending())

    # ================================================================ ფორმა
    def _set_status(self, k, st, tip=""):
        n = len(self.sources.get(k, []))
        txt = {"ok": f"✔ {n} წყარო", "single": "⚠ 1 წყარო", "conflict": "⚠ განსხვავება",
               "missing": "✖ შეავსეთ", "manual": MANUAL, "empty": ""}[st]
        set_status(self.fields[k], self.chips[k], st, txt)
        self.chips[k].tip = tip

    def reset_form(self):
        self.filling = True
        self.sources = {}
        for k, e in self.fields.items():
            e.set_value("")
            self._set_status(k, "empty")
        self.fields["oblig_num"].set_values([])
        self.set_fee("")
        self.fee_warn.setText("")
        self.persons.setPlainText("")
        self.rep_check.setChecked(False)
        self.rep_name.set_value("")
        self.rep_pn.set_value("")
        self.rep_cands.set_values([])
        self.rep_cands.set_value("")
        self.rep_info.setText("")
        self.rep_crop.pm = None
        for e in (self.rep_name, self.rep_pn):
            e._tween.stop()
            e.set_fill("#FFFFFF")
        self.cond_check.setChecked(False)
        self.cond_code.set_value("")
        self.cond_info.setText("")
        self._cond_toggle()
        self.crop_side.clear()
        self.banner.hide_banner()
        self.extra = {}
        self.auto_addr = ""
        self.filling = False
        self._rep_toggle()

    def _manual_values(self):
        return {k: e.text() for k, e in self.fields.items() if self.chips[k].text == MANUAL}

    def _fill(self, fld, extra):
        fee = self.fee()
        manual = self._manual_values()               # ხელით შეცვლილი ველები ხელახალ დამუშავებაზე არ იკარგება
        manual.update(self.restore_manual or {})     # „დაბრუნება“ (ახალი ქეისის გაუქმება)
        self.restore_manual = None
        self.reset_form()
        self.set_fee(fee)
        self.filling = True
        self.extra = extra
        for k, f in fld.items():
            if k not in self.fields:
                continue
            value = fix_symbols(f.best() or "")
            if k == "address":
                self.auto_addr = value               # (ლექსიკონი: ხელით შესწორების ამოცნობა)
            self.fields[k].set_value(value)
            self.sources[k] = f.cands
            tip = "\n".join(f"{s}:  {v}" for v, s in f.cands) or "ვერცერთ დოკუმენტში ვერ მოიძებნა"
            self._set_status(k, f.status(), tip)
        self.fields["oblig_num"].set_values(extra.get("oblig_cands") or [])
        if self.fields["oblig_num"].text() and not extra.get("oblig_verified"):
            self._set_status("oblig_num", "conflict",
                             "ნომრით (ხელშეკრულება / საკუთრების მოწმობა) ვერ დადასტურდა.\n"
                             + "\n".join(f"{s}:  {v}" for v, s in fld["oblig_num"].cands))
            self.chips["oblig_num"].set_text("⚠ დაადასტურეთ", ST["conflict"][2])
        crop = extra.get("date_crop")
        if crop is not None:
            self.crop_side.show_crop(crop)
        self.cond_check.setChecked(bool(extra.get("cond")))
        self.cond_code.set_value(fld["cond_code"].best() or "")
        self.cond_info.setText("✓ პირობა ნაპოვნია" if extra.get("cond")
                               else "პირობა ვერ მოიძებნა — მე-2 პუნქტი ამოიშლება")
        self._cond_toggle()
        pc = extra.get("poa_cands") or []
        has_poa = bool(extra.get("has_poa"))
        self.rep_check.setChecked(has_poa)
        if pc:
            self.rep_name.set_value(pc[0][0])
            self.rep_pn.set_value(pc[0][1])
            self.rep_cands.set_values([f"{c[0]} ; {c[1]}" for c in pc])
            self.rep_cands.set_value(f"{pc[0][0]} ; {pc[0][1]}")
        if has_poa:
            for e in (self.rep_name, self.rep_pn):
                e.animate_fill([ST["single" if pc else "missing"][0]], 400)
            self.rep_info.setText("მინდობილობიდან — შეადარეთ სურათს" if pc
                                  else "მინდობილი პირი ვერ მოიძებნა — შეიყვანეთ ხელით")
        crop = extra.get("poa_crop")
        if crop is not None:
            try:
                self.rep_crop.set_image(crop, 900, 120)
            except Exception:
                log_error(traceback.format_exc())
                self.rep_crop.pm = None
        self.filling = False
        self._rep_toggle()
        warnings = extra.get("warnings") or []
        if warnings:
            self.banner.show_lines(warnings)
        for k, val in manual.items():
            self.fields[k].set_value(val)
            self._set_status(k, "manual", "შეცვლილია ხელით (ხელახალი დამუშავებისას შენარჩუნდა)")
        self.scroll.to_top()

    def _edited(self, key):
        if not self.filling:
            self._set_status(key, "manual", "შეცვლილია ხელით")

    # ================================================================ პირები
    def _rep_toggle(self):
        on = self.rep_check.isChecked()
        self.rep_row.setVisible(on)
        self.rep_cands.setVisible(on and bool(self.rep_cands.values))
        self.rep_info.setVisible(on and bool(self.rep_info.text()))
        self.rep_crop.setVisible(on and self.rep_crop.pm is not None)
        if on:
            default = self.extra.get("owners") or self.extra.get("applicants") or []
        else:
            default = self.extra.get("applicants") or self.extra.get("owners") or []
        self._set_persons(default)

    def _rep_pick(self, value):
        n, p = [x.strip() for x in value.split(";")]
        self.rep_name.set_value(n)
        self.rep_pn.set_value(p)

    def _set_persons(self, lst):
        self.persons.setPlainText("\n".join(f"{n} ; {p}" for n, p in lst))
        self.preview_persons()

    def get_persons(self):
        out = []
        for line in self.persons.toPlainText().splitlines():
            if not line.strip():
                continue
            parts = re.split(r"[;,\t]", line, maxsplit=1)
            name = parts[0].strip()
            pn = re.sub(r"\D", "", parts[1]) if len(parts) > 1 else ""
            m = re.search(r"(\d{9,11})\s*$", name)
            if not pn and m:
                pn = m.group(1)
                name = name[:m.start()].strip()
            out.append((name, pn))
        return out

    def _rep_value(self):
        if not self.rep_check.isChecked():
            return None
        return (self.rep_name.text().strip(), re.sub(r"\D", "", self.rep_pn.text()))

    def preview_persons(self):
        s = render.persons_phrase(self.get_persons(), self._rep_value())
        self.preview_box.label.setText(
            ("ბრძანებაში ჩაიწერება:  „…ასევე, " + s + " … განცხადებისა…“") if s else
            "აქ გამოჩნდება, როგორ ჩაიწერება პირები ბრძანებაში (ბრუნვაში).")

    # ================================================================ „ახალი ქეისი“ / „დაბრუნება“
    def new_case(self):
        if self.clearing:
            return
        snap = {"files": [(f["path"], f["kind"]) for f in self.docs.files], "fee": self.fee(),
                "manual": self._manual_values()}
        self.smooth_clear(lambda: (self._new_case(), self._offer_undo(snap)))

    def _restore_case(self, snap):
        self._new_case()
        self.restore_manual = dict(snap["manual"])
        self.set_fee(snap["fee"])
        self.docs.show_added(snap["files"])
        if self.docs.pending():
            for p, k in snap["files"]:
                if k == "pending":
                    self.docs._classify(p, 0)
        self.schedule_process(150)

    def _new_case(self):
        self.gen += 1
        self.proc_timer.stop()                   # ძველი ქეისის დაგეგმილი დამუშავება აღარ გაეშვას
        self.docs.clear()
        self.reset_form()

    def smooth_clear(self, then):
        """ჯერ ფორმა რბილად ადის თავში, შემდეგ შიგთავსი (ველები, ნიშნები, ფაილები, გადახედვა) ერთი საერთო
        ანიმაციით ქრება და მხოლოდ ამის შემდეგ სუფთავდება — „თავიდან ჩატვირთვის“ შეგრძნების გარეშე."""
        self.clearing = True
        self.banner.hide_banner()
        self.crop_side.clear()

        def fade():
            edits = [e for e in list(self.fields.values()) + [self.cond_code, self.rep_name, self.rep_pn]]
            edits = [e.edit if isinstance(e, ComboField) else e for e in edits]
            fills = [(w, w.fill) for w in list(self.fields.values()) + [self.rep_name, self.rep_pn]
                     if w.fill != "#FFFFFF"]
            for w, _ in fills:
                w._tween.stop()
            effects = self.docs.fade_effects()
            labels = [self.preview_box.label, self.cond_info, self.rep_info, self.persons]
            an = QVariantAnimation(self)
            an.setDuration(self.CLEAR_MS)
            an.setStartValue(0.0)
            an.setEndValue(1.0)

            def step(t):
                e = t * t * (3 - 2 * t)
                alpha = int(round(255 * (1 - e)))
                for w in edits + labels:
                    pal = w.palette()
                    for role in (QPalette.Text, QPalette.WindowText):
                        c = QColor(pal.color(role))
                        c.setAlpha(alpha)
                        pal.setColor(role, c)
                    w.setPalette(pal)
                for w, c0 in fills:
                    w.set_fill(P.mix(c0, "#FFFFFF", e))
                for chip in self.chips.values():
                    chip.alpha = 1 - e
                    chip.update()
                for eff in effects:
                    eff.setOpacity(1 - e)

            def finish():
                try:
                    then()
                except Exception:
                    log_error(traceback.format_exc())
                finally:
                    for w in edits + labels:      # ცარიელ ველებს ტექსტის ჩვეული ფერი უბრუნდება
                        w.retheme()
                    self.clearing = False
            an.valueChanged.connect(step)
            an.finished.connect(finish)
            an.start()

        if self.scroll.verticalScrollBar().value() > 1:
            self.scroll.scroll_to(0)

            def wait(n=0):
                if self.scroll.verticalScrollBar().value() <= 1 or n > 60:
                    self.scroll.to_top()
                    fade()
                else:
                    QTimer.singleShot(16, lambda: wait(n + 1))
            wait()
        else:
            fade()

    def _offer_undo(self, snap):
        """„ახალი ქეისის“ შემდეგ 10 წამით „დაბრუნება“. ღილაკი ადგილზე რჩება (უხილავი) — ზოლში არაფერი იძვრის."""
        self._end_undo(instant=True)
        if not snap["files"]:
            return

        def restore():
            self._end_undo()
            self._restore_case(snap)
        ring = UndoRing(self.head, self.nc_btn, self.UNDO_SEC, restore, self._end_undo, tip="ქეისის დაბრუნება")
        self.ring = ring
        self.nc_btn.setEnabled(False)
        self._fade_pair(self.nc_btn.set_alpha, ring.set_alpha)

    def _fade_pair(self, out_fn, in_fn, ms=320, done=None):
        an = QVariantAnimation(self)
        an.setDuration(ms * 2)
        an.setStartValue(0.0)
        an.setEndValue(2.0)

        def step(v):
            try:
                if v < 1:
                    out_fn(1 - v)
                else:
                    out_fn(0.0)
                    in_fn(v - 1)
            except RuntimeError:                 # რგოლი უკვე წაშლილია
                an.stop()
        an.valueChanged.connect(step)
        if done:
            an.finished.connect(done)
        an.start()
        self._pair = an

    def _end_undo(self, instant=False):
        ring, self.ring = self.ring, None
        if ring is None:
            return
        if getattr(self, "_pair", None) is not None:
            self._pair.stop()

        def gone():
            ring.hide()
            ring.deleteLater()
        self.nc_btn.setEnabled(True)
        if instant:
            gone()
            self.nc_btn.set_alpha(1.0)
        else:
            ring.timer.stop()
            self._fade_pair(ring.set_alpha, self.nc_btn.set_alpha, done=gone)

    # ================================================================ შექმნა
    def values(self):
        v = {k: self.fields[k].text() for k in self.fields}
        v["persons"] = self.get_persons()
        v["rep"] = self._rep_value()
        v["cond"] = self.cond_check.isChecked()
        v["cond_code"] = self.cond_code.text()
        v["fee"] = self.fee()
        return v

    def validate(self, v):
        probs = []
        for key, label in ALL_FIELDS:
            val = v[key].strip()
            if not val:
                probs.append(f"„{label}“ ცარიელია")
            elif key in DATE_KEYS and not parse_date(val):
                probs.append(f"„{label}“ — თარიღი ვერ ამოვიცანი (ფორმატი: 25.05.2026)")
        for name, pn in v["persons"]:
            if pn and len(pn) not in (9, 11):
                probs.append(f"{name}: პირადი ნომერი {len(pn)}-ნიშნაა")
        if not v["persons"]:
            probs.append("განმცხადებელი მითითებული არ არის")
        if (v["oblig_num"].strip() and self.extra and not self.extra.get("oblig_verified")
                and self.chips["oblig_num"].text != MANUAL):
            probs.append("სარეგისტრაციო ნომერი ხელშეკრულების/მოწმობის ნომრით ვერ დადასტურდა — გადაამოწმეთ ამონაწერში")
        if self.extra.get("has_poa") and not v["rep"]:
            probs.append("ჩაგდებულია მინდობილობა, მაგრამ „წარმომადგენელი“ მონიშნული არ არის")
        if v["rep"] and (not v["rep"][0] or len(v["rep"][1]) != 11):
            probs.append("წარმომადგენლის სახელი ან პირადი ნომერი (11 ციფრი) არასრულია")
        if v["cond"] and not engine.CAD_RE.fullmatch(render.num(v["cond_code"])):
            probs.append("მე-2 პუნქტის საკადასტრო კოდი არასწორია")
        for k in ("old_code", "new_code"):
            if v[k].strip() and not engine.CAD_RE.fullmatch(render.num(v[k])):
                probs.append(f"საკადასტრო კოდი „{v[k]}“ არასწორი ფორმატისაა")
        if v["oblig_num"].strip() and not re.fullmatch(r"8[89]\d{10}", v["oblig_num"].strip()):
            probs.append("სარეგისტრაციო ნომერი 88-ით ან 89-ით დაწყებული 12 ციფრი უნდა იყოს")
        return probs

    def _out_dir(self):
        """ხელშეკრულების საქაღალდიდან ერთი დონით ზემოთ → „4. სააგენტოს ბრძანება“."""
        contract = next((f["path"] for f in self.docs.files if f["kind"] == "contract"), None)
        if contract:
            cdir = os.path.dirname(ud.original_of(contract))
            parent = os.path.dirname(cdir)
            for base in (parent, cdir):
                try:
                    subs = sorted(e for e in os.listdir(base) if os.path.isdir(os.path.join(base, e)))
                except Exception:
                    continue
                for e in subs:
                    if re.match(r"^\s*4\s*[.)\-_ ]", e):
                        return os.path.join(base, e)
                for e in subs:
                    if "ბრძანებ" in e:
                        return os.path.join(base, e)
            return parent or cdir
        return self.win.settings.get("out_dir") or os.path.join(os.path.expanduser("~"), "Documents")

    def _ask_path(self, initial):
        path, _ = QFileDialog.getSaveFileName(self.win, "ბრძანების შენახვა", initial, "Word (*.docx)")
        if not path:
            return ""
        path = os.path.normpath(path)
        return path if os.path.splitext(path)[1] else path + ".docx"

    def generate(self):
        if self.busy():
            show_info(self.win, "ბრძანება", "დოკუმენტები ჯერ კიდევ მუშავდება — მოიცადეთ რამდენიმე წამი.")
            return
        v = self.values()
        if not v["fee"]:
            self.fee_warn.setText("◀ აირჩიეთ საფასური!")
            self.scroll.to_top()
            show_warning(self.win, "საფასური", "აირჩიეთ საფასური (უფასო / 100 / 200 / 400 / 800 ₾).")
            return
        probs = self.validate(v)
        if probs and not ask_yes_no(self.win, "გადაამოწმეთ", "ყურადღება:\n\n• " + "\n• ".join(probs) +
                                    "\n\nმაინც შევქმნა ბრძანება?"):
            return
        for k in DATE_KEYS:
            t = parse_date(v[k])
            if t:
                v[k] = date_dmy(t)
        safe = re.sub(r'[\\/:*?"<>|]', "_", f"ბრძანება - {v['old_code'] or 'ს.კ'}")
        path = self._ask_path(os.path.join(self._out_dir(), safe + ".docx"))
        if not path:
            return
        self.win.settings["out_dir"] = os.path.dirname(path)
        ud.save_settings(self.win.settings)
        try:
            render.render(ud.USER_TEMPLATE, path, v)
        except render.TemplateError as e:
            show_error(self.win, "შაბლონის შეცდომა",
                       "შაბლონში {{ }} ან {% %} ჩანაწერი დაზიანებულია (სავარაუდოდ რედაქტირებისას).\n\n"
                       f"დეტალები: {e}\n\nგაასწორეთ შაბლონი ან აღადგინეთ საწყისი შაბლონი.")
            return
        except PermissionError:
            show_error(self.win, "შეცდომა", "ფაილი ვერ შეინახა — შესაძლოა Word-ში უკვე ღიაა. დახურეთ და სცადეთ თავიდან.")
            return
        except Exception:
            log_error(traceback.format_exc())
            show_error(self.win, "შეცდომა", traceback.format_exc()[-800:])
            return
        ud.open_path(path)
