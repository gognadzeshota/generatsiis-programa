# -*- coding: utf-8 -*-
"""უქმე და არასამუშაო დღეები (ვადის დათვლისას არ ითვლება) — ურბანულის წერილის ეკრანიდან და მართვის პანელიდან."""
import datetime as _dt

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout

import userdata as ud
import workdays
from georgian import date_dmy, parse_date

from . import palette as P
from .fields import TextArea
from .widgets import Button, Label, Line, Pill, light_btn
from .windows import ModernWindow

NAMES = {(1, 1): "ახალი წელი", (1, 2): "ახალი წელი", (1, 7): "შობა", (1, 19): "ნათლისღება", (3, 3): "დედის დღე",
         (3, 8): "ქალთა დღე", (4, 9): "ეროვნული ერთიანობის დღე", (5, 9): "ფაშიზმზე გამარჯვების დღე",
         (5, 12): "ანდრია პირველწოდებულის დღე", (5, 17): "ოჯახის სიწმინდის დღე", (5, 26): "დამოუკიდებლობის დღე",
         (8, 28): "მარიამობა", (10, 14): "მცხეთობა", (11, 23): "გიორგობა"}


class HolidaysDialog(ModernWindow):
    def __init__(self, win):
        super().__init__(win, "უქმე და არასამუშაო დღეები", "calendar", P.BLUE, width=640,
                         subtitle="ვადის დათვლისას არ ითვლება")
        foot = self.footer()
        foot.addWidget(Label("შაბათ-კვირაც არასამუშაოა", P.MUTED, pt=9))
        foot.addStretch(1)
        foot.addWidget(light_btn("გაუქმება", self.close_window, padx=16, pady=7))
        foot.addWidget(Button("შენახვა", self.save, "check", pt=12, bold=True, padx=24, pady=7))
        b = self.body_layout
        today = _dt.date.today()
        b.addSpacing(2)
        b.addWidget(Label("კანონით დადგენილი უქმე დღეები — ავტომატურად ითვლება", P.MUTED, pt=9, bold=True))
        b.addSpacing(6)
        cols = QHBoxLayout()
        cols.setSpacing(20)
        for year in (today.year, today.year + 1):
            col = QVBoxLayout()
            col.setSpacing(1)
            col.addWidget(Label(str(year), P.NAVY, pt=12, bold=True))
            col.addSpacing(3)
            easter = workdays.orthodox_easter(year)
            moving = {easter - _dt.timedelta(days=2): "დიდი პარასკევი", easter - _dt.timedelta(days=1): "დიდი შაბათი",
                      easter: "აღდგომა", easter + _dt.timedelta(days=1): "მიცვალებულთა მოხსენიება"}
            for day in sorted(workdays.holidays(year)):
                past = day < today
                row = QHBoxLayout()
                row.setSpacing(8)
                row.addWidget(Pill(f"{day:%d.%m}", "#F3F5F9" if past else P.FEE_BG, P.MUTED if past else P.NAVY,
                                   minw=52))
                row.addWidget(Label(NAMES.get((day.month, day.day)) or moving.get(day, ""),
                                    P.MUTED if past else P.TEXT, pt=9))
                row.addStretch(1)
                col.addLayout(row)
            col.addStretch(1)
            cols.addLayout(col, 1)
        b.addLayout(cols)
        b.addSpacing(14)
        b.addWidget(Line())
        b.addSpacing(10)
        b.addWidget(Label("დამატებითი დასვენების დღეები (მაგ. მთავრობის დადგენილებით)", P.MUTED, pt=9, bold=True))
        b.addWidget(Label("თითო თარიღი ცალკე ხაზზე, მაგალითად: 25.12.2026", P.MUTED, pt=9))
        b.addSpacing(6)
        self.days = TextArea(4)
        self.days.setPlainText("\n".join(win.settings.get("extra_holidays", [])))
        b.addWidget(self.days)
        b.addSpacing(4)
        self.show_window()
        QTimer.singleShot(80, lambda: None if self.closing else self.days.setFocus())

    def save(self):
        values = []
        for line in self.days.toPlainText().splitlines():
            t = parse_date(line.strip())
            if t:
                values.append(date_dmy(t))
        self.win.settings["extra_holidays"] = values
        ud.save_settings(self.win.settings)
        self.close_window()
        self.win.holidays_changed()
