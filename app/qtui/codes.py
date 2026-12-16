# -*- coding: utf-8 -*-
"""„ამჟამინდელი საკადასტრო კოდი“ — დაყოფილი ერთეულებისთვის (წერილი ურბანულს).

გაერთიანებული ნაკვეთი რამდენიმე ერთეულად თუ დაიყო, ველში ერთი კოდი აღარ ეტევა. ადრე ველი მხოლოდ პირველ კოდს
იღებდა და დანარჩენი ხელით იწერებოდა Word-ში. ახლა:
  • ველი (CodesField) ჩვეულებრივად გამოიყურება — პირველი კოდი + ნიშანი „+2“; ზომა და ადგილი არ იცვლება;
  • დაჭერისას ველიდან იშლება პანელი (CodesPopover) — iPhone-ის ვიჯეტივით, ზამბარით; პანელი ბარათის თავზე
    ცალკე ფენაა (განლაგებას არ ეხება), ბარათს არ სცდება და საფასურის ღილაკებს არ ეხება;
  • შიგნით თითო კოდზე პატარა ველი: ერთი დაჭერა — კოპირება (✓), ორი — შესწორება (Enter/სხვაგან დაჭერა — შენახვა,
    Esc/ცარიელი — გაუქმება), შესწორებულზე ↶ — თავდაპირველის დაბრუნება; ბევრი კოდი — შიგნით გადახვევა.
ერთი კოდისას ველი ზუსტად ძველებურია (ჩვეულებრივი LineField)."""
from PySide6.QtCore import QEasingCurve, QEvent, QObject, QPointF, QRect, QRectF, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QApplication, QWidget

from . import icons
from . import palette as P
from .fields import LineField
from .widgets import font, rrect, scrolling

BADGE_BG, BADGE_FG = "#E4ECFB", P.BLUE
EDIT_BG = "#EEF1FF"


def _lerp(a, b, t):
    return a + (b - a) * t


def _lerp_rect(a, b, t):
    return QRectF(_lerp(a.x(), b.x(), t), _lerp(a.y(), b.y(), t), _lerp(a.width(), b.width(), t),
                  _lerp(a.height(), b.height(), t))


class CodesField(LineField):
    """ჩვეულებრივი ველი; codes > 1 → კითხვადი ველი ნიშნით „+N“, დაჭერა ხსნის პანელს (opened signal)."""
    open_request = Signal()

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.codes = []           # [{"code", "orig", "file"}] — მხოლოდ დაყოფისას (≥2)
        self._badge_w = 0

    # ------------------------------------------------ რეჟიმი
    def split(self):
        return len(self.codes) > 1

    def set_codes(self, codes):
        self.codes = list(codes)
        if self.split():
            self.setReadOnly(True)
            self.setFocusPolicy(Qt.NoFocus)
            self.setCursor(Qt.PointingHandCursor)
            self.set_value(self.codes[0]["code"])
            fm = QFontMetrics(font(8.5, True))
            self._badge_w = fm.horizontalAdvance(f"+{len(self.codes) - 1}") + 14
            self.setTextMargins(self.PADX - 2, 0, self._badge_w + 8, 0)
        else:
            self.setReadOnly(False)
            self.setFocusPolicy(Qt.StrongFocus)
            self.setCursor(Qt.IBeamCursor)
            self._badge_w = 0
            self.setTextMargins(self.PADX - 2, 0, self.PADX - 2, 0)
        self.update()

    def values(self):
        return [c["code"] for c in self.codes]

    def sync_first(self):
        if self.split():
            self.set_value(self.codes[0]["code"])
            self.update()

    # ------------------------------------------------ მოვლენები
    def mousePressEvent(self, e):
        if self.split() and e.button() == Qt.LeftButton:
            e.accept()
            return
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        if self.split() and e.button() == Qt.LeftButton:
            e.accept()
            if self.rect().contains(e.position().toPoint()):
                self.open_request.emit()
            return
        super().mouseReleaseEvent(e)

    def mouseDoubleClickEvent(self, e):
        if self.split():
            e.accept()
            return
        super().mouseDoubleClickEvent(e)

    def contextMenuEvent(self, e):
        if self.split():
            e.accept()
            return
        super().contextMenuEvent(e)

    def paintEvent(self, e):
        super().paintEvent(e)
        if not self.split():
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        f = font(8.5, True)
        fm = QFontMetrics(f)
        h = fm.height() + 4
        r = QRectF(self.width() - self._badge_w - 5, (self.height() - h) / 2, self._badge_w, h)
        p.fillPath(rrect(r, h / 2), QColor(P.bg(BADGE_BG)))
        p.setFont(f)
        p.setPen(QColor(P.fg(BADGE_FG, BADGE_BG)))
        p.drawText(r, Qt.AlignCenter, f"+{len(self.codes) - 1}")
        p.end()


class _Outside(QObject):
    """პანელის გარეთ დაჭერა ხურავს მას (შესწორება ჯერ ინახება)."""

    def __init__(self, pop):
        super().__init__(pop)
        self.pop = pop

    def eventFilter(self, obj, e):
        if e.type() == QEvent.MouseButtonPress and self.pop.is_open():
            try:
                gp = e.globalPosition().toPoint()
            except AttributeError:
                return False
            vis = self.pop.visual_rect().toRect()
            if not QRect(self.pop.mapToGlobal(vis.topLeft()), vis.size()).contains(gp):
                self.pop.collapse()
        return False


class CodesPopover(QWidget):
    """გაშლილი პანელი. ერთი ვიჯეტი ხატავს ყველა პატარა ველს (ცალკე ვიჯეტები არ იქმნება — სწრაფია და გაშლისას
    არ „ციმციმებს“); შესწორებისას ერთი LineField დგება შესაბამის ადგილას."""
    SH = 8              # ჩრდილის ადგილი ვიზუალური პანელის გარშემო
    PAD = 10
    GAP = 6
    RADIUS = 13
    OPEN_MS, CLOSE_MS = 460, 300
    changed = Signal()  # კოდი შესწორდა / დაბრუნდა

    def __init__(self, card, field, bounds):
        """card — თეთრი ბარათი (მშობელი); field — CodesField; bounds() → QRectF ბარათის კოორდინატებში, სადაც
        პანელი უნდა დაეტიოს (საფასურის ღილაკების ქვემოთ, ბარათის კიდეებამდე)."""
        super().__init__(card)
        self.card, self.field, self.bounds = card, field, bounds
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMouseTracking(True)
        self.t = 0.0                    # 0 — დაკეცილი (ველის ადგილას), 1 — გაშლილი
        self.state = "closed"           # closed | opening | open | closing
        self.src = self.dst = QRectF()
        self.off = 0.0                  # შიგნით გადახვევა
        self._off_to = 0.0
        self.hover = -1
        self.hover_undo = False
        self.copied = -1
        self.editing = -1
        self.editor = None
        self.bar_alpha = 0.0
        self._press = None
        self.f = font(10)
        self.fh = font(8.5, True)
        fm = QFontMetrics(self.f)
        self.icon_slot = fm.height() + 6
        self.chip_w = fm.horizontalAdvance("01.81.02.190.041") + 2 * 9 + self.icon_slot
        self.chip_h = fm.height() + 12
        self.head_h = QFontMetrics(self.fh).height() + 6
        self.an = QVariantAnimation(self)
        self.an.valueChanged.connect(self._step)
        self.an.finished.connect(self._anim_done)
        self.scroll_an = QVariantAnimation(self)
        self.scroll_an.setDuration(180)
        self.scroll_an.setEasingCurve(QEasingCurve.OutCubic)
        self.scroll_an.valueChanged.connect(self._scroll_step)
        self.bar_timer = QTimer(self)
        self.bar_timer.setSingleShot(True)
        self.bar_timer.timeout.connect(self._bar_fade)
        self.copy_timer = QTimer(self)
        self.copy_timer.setSingleShot(True)
        self.copy_timer.timeout.connect(self._copied_off)
        self._outside = _Outside(self)
        self.hide()

    # ================================================================ გეომეტრია
    def codes(self):
        return self.field.codes

    def is_open(self):
        return self.state in ("opening", "open")

    def _field_rect(self):
        tl = self.field.mapTo(self.card, self.field.rect().topLeft())
        return QRectF(tl.x(), tl.y(), self.field.width(), self.field.height())

    def _layout_for(self, width):
        inner = width - 2 * self.PAD
        cols = max(1, int((inner + self.GAP) // (self.chip_w + self.GAP)))
        cols = min(cols, len(self.codes()))
        cw = (inner - (cols - 1) * self.GAP) / cols
        rows = (len(self.codes()) + cols - 1) // cols
        return cols, cw, rows

    def _target(self):
        """გაშლილი პანელის ადგილი: ველთან ახლოს, ბარათის საზღვრებში."""
        b = self.bounds()
        fr = self._field_rect()
        n = len(self.codes())
        cols = min(n, 3)
        want_w = 2 * self.PAD + cols * self.chip_w + (cols - 1) * self.GAP
        w = min(max(want_w, fr.width()), b.width())
        x = fr.center().x() - w / 2
        x = max(b.left(), min(x, b.right() - w))
        cols, cw, rows = self._layout_for(w)
        want_h = self.head_h + 2 * self.PAD - 4 + rows * self.chip_h + (rows - 1) * self.GAP
        h = min(want_h, b.height())
        y = fr.top() - (h - fr.height()) / 2           # ველის ცენტრიდან ორივე მხარეს
        y = max(b.top(), min(y, b.bottom() - h))
        return QRectF(x, y, w, h)

    def visual_rect(self):
        """ვიზუალური პანელი საკუთარ კოორდინატებში."""
        return QRectF(self.SH, self.SH, self.width() - 2 * self.SH, self.height() - 2 * self.SH)

    def _apply_geom(self):
        r = _lerp_rect(self.src, self.dst, self.t)
        self.setGeometry(QRectF(r.x() - self.SH, r.y() - self.SH, r.width() + 2 * self.SH,
                                r.height() + 2 * self.SH).toAlignedRect())
        self._place_editor()
        self.update()

    def _content(self):
        """(cols, cw, ხილული სიმაღლე, სრული სიმაღლე) — ყოველთვის გაშლილი ზომით: გაშლისას შიგთავსი არ
        გადალაგდება (ადრე სვეტები 2→3 ხტოდა), მთლიანად მასშტაბდება — iPhone-ის ვიჯეტივით."""
        cols, cw, rows = self._layout_for(self.dst.width())
        view_h = self.dst.height() - self.head_h - self.PAD + 4
        full = rows * self.chip_h + (rows - 1) * self.GAP + self.PAD
        return cols, cw, view_h, full

    def _local_chip(self, i):
        """პატარა ველი გაშლილი პანელის საკუთარ კოორდინატებში (0,0 — პანელის ზედა მარცხენა კუთხე)."""
        cols, cw, _vh, _full = self._content()
        r, c = divmod(i, cols)
        return QRectF(self.PAD + c * (cw + self.GAP), self.head_h + r * (self.chip_h + self.GAP) - self.off,
                      cw, self.chip_h)

    def _chip_rect(self, i):
        v = self.visual_rect()
        return self._local_chip(i).translated(v.left(), v.top())

    def _max_off(self):
        _c, _cw, vh, full = self._content()
        return max(0.0, full - vh)

    def _undo_rect(self, i):
        r = self._chip_rect(i)
        s = self.icon_slot
        return QRectF(r.right() - s - 2, r.top() + (r.height() - s) / 2, s, s)

    def _at(self, pos):
        if self.state != "open":
            return -1
        v = self.visual_rect()
        clip = QRectF(v.left(), v.top() + self.head_h - 2, v.width(), v.height() - self.head_h + 2)
        if not clip.contains(pos):
            return -1
        for i in range(len(self.codes())):
            if self._chip_rect(i).contains(pos):
                return i
        return -1

    # ================================================================ გაშლა / დაკეცვა
    def expand(self):
        if self.is_open() or len(self.codes()) < 2:
            return
        self.src = self._field_rect()
        self.dst = self._target()
        self.off = self._off_to = 0.0
        self.hover, self.copied = -1, -1
        self.state = "opening"
        self.raise_()
        self.show()
        QApplication.instance().installEventFilter(self._outside)
        self.setFocus(Qt.OtherFocusReason)
        # iPhone-ის ვიჯეტის მსგავსი ზამბარა: მცირე გადაჭარბება და რბილი დადგომა
        curve = QEasingCurve(QEasingCurve.OutBack)
        curve.setOvershoot(0.85)
        self._run(self.t, 1.0, self.OPEN_MS, curve)

    def collapse(self, instant=False):
        if self.state in ("closed", "closing") and not instant:
            return
        self._commit()
        QApplication.instance().removeEventFilter(self._outside)
        self.src = self._field_rect()          # ველი შეიძლება გადაადგილდა (ფანჯრის ზომა)
        if instant:
            self.an.stop()
            self.t = 0.0
            self._anim_done(force_closed=True)
            return
        self.state = "closing"
        self._run(self.t, 0.0, self.CLOSE_MS, QEasingCurve(QEasingCurve.InOutCubic))

    def _run(self, a, b, ms, curve):
        self.an.stop()
        self.an.setStartValue(float(a))
        self.an.setEndValue(float(b))
        self.an.setDuration(int(ms * max(0.35, abs(b - a))))
        self.an.setEasingCurve(curve)
        self.an.start()

    def _step(self, v):
        self.t = float(v)
        self._apply_geom()

    def _anim_done(self, force_closed=False):
        if self.state == "opening" and not force_closed:
            self.state = "open"
            self.t = 1.0
            self._apply_geom()
            self._hover_from_cursor()
            if self._max_off() > 0:              # მეტი კოდია, ვიდრე ჩანს — ზოლი წამით გამოჩნდება (iPhone-ის მსგავსად)
                self.bar_alpha = 1.0
                self.bar_timer.start(1100)
                self.update()
        elif self.state == "closing" or force_closed:
            self.state = "closed"
            self.t = 0.0
            self.hide()
            self.field.update()

    def relayout(self):
        """ფანჯრის ზომა შეიცვალა — გაშლილი პანელი ახალ ადგილს იკავებს."""
        if self.state == "open":
            self.dst = self._target()
            self.off = min(self.off, self._max_off())
            self._apply_geom()
        elif self.state != "closed":
            self.collapse(instant=True)

    def hideEvent(self, e):
        """ეკრანი შეიცვალა / ახალი ქეისი — გაშლილი პანელი უხმოდ იკეცება."""
        super().hideEvent(e)
        if self.state != "closed":
            self.collapse(instant=True)

    # ================================================================ შესწორება
    def _start_edit(self, i):
        self._commit()
        self.copied = -1
        self.editing = i
        ed = LineField(pt=10, expand=True, parent=self)
        ed.set_value(self.codes()[i]["code"])
        ed.selectAll()
        ed.installEventFilter(self)
        self.editor = ed
        self._place_editor()
        ed.show()
        ed.setFocus(Qt.MouseFocusReason)
        self.update()

    def _place_editor(self):
        if self.editor is None or self.editing < 0:
            return
        r = self._chip_rect(self.editing).toAlignedRect()
        self.editor.setGeometry(r)
        v = self.visual_rect()
        top = v.top() + self.head_h - 2
        self.editor.setVisible(r.top() >= top - 1 and r.bottom() <= v.bottom() + 1)

    def _commit(self, cancel=False):
        if self.editor is None:
            return
        ed, i = self.editor, self.editing
        self.editor, self.editing = None, -1
        val = ed.text().strip().lstrip("№").strip()
        ed.removeEventFilter(self)
        ed.hide()
        ed.deleteLater()
        if not cancel and val and 0 <= i < len(self.codes()) and val != self.codes()[i]["code"]:
            self.codes()[i]["code"] = val
            self.field.sync_first()
            self.changed.emit()
        if self.is_open():
            self.setFocus(Qt.OtherFocusReason)
        self.update()

    def _restore(self, i):
        c = self.codes()[i]
        if c["code"] != c["orig"]:
            c["code"] = c["orig"]
            self.field.sync_first()
            self.changed.emit()
        self.update()

    def eventFilter(self, obj, e):
        if obj is self.editor:
            if e.type() == QEvent.KeyPress:
                if e.key() in (Qt.Key_Return, Qt.Key_Enter):
                    QTimer.singleShot(0, self._commit)
                    return True
                if e.key() == Qt.Key_Escape:
                    QTimer.singleShot(0, lambda: self._commit(cancel=True))
                    return True
            elif e.type() == QEvent.FocusOut:
                QTimer.singleShot(0, self._commit)
        return False

    # ================================================================ მაუსი / კლავიატურა
    def _hover_from_cursor(self):
        from PySide6.QtGui import QCursor
        pos = QPointF(self.mapFromGlobal(QCursor.pos()))
        self._set_hover(pos)

    def _set_hover(self, pos):
        i = self._at(pos)
        u = i >= 0 and self._edited(i) and self._undo_rect(i).contains(pos)
        if (i, u) != (self.hover, self.hover_undo):
            self.hover, self.hover_undo = i, u
            self.setCursor(Qt.PointingHandCursor if i >= 0 else Qt.ArrowCursor)
            self.update()

    def _edited(self, i):
        c = self.codes()[i]
        return c["code"] != c["orig"]

    def mouseMoveEvent(self, e):
        if not scrolling():
            self._set_hover(e.position())

    def leaveEvent(self, e):
        self.hover, self.hover_undo = -1, False
        self.update()

    def mousePressEvent(self, e):
        e.accept()
        self._press = (self._at(e.position()), self.hover_undo) if e.button() == Qt.LeftButton else None

    def mouseReleaseEvent(self, e):
        e.accept()
        press, self._press = self._press, None
        if press is None or e.button() != Qt.LeftButton:
            return
        i = self._at(e.position())
        if i < 0 or i != press[0]:
            return                       # დაჭერა და აშვება ერთ ველზე უნდა იყოს
        if self._edited(i) and self._undo_rect(i).contains(e.position()):
            self._restore(i)
            return
        if i == self.editing:
            return
        QApplication.clipboard().setText(self.codes()[i]["code"])
        self.copied = i
        self.copy_timer.start(1100)
        self.update()

    def mouseDoubleClickEvent(self, e):
        e.accept()
        i = self._at(e.position())
        if i >= 0 and not (self._edited(i) and self._undo_rect(i).contains(e.position())):
            self._start_edit(i)

    def _copied_off(self):
        self.copied = -1
        self.update()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.collapse()
            e.accept()
            return
        super().keyPressEvent(e)

    def wheelEvent(self, e):
        mx = self._max_off()
        if mx <= 0 or self.state != "open":
            e.accept()                   # გარე გვერდი პანელის ქვეშ არ უნდა გადაიხვიოს
            return
        e.accept()
        self._commit()
        px = e.pixelDelta().y()
        dy = -px if px else -e.angleDelta().y() / 120 * (self.chip_h + self.GAP)
        self._off_to = max(0.0, min(mx, self._off_to + dy))
        if px:                           # თაჩპადი — თითს უშუალოდ მისდევს
            self.scroll_an.stop()
            self.off = self._off_to
            self.update()
        else:
            self.scroll_an.stop()
            self.scroll_an.setStartValue(self.off)
            self.scroll_an.setEndValue(self._off_to)
            self.scroll_an.start()
        self.bar_alpha = 1.0
        self.bar_timer.start(900)
        self._set_hover(e.position())

    def _scroll_step(self, v):
        self.off = float(v)
        self._place_editor()
        self.update()

    def _bar_fade(self):
        an = QVariantAnimation(self)
        an.setDuration(350)
        an.setStartValue(1.0)
        an.setEndValue(0.0)
        an.valueChanged.connect(lambda v: (setattr(self, "bar_alpha", float(v)), self.update()))
        an.start(QVariantAnimation.DeleteWhenStopped)

    # ================================================================ ხატვა
    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        t = max(0.0, min(1.0, self.t))
        v = self.visual_rect()
        radius = _lerp(5, self.RADIUS, min(1.0, t))
        # რბილი ჩრდილი — მხოლოდ გაშლისას ჩნდება
        sh = min(1.0, t * 1.4)
        for k in range(self.SH, 0, -2):
            a = int(14 * sh * (1 - k / (self.SH + 1)))
            p.fillPath(rrect(v.adjusted(-k, -k + 2, k, k + 2), radius + k), QColor(16, 32, 64, a))
        card_bg = P.bg(P.CARD)
        p.fillPath(rrect(v, radius), QColor(card_bg))
        p.setPen(QPen(QColor(P.bg("#C9D6EA" if t > 0.05 else P.BORDER)), 1))
        p.drawPath(rrect(v.adjusted(0.5, 0.5, -0.5, -0.5), radius))

        # დაკეცილი ველის სახე ქრება, პატარა ველები ჩნდება (გადადნობა)
        old_a = max(0.0, 1 - t / 0.35)
        if old_a > 0:
            p.setOpacity(old_a)
            p.setFont(font(11))
            p.setPen(QColor(P.fg(P.TEXT, P.CARD)))
            p.drawText(v.adjusted(LineField.PADX, 0, -8, 0), Qt.AlignVCenter | Qt.AlignLeft,
                       self.codes()[0]["code"] if self.codes() else "")
        new_a = max(0.0, min(1.0, (t - 0.3) / 0.5))
        if new_a <= 0:
            p.end()
            return
        p.setOpacity(new_a)
        p.setClipPath(rrect(v, radius))
        # შიგთავსი გაშლილი პანელის ზომითაა დალაგებული და მიმდინარე ზომაზე მასშტაბდება (გადალაგების გარეშე)
        dw, dh = max(1.0, self.dst.width()), max(1.0, self.dst.height())
        k = min(v.width() / dw, v.height() / dh) if self.state != "open" else 1.0
        p.save()
        p.translate(v.left(), v.top() + (1 - new_a) * 6)       # შემოსვლისას ოდნავ ქვემოდან ამოდის
        p.scale(k, k)
        p.setFont(self.fh)
        p.setPen(QColor(P.fg(P.MUTED, P.CARD)))
        p.drawText(QRectF(self.PAD + 2, 4, dw - 2 * self.PAD, self.head_h - 4),
                   Qt.AlignVCenter | Qt.AlignLeft, f"დაყოფილი ერთეულები · {len(self.codes())}")
        p.setClipRect(QRectF(0, self.head_h - 2, dw, dh - self.head_h + 1), Qt.IntersectClip)
        for i, c in enumerate(self.codes()):
            r = self._local_chip(i)
            if r.bottom() < self.head_h - 4 or r.top() > dh:
                continue
            self._paint_chip(p, i, c, r)
        p.restore()
        # გადახვევის ზოლი (iOS-ის მსგავსად — მხოლოდ გადახვევისას)
        mx = self._max_off()
        if mx > 0 and self.bar_alpha > 0:
            _c, _cw, vh, full = self._content()
            track_top = v.top() + self.head_h
            bh = max(18.0, vh * vh / full)
            by = track_top + (vh - bh) * (self.off / mx)
            p.setOpacity(new_a * self.bar_alpha * 0.55)
            p.fillPath(rrect(QRectF(v.right() - 5, by, 3, bh - 4), 1.5), QColor(P.bg("#8A97A8")))
        p.end()

    def _paint_chip(self, p, i, c, r):
        edited = self._edited(i)
        bad = not _valid(c["code"])
        hov = i == self.hover
        if i == self.copied:
            fill, border = "#E3F5EA", "#8FD1A8"
        elif edited:
            fill, border = EDIT_BG, "#B9C5F5"
        else:
            fill, border = ("#EEF3FB" if hov else "#F6F8FB"), ("#C9D6EA" if hov else P.BORDER)
        if bad:
            border = "#D92D20"
        rr = r.adjusted(0.5, 0.5, -0.5, -0.5)
        p.fillPath(rrect(rr, 7), QColor(P.bg(fill)))
        p.setPen(QPen(QColor(P.bg(border)), 1))
        p.drawPath(rrect(rr, 7))
        if i == self.editing:
            return
        s = self.icon_slot
        p.setFont(self.f)
        p.setPen(QColor(P.fg(P.TEXT, fill)))
        text_r = r.adjusted(9, 0, -(s + 4), 0)
        p.drawText(text_r, Qt.AlignVCenter | Qt.AlignLeft,
                   QFontMetrics(self.f).elidedText(c["code"], Qt.ElideRight, int(text_r.width())))
        # ხატულის ადგილი: ✓ — დაკოპირდა; ↶ — შესწორებულის დაბრუნება; მიტანისას — კოპირების მინიშნება
        isz = s - 8
        ir = QRectF(r.right() - s - 2, r.top() + (r.height() - s) / 2, s, s)
        ix, iy = ir.x() + (ir.width() - isz) / 2, ir.y() + (ir.height() - isz) / 2
        if i == self.copied:
            icons.draw(p, "check", ix, iy, isz, P.fg("#1E7A45", fill))
        elif edited:
            if self.hover_undo and hov:
                p.fillPath(rrect(ir.adjusted(1, 1, -1, -1), 5), QColor(P.bg("#DDE3FB")))
            icons.draw(p, "undo", ix, iy, isz, P.fg("#3A4DB0", fill))
        elif hov:
            p.setOpacity(p.opacity() * 0.7)
            icons.draw(p, "files", ix, iy, isz, P.fg(P.MUTED, fill))
            p.setOpacity(min(1.0, p.opacity() / 0.7))

    def tip_at(self, pos):
        i = self._at(QPointF(pos))
        if i < 0 or i == self.editing:
            return ""
        c = self.codes()[i]
        if self._edited(i) and self._undo_rect(i).contains(QPointF(pos)):
            return f"თავდაპირველის დაბრუნება: {c['orig']}"
        lines = [c.get("file") or ""]
        if self._edited(i):
            lines.append(f"შეცვლილია ხელით (ამონაწერში: {c['orig']})")
        lines.append("დაჭერა — კოპირება · ორჯერ დაჭერა — შესწორება")
        return "\n".join(x for x in lines if x)


def _valid(code):
    import engine
    return bool(engine.CAD_RE.fullmatch(code or ""))
