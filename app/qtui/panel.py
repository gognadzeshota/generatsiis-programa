# -*- coding: utf-8 -*-
"""მართვის პანელი და დოკუმენტების შაბლონების ფანჯარა."""
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

import userdata as ud

from . import palette as P
from .fields import LineField
from .widgets import IconView, Label, Line, Pill, ScrollArea, light_btn
from .windows import ModernWindow

TPL_COLOR = {"order": P.BLUE, "letter1": "#7A4FD6", "letterN": "#7A4FD6", "send": "#C2417A", "swap": P.BLUE}
TPL_ORDER = ("letter1", "letterN", "order", "send", "swap")


def template_keys():
    order = list(TPL_ORDER) + [k for k in ud.TEMPLATES if k not in TPL_ORDER]
    return [k for k in order if k in ud.TEMPLATES]


def _row():
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(0)
    return w, h


def _badge_icon(name, color):
    return IconView(name, 16, color, badge=P.mix(color, P.CARD, 0.88), pad=6)


def _section(layout, text):
    layout.addWidget(Label(text, P.MUTED, pt=9, bold=True))
    layout.addSpacing(5)


def _divider(layout):
    layout.addSpacing(12)
    layout.addWidget(Line())
    layout.addSpacing(10)


class ControlPanel(ModernWindow):
    """შაბლონები, ლექსიკონი, უქმე დღეები, ხელმოწერის მოლოდინი — ერთ ადგილას."""

    def __init__(self, win, anchor, replace=None):
        super().__init__(win, "მართვის პანელი", "sliders", P.BLUE, width=560, anchor=anchor, align="right",
                         subtitle="ყველა ფილის პარამეტრები")
        foot = self.footer()
        foot.addWidget(Label(f"ვერსია {win.version}  ·  განახლება ავტომატურია", P.MUTED, pt=9))
        foot.addStretch(1)
        foot.addWidget(light_btn("შაბლონების საქაღალდე", lambda: self._do(lambda: ud.open_path(ud.DATA_DIR)),
                                 icon="folder"))
        B = self.body_layout
        _section(B, "შაბლონები")
        r, h = _row()
        h.addWidget(_badge_icon("template", P.BLUE))
        h.addSpacing(10)
        h.addWidget(Label("დოკუმენტების შაბლონები"))
        h.addSpacing(8)
        h.addWidget(Pill(str(len(template_keys())), P.FEE_BG, P.NAVY, minw=26))
        h.addStretch(1)
        tb = light_btn("ჩამოშლა", self._templates, icon="chevron", fg=P.NAVY, padx=10, pady=6)
        tb.tip = "შაბლონების სია — რედაქტირება და აღდგენა"
        tb.setFixedWidth(150)
        h.addWidget(tb)
        B.addWidget(r)
        _divider(B)
        _section(B, "ცნობარები")
        r, h = _row()
        h.setSpacing(10)
        h.addWidget(light_btn("ბრუნვების ლექსიკონი", lambda: self._do(win.open_lexicon), icon="lexicon",
                              fg=P.NAVY, pady=10), 1)
        h.addWidget(light_btn("უქმე დღეები", lambda: self._do(win.holidays_dialog), icon="calendar",
                              fg=P.NAVY, pady=10), 1)
        B.addWidget(r)
        _divider(B)
        _section(B, "docflow")
        n = len(win.pending_docflow())
        r, h = _row()
        h.addWidget(_badge_icon("clock", "#C2417A"))
        h.addSpacing(10)
        h.addWidget(Label("ხელმოწერის მოლოდინი"))
        h.addSpacing(8)
        h.addWidget(Pill(str(n), P.FEE_BG if n else "#F3F5F8", P.NAVY if n else P.MUTED, minw=26))
        h.addStretch(1)
        b = light_btn("გახსნა", lambda: self._do(win.open_pending), icon="chevron", fg=P.NAVY, padx=10, pady=6)
        b.setFixedWidth(150)
        b.setEnabled(bool(n))
        h.addWidget(b)
        B.addWidget(r)
        self.show_window(instant=replace is not None)
        if replace is not None:
            replace.close_window(instant=True)

    def _do(self, fn):
        self.close_window(instant=True)
        QTimer.singleShot(0, fn)

    def _templates(self):
        self.win.panel = TemplatesWindow(self.win, self.anchor, replace=self)


class TemplatesWindow(ModernWindow):
    """თითო სტრიქონში შაბლონი, „რედაქტირება“ და „აღდგენა“. 7-ზე მეტ შაბლონზე — ძებნა და გადახვევა."""
    MAX_ROWS = 7

    def __init__(self, win, anchor, replace=None):
        super().__init__(win, "დოკუმენტების შაბლონები", "template", P.BLUE, width=560, anchor=anchor,
                         align="right", subtitle="რედაქტირება და აღდგენა")
        foot = self.footer()
        foot.addWidget(light_btn("მართვის პანელი", self._back, icon="sliders", fg=P.NAVY))
        foot.addStretch(1)
        foot.addWidget(light_btn("შაბლონების საქაღალდე", lambda: self._do(lambda: ud.open_path(ud.DATA_DIR)),
                                 icon="folder"))
        keys = template_keys()
        self.rows = []
        host, search = self.body_layout, None
        if len(keys) > self.MAX_ROWS:            # ბევრი შაბლონი — ძებნა
            sw, sh = _row()
            sh.addWidget(IconView("search", 16, P.MUTED))
            sh.addSpacing(8)
            search = LineField(20, expand=True)
            search.textChanged.connect(self._filter)
            sh.addWidget(search, 1)
            self.body_layout.addWidget(sw)
            self.body_layout.addSpacing(8)
            inner = QWidget()
            host = QVBoxLayout(inner)
            host.setContentsMargins(0, 0, 6, 0)
            host.setSpacing(0)
        for k in keys:
            r, h = _row()
            h.setContentsMargins(0, 3, 0, 3)
            h.addWidget(_badge_icon("template", TPL_COLOR.get(k, P.BLUE)))
            h.addSpacing(10)
            h.addWidget(Label(ud.TEMPLATES[k][1]), 1)
            h.addSpacing(8)
            h.addWidget(light_btn("რედაქტირება", lambda k=k: self._do(lambda: win.edit_template(k)),
                                  icon="edit", fg=P.NAVY, padx=10, pady=6))
            h.addSpacing(6)
            rb = light_btn("", lambda k=k: self._do(lambda: win.restore_template(k)), icon="undo", fg=P.MUTED,
                           padx=7, pady=6)
            rb.tip = "საწყისი შაბლონის აღდგენა (თქვენი ასლი შეინახება)"
            h.addWidget(rb)
            host.addWidget(r)
            self.rows.append((ud.TEMPLATES[k][1].lower(), r))
        if search is not None:
            host.addStretch(1)
            sa = ScrollArea(inner, P.CARD)
            sa.setFixedHeight(self.rows[0][1].sizeHint().height() * self.MAX_ROWS)
            self.body_layout.addWidget(sa)
        self.show_window(instant=replace is not None)
        if replace is not None:
            replace.close_window(instant=True)
        if search is not None:
            QTimer.singleShot(250, lambda: None if self.closing else search.setFocus())

    def _filter(self, text):
        q = text.strip().lower()
        for name, r in self.rows:
            r.setVisible(not q or q in name)

    def _do(self, fn):
        self.close_window(instant=True)
        QTimer.singleShot(0, fn)

    def _back(self):
        self.win.panel = ControlPanel(self.win, self.anchor, replace=self)
