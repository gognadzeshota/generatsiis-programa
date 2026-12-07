# -*- coding: utf-8 -*-
"""დოკუმენტის ეკრანის „ჩარჩო“: სათაური, ეტაპების ზოლი, ფერადი ხაზი. შიგთავსს ქვეკლასი აგებს (build_content);
ჯერ გადმოუტანელ ეკრანებზე — განმარტების ბარათი."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout

from . import palette as P
from .stages import STAGES, TEMPLATE_MENU, nav_keys
from .tiles import NavTile
from .widgets import Button, Card, IconView, Label, Surface

# რომელ ეტაპზე გადმოვა ეკრანის შიგთავსი (qt-gadatana §4)
PORT_STAGE = {"letter": 3, "send": 3, "swap": 4}


class StageScreen(Surface):
    def __init__(self, win, key):
        super().__init__(P.BG)
        self.win, self.key = win, key
        icon, title, topic, addressee, color = STAGES[key]
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)

        head = Surface(P.NAVY)
        h = QHBoxLayout(head)
        h.setContentsMargins(14, 8, 18, 8)
        h.setSpacing(0)
        h.addWidget(Button("მთავარი", lambda: win.show_screen("home"), "home", bg=P.HEAD_BTN, active=P.HEAD_BTN_H,
                           padx=12, pady=6, outside=P.NAVY))
        h.addSpacing(18)
        h.addWidget(IconView(icon, 22, "#FFFFFF", ctx=P.NAVY, badge=color, pad=8))
        h.addSpacing(10)
        h.addWidget(Label(title, "#FFFFFF", P.NAVY, pt=16, bold=True))
        h.addSpacing(16)
        info = QVBoxLayout()
        info.setSpacing(0)
        rows = [("topic", "თემატიკა", topic)] + ([(addressee[0], "ადრესატი", addressee[1])] if addressee else [])
        info.addStretch(1)
        for ic, tip, val in rows:
            r = QHBoxLayout()
            r.setSpacing(4)
            iv = IconView(ic, 14, "#AFC3DD", ctx=P.NAVY)
            iv.tip = tip
            r.addWidget(iv)
            r.addWidget(Label(val, "#AFC3DD", P.NAVY, pt=9))
            r.addStretch(1)
            info.addLayout(r)
        info.addStretch(1)
        h.addLayout(info, 1)
        label, keys = TEMPLATE_MENU[key]
        self.tpl_btn = Button(label, None, "template", bg=P.HEAD_BTN, active=P.HEAD_BTN_H, padx=12, pady=6,
                              outside=P.NAVY)
        self.menu = win.template_menu(keys)
        self.tpl_btn.clicked.connect(lambda _=False: self.menu.popup_under(self.tpl_btn))
        h.addWidget(self.tpl_btn)
        self.head = head
        self.head_extra(h)
        head.setMinimumHeight(60)
        v.addWidget(head)

        band = Surface(P.NAV_BAND)
        b = QHBoxLayout(band)
        b.setContentsMargins(12, 2, 12, 6)
        b.setSpacing(6)
        for k in nav_keys(key):
            b.addWidget(NavTile(k, lambda k=k: win.show_screen(k), current=k == key))
        b.addStretch(1)
        v.addWidget(band)
        stripe = Surface(color)
        stripe.setFixedHeight(3)
        v.addWidget(stripe)
        self.build_content(v, color)

    def head_extra(self, layout):
        """სათაურის მარჯვენა მხარის დამატებითი ღილაკები (მაგ. „ახალი ქეისი“)."""

    def build_content(self, v, color):
        v.addStretch(1)
        card = Card(stripe=color)
        card.setFixedWidth(520)
        c = QVBoxLayout(card)
        c.setContentsMargins(28, 28, 28, 24)
        c.setSpacing(8)
        for text, col, pt, bold in (("ეს ეკრანი Qt-ზე ჯერ არ არის გადმოტანილი", P.NAVY, 12, True),
                                    (f"გადმოვა ეტაპ {PORT_STAGE[self.key]}-ზე. სამუშაოდ გამოიყენეთ ძირითადი პროგრამა.",
                                     P.MUTED, 10, False)):
            lb = Label(text, col, pt=pt, bold=bold, wrap=True)
            lb.setAlignment(Qt.AlignCenter)
            c.addWidget(lb)
        v.addWidget(card, 0, Qt.AlignHCenter)
        v.addStretch(2)
