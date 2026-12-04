# -*- coding: utf-8 -*-
"""ეტაპი 0: მინიმალური Qt ფანჯარა — „გენერაციის“ მთავარი ეკრანის მსგავსი (ზედა ზოლი, ფილები, ფორმის ეკრანი
ბევრი ველით), რომ გაიზომოს: გაშვება, ჩაკეცვა/აკეცვა, ეკრანების და რეჟიმის გადართვა — შავი/ცარიელი კადრის გარეშე.

ცალკე გაშვება:  pythonw app\\qtui\\probe.py   (გაზომვით — tools\\qtmeasure.py)
ეს ფაილი საბოლოო ინტერფეისის ნაწილი არ არის — ეტაპ 1-ში ნამდვილი ვიჯეტებით ჩანაცვლდება.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
APP_DIR = os.path.dirname(HERE)
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

from PySide6.QtCore import Qt, QRectF, QSize  # noqa: E402
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen  # noqa: E402
from PySide6.QtWidgets import (QApplication, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,  # noqa: E402
                               QPushButton, QScrollArea, QStackedWidget, QVBoxLayout, QWidget)

from qtui.palette import C  # noqa: E402

IS_WIN = sys.platform == "win32"


def title_bar(win, dark):
    """Windows-ის სათაურის ზოლი მუქი/ღია (theme.title_bar-ის ლოგიკა: DWMWA_USE_IMMERSIVE_DARK_MODE 20, ძველზე 19)."""
    if not IS_WIN:
        return
    try:
        import ctypes
        hwnd = int(win.winId())
        val = ctypes.c_int(1 if dark else 0)
        for attr in (20, 19):
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(val), ctypes.sizeof(val)) == 0:
                break
    except Exception:
        pass


class Tile(QWidget):
    """ფილა: ერთი ვიჯეტი, საკუთარი paintEvent — მომრგვალებული ბარათი anti-aliasing-ით, ჩრდილის გარეშე
    (მომხმარებლის მოთხოვნა: ფილებს ჩრდილი აღარ სჭირდება). Tk-ში აქ ~10 ცალკე ფანჯარა იყო."""

    def __init__(self, title, sub, color, parent=None):
        super().__init__(parent)
        self.title, self.sub, self.color = title, sub, color
        self.hover = False
        self.setFixedSize(276, 262)
        self.setAttribute(Qt.WA_Hover, True)
        self.setCursor(Qt.PointingHandCursor)

    def enterEvent(self, e):
        self.hover = True
        self.update()

    def leaveEvent(self, e):
        self.hover = False
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(r, 12, 12)
        p.fillPath(path, QColor(C.card_hover if self.hover else C.card))
        p.setPen(QPen(QColor(self.color if self.hover else C.border), 1))
        p.drawPath(path)
        # ხატულის ფერადი რბილი კვადრატი
        ic = QRectF(r.center().x() - 38, 40, 76, 76)
        sq = QPainterPath()
        sq.addRoundedRect(ic, 18, 18)
        col = QColor(self.color)
        col.setAlpha(40)
        p.fillPath(sq, col)
        p.setPen(QPen(QColor(self.color), 3, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawRoundedRect(ic.adjusted(22, 16, -22, -16), 4, 4)
        p.drawLine(ic.left() + 30, ic.top() + 32, ic.right() - 30, ic.top() + 32)
        p.drawLine(ic.left() + 30, ic.top() + 42, ic.right() - 30, ic.top() + 42)
        # ტექსტი
        p.setPen(QColor(C.text))
        f = QFont("Sylfaen", 12)
        f.setBold(True)
        p.setFont(f)
        p.drawText(QRectF(16, 132, r.width() - 32, 60), Qt.AlignHCenter | Qt.AlignTop | Qt.TextWordWrap, self.title)
        p.setPen(QColor(C.muted))
        p.setFont(QFont("Sylfaen", 9))
        p.drawText(QRectF(16, 196, r.width() - 32, 50), Qt.AlignHCenter | Qt.AlignTop | Qt.TextWordWrap, self.sub)
        p.end()


class Card(QFrame):
    """ბარათი ფორმის ეკრანისთვის — QSS-ით (border-radius), ცალკე ფანჯრის გარეშე."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("card")


class Header(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(64)

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(C.navy))
        p.end()


TILES = [
    ("კონფიგურაციის მოხსნა", [
        ("წერილი ურბანულ სააგენტოში", "კონფიგურაციის მოხსნა · ურბანული", "blue"),
        ("ბრძანება", "აუქციონის პირობის შესრულება", "blue"),
        ("წერილი განმცხადებელს", "ხელმოწერილი ბრძანების გაგზავნა", "send"),
    ]),
    ("მხარის ჩანაცვლება (სარგებლობა)", [
        ("ბრძანება", "მოიჯარის/მოსარგებლის შეცვლა", "blue"),
        ("კორესპონდენცია", "ბრძანების გაგზავნა განმცხადებელს", "send"),
        (None, None, None),
    ]),
]


def qss():
    return f"""
    QWidget#page {{ background: {C.bg}; }}
    QScrollArea, QScrollArea > QWidget > QWidget {{ background: {C.bg}; border: none; }}
    QFrame#card {{ background: {C.card}; border: 1px solid {C.border}; border-radius: 12px; }}
    QLabel {{ color: {C.text}; background: transparent; }}
    QLabel#sec {{ color: {C.title}; font-size: 13pt; font-weight: bold; }}
    QLabel#muted {{ color: {C.muted}; }}
    QLineEdit {{ background: {C.card}; color: {C.text}; border: 1px solid {C.border}; border-radius: 5px;
                 padding: 4px 6px; selection-background-color: {C.blue}; }}
    QLineEdit:focus {{ border: 1px solid {C.blue}; }}
    QPushButton#head {{ color: {C.head_text}; background: transparent; border: 1px solid rgba(255,255,255,60);
                        border-radius: 8px; padding: 6px 14px; }}
    QPushButton#head:hover {{ background: rgba(255,255,255,30); }}
    """


class ProbeWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("გენერაცია — Qt (ეტაპი 0)")
        self.resize(1360, 780)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        head = Header()
        hl = QHBoxLayout(head)
        hl.setContentsMargins(24, 0, 24, 0)
        t = QLabel("გენერაცია")
        t.setStyleSheet("color: white; font-size: 16pt; font-weight: bold;")
        hl.addWidget(t)
        hl.addStretch(1)
        self.b_page = QPushButton("ფორმის ეკრანი")
        self.b_page.setObjectName("head")
        self.b_page.clicked.connect(lambda: self.show_page(1 - self.stack.currentIndex()))
        self.b_theme = QPushButton("ღამე")
        self.b_theme.setObjectName("head")
        self.b_theme.clicked.connect(self.toggle_theme)
        hl.addWidget(self.b_page)
        hl.addWidget(self.b_theme)
        lay.addWidget(head)

        self.stack = QStackedWidget()
        self.stack.addWidget(self._home())
        self.stack.addWidget(self._form())
        lay.addWidget(self.stack, 1)
        self.apply_theme()

    def _home(self):
        page = QWidget()
        page.setObjectName("page")
        v = QVBoxLayout(page)
        v.setContentsMargins(40, 30, 40, 30)
        v.addStretch(1)
        for sec, tiles in TILES:
            lb = QLabel(sec)
            lb.setObjectName("sec")
            v.addWidget(lb, 0, Qt.AlignHCenter)
            row = QHBoxLayout()
            row.addStretch(1)
            for title, sub, col in tiles:
                if title is None:
                    w = QWidget()
                    w.setFixedSize(276, 262)
                else:
                    w = Tile(title, sub, getattr(C, col))
                row.addWidget(w)
                row.addSpacing(16)
            row.addStretch(1)
            v.addLayout(row)
            v.addSpacing(24)
        v.addStretch(1)
        return page

    def _form(self):
        """ბრძანების ეკრანის მსგავსი დატვირთვა: ~12 ბარათი × 6 ველი (≈ 150 ვიჯეტი) გადახვევადში."""
        sa = QScrollArea()
        sa.setWidgetResizable(True)
        page = QWidget()
        page.setObjectName("page")
        v = QVBoxLayout(page)
        v.setContentsMargins(40, 24, 40, 24)
        v.setSpacing(14)
        for i in range(12):
            card = Card()
            g = QGridLayout(card)
            g.setContentsMargins(18, 14, 18, 14)
            g.setHorizontalSpacing(14)
            hd = QLabel(f"ჯგუფი {i + 1} — ხელშეკრულება და ოქმი")
            hd.setObjectName("sec")
            g.addWidget(hd, 0, 0, 1, 4)
            for j in range(6):
                lb = QLabel(["ხელშეკრულების თარიღი", "ნომერი", "მისამართი", "ფართობი", "ს.კ.", "განმცხადებელი"][j])
                lb.setObjectName("muted")
                e = QLineEdit("01.12.2026" if j == 0 else "ქ. თბილისში, ვაჟა-ფშაველას გამზირის №46-ში")
                g.addWidget(lb, 1 + j // 2, (j % 2) * 2)
                g.addWidget(e, 1 + j // 2, (j % 2) * 2 + 1)
            v.addWidget(card)
        sa.setWidget(page)
        return sa

    def apply_theme(self):
        self.setStyleSheet(qss())
        self.b_theme.setText("დღე" if C.is_dark() else "ღამე")
        for t in self.findChildren(Tile):
            t.update()
        title_bar(self, C.is_dark())

    def toggle_theme(self):
        C.set_mode("light" if C.is_dark() else "dark")
        self.apply_theme()

    def show_page(self, i):
        self.stack.setCurrentIndex(i)
        self.b_page.setText("მთავარი" if i == 1 else "ფორმის ეკრანი")


def make_app(argv=None):
    try:
        import userdata as ud
        ud.set_app_id()               # ამოცანების ზოლის ხატულა — ფანჯრის შექმნამდე
    except Exception:
        pass
    app = QApplication.instance() or QApplication(argv or sys.argv)
    app.setFont(QFont("Sylfaen", 10))
    return app


def main():
    app = make_app()
    if "--dark" in sys.argv:
        C.set_mode("dark")
    w = ProbeWindow()
    w.showMaximized()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
