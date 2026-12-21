# -*- coding: utf-8 -*-
"""ბრძანების ეკრანი (კონფიგურაციის მოხსნა): დოკუმენტები → ავტომატური დამუშავება → შესამოწმებელი ფორმა →
Word-ის შაბლონი. ლოგიკა (შევსება, შემოწმება, შენახვის საქაღალდე) v60-ის Tk ინტერფეისის ზუსტი ასლია —
engine/render უცვლელია, ამიტომ დოკუმენტი იგივე გამოდის."""
import os
import re
import traceback

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

import engine
import render
import userdata as ud
from georgian import date_dmy, fix_symbols, parse_date

from . import palette as P
from .case import MANUAL, CaseScreen, FormCard, PreviewBox, ask_docx_path
from .docs import DocsPanel, case_folder
from .extras import BottomBanner, Picture, SideCrop
from .fields import ST, Check, Chip, ChoiceButton, ComboField, LineField, TextArea, set_status
from .lexadd import LexSlot
from .widgets import Button, Label, Line, ScrollArea, Surface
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
CONTRACT_KEYS = ("contract_date", "contract_num")      # ძველი ფორმის ქეისში ცარიელია: ხელშეკრულება თავად ოქმია


class OrderScreen(CaseScreen):
    def __init__(self, win, key="order"):
        self.extra = {}
        self.sources = {}
        self.filling = False
        self.gen = 0                 # ფაილების ნაკრების „ვერსია“ — მოძველებული შედეგი არ ჩაიწერება
        self.jobs = 0
        self.auto_addr = ""
        self.restore_manual = None
        self.old_choice = None        # „ძველი ფორმა“: None — პროგრამის ამოცნობით, True/False — მომხმარებლის არჩევანი
        self.old_stash = {}
        self.engine_warnings = []     # engine-ის გაფრთხილებები (ზოლში მათ დინამიკური ხაზები ემატება)
        super().__init__(win, key)
        self.proc_timer = QTimer(self)
        self.proc_timer.setSingleShot(True)
        self.proc_timer.timeout.connect(self.process)
        self.warn_timer = QTimer(self)               # ხელით შესწორების შემდეგ ზოლის განახლება (ყოველ ასოზე არა)
        self.warn_timer.setSingleShot(True)
        self.warn_timer.timeout.connect(self._refresh_banner)
        self.reset_form()

    # ================================================================ აგება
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
        # ორივე ბარათი თანაბრად იზიდავს თავისუფალ ადგილს: ზედა კიდე „განცხადების“ ბარათის კიდეს ემთხვევა,
        # ქვედა — მის ქვედა კიდეს (ადრე ქვემოთ ცარიელი ადგილი რჩებოდა); შიგთავსი ბარათში შუაშია
        cl.addWidget(self._group("registry", center=True), 1)
        cl.addWidget(self._build_point2(), 1)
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

    def _group(self, key, center=False):
        title, color, fields = GROUPS[key]
        card = FormCard(title, color)
        if key == "contract":                       # სათაურის სტრიქონში — ბარათის განლაგება არ იცვლება
            self.old_check = Check("მხოლოდ ოქმი")
            self.old_check.setToolTip("ძველ ქეისებში ცალკე ხელშეკრულება არ არსებობს — აუქციონის პირობები თავად ოქმშია.\n"
                                      "მონიშნულზე ბრძანებაში მხოლოდ ოქმი ჩაიწერება.")
            self.old_check.clicked.connect(self._old_clicked)
            card.header.addWidget(self.old_check)
        if center:
            card.v.addStretch(1)                    # შიგთავსი სათაურის ქვეშ ვერტიკალურად შუაშია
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
                self.crop_side.top_fn = lambda c=self.old_check: c.geometry().bottom() + 3
                self.crop_rows = [holder]
            elif k == "protocol_date":              # ძველი ფორმა — სურათი ოქმის თარიღთან გადადის
                self.crop_rows.append(holder)
        if center:
            card.v.addSpacing(8)                    # ქვედა დაშორება = ზედას (სათაურსა და პირველ წარწერას შორის 8)
        card.v.addStretch(1)
        return card

    def _build_point2(self):
        card = FormCard("მე-2 პუნქტი  —  მისასვლელის პირობა", "#C2417A")
        card.v.addStretch(1)                        # შიგთავსი ბარათში ვერტიკალურად შუაშია (იხ. _group)
        card.v.addSpacing(8)
        self.cond_check = Check("ხელშეკრულებაში არის მისასვლელის პირობა")
        self.cond_check.toggled.connect(lambda _on: (self._cond_toggle(), self._warn_soon()))
        card.v.addWidget(self.cond_check)
        card.v.addSpacing(4)
        row = QHBoxLayout()
        row.setSpacing(6)
        row.addWidget(Label("მისასვლელი ნაკვეთის ს.კ.:", P.MUTED, pt=9))
        self.cond_code = LineField()
        self.cond_code.edited.connect(self._warn_soon)
        row.addWidget(self.cond_code)
        row.addStretch(1)
        card.v.addLayout(row)
        self.cond_info = Label("", P.MUTED, pt=9, wrap=True)
        self.cond_info.setContentsMargins(0, 4, 0, 0)
        self.cond_info.hide()                       # ტექსტი მხოლოდ „პირობა ვერ მოიძებნა“-ზე ჩანს (_cond_note)
        card.v.addWidget(self.cond_info)
        card.v.addSpacing(8)
        card.v.addStretch(1)
        return card

    def _cond_note(self, text):
        """„პირობა ნაპოვნია“ წარწერა აღარ გვჭირდება (ჩამრთველი ისედაც მონიშნულია) — ცარიელი წარწერა არ იკავებს ადგილს."""
        self.cond_info.setText(text)
        self.cond_info.setVisible(bool(text))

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
        self.rep_check.clicked.connect(lambda _=False: (self._rep_toggle(), self._warn_soon()))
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
        self.preview_box = PreviewBox()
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
        self._refresh_banner()                   # ზოლში ეწერა „საფასური არჩეული არ არის“ — ახლა უნდა გაქრეს

    # რომელი დოკუმენტი რომელ ველებს ავსებს: დოკუმენტი „აკლია“ მხოლოდ მაშინ, თუ ამ ველებიდან რომელიმე ცარიელია
    # (ხელით შევსებულზე ზოლი ტყუილად აღარ ამახსოვრებს)
    NEEDED_DOCS = (("contract", "ხელშეკრულება", ("contract_date", "contract_num", "protocol_date", "protocol_num")),
                   ("extract", "ამონაწერი", ("address", "area", "old_code", "new_code", "oblig_num")),
                   ("cover", "თავფურცელი", ("cover_date", "qn")),
                   ("letter", "ურბანულის წერილი", ("letter_date", "letter_num")))

    def _warn_lines(self):
        """ზოლის ხაზები: engine-ის გაფრთხილებები + ის, რაც ფორმიდან ჩანს (აკლია დოკუმენტი, პირადი ნომერი,
        წარმომადგენელი, მე-2 პუნქტი, საფასური). ეს ხაზები ფორმის ყოველი შესწორების შემდეგ თავიდან გამოითვლება."""
        lines = list(self.engine_warnings)
        note = self.extra.get("oblig_note")      # ნომერი აირჩიეს/შეასწორეს (✎ ხელით) → გაფრთხილება ქრება
        if note and self.fields["oblig_num"].text() and self.chips["oblig_num"].text != MANUAL:
            lines.insert(0, note[2])
        kinds = {f["kind"] for f in self.docs.files}
        persons = self.get_persons()
        miss = []
        for kind, name, keys in self.NEEDED_DOCS:
            if kind in kinds:
                continue
            if self.old_check.isChecked():
                keys = [k for k in keys if k not in CONTRACT_KEYS]
            filled = all(self.fields[k].text().strip() for k in keys)
            if kind == "cover":
                filled = filled and bool(persons)
            if not filled:
                miss.append(name)
        if miss:
            lines.insert(0, "აკლია: " + ", ".join(miss))
        elif not persons and "cover" in kinds:
            lines.append("განმცხადებელი თავფურცლიდან ვერ ამოიკითხა — პირების ველი შეავსეთ ხელით.")
        for name, pn in persons:
            if pn and len(pn) not in (9, 11):
                lines.append(f"{name}: პირადი ნომერი ან საიდენტიფიკაციო კოდი {len(pn)}-ნიშნაა (უნდა იყოს 11 ან 9 ციფრი).")
        rep = self._rep_value()
        if rep is not None:
            rname, rpn = rep
            if not rname and not rpn:
                if not (self.extra.get("has_poa") and not self.extra.get("poa_cands")):   # ამ შემთხვევას engine ფარავს
                    lines.append("„წარმომადგენელი“ მონიშნულია, მაგრამ მისი სახელი და პირადი ნომერი არ არის შევსებული.")
            elif not rname:
                lines.append("წარმომადგენლის სახელი ცარიელია.")
            elif len(rpn) != 11:
                lines.append(f"წარმომადგენლის პირადი ნომერი {len(rpn)}-ნიშნაა (უნდა იყოს 11)." if rpn
                             else "წარმომადგენლის პირადი ნომერი ცარიელია (უნდა იყოს 11 ციფრი).")
        elif self.extra.get("has_poa"):
            lines.append("ჩაგდებულია მინდობილობა, მაგრამ „წარმომადგენელი“ მონიშნული არ არის — ბრძანებაში "
                         "წარმომადგენელი არ ჩაიწერება.")
        if self.cond_check.isChecked() and not engine.CAD_RE.fullmatch(render.num(self.cond_code.text())):
            lines.append("მე-2 პუნქტის (მისასვლელი) საკადასტრო კოდი ცარიელია ან არასწორი ფორმატისაა.")
        if not self.fee():
            lines.append("საფასური არჩეული არ არის — ბრძანებაში საფასურის პუნქტი ვერ ჩაიწერება.")
        return lines

    def _warn_soon(self, *_):
        t = getattr(self, "warn_timer", None)    # ფორმის აგებისას ტაიმერი ჯერ არ არსებობს
        if t is not None:
            t.start(500)

    def _refresh_banner(self):
        """ზოლის თავიდან გამოთვლა: გასწორებული გაფრთხილება თავად ქრება, ახალი — ჩნდება."""
        if self.filling or not self.extra:       # დოკუმენტები ჯერ არ დამუშავებულა — ზოლი ცარიელი ფორმაზე არ ჩანს
            return
        lines = self._warn_lines()
        if lines:
            self.banner.show_lines(lines)
        else:
            self.banner.hide_banner()

    def _old_clicked(self, *_):
        self.old_choice = self.old_check.isChecked()
        self._old_apply()
        self._warn_soon()

    def _old_apply(self):
        """ძველი ფორმა: ხელშეკრულების ველები ცარიელდება და ითიშება (ბრძანება მხოლოდ ოქმს ახსენებს), თარიღის სურათი
        ოქმის თარიღთან გადადის. მოხსნისას ველები თავის მნიშვნელობასა და სტატუსს იბრუნებს."""
        on = self.old_check.isChecked()
        for k in CONTRACT_KEYS:
            e, chip = self.fields[k], self.chips[k]
            if on and k not in self.old_stash:
                self.old_stash[k] = (e.text(), chip.text, chip.tip)
                e.set_value("")
                self._set_status(k, "empty")
            elif not on and k in self.old_stash:
                text, st, tip = self.old_stash.pop(k)
                e.set_value(text)
                f = self.old_status.get(k, "empty")
                self._set_status(k, "manual" if st == MANUAL else f, tip)
            e.setEnabled(not on)
            e.setPlaceholderText("ცალკე არ არსებობს" if on else "")
        self.crop_side.row = self.crop_rows[1 if on else 0]
        self.crop_side._place()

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
        self._cond_note("")
        self._cond_toggle()
        self.crop_side.clear()
        self.old_stash, self.old_status = {}, {}
        self.old_check.setChecked(False)
        self._old_apply()
        self.banner.hide_banner()
        self.engine_warnings = []
        self.warn_timer.stop()
        self.extra = {}
        self.auto_addr = ""
        self.filling = False
        self._rep_toggle()

    def _manual_values(self):
        out = {k: e.text() for k, e in self.fields.items() if self.chips[k].text == MANUAL}
        out.update({k: s[0] for k, s in self.old_stash.items() if s[1] == MANUAL})     # ძველი ფორმა: დამალული ველები
        return out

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
            tip = f.tip()
            self._set_status(k, f.status(), tip)
            self.old_status[k] = f.status()
        self.fields["oblig_num"].set_values(extra.get("oblig_cands") or [])
        if self.fields["oblig_num"].text() and not extra.get("oblig_verified"):
            chip, _, full = extra["oblig_note"]
            self._set_status("oblig_num", "conflict", full + "\n\nწყარო:  "
                             + "\n".join(f"{s}:  {v}" for v, s in fld["oblig_num"].cands))
            self.chips["oblig_num"].set_text("⚠ " + chip, ST["conflict"][2])
        crop = extra.get("date_crop")
        if crop is not None:
            self.crop_side.show_crop(crop)
        self.cond_check.setChecked(bool(extra.get("cond")))
        self.cond_code.set_value(fld["cond_code"].best() or "")
        self._cond_note("" if extra.get("cond") else "პირობა ვერ მოიძებნა — მე-2 პუნქტი ამოიშლება")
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
        self.engine_warnings = extra.get("warnings") or []
        for k, val in manual.items():
            self.fields[k].set_value(val)
            self._set_status(k, "manual", "შეცვლილია ხელით (ხელახალი დამუშავებისას შენარჩუნდა)")
        old = self.old_choice                    # მომხმარებლის არჩევანი ხელახალ დამუშავებაზე რჩება
        if old is None:                          # ხელით ჩაწერილი ხელშეკრულება → ის არსებობს
            old = bool(extra.get("old_form")) and not any(manual.get(k) for k in CONTRACT_KEYS)
        self.old_check.setChecked(old)
        self._old_apply()
        self._refresh_banner()                   # ხელით შენარჩუნებული ველების შემდეგ — რომ „აკლია“ მათ ითვალისწინებდეს
        self.scroll.to_top()

    def _edited(self, key):
        if not self.filling:
            self._set_status(key, "manual", "შეცვლილია ხელით")
            if key == "oblig_num":
                self._warn_soon()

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
        self._warn_soon()
        s = render.persons_phrase(self.get_persons(), self._rep_value())
        self.preview_box.label.setText(
            ("ბრძანებაში ჩაიწერება:  „…ასევე, " + s + " … განცხადებისა…“") if s else
            "აქ გამოჩნდება, როგორ ჩაიწერება პირები ბრძანებაში (ბრუნვაში).")

    # ================================================================ „ახალი ქეისი“ / „დაბრუნება“
    def snapshot(self):
        files = [(f["path"], f["kind"]) for f in self.docs.files]
        return {"files": files, "has_files": bool(files), "fee": self.fee(), "manual": self._manual_values(),
                "old": self.old_choice}

    def _restore_case(self, snap):
        self._new_case()
        self.restore_manual = dict(snap["manual"])
        self.old_choice = snap.get("old")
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
        self.old_choice = None
        self.reset_form()

    def before_clear(self):
        self.banner.hide_banner()
        self.crop_side.clear()

    def fade_items(self):
        fields = list(self.fields.values()) + [self.cond_code, self.rep_name, self.rep_pn]
        labels = [self.preview_box.label, self.cond_info, self.rep_info, self.persons]
        return fields, list(self.chips.values()), labels, self.docs.fade_effects()

    # ================================================================ შექმნა
    def values(self):
        v = {k: self.fields[k].text() for k in self.fields}
        v["persons"] = self.get_persons()
        v["rep"] = self._rep_value()
        v["cond"] = self.cond_check.isChecked()
        v["cond_code"] = self.cond_code.text()
        v["fee"] = self.fee()
        v["old_form"] = self.old_check.isChecked()
        return v

    def validate(self, v):
        probs = []
        for key, label in ALL_FIELDS:
            val = v[key].strip()
            if v["old_form"] and key in CONTRACT_KEYS:
                continue                         # ძველი ფორმა — ხელშეკრულება თავად ოქმია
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
            probs.append("სარეგისტრაციო ნომერი დაუდასტურებელია: " + self.extra["oblig_note"][1])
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
        """ზუსტად ის საქაღალდე, სადაც ატვირთული დოკუმენტებია; დოკუმენტების გარეშე — ბოლოს გამოყენებული."""
        return case_folder(self.docs.files) or self.win.settings.get("out_dir") \
            or os.path.join(os.path.expanduser("~"), "Documents")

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
        path = ask_docx_path(self.win, "ბრძანების შენახვა", os.path.join(self._out_dir(), safe + ".docx"))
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
