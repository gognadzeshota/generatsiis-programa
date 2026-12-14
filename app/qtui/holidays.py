# -*- coding: utf-8 -*-
"""უქმე და არასამუშაო დღეები (ვადის დათვლისას არ ითვლება) — ურბანულის წერილის ეკრანიდან და მართვის პანელიდან.

მუდმივი უქმე დღეები (შრომის კოდექსი) შეიძლება ამოიშალოს და დაემატოს ახალი; ერთჯერადი დღეები (მაგ. მთავრობის
დადგენილებით) — ქვედა ველში, თითო თარიღი ცალკე ხაზზე."""
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

import userdata as ud
import workdays
from georgian import date_dmy, parse_date

from . import palette as P
from .fields import LineField, TextArea
from .widgets import Button, Label, Line, Pill, light_btn
from .windows import ModernWindow

ERR = "#D92D20"                     # შეცდომის ტექსტი
MOVING = "დიდი პარასკევი, დიდი შაბათი, აღდგომა, მიცვალებულთა მოხსენიება"


class HolidaysDialog(ModernWindow):
    def __init__(self, win):
        super().__init__(win, "უქმე და არასამუშაო დღეები", "calendar", P.BLUE, width=760,
                         subtitle="ვადის დათვლისას არ ითვლება")
        foot = self.footer()
        foot.addWidget(Label("შაბათ-კვირაც არასამუშაოა", P.MUTED, pt=9))
        foot.addStretch(1)
        foot.addWidget(light_btn("გაუქმება", self.close_window, padx=16, pady=7))
        foot.addWidget(Button("შენახვა", self.save, "check", pt=12, bold=True, padx=24, pady=7))
        # სამუშაო სურათი: ჯერ გაუქმებული/დამატებული დღეები, შენახვამდე არაფერი იწერება
        self.off, self.added = workdays.load_custom(win.settings)
        b = self.body_layout
        b.addSpacing(2)
        b.addWidget(Label("მუდმივი უქმე დღეები — შრომის კოდექსი", P.NAVY, pt=12, bold=True))
        b.addSpacing(2)
        b.addWidget(Label("გაუქმებული დღე ამოიშლება, ახალი დღე დაემატება. ცვლილება შენახვის შემდეგ ძალაში შევა.",
                          P.MUTED, pt=9))
        b.addSpacing(8)
        self.cols = QWidget()
        self.cols_l = QHBoxLayout(self.cols)
        self.cols_l.setContentsMargins(0, 0, 0, 0)
        self.cols_l.setSpacing(24)
        b.addWidget(self.cols)
        b.addSpacing(10)
        add = QHBoxLayout()
        add.setSpacing(8)
        self.e_date = LineField(6, pt=10)
        self.e_date.setPlaceholderText("დდ.თთ")
        self.e_name = LineField(28, pt=10, expand=True)
        self.e_name.setPlaceholderText("დღის სახელი")
        self.e_name.returnPressed.connect(self._add)
        self.btn_add = Button("დამატება", self._add, "plus", padx=14, pady=6)
        add.addWidget(self.e_date)
        add.addWidget(self.e_name, 1)
        add.addWidget(self.btn_add)
        b.addLayout(add)
        # სტრიქონი ყოველთვის დგას — შეცდომის გამოჩენა სიას არ წევს
        self.err = Label(" ", ERR, pt=9)
        b.addWidget(self.err)
        b.addSpacing(4)
        b.addWidget(Label(f"მოძრავი დღეები (აღდგომასთან დაკავშირებული) ავტომატურად ითვლება: {MOVING}",
                          P.MUTED, pt=9, wrap=True))
        b.addSpacing(12)
        b.addWidget(Line())
        b.addSpacing(10)
        b.addWidget(Label("დამატებითი დასვენების დღეები (ერთჯერადი, მაგ. მთავრობის დადგენილებით)", P.MUTED, pt=9,
                          bold=True))
        b.addWidget(Label("თითო თარიღი ცალკე ხაზზე, მაგალითად: 25.12.2026", P.MUTED, pt=9))
        b.addSpacing(6)
        self.days = TextArea(3)
        self.days.setPlainText("\n".join(win.settings.get("extra_holidays", [])))
        b.addWidget(self.days)
        b.addSpacing(4)
        self._refresh()
        self.show_window()
        QTimer.singleShot(80, lambda: None if self.closing else self.e_date.setFocus())

    # ------------------------------------------------ მუდმივი დღეების სია
    def _refresh(self):
        while self.cols_l.count():
            it = self.cols_l.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        items = sorted(set(workdays.FIXED) | set(self.added))
        half = (len(items) + 1) // 2
        for chunk in (items[:half], items[half:]):
            col = QWidget()
            cl = QVBoxLayout(col)
            cl.setContentsMargins(0, 0, 0, 0)
            cl.setSpacing(6)
            for md in chunk:
                cl.addWidget(self._row(md))
            cl.addStretch(1)
            self.cols_l.addWidget(col, 1)

    def _row(self, md):
        std = md in workdays.FIXED_SET
        off = std and md in self.off
        r = QWidget()
        h = QHBoxLayout(r)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(8)
        h.addWidget(Pill(workdays.md_text(md), "#F3F5F9" if off else P.FEE_BG, P.MUTED if off else P.NAVY, minw=52))
        name = self.added.get(md) or workdays.FIXED_NAMES.get(md, "")
        h.addWidget(Label(name + ("  — ამოშლილია" if off else ""), P.MUTED if off else P.TEXT, pt=9), 1)
        if not std:
            btn = self._btn("trash", "წაშლა", lambda m=md: self._remove(m))
        elif off:
            btn = self._btn("undo", "აღდგენა", lambda m=md: self._toggle(m))
        else:
            btn = self._btn("x", "ამოშლა", lambda m=md: self._toggle(m))
        h.addWidget(btn)
        return r

    def _btn(self, icon, tip, cmd):
        b = Button("", cmd, icon, bg=P.LIGHT_BTN[0], active=P.LIGHT_BTN[1], fg=P.TEXT, padx=7, pady=4)
        b.tip = tip
        return b

    def _toggle(self, md):
        if md in self.off:
            self.off.discard(md)
        else:
            self.off.add(md)
        self._refresh()

    def _remove(self, md):
        self.added.pop(md, None)
        self._refresh()

    def _err(self, msg):
        self.err.setText(msg or " ")

    def _add(self):
        md = workdays.parse_md(self.e_date.text())
        name = self.e_name.text().strip()
        if md is None:
            return self._err("თარიღი — დდ.თთ, მაგალითად 25.12")
        if not name:
            return self._err("დაწერეთ დღის სახელი")
        if md in workdays.FIXED_SET:
            return self._err("ეს დღე უკვე სიაშია" + (" — აღადგინეთ ამოშლილი" if md in self.off else ""))
        if md in self.added:
            return self._err("ეს დღე უკვე დამატებულია")
        self.added[md] = name[:60]
        self.e_date.clear()
        self.e_name.clear()
        self._err("")
        self._refresh()
        self.e_date.setFocus()

    # ------------------------------------------------ შენახვა
    def save(self):
        values = []
        for line in self.days.toPlainText().splitlines():
            t = parse_date(line.strip())
            if t:
                values.append(date_dmy(t))
        s = self.win.settings
        s["extra_holidays"] = values
        s["fixed_off"] = [workdays.md_text(md) for md in sorted(self.off)]
        s["fixed_added"] = [{"date": workdays.md_text(md), "name": n} for md, n in sorted(self.added.items())]
        ud.save_settings(s)
        workdays.apply(s)
        self.close_window()
        self.win.holidays_changed()

