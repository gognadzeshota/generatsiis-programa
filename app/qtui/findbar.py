# -*- coding: utf-8 -*-
"""Ctrl+F — ფრაზის ძებნა მიმდინარე ეკრანის ველებში/წარწერებში და ჩაგდებული დოკუმენტების ტექსტში.
Enter / F3 — შემდეგი, Shift+Enter — წინა, Esc — დახურვა. დოკუმენტის შედეგზე დაწკაპუნება ფაილს ხსნის.

მონიშვნა — ნახევრად გამჭვირვალე „მარკერი“ ნაპოვნი სიმბოლოების თავზე (თავად ველი არ იცვლება, მაუსს არ იჭერს)."""
import os
import re
import sys

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPen, QTextCursor, QTextLayout, QTextOption
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLabel, QVBoxLayout, QWidget

import engine

from . import palette as P
from .docs import DocsPanel, _FileName, open_file
from .fields import Check, Chip, LineField, TextArea
from .tiles import LiftTile
from .widgets import Button, IconView, Label, ScrollArea, font, rrect
from .windows import ModernWindow

HL, HL_CUR = QColor(255, 205, 40, 105), QColor(255, 130, 0, 150)
BAR_W = 590
MAX_DOC_HITS = 60
SHOWN_DOC_HITS = 6


def find_regex(q):
    """ძებნის ფრაზა → regex, რომელიც უგულებელყოფს ჰარებს/ხაზის გადატანას, ბრჭყალების სახეს,
    №/N/#-ს და ტირეების სახეს (დოკუმენტიდან კოპირებისას ესენი ხშირად იცვლება)."""
    out = []
    for ch in re.sub(r"\s+", "", q or "")[:300]:
        if ch in "\"„“”«»'’‚":
            out.append("[\"„“”«»'’‚]")
        elif ch in "№N#":
            out.append("(?:№|N|#)?")          # ველში ნომერი ხშირად „№“-ის გარეშე წერია
        elif ch in "-–—":
            out.append("[-–—]")
        else:
            out.append(re.escape(ch))
    return re.compile(r"\s*".join(out), re.IGNORECASE) if out else None


# ---------------------------------------------------------------- რა ტექსტი უჩანს ვიჯეტს და სად
def text_of(w):
    if isinstance(w, LineField):
        return w.text()
    if isinstance(w, TextArea):
        return w.toPlainText()
    if isinstance(w, Chip):
        return w._parts()[1]
    if isinstance(w, _FileName):
        return w.text
    if isinstance(w, (QLabel, Check)):
        return w.text()
    if isinstance(w, LiftTile):
        return "\n".join(b[0] for b in w.text_blocks())
    return ""


def _one_line(w, text, a, b, f, x):
    """ერთხაზიანი, ვერტიკალურად ცენტრში დახატული ტექსტი."""
    fm = QFontMetrics(f)
    x0, x1 = x + fm.horizontalAdvance(text[:a]), x + fm.horizontalAdvance(text[:b])
    return [QRectF(x0, (w.height() - fm.height()) / 2, x1 - x0, fm.height())]


def _label_rects(w, text, a, b):
    area = w.contentsRect().adjusted(w.margin(), w.margin(), -w.margin(), -w.margin())
    return _layout_rects(w, text, a, b, w.font(), area, w.alignment(), w.wordWrap())


def _tile_rects(w, a, b):
    """ფილაზე ტექსტი ვიჯეტი არ არის (იხატება) — ადგილებს თავად ფილა ამბობს."""
    out, start = [], 0
    for text, area, f, flags in w.text_blocks():
        i, j = max(a - start, 0), min(b - start, len(text))
        if i < j:
            rects = _layout_rects(w, text, i, j, f, area, flags, bool(flags & Qt.TextWordWrap))
            out += [r.translated(w.content_origin()) for r in rects]
        start += len(text) + 1
    return out


def _layout_rects(device, text, a, b, f, area, al, wrap):
    """[a, b) სიმბოლოები ტექსტში, რომელიც area-ში al სწორებით (და გადატანით) იხატება."""
    lay = QTextLayout(text.replace("\n", " "), f, device)
    opt = QTextOption()
    opt.setWrapMode(QTextOption.WordWrap if wrap else QTextOption.ManualWrap)
    lay.setTextOption(opt)
    lines, y = [], 0.0
    lay.beginLayout()
    while True:
        line = lay.createLine()
        if not line.isValid():
            break
        line.setLineWidth(area.width() if wrap else 100000)
        line.setPosition(QPointF(0, y))
        y += line.height()
        lines.append(line)
    lay.endLayout()
    top = area.y()
    if al & Qt.AlignVCenter:
        top += (area.height() - y) / 2
    elif al & Qt.AlignBottom:
        top += area.height() - y
    out = []
    for line in lines:
        s, e = line.textStart(), line.textStart() + line.textLength()
        i, j = max(a, s), min(b, e)
        if i >= j:
            continue
        x = area.x()
        if al & Qt.AlignHCenter:
            x += (area.width() - line.naturalTextWidth()) / 2
        elif al & Qt.AlignRight:
            x += area.width() - line.naturalTextWidth()
        x0, x1 = line.cursorToX(i)[0], line.cursorToX(j)[0]
        out.append(QRectF(x + x0, top + line.y(), x1 - x0, line.height()))
    return out


def rects_of(w, a, b):
    """ნაპოვნი [a, b) სიმბოლოების მართკუთხედები მარკერის კოორდინატებში."""
    text = text_of(w)
    if isinstance(w, TextArea):
        lines = {}
        c = QTextCursor(w.document())
        for i in range(a, min(b, len(text)) + 1):
            c.setPosition(i)
            r = w.cursorRect(c)
            x = r.left()
            lo, hi, h = lines.get(r.top(), (x, x, r.height()))
            lines[r.top()] = (min(lo, x), max(hi, x), h)
        return [QRectF(lo, y, hi - lo, h) for y, (lo, hi, h) in lines.items() if hi > lo]
    if isinstance(w, LineField):
        fm = QFontMetrics(w.font())
        x = w.cursorRect().left() + 5 - fm.horizontalAdvance(text[:w.cursorPosition()])    # ველი შეიძლება გადახვეული იყოს
        return [r & QRectF(3, 0, w.width() - 6, w.height()) for r in _one_line(w, text, a, b, w.font(), x)]
    if isinstance(w, Chip):
        icon = w._parts()[0]
        return _one_line(w, text, a, b, w.f, w.PADX + (QFontMetrics(w.f).height() if icon else 0))
    if isinstance(w, Check):
        return _one_line(w, text, a, b, w.font(), w.BOX + 8)
    if isinstance(w, _FileName):
        return [r & QRectF(w.rect()) for r in _one_line(w, text, a, b, w.font(), 0)]
    if isinstance(w, LiftTile):
        return _tile_rects(w, a, b)
    return _label_rects(w, text, a, b)


class _Marker(QWidget):
    def __init__(self, target, spans):
        self.host = target.viewport() if isinstance(target, TextArea) else target
        super().__init__(self.host)
        self.target, self.spans, self.cur = target, spans, None
        self.source = text_of(target)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setFocusPolicy(Qt.NoFocus)
        self.host.installEventFilter(self)
        if isinstance(target, TextArea):
            target.updateRequest.connect(self._moved)      # გადახვევისას viewport შვილებსაც გადაადგილებს
        self._moved()
        self.show()

    def _moved(self, *_):
        if self.geometry() != self.host.rect():
            self.setGeometry(self.host.rect())
        self.update()

    def eventFilter(self, obj, e):
        if e.type() == QEvent.Resize:
            self._moved()
        return False

    def drop(self):
        self.host.removeEventFilter(self)
        if isinstance(self.target, TextArea):
            self.target.updateRequest.disconnect(self._moved)
        self.hide()
        self.deleteLater()

    def paintEvent(self, e):
        if text_of(self.target) != self.source:       # ველი შეიცვალა — ძველი პოზიციები აღარ ემთხვევა
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        for span in self.spans:
            for r in rects_of(self.target, *span):
                if r.width() > 0:
                    p.fillPath(rrect(r.adjusted(-0.5, 0, 0.5, 0), 3), HL_CUR if span == self.cur else HL)
        p.end()


class _DocRow(QWidget):
    """ნაპოვნი ადგილი დოკუმენტში — დაწკაპუნებით ფაილი იხსნება."""

    def __init__(self, win, path, page, ctx):
        super().__init__()
        self.win, self.path = win, path
        self.hover = self.down = False
        self.setCursor(Qt.PointingHandCursor)
        h = QHBoxLayout(self)
        h.setContentsMargins(8, 3, 8, 3)
        h.setSpacing(6)
        h.addWidget(IconView("doc", 14, P.BLUE), 0, Qt.AlignTop)
        self.label = Label(f"{os.path.basename(path)} — გვ. {page}:  …{ctx}…", pt=9, wrap=True)
        h.addWidget(self.label, 1)

    def enterEvent(self, e):
        self.hover = True
        self.update()

    def leaveEvent(self, e):
        self.hover = False
        self.update()

    def mousePressEvent(self, e):
        self.down = e.button() == Qt.LeftButton
        e.accept()

    def mouseReleaseEvent(self, e):
        down, self.down = self.down, False
        e.accept()
        if down and self.rect().contains(e.position().toPoint()):
            open_file(self.win, self.path)

    def paintEvent(self, e):
        if self.hover:
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing)
            p.fillPath(rrect(self.rect(), 6), QColor(P.bg("#EEF3FB")))
            p.end()


class _DocList(QWidget):
    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillPath(rrect(self.rect(), 8), QColor(P.bg(P.CARD)))
        p.end()


class FindBar(QWidget):
    def __init__(self, win):
        super().__init__(win)
        self.hide()
        self.win = win
        self.hits, self.cur, self.markers = [], -1, {}
        self.doc_head = None            # სიის სათაური; მასზე დაწკაპუნება შლის/კეცავს სიას
        self.doc_rows = []
        self.folded = False
        v = QVBoxLayout(self)
        v.setContentsMargins(8, 6, 8, 6)
        v.setSpacing(6)
        h = QHBoxLayout()
        h.setSpacing(4)
        h.addWidget(IconView("search", 18, "#FFFFFF", ctx=P.NAVY))
        h.addSpacing(2)
        self.entry = LineField(30, pt=11, expand=True)
        self.entry.installEventFilter(self)
        h.addWidget(self.entry, 1)
        self.count = Label("", "#AFC3DD", P.NAVY, pt=9)
        self.count.setFixedWidth(QFontMetrics(font(9)).horizontalAdvance("ეკრანზე: 888/888") + 8)
        h.addWidget(self.count)
        for icon, cmd, tip in (("up", lambda: self.step(-1), "წინა (Shift+Enter)"),
                               ("down", lambda: self.step(1), "შემდეგი (Enter)"),
                               ("x", self.close_bar, "დახურვა (Esc)")):
            b = Button("", cmd, icon, bg="#2C4D78", active="#36598A", padx=6, pady=5, outside=P.NAVY)
            b.tip = tip
            h.addWidget(b)
        v.addLayout(h)
        self.docs = _DocList()
        self.docs_v = QVBoxLayout(self.docs)
        self.docs_v.setContentsMargins(4, 6, 4, 6)
        self.docs_v.setSpacing(0)
        v.addWidget(self.docs)
        self.docs.hide()
        self.setFixedWidth(BAR_W)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.search)
        self.entry.textChanged.connect(lambda _t: self.timer.start(220))
        win.installEventFilter(self)
        QApplication.instance().installEventFilter(self)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillPath(rrect(self.rect(), 10), QColor(P.bg(P.NAVY)))
        p.setPen(QPen(QColor(255, 255, 255, 45), 1))       # ღამის რეჟიმში ზოლის ფერი სათაურისას ემთხვევა
        p.drawPath(rrect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 10))
        p.end()

    # ------------------------------------------------ კლავიშები
    def eventFilter(self, obj, e):
        t = e.type()
        if obj is self.win and t == QEvent.Resize and self.isVisible():
            self._place()
        if obj is self.doc_head and t == QEvent.MouseButtonRelease and obj.rect().contains(e.position().toPoint()):
            self._fold(not self.folded)
            return True
        if t != QEvent.KeyPress:
            return False
        if obj is self.entry:
            if e.key() in (Qt.Key_Return, Qt.Key_Enter):
                if self.timer.isActive():
                    self.search()
                else:
                    self.step(-1 if e.modifiers() & Qt.ShiftModifier else 1)
                return True
            if e.key() == Qt.Key_Escape:
                self.close_bar()
                return True
        if not isinstance(obj, QWidget) or obj.window() is not self.win or ModernWindow.open_windows:
            return False
        mods = e.modifiers()
        ctrl_f = (mods & Qt.ControlModifier and not mods & Qt.AltModifier
                  and (e.key() == Qt.Key_F or (sys.platform == "win32" and e.nativeVirtualKey() == 70)))
        if ctrl_f:                                   # ქართულ განლაგებაზეც — ფიზიკური კოდით
            self.open_bar()
            return True
        if e.key() == Qt.Key_F3:
            if self.isVisible():
                self.step(-1 if mods & Qt.ShiftModifier else 1)
            else:
                self.open_bar()
            return True
        return False

    # ------------------------------------------------ გახსნა / დახურვა
    def _place(self):
        self.adjustSize()
        self.move(self.win.width() - self.width() - 24, 64)

    def open_bar(self):
        sel = ""
        w = QApplication.focusWidget()
        if w is not self.entry:
            if isinstance(w, LineField):
                sel = w.selectedText()
            elif isinstance(w, TextArea):
                sel = w.textCursor().selectedText()
        self._place()
        self.show()
        self.raise_()
        if sel.strip():
            self.entry.set_value(sel.strip())
        self.entry.setFocus()
        self.entry.selectAll()
        self.search()

    def close_bar(self):
        self.timer.stop()                      # აკრეფისთანავე Esc — დაგეგმილმა ძებნამ აღარ უნდა მონიშნოს
        self._unmark()
        self.hits, self.cur = [], -1
        self.hide()

    # ------------------------------------------------ ძებნა
    def _unmark(self):
        for m in self.markers.values():
            try:
                m.drop()
            except RuntimeError:               # ვიჯეტი (და მარკერიც) უკვე წაშლილია
                pass
        self.markers = {}

    def search(self):
        self.timer.stop()
        self._unmark()
        self.hits, self.cur = [], -1
        self.doc_head, self.doc_rows, self.folded = None, [], False
        while self.docs_v.count():
            item = self.docs_v.takeAt(0)
            if item.widget():
                item.widget().hide()
                item.widget().deleteLater()
        self.docs.hide()
        rx = find_regex(self.entry.text()) if self.isVisible() else None
        if not rx:
            self.count.setText("")
            self._place()
            return
        screen = self.win.stack.currentWidget()
        found = []
        for w in screen.findChildren(QWidget):
            text = text_of(w)
            if not text or isinstance(w, _Marker) or not w.isVisibleTo(screen):
                continue
            spans = [m.span() for m in rx.finditer(text) if m.end() > m.start()]
            if spans:
                at = w.mapTo(screen, QPoint(0, 0))
                found.append(((at.y(), at.x()), w, spans))
        for _, w, spans in sorted(found, key=lambda f: f[0]):       # ზემოდან ქვემოთ
            self.markers[w] = _Marker(w, spans)
            self.hits += [(w, s) for s in spans]
        self._search_docs(rx, screen)
        self._place()
        self.raise_()
        if self.hits:
            self.step(1)
        else:
            self.count.setText("ეკრანზე: 0")

    def _search_docs(self, rx, screen):
        paths = []
        for panel in screen.findChildren(DocsPanel):
            if not panel.dead:
                paths += [p for p in panel.paths() if p not in paths]
        res = []
        for path in paths:
            d = engine.cached_doc(path)
            if d is None:
                continue
            pages = list(d.pages)
            for i, t in getattr(d, "ocr", {}).items():
                if 0 <= i < len(pages) and len(pages[i].strip()) < 80:
                    pages[i] = t
            for i, t in enumerate(pages):
                for m in rx.finditer(t or ""):
                    if len(res) > MAX_DOC_HITS:
                        break
                    a, b = max(0, m.start() - 40), min(len(t), m.end() + 40)
                    res.append((path, i + 1, re.sub(r"\s+", " ", t[a:b]).strip()))
        if not res:
            return
        more = "+" if len(res) > MAX_DOC_HITS else ""
        self.doc_title = f"დოკუმენტებში: {len(res)}{more}"
        self.doc_head = Label("", P.NAVY, pt=9, bold=True)
        self.doc_head.setContentsMargins(8, 0, 8, 0)
        self.doc_head.setCursor(Qt.PointingHandCursor)
        self.doc_head.installEventFilter(self)
        self.docs_v.addWidget(self.doc_head)
        for path, page, ctx in res[:SHOWN_DOC_HITS]:
            self.doc_rows.append(_DocRow(self.win, path, page, ctx))
        if len(res) > SHOWN_DOC_HITS:
            tail = Label(f"… და კიდევ {len(res) - SHOWN_DOC_HITS}", P.MUTED, pt=8)
            tail.setContentsMargins(8, 2, 8, 0)
            self.doc_rows.append(tail)
        for r in self.doc_rows:
            self.docs_v.addWidget(r)
        self.docs.show()
        self._fold(False)

    def _fold(self, folded):
        """სია იკეცება სათაურამდე, როცა მიმდინარე შედეგს ფარავს (და გადახვევით თავს ვერ აარიდებს)."""
        if self.doc_head is None:
            return
        self.folded = folded
        for r in self.doc_rows:
            r.setVisible(not folded)
        self.doc_head.setText(self.doc_title + ("   (ჩამოშლა ▾)" if folded else "   (დააწკაპუნეთ — ფაილი გაიხსნება)"))
        # სიის სიმაღლე ზუსტად შიგთავსისაა (გადატანილი ხაზების ჩათვლით)
        self.docs_v.invalidate()
        # დაკეცილზე გადასატანი ხაზი არ რჩება და totalHeightForWidth -1-ს აბრუნებს (სია სრულად ქრებოდა)
        self.docs.setFixedHeight(self.docs_v.totalHeightForWidth(BAR_W - 16) if self.docs_v.hasHeightForWidth()
                                 else self.docs_v.sizeHint().height())
        self.layout().activate()
        self._place()

    # ------------------------------------------------ გადასვლა
    def step(self, d):
        if not self.hits:
            return
        if 0 <= self.cur < len(self.hits):
            old = self.markers.get(self.hits[self.cur][0])
            self.cur = (self.cur + d) % len(self.hits)
            if old is not None:
                old.cur = None
                old.update()
        else:
            self.cur = 0 if d > 0 else len(self.hits) - 1
        w, span = self.hits[self.cur]
        try:
            m = self.markers[w]
            m.cur = span
            self._reveal(w, span)
            m.update()
        except (KeyError, RuntimeError):        # ვიჯეტი ძებნის შემდეგ წაიშალა
            self.search()
            return
        self.count.setText(f"ეკრანზე: {self.cur + 1}/{len(self.hits)}")

    def _reveal(self, w, span):
        """მიმდინარე შედეგი ეკრანზე უნდა ჩანდეს: ველის შიგნით და გადახვევად არეში."""
        if isinstance(w, LineField):
            if not w.hasFocus():
                w.setCursorPosition(span[1])
                w.setCursorPosition(span[0])
        elif isinstance(w, TextArea):
            c = w.textCursor()
            c.setPosition(span[0])
            w.setTextCursor(c)
            w.ensureCursorVisible()
        self._fold(False)
        rects = rects_of(w, *span)
        hit = rects[0] if rects else QRectF(0, 0, 1, 20)
        top = int(hit.y())
        host = w.viewport() if isinstance(w, TextArea) else w
        at = host.mapTo(self.win, QPoint(int(hit.x()), top))
        left, right = at.x(), at.x() + int(hit.width())
        under = right > self.x() and left < self.x() + self.width()      # ზოლის ქვეშ შეიძლება მოხვდეს
        y_win = at.y()                                                   # სად აღმოჩნდება გადახვევის შემდეგ
        p = w.parentWidget()
        while p is not None:
            if isinstance(p, ScrollArea):
                body, h = p.widget(), p.viewport().height()
                y = host.mapTo(body, QPoint(0, top)).y()
                area_top = p.viewport().mapTo(self.win, QPoint(0, 0)).y()
                margin = max(8, self.geometry().bottom() - area_top + 12) if under else 8
                if y < p.p + margin or y + 30 > p.p + h:
                    goal = max(0.0, min(y - max(h / 3, margin), float(p.verticalScrollBar().maximum())))
                    y_win -= int(goal - p.p)
                    p.scroll_to(goal)
            p = p.parentWidget()
        if under and y_win < self.geometry().bottom() + 4:
            self._fold(True)
