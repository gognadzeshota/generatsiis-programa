# -*- coding: utf-8 -*-
"""წერილი ურბანულ სააგენტოში: თითო კონფიგურაცია — თავისი დოკუმენტები და ველები (Slot); საერთო ბარათში —
საფასური, განცხადება, ამჟამინდელი ს.კ. და პასუხის ვადა. ლოგიკა v60-ის Tk ინტერფეისის ზუსტი ასლია —
engine/render/workdays უცვლელია, ამიტომ წერილი იგივე გამოდის."""
import datetime as _dt
import os
import re
import traceback

from PySide6.QtCore import QEvent, QRectF, QTimer
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import QGraphicsOpacityEffect, QGridLayout, QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

import engine
import georgian
import reminders
import render
import userdata as ud
import workdays
from georgian import fix_symbols, parse_date

from . import palette as P
from .case import MANUAL, CaseScreen, FormCard, ask_docx_path
from .codes import CodesField, CodesPopover
from .docs import DocsPanel, case_folder
from .extras import BottomBanner, SideCrop
from .fields import ST, Chip, ChoiceButton, LineField, set_status
from .lexadd import LexSlot
from .stages import LETTER_COLOR
from .widgets import Button, Label, Line, ScrollArea, Surface, font
from .windows import ask_yes_no, show_error, show_info, show_warning
from .work import log_error

SLOT_FIELDS = [
    ("contract_date", "ხელშეკრულების თარიღი"),
    ("contract_num", "ხელშეკრულების ნომერი  (ე-…)"),
    ("address", "მისამართი"),
    ("area", "ფართობი, კვ.მ."),
    ("old_code", "თავდაპირველი საკადასტრო კოდი"),
]
SHARED_FIELDS = [
    ("cover_date", "განცხადების თარიღი"),
    ("qn", "განცხადების ნომერი  (QN… ან …-61)"),
    ("new_code", "ამჟამინდელი საკადასტრო კოდი"),
]
DROP_COLORS = ("#F2ECFD", "#E7DDFB", "#C9B6F2", LETTER_COLOR)
SHARED_STATUS = {"ok": "✔ დადასტურდა", "single": "⚠ 1 წყარო", "conflict": "⚠ განსხვავება",
                 "missing": "✖ შეავსეთ", "manual": MANUAL, "empty": ""}


class Slot(FormCard):
    """ერთი კონფიგურაცია = ერთი ხელშეკრულება (+ ძველი/ახალი ამონაწერი, განცხადება)."""

    def __init__(self, view, idx):
        super().__init__(f"კონფიგურაცია №{idx}", LETTER_COLOR)
        self.view, self.win, self.idx = view, view.win, idx
        self.gen = 0
        self.result = None
        self.warn_list = []                  # გაფრთხილებები ეკრანის ქვედა ყვითელ ზოლში ჩანს
        self.auto_addr = ""
        self.restore_manual = None
        self.dead = False
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.process)

        self.rm = Button("წაშლა", lambda: view.remove_slot(self), "x", bg=P.CARD, active="#FDECEC", fg="#B0B8C4",
                         pt=9, padx=8, pady=2)
        self.header.addWidget(self.rm)

        row = QHBoxLayout()
        row.setSpacing(16)
        self.docs = DocsPanel(self.win, "ხელშეკრულება, ამონაწერები, თავფურცელი",
                              f"კონფიგურაცია №{idx} — დოკუმენტები", self.schedule, color=LETTER_COLOR,
                              embedded=True, drop_colors=DROP_COLORS)
        self.docs.setFixedWidth(320)
        row.addWidget(self.docs)
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(0)
        self.fields, self.chips = {}, {}
        for k, label in SLOT_FIELDS:
            rl.addSpacing(6)
            rl.addWidget(Label(label, P.MUTED, pt=9))
            rl.addSpacing(1)
            holder = QWidget()
            h = QHBoxLayout(holder)
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(8)
            e = LineField(expand=k == "address")
            chip = Chip()
            h.addWidget(e, 1 if k == "address" else 0)
            h.addWidget(chip)
            if k == "address":                      # ველი | სტატუსი | ლექსიკონის ხატულა
                self.lex = LexSlot(self.win, e, lambda: self.auto_addr)
                h.addWidget(self.lex.btn)
            else:
                h.addStretch(1)
            e.edited.connect(lambda kk=k: self._edited(kk))
            rl.addWidget(holder)
            self.fields[k], self.chips[k] = e, chip
            if k == "contract_date":                # ხელნაწერი თარიღის სურათი — ველის გვერდით
                self.crop = SideCrop(self, holder, lambda ee=e, cc=chip: ee.width() + 8 + max(cc.width(), 90))
        rl.addStretch(1)
        row.addWidget(right, 1)
        self.v.addLayout(row)

    def renumber(self, idx):
        self.idx = idx
        self.title_label.setText(f"კონფიგურაცია №{idx}")
        self.docs.dialog_title = f"კონფიგურაცია №{idx} — დოკუმენტები"

    def values(self):
        return {k: e.text() for k, e in self.fields.items()}

    def manual_values(self):
        return {k: e.text() for k, e in self.fields.items() if self.chips[k].text == MANUAL}

    def busy(self):
        return self.timer.isActive() or self.docs.pending()

    def reset(self):
        """„ახალი ქეისი“: კონფიგურაცია ადგილზე სუფთავდება (ეკრანი თავიდან არ შენდება)."""
        self.gen += 1
        self.timer.stop()
        self.docs.clear()
        self.result = None
        self.restore_manual = None
        self.clear_fields()

    def dispose(self):
        """წაშლა: დაგეგმილი დამუშავება უქმდება, მიმდინარე შედეგი აღარ ჩაიწერება."""
        self.dead = True
        self.gen += 1
        self.timer.stop()
        self.docs.dispose()
        self.crop.clear()
        self.hide()
        self.deleteLater()

    # ------------------------------------------------ დამუშავება
    def schedule(self, delay=900):
        """რამდენიმე ჩაგდება ზედიზედ → ერთი დამუშავება (ბოლო ჩაგდებიდან ~1 წამში)."""
        if self.dead:
            return
        self.timer.stop()
        self.gen += 1
        if self.docs.pending():
            return
        self.timer.start(delay)

    def process(self):
        self.timer.stop()
        if self.dead:
            return
        if not self.docs.files:
            self.result = None
            self.clear_fields()
            self.view.refresh_shared()
            return
        gen = self.gen
        paths = self.docs.paths()
        kinds = {f["path"]: f["kind"] for f in self.docs.files}
        view, win = self.view, self.win
        view.jobs += 1

        def work():
            if gen != self.gen or self.dead:
                win.after(0, view.job_finished)
                return
            try:
                fld, extra = engine.process(paths, kinds, log=lambda m: None, purpose="letter")
            except Exception:
                tb = traceback.format_exc()
                log_error(tb)
                win.after(0, lambda: self._failed(tb, gen))
                return
            win.after(0, lambda: self._done(fld, extra, gen))
        win.worker.submit(work)

    def _done(self, fld, extra, gen):
        self.view.job_finished()
        if gen == self.gen and not self.dead:
            self.fill_fields(fld, extra)

    def _failed(self, tb, gen):
        self.view.job_finished()
        if gen == self.gen and not self.dead:
            show_error(self.win, "შეცდომა", tb[-800:])

    # ------------------------------------------------ ფორმა
    def _status(self, k, st, tip, n=0):
        txt = {"ok": f"✔ {n} წყარო", "single": "⚠ 1 წყარო", "conflict": "⚠ განსხვავება",
               "missing": "✖ შეავსეთ", "manual": MANUAL, "empty": ""}[st]
        set_status(self.fields[k], self.chips[k], st, txt)
        self.chips[k].tip = tip

    def clear_fields(self):
        for k, e in self.fields.items():
            e.set_value("")
            self._status(k, "empty", "")
        self.auto_addr = ""
        self.crop.clear()
        self.warn_list = []

    def fill_fields(self, fld, extra):
        self.result = (fld, extra)
        manual = self.manual_values()                 # ხელით შეცვლილი ველები ხელახალ დამუშავებაზე არ იკარგება
        manual.update(self.restore_manual or {})      # „დაბრუნება“ (ახალი ქეისის გაუქმება)
        self.restore_manual = None
        self.clear_fields()
        for k, e in self.fields.items():
            f = fld[k]
            value = fix_symbols(f.best() or "")
            if k == "address":
                self.auto_addr = value
            e.set_value(value)
            tip = f.tip()
            self._status(k, f.status(), tip, len(f.cands))
        crop = extra.get("date_crop")
        if crop is not None:
            self.crop.show_crop(crop)
        self.apply_manual(manual)
        kinds = {f["kind"] for f in self.docs.files}
        miss = [n for k, n in (("contract", "ხელშეკრულება"), ("extract", "ამონაწერი")) if k not in kinds]
        w = list(extra.get("warnings", []))            # engine (purpose="letter") წერილისთვის უადგილოს არ აბრუნებს
        if miss:
            w.insert(0, "აკლია: " + ", ".join(miss))
        self.warn_list = w
        self.view.refresh_shared()

    def apply_manual(self, manual):
        for k, val in manual.items():
            self.fields[k].set_value(val)
            self._status(k, "manual", "შეცვლილია ხელით (ხელახალი დამუშავებისას შენარჩუნდა)")

    def _edited(self, k):
        self._status(k, "manual", "შეცვლილია ხელით")
        self.view.warn_soon()                          # ძველი/ახალი კოდის შედარება ხელით შესწორებას უნდა მისდევდეს


class LetterScreen(CaseScreen):
    def __init__(self, win, key="letter"):
        self.slots = []
        self.jobs = 0
        self._dl_manual = False
        self._codes_edit = {}        # დაყოფილი კოდების ხელით შესწორება: {ამონაწერის კოდი: ახალი} — ხელახალ დამუშავებაზე რჩება
        self._split_info = None      # engine-ის extra["split"] (სტატუსი, მინიშნება) — ერთი კონფიგურაციისას
        super().__init__(win, key)
        self._wtimer = QTimer(self)
        self._wtimer.setSingleShot(True)
        self._wtimer.timeout.connect(self._update_banner)
        self.add_slot()

    # ================================================================ აგება
    def build_content(self, v, color):
        wrap = QWidget()
        wl = QVBoxLayout(wrap)
        wl.setContentsMargins(14, 12, 14, 12)
        host = QWidget()
        hl = QVBoxLayout(host)
        hl.setContentsMargins(0, 0, 0, 0)
        form = QWidget()
        fl = QVBoxLayout(form)
        fl.setContentsMargins(0, 0, 0, 0)
        fl.setSpacing(0)
        fl.addWidget(self._build_shared())
        fl.addSpacing(10)
        self.mode = Label("", LETTER_COLOR, P.BG, pt=9, bold=True)
        fl.addWidget(self.mode)
        fl.addSpacing(6)
        self.slot_box = QVBoxLayout()
        self.slot_box.setSpacing(10)
        fl.addLayout(self.slot_box)
        fl.addSpacing(10)
        add = Button("კონფიგურაციის დამატება", self.add_slot, "plus", bg="#EDE6FB", active="#E1D6F8",
                     fg=LETTER_COLOR, pt=12, bold=True, pady=8, outside=P.BG)
        add.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        fl.addWidget(add)
        fl.addSpacing(20)
        fl.addStretch(1)
        self.scroll = ScrollArea(form, P.BG)
        hl.addWidget(self.scroll)
        self.banner = BottomBanner(host, hl)
        wl.addWidget(host)
        v.addWidget(wrap, 1)

        v.addWidget(Line())
        bottom = Surface(P.CARD)
        b = QHBoxLayout(bottom)
        b.setContentsMargins(16, 10, 16, 10)
        b.addStretch(1)
        self.btn_gen = Button("წერილის შექმნა", self.generate, bg=P.GREEN, active=P.GREEN_D, pt=12, bold=True,
                              padx=26, pady=10)
        b.addWidget(self.btn_gen)
        v.addWidget(bottom)

    def _build_shared(self):
        card = FormCard("საფასური, განცხადება და პასუხის ვადა", P.NAVY)
        card.v.addSpacing(8)
        row = QHBoxLayout()
        row.setSpacing(10)
        self.fee_btns = []
        for letter, label in render.FEES:
            b = ChoiceButton(f"{label}\n{workdays.FEE_DAYS[letter]} სამუშაო დღე", letter)
            b.clicked.connect(lambda _=False, x=letter: self._fee_clicked(x))
            row.addWidget(b)
            self.fee_btns.append(b)
        card.v.addLayout(row)
        card.v.addSpacing(10)

        # ოთხი თანაბარი სვეტი — თარიღი | ნომერი | ს.კ. | პასუხის ვადა; სტატუსის ნიშანს / კალენდრის ღილაკს
        # ფიქსირებული ადგილი აქვს, ამიტომ ველები სიმეტრიულია და ნიშნის გაჩენა არაფერს ძრავს
        fm = QFontMetrics(font(9, True))
        side = max(104, max(fm.horizontalAdvance(t[1:].strip()) + fm.height() + 2 * Chip.PADX
                            for t in SHARED_STATUS.values() if t) + 2)
        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(0)
        self.sfields, self.schips = {}, {}

        def cell(col, caption, cls=LineField):
            box = QWidget()
            box.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            cl = QVBoxLayout(box)
            cl.setContentsMargins(0, 0, 0, 0)
            cl.setSpacing(1)
            cl.addWidget(caption)
            line = QHBoxLayout()
            line.setSpacing(6)
            e = cls(8, expand=True)
            hold = QWidget()
            hold.setFixedWidth(side)
            hh = QHBoxLayout(hold)
            hh.setContentsMargins(0, 0, 0, 0)
            line.addWidget(e, 1)
            line.addWidget(hold)
            cl.addLayout(line)
            grid.addWidget(box, 0, col)
            grid.setColumnStretch(col, 1)
            return cl, e, hh

        for col, (k, label) in enumerate(SHARED_FIELDS):
            cl, e, hh = cell(col, Label(label, P.MUTED, pt=9), CodesField if k == "new_code" else LineField)
            chip = Chip()
            hh.addWidget(chip)
            hh.addStretch(1)
            cl.addStretch(1)
            e.edited.connect(lambda kk=k: self._s_edited(kk))
            self.sfields[k], self.schips[k] = e, chip
        cl, self.deadline, hh = cell(3, Label("პასუხის ვადა", P.NAVY, pt=9, bold=True))
        cal = Button("", self.win.holidays_dialog, "calendar", bg="#EEF3FB", active="#DCE6F6", fg=P.BLUE, padx=4,
                     pady=4)
        cal.tip = "უქმე დღეები (ვადის დათვლისას არ ითვლება)"
        hh.addWidget(cal)
        hh.addStretch(1)
        self.deadline.edited.connect(self._dl_edited)
        self.dl_info = Label("", P.MUTED, pt=8, wrap=True)
        # ორი ხაზის ადგილი დაჯავშნულია — განმარტების გაჩენა ქვემოთ მდგარ კონფიგურაციებს არ ძრავს
        self.dl_info.setMinimumHeight(2 * QFontMetrics(self.dl_info.font()).lineSpacing())
        cl.addSpacing(3)
        cl.addWidget(self.dl_info)
        cl.addStretch(1)
        card.v.addLayout(grid)
        # დაყოფილი ერთეულები: ველიდან გაშლადი პანელი — ბარათის თავზე ცალკე ფენა (განლაგებას არ ძრავს)
        self.shared_card = card
        codes_field = self.sfields["new_code"]
        self.codes_pop = CodesPopover(card, codes_field, self._codes_bounds)
        codes_field.open_request.connect(self.codes_pop.expand)
        self.codes_pop.changed.connect(self._codes_changed)
        card.installEventFilter(self)
        return card

    def _codes_bounds(self):
        """პანელის საზღვრები ბარათში: საფასურის ღილაკების ქვემოთ, თეთრი ბარათის კიდეებამდე."""
        card = self.shared_card
        fee_bottom = max(b.mapTo(card, b.rect().bottomLeft()).y() for b in self.fee_btns)
        top = fee_bottom + 8
        return QRectF(6, top, card.width() - 12, card.height() - 6 - top)

    def eventFilter(self, obj, e):
        if obj is getattr(self, "shared_card", None) and e.type() == QEvent.Resize:
            QTimer.singleShot(0, self.codes_pop.relayout)
        return super().eventFilter(obj, e)

    # ================================================================ საფასური
    def fee(self):
        return next((b.value for b in self.fee_btns if b.isChecked()), "")

    def set_fee(self, value):
        for b in self.fee_btns:
            b.setChecked(b.value == value)

    def _fee_clicked(self, value):
        self.set_fee(value)
        self.recalc()
        self._update_banner()

    def warn_soon(self):
        """ხელით შესწორების შემდეგ ზოლი ~0.5 წმ-ში ახლდება (ყოველ ასოზე არა)."""
        self._wtimer.start(500)

    # ================================================================ კონფიგურაციები
    def add_slot(self):
        s = Slot(self, len(self.slots) + 1)
        self.slot_box.addWidget(s)
        self.slots.append(s)
        self._update_mode()
        return s

    def _drop_slot(self, s):
        s.dispose()
        self.slot_box.removeWidget(s)
        self.slots.remove(s)

    def remove_slot(self, s):
        if len(self.slots) == 1:                 # ერთადერთი კონფიგურაცია არ იშლება — სუფთავდება
            s.gen += 1                           # მიმდინარე დამუშავების შედეგი ველებს აღარ შეავსებს
            s.timer.stop()
            s.docs.clear()
            s.process()
            return
        self._drop_slot(s)
        for i, x in enumerate(self.slots, 1):
            x.renumber(i)
        self._update_mode()
        self.refresh_shared()

    def active_slots(self):
        return [s for s in self.slots if s.docs.files or any(e.text().strip() for e in s.fields.values())]

    def _update_mode(self):
        n = max(1, len(self.active_slots()))
        self.mode.setText("შაბლონი: ერთი კონფიგურაცია" if n == 1 else f"შაბლონი: რამდენიმე კონფიგურაცია ({n})")
        for s in self.slots:
            text = "წაშლა" if len(self.slots) > 1 else "გასუფთავება"
            if s.rm.text() != text:
                s.rm.setText(text)
                s.rm.updateGeometry()

    def job_finished(self):
        self.jobs = max(0, self.jobs - 1)

    def busy(self):
        return bool(self.jobs or any(s.busy() for s in self.slots))

    # ================================================================ „ახალი ქეისი“ / „დაბრუნება“
    def snapshot(self):
        slots = [{"files": [(f["path"], f["kind"]) for f in s.docs.files], "manual": s.manual_values()}
                 for s in self.slots]
        return {"slots": slots, "has_files": any(x["files"] for x in slots), "fee": self.fee(),
                "shared": {k: e.text() for k, e in self.sfields.items() if self.schips[k].text == MANUAL},
                "deadline": self.deadline.text() if self._dl_manual else None,
                "codes_edit": dict(self._codes_edit)}

    def before_clear(self):
        self.codes_pop.collapse(instant=True)
        self.banner.hide_banner()
        for s in self.slots:
            s.crop.clear()

    def fade_items(self):
        fields = [e for s in self.slots for e in s.fields.values()] + list(self.sfields.values()) + [self.deadline]
        chips = [c for s in self.slots for c in s.chips.values()] + list(self.schips.values())
        effects = self.slots[0].docs.fade_effects()
        for s in self.slots[1:]:                 # დამატებული კონფიგურაციები მთლიანად ქრება (მერე იშლება)
            eff = QGraphicsOpacityEffect(s)
            eff.setOpacity(1.0)
            s.setGraphicsEffect(eff)
            effects.append(eff)
        return fields, chips, [self.dl_info], effects

    def _new_case(self):
        for s in list(self.slots[1:]):
            self._drop_slot(s)
        first = self.slots[0]
        first.reset()
        first.renumber(1)
        self._update_mode()
        self.set_fee("")
        self._codes_edit = {}
        self._clear_split()
        for k, e in self.sfields.items():
            e.set_value("")
            self._s_status(k, "empty", "")
        self.deadline.set_value("")
        self.deadline._tween.stop()
        self.deadline.set_fill("#FFFFFF")
        self._dl_manual = False
        self.dl_info.setText("")
        self.banner.hide_banner()

    def _restore_case(self, snap):
        self._new_case()
        self._codes_edit = dict(snap.get("codes_edit") or {})
        for i, ss in enumerate(snap["slots"]):
            s = self.add_slot() if i else self.slots[0]
            if ss["files"]:
                s.restore_manual = dict(ss["manual"])
                s.docs.show_added(ss["files"])
                for p, k in ss["files"]:
                    if k == "pending":
                        s.docs._classify(p, 0)
                s.schedule(150)
            else:
                s.apply_manual(ss["manual"])
        self._update_mode()
        self.set_fee(snap["fee"])
        for k, val in snap["shared"].items():            # ხელით შეცვლილი საერთო ველები
            self.sfields[k].set_value(val)
            self._s_status(k, "manual", "შეცვლილია ხელით")
        if snap["deadline"] is not None:
            self.deadline.set_value(snap["deadline"])
            self._dl_manual = True
        self.recalc()

    # ================================================================ საერთო ველები
    def refresh_shared(self):
        """განცხადება და ახალი ს.კ. — ყველა კონფიგურაციის შედეგებიდან."""
        self._update_mode()
        covers, qns, codes = [], [], []
        for s in self.slots:
            if not s.result:
                continue
            fld, extra = s.result
            for v, src in fld["cover_date"].cands:
                covers.append((v, f"კონფ. №{s.idx} — {src}"))
            for v, src in fld["qn"].cands:
                qns.append((v, f"კონფ. №{s.idx} — {src}"))
            for v, src in fld["new_code"].cands:
                if src == "ახალი ამონაწერი":
                    codes.append((v, f"კონფ. №{s.idx}"))
        # განცხადების თარიღი: რამდენიმე განცხადებისას ვადა უადრესიდან აითვლება
        if covers and self.schips["cover_date"].text != MANUAL:
            earliest = min(covers, key=lambda c: (parse_date(c[0]) or (9999, 1, 1)))
            self.sfields["cover_date"].set_value(earliest[0])
            several = len({c[0] for c in covers}) > 1
            self._s_status("cover_date", "ok" if several else "single",
                           "\n".join(f"{s}: {v}" for v, s in covers)
                           + ("\n(ვადა აითვლება უადრესი განცხადებიდან)" if several else ""))
        if qns and self.schips["qn"].text != MANUAL:
            self.sfields["qn"].set_value(qns[0][0])
            self._s_status("qn", "single" if len({q[0] for q in qns}) == 1 else "conflict",
                           "\n".join(f"{s}: {v}" for v, s in qns))
        split = self._find_split()
        if split:
            self._apply_split(split)
        else:
            if self.sfields["new_code"].split():         # დაყოფა აღარ არის (ამონაწერი წაიშალა) — ჩვეულებრივი ველი
                self._clear_split()
            if codes and self.schips["new_code"].text != MANUAL:
                vals = {c[0] for c in codes}
                self.sfields["new_code"].set_value(fix_symbols(codes[0][0]))
                self._s_status("new_code", "conflict" if len(vals) > 1 else ("ok" if len(codes) > 1 else "single"),
                               "\n".join(f"{s}: {v}" for v, s in codes))
        self._update_banner()
        self.recalc()

    # ------------------------------------------------ დაყოფილი ერთეულები
    def _find_split(self):
        """engine-ის „დაყოფა“ — მხოლოდ ერთი კონფიგურაციისას (დაყოფილზე წერილი ერთი კონფიგურაციის შაბლონით იწერება)."""
        done = [s for s in self.slots if s.result]
        if len(self.active_slots()) != 1 or len(done) != 1:
            return None
        return done[0].result[1].get("split")

    def _apply_split(self, split):
        self._split_info = split
        codes = []
        for c in split["codes"]:
            orig = fix_symbols(c["code"]).lstrip("№")
            codes.append({"code": self._codes_edit.get(orig, orig), "orig": orig, "file": c.get("file", "")})
        self.sfields["new_code"].set_codes(codes)
        self.codes_pop.update()
        self._codes_status()

    def _clear_split(self):
        self.codes_pop.collapse(instant=True)
        self._split_info = None
        self.sfields["new_code"].set_codes([])
        self.sfields["new_code"].set_value("")
        self._s_status("new_code", "empty", "")

    def _codes_changed(self):
        f = self.sfields["new_code"]
        self._codes_edit = {c["orig"]: c["code"] for c in f.codes if c["code"] != c["orig"]}
        self._codes_status()
        self.warn_soon()

    def _codes_status(self):
        """სტატუსი მთელ ჯგუფს ეხება: თითო კოდი თავის ამონაწერშია, ამიტომ „1 წყარო“ ცალ-ცალკე ყოველთვის ყვითელი
        იქნებოდა. ✔ — საწყისი კოდი ხელშეკრულებაშია და ყველა ახალი ერთეულის მესაკუთრე ერთია (engine._split_codes)."""
        f = self.sfields["new_code"]
        info = self._split_info or {}
        tip = info.get("tip", "")
        bad = [c["code"] for c in f.codes if not engine.CAD_RE.fullmatch(c["code"])]
        edited = [c for c in f.codes if c["code"] != c["orig"]]
        if bad:
            st = "missing"
            tip = "არასწორი ფორმატის კოდი: " + ", ".join(bad) + "\n\n" + tip
        elif edited:
            st = "manual"
            tip = "შეცვლილია ხელით:\n" + "\n".join(f"   {c['orig']} → {c['code']}" for c in edited) + "\n\n" + tip
        else:
            st = info.get("status", "single")
        self._s_status("new_code", st, tip.strip())
        chip = self.schips["new_code"]
        chip.source = _AllCodes(f)                       # ნიშანზე დაჭერა ყველა კოდს აკოპირებს
        chip.tip = chip._tip                              # COPY_HINT-ის განახლება

    def _update_banner(self):
        """გაფრთხილებების ზოლი: კონფიგურაციების გაფრთხილებები + ის, რაც საერთო ბარათიდან ჩანს.
        ხელახლა გამოითვლება ყოველი დამუშავების, ხელით შესწორების და საფასურის არჩევის შემდეგ — გასწორებული
        გაფრთხილება ზოლიდან თავად ქრება (ადრე ზოლი მხოლოდ დამუშავებისას ახლდებოდა)."""
        done = [s for s in self.slots if s.result]
        if not done:
            self.banner.hide_banner()
            return
        many = len(done) > 1
        warns = [(f"კონფ. №{s.idx}: " if many else "") + x for s in done for x in s.warn_list]
        # თავფურცლის გარეშე განცხადების თარიღი/ნომერი და პასუხის ვადა ვერ დგინდება (ერთი თავფურცელი საკმარისია)
        by_hand = self.schips["cover_date"].text == MANUAL and self.schips["qn"].text == MANUAL
        if not by_hand and not any(f["kind"] == "cover" for s in done for f in s.docs.files):
            warns.insert(0, "აკლია: განცხადების თავფურცელი — განცხადების თარიღი და ნომერი შეავსეთ ხელით.")
        if len(self.active_slots()) > 1:
            for s in done:
                sp = s.result[1].get("split")
                if sp:
                    warns.append(f"კონფ. №{s.idx}: ნაკვეთი გაერთიანების შემდეგ დაიყო ({len(sp['codes'])} ერთეული) — "
                                 "დაყოფილ ერთეულებზე წერილი ერთი კონფიგურაციის შაბლონით იწერება; წერილში ჩაიწერება "
                                 "მხოლოდ პირველი კოდი.")
        vals = {v for s in done for v, src in s.result[0]["new_code"].cands if src == "ახალი ამონაწერი"}
        if len(vals) > 1:
            warns.append("კონფიგურაციების ახალ ამონაწერებში სხვადასხვა საკადასტრო კოდია: " + ", ".join(sorted(vals))
                         + ". წერილში ერთი ამჟამინდელი კოდი იწერება — გადაამოწმეთ.")
        new = self.sfields["new_code"].text().strip()
        for s in done:
            # ერთი ამონაწერისას ამას engine-ის გაფრთხილება ფარავს (extract_count == 1)
            if (s.result[1].get("extract_count") or 0) < 2:
                continue
            old = s.fields["old_code"].text().strip()
            if old and new and old == new:
                warns.append((f"კონფ. №{s.idx}: " if many else "")
                             + "ძველი და ახალი საკადასტრო კოდი ერთნაირია, წერილში კი წერია, რომ ნაკვეთი გაერთიანების "
                               "შედეგად მოექცა ახალ საკადასტრო ერთეულში — გადაამოწმეთ ამონაწერები.")
        if not self.fee() and not parse_date(self.deadline.text()):
            warns.append("საფასური არჩეული არ არის — პასუხის ვადა ვერ დაითვლება.")
        if warns:
            self.banner.show_lines(warns)
        else:
            self.banner.hide_banner()

    def _s_status(self, k, st, tip):
        set_status(self.sfields[k], self.schips[k], st, SHARED_STATUS[st])
        self.schips[k].tip = tip

    def _s_edited(self, k):
        self._s_status(k, "manual", "შეცვლილია ხელით")
        if k == "cover_date":
            self.recalc()
        self.warn_soon()

    # ================================================================ ვადა
    def _dl_edited(self):
        self._dl_manual = True
        self.deadline._tween.stop()
        self.deadline.set_fill(ST["manual"][0])

    def extra_holidays(self):
        out = []
        for x in self.win.settings.get("extra_holidays", []):
            t = parse_date(x)
            if t:
                out.append(_dt.date(*t))
        return out

    def recalc(self):
        t = parse_date(self.sfields["cover_date"].text())
        fee = self.fee()
        if not t or not fee:
            self.dl_info.setText("")
            return
        last, letter_day = workdays.letter_deadline(_dt.date(*t), fee, self.extra_holidays())
        n = workdays.FEE_DAYS[fee]
        self.dl_info.setText(f"{georgian.ordinal(n)} სამუშაო დღე: {last:%d.%m.%Y}  →  წერილში: {letter_day:%d.%m.%Y}"
                             + (f"   (✎ ხელით; ავტომატური: {letter_day:%d.%m.%Y})" if self._dl_manual else ""))
        if not self._dl_manual:
            value = f"{letter_day:%d.%m.%Y}"
            changed = self.deadline.text() != value
            self.deadline.set_value(value)
            if changed or self.deadline.fill != ST["ok"][0]:
                self.deadline.animate_fill([ST["ok"][0]], 400)

    # ================================================================ შექმნა
    def generate(self):
        if self.busy():
            show_info(self.win, "წერილი", "დოკუმენტები ჯერ კიდევ მუშავდება — მოიცადეთ რამდენიმე წამი.")
            return
        slots = self.active_slots()
        if not slots:
            show_info(self.win, "წერილი", "ჯერ ჩააგდეთ კონფიგურაციის დოკუმენტები.")
            return
        multi = len(slots) > 1
        shared = {k: e.text() for k, e in self.sfields.items()}
        deadline = self.deadline.text()
        probs = []
        for s in slots:
            for k, label in SLOT_FIELDS:
                val = s.fields[k].text().strip()
                if not val:
                    probs.append(f"კონფ. №{s.idx}: „{label}“ ცარიელია")
                elif k == "contract_date" and not parse_date(val):
                    probs.append(f"კონფ. №{s.idx}: ხელშეკრულების თარიღი ვერ ამოვიცანი")
                elif k == "old_code" and not engine.CAD_RE.fullmatch(render.num(val)):
                    probs.append(f"კონფ. №{s.idx}: საკადასტრო კოდი არასწორი ფორმატისაა")
        codes_f = self.sfields["new_code"]
        new_codes = codes_f.values() if codes_f.split() and not multi else []
        if not shared["new_code"].strip():
            probs.append("ამჟამინდელი (გაერთიანებული) საკადასტრო კოდი ცარიელია")
        for c in new_codes:
            if not engine.CAD_RE.fullmatch(render.num(c)):
                probs.append(f"ამჟამინდელი საკადასტრო კოდი „{c}“ არასწორი ფორმატისაა")
        if not multi:
            if not parse_date(shared["cover_date"]):
                probs.append("განცხადების თარიღი ცარიელია ან არასწორია")
            if not shared["qn"].strip():
                probs.append("განცხადების ნომერი ცარიელია")
        if not parse_date(deadline):
            if not self.fee():
                show_warning(self.win, "საფასური", "აირჩიეთ საფასური — მისით დაითვლება პასუხის ვადა.")
                return
            probs.append("წერილში მისათითებელი თარიღი ცარიელია")
        if probs and not ask_yes_no(self.win, "გადაამოწმეთ",
                                    "ყურადღება:\n\n• " + "\n• ".join(probs) + "\n\nმაინც შევქმნა წერილი?"):
            return
        v = {"slots": [s.values() for s in slots], "new_code": shared["new_code"], "cover_date": shared["cover_date"],
             "qn": shared["qn"], "deadline": deadline, "year": _dt.date.today().year, "new_codes": new_codes}
        safe = re.sub(r'[\\/:*?"<>|]', "_", f"წერილი ურბანულს - {fix_symbols(v['new_code']).lstrip('№') or 'ს.კ'}")
        path = ask_docx_path(self.win, "წერილის შენახვა", os.path.join(self._out_dir(slots), safe + ".docx"))
        if not path:
            return
        self.win.settings["letter_out_dir"] = os.path.dirname(path)
        ud.save_settings(self.win.settings)
        try:
            render.render_letter(ud.user_tpl("letterN" if multi else "letter1"), path, v)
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
        # შეხსენება — ურბანულის პასუხის ვადის კონტროლი (ზარი მთავარ ეკრანზე)
        try:
            reminders.add_or_update(self._case_name(slots), v["qn"].strip(), v["deadline"].strip(), path,
                                    answer_by=self._answer_by())
            self.win.reminders_changed()
        except Exception:
            log_error(traceback.format_exc())
        ud.open_path(path)

    def _answer_by(self):
        """განცხადებაზე პასუხის ბოლო დღე (საფასურის N-ე სამუშაო დღე უადრესი განცხადებიდან) — „dd.mm.yyyy“ ან ""."""
        t, fee = parse_date(self.sfields["cover_date"].text()), self.fee()
        if not t or not fee:
            return ""
        try:
            last, _letter = workdays.letter_deadline(_dt.date(*t), fee, self.extra_holidays())
            return f"{last:%d.%m.%Y}"
        except Exception:
            return ""

    def _case_name(self, slots):
        """ქეისის სახელი შეხსენებისთვის: ერთ-ერთი მესაკუთრე (თუ არ არის — განმცხადებელი, ბოლოს — მისამართი)."""
        for key in ("owners", "applicants"):
            for s in slots:
                ex = s.result[1] if s.result else {}
                for p in ex.get(key) or []:
                    nm = (p[0] if isinstance(p, (list, tuple)) else str(p)).strip()
                    if nm:
                        return nm
        for s in slots:
            a = s.fields["address"].text().strip()
            if a:
                return a
        return ""

    def _out_dir(self, slots):
        """ზუსტად ის საქაღალდე, სადაც ატვირთული დოკუმენტებია (ყველა კონფიგურაციისა ერთად)."""
        return case_folder([f for s in slots for f in s.docs.files]) or self.win.settings.get("letter_out_dir") \
            or os.path.join(os.path.expanduser("~"), "Documents")


class _AllCodes:
    """სტატუსის ნიშნის „წყარო“ დაყოფისას: დაჭერით ყველა კოდი კოპირდება („X, Y, Z“)."""

    def __init__(self, field):
        self.field = field

    def text(self):
        return ", ".join(self.field.values())
