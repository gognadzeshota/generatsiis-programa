# -*- coding: utf-8 -*-
"""დოკუმენტის ცვლილება (PDF და DjVu): გვერდების წაშლა, გადაადგილება, ამოტრიალება, ფაილების გაერთიანება და
DjVu → PDF. ერთი ფანჯარა ორი ადგილიდან იხსნება: მთავარი ეკრანის ღილაკიდან „დოკუმენტის ცვლილება“ (ცარიელი —
ფაილები ჩაიგდება) და ქეისის დოკუმენტის გვერდით აიქონიდან.

ყველა გვერდი პატარა სურათადაა. დაწკაპუნება — მონიშვნა; ზედა ზოლის მოქმედებები მხოლოდ მონიშნულებს ეხება;
გადათრევა — რიგის შეცვლა (მონიშნულის გადათრევა ყველა მონიშნულს გადაიტანს).

„საქაღალდეში შევინახო“ (ნაგულისხმევად მონიშნული): შედეგი ძველი ფაილის ნაცვლად ჩაიწერება, გაერთიანებისას —
ცალკეული ფაილების ნაცვლად (ძველების ასლი %APPDATA%\\Brdzaneba\\backup_pages-ში რჩება). მოუნიშნავი: საქაღალდეში
ძველი ფაილები უცვლელია — მთავარი ეკრანიდან შედეგი ახალ ფაილად იწერება, ქეისიდან — მხოლოდ პროგრამაში.
ყველაფერი ადგილობრივად (PDF — PyMuPDF, DjVu — djvuedit.py და djvu_rs)."""
import math
import os
import re
import threading
import time
import traceback

from PySide6.QtCore import QFile, QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFontMetrics, QImage, QPainter, QPen, QPixmap, QTransform
from PySide6.QtWidgets import (QAbstractButton, QFileDialog, QGridLayout, QHBoxLayout, QSizePolicy, QVBoxLayout,
                               QWidget)

import engine
import userdata as ud

from . import icons
from . import palette as P
from .fields import Check, LineField, ctrl_action
from .widgets import Button, IconView, Label, Line, ScrollArea, elide, font, light_btn, rrect, scrolling
from .windows import CloseButton, ModernWindow, PopMenu, Toast, ask_yes_no, show_error
from .work import expand_paths, log_error, path_key

DEL_RED = "#E5484D"
SRC_COLORS = ("#2E6BD9", "#D9822B", "#0E9F8E", "#7A4FD6", "#C2417A", "#3C6E8F", "#8A9A2B", "#B4533C")
COMPRESS_LEVELS = {"high": (200, 85), "mid": (150, 70), "low": (100, 50)}     # DPI, JPEG ხარისხი
COMPRESS_NAMES = {"high": "მაღალი ხარისხი", "mid": "საშუალო", "low": "მინიმალური ზომა"}
DJVU_JPEG = 85          # DjVu → PDF: შავ-თეთრი გვერდი უდანაკარგოდ რჩება, ფერადი — JPEG (ფაილი 3-ჯერ პატარაა)


def _backup(path):
    """გადასაწერი ან წასაშლელი ფაილის ასლი — შემთხვევითი ცვლილება რომ დაბრუნდეს."""
    try:
        if not os.path.exists(path) or ud.original_of(path) != path:
            return                      # ახალი ან ერთჯერადი (მხოლოდ პროგრამის) ფაილი
        os.makedirs(ud.BACKUP_DIR, exist_ok=True)
        dst = os.path.join(ud.BACKUP_DIR, time.strftime("%Y%m%d-%H%M%S_") + os.path.basename(path))
        base, ext = os.path.splitext(dst)
        n = 2
        while os.path.exists(dst):
            dst = f"{base} ({n}){ext}"
            n += 1
        with open(path, "rb") as fh, open(dst, "wb") as out:
            out.write(fh.read())
        ud.prune_backups()
    except OSError:
        log_error(traceback.format_exc())
        raise                           # ასლის გარეშე ფაილს არ ვცვლით


def _write(out_path, data):
    tmp = out_path + ".tmp_generacia"
    with open(tmp, "wb") as fh:
        fh.write(data)
    try:
        os.replace(tmp, out_path)
    except OSError:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def edit_file(path, pages, rotate=None, order=None, out_path=None, compress=None):
    """გვერდების წაშლა, მობრუნება და გადალაგება. rotate — {გვერდი: გრადუსი საათის ისრით}, order — ახალი რიგი;
    ნომრები ყველგან ძველი ფაილისაა. out_path — სად ჩაიწეროს (ნაგულისხმევად path-ის ადგილას).
    compress — შეკუმშვის დონე (COMPRESS_LEVELS) ან None. ბრუნავს (წაშლილი, მობრუნებული, (უშეკუმშავი, საბოლოო)
    ზომა ბაიტებში)."""
    pages = sorted(set(pages))
    rotate = {i: d % 360 for i, d in (rotate or {}).items() if d % 360 and i not in pages}
    out_path = out_path or path
    with open(path, "rb") as fh:
        data = fh.read()
    _backup(out_path)
    if path.lower().endswith((".djvu", ".djv")):
        import djvuedit
        if pages or rotate or order:
            out = djvuedit.edit_pages(data, pages, rotate, order)
        else:
            out = data                        # მხოლოდ პროგრამის ასლის საქაღალდეში გადატანა
    else:
        import pymupdf as fitz
        with engine.PDF_LOCK:
            d = fitz.open(stream=data, filetype="pdf")
            for i, deg in rotate.items():        # ჯერ მობრუნება — ნომრები წაშლამდე ძველია
                pg = d[i]
                pg.set_rotation((pg.rotation + deg) % 360)
            if order:                             # რიგიც და წაშლაც ერთად
                d.select([i for i in order if i not in pages])
            elif pages:
                d.delete_pages(list(pages))
            out = d.tobytes(garbage=3, deflate=True) if (pages or rotate or order) else data
            d.close()
    plain = len(out)
    if compress and not _is_djvu(path):
        out = compress_bytes(out, compress)
    engine.forget(path)                       # ძველი ასლი ქეშიდან (Windows-ზე ფაილს აღარ „ეჭიდება“)
    engine.forget(out_path)
    _write(out_path, out)
    engine.forget(out_path)                   # შუალედში (წაკითხვისას) ქეშში მოხვედრილი ძველი ასლიც
    return len(pages), len(rotate), (plain, len(out))


def _is_djvu(path):
    return path.lower().endswith((".djvu", ".djv"))


def as_pdf_bytes(data, djvu):
    if not djvu:
        return data
    import djvu_rs
    return djvu_rs.Document.from_bytes(data).to_pdf(dpi=0, jpeg_quality=DJVU_JPEG)


def build_pdf(sources, plan):
    """ახალი PDF რამდენიმე ფაილის გვერდებისგან. sources: [(შიგთავსი, DjVu?)]; plan: [(ფაილი, გვერდი, მობრუნება)]
    საბოლოო რიგით. DjVu ჯერ PDF-ად გადადის. ბრუნავს ახალი ფაილის შიგთავსს."""
    import pymupdf as fitz
    pdfs = {i: as_pdf_bytes(sources[i][0], sources[i][1]) for i in {s for s, _, _ in plan}}
    with engine.PDF_LOCK:
        docs = {i: fitz.open(stream=d, filetype="pdf") for i, d in pdfs.items()}
        out = fitz.open()
        runs = []                      # ზედიზედ მდგარი გვერდები ერთი ჩასმით — ფაილი ზედმეტად არ იბერება
        for src, page, _ in plan:
            if runs and runs[-1][0] == src and runs[-1][2] + 1 == page:
                runs[-1][2] = page
            else:
                runs.append([src, page, page])
        last = {r[0]: k for k, r in enumerate(runs)}
        for k, (src, a, b) in enumerate(runs):
            out.insert_pdf(docs[src], from_page=a, to_page=b, final=int(k == last[src]))
        for pos, (_, _, deg) in enumerate(plan):
            if deg:
                pg = out[pos]
                pg.set_rotation((pg.rotation + deg) % 360)
        data = out.tobytes(garbage=3, deflate=True)
        out.close()
        for d in docs.values():
            d.close()
    return data


def compress_bytes(data, level):
    """PDF-ის შეკუმშვა: სურათები მითითებულ DPI-მდე ჩამოდის (ტექსტი და ვექტორი უცვლელია), ფაილი იფუთება.
    თუ შედეგი ორიგინალზე პატარა არ არის — ორიგინალი რჩება."""
    import pymupdf as fitz
    dpi, quality = COMPRESS_LEVELS[level]
    with engine.PDF_LOCK:
        d = fitz.open(stream=data, filetype="pdf")
        try:
            try:
                d.rewrite_images(dpi_threshold=dpi, dpi_target=dpi, quality=quality)
            except (AttributeError, TypeError):   # PyMuPDF-ის ამ ვერსიაში სურათების ფუნქცია სხვაგვარადაა
                pass
            out = d.tobytes(garbage=4, deflate=True, clean=True)
        finally:
            d.close()
    return out if len(out) < len(data) else data


def split_pdf(data, cut):
    """ერთი PDF ორად: პირველი `cut` გვერდი და დანარჩენი. ბრუნავს ორ შიგთავსს."""
    import pymupdf as fitz
    with engine.PDF_LOCK:
        d = fitz.open(stream=data, filetype="pdf")
        a, b = fitz.open(), fitz.open()
        try:
            a.insert_pdf(d, from_page=0, to_page=cut - 1)
            b.insert_pdf(d, from_page=cut, to_page=d.page_count - 1)
            return a.tobytes(garbage=3, deflate=True), b.tobytes(garbage=3, deflate=True)
        finally:
            a.close()
            b.close()
            d.close()


def free_path(path, taken=()):
    """path, თუ ასეთი ფაილი არ არის (ან ის ისედაც ჩასანაცვლებელია — taken); თორემ „სახელი (2).pdf“."""
    base, ext = os.path.splitext(path)
    keys = {path_key(p) for p in taken}
    n, out = 2, path
    while os.path.exists(out) and path_key(out) not in keys:
        out = f"{base} ({n}){ext}"
        n += 1
    return out


def remove_file(path):
    """გაერთიანებული/გარდაქმნილი ძველი ფაილი — Recycle Bin-ში, თუ დისკს აქვს; თორემ იშლება (ასლი უკვე შენახულია)."""
    if not os.path.exists(path):
        return True
    try:
        r = QFile.moveToTrash(path)
        if (r[0] if isinstance(r, tuple) else r) and not os.path.exists(path):
            return True
    except Exception:
        pass
    try:
        os.remove(path)
        return True
    except OSError:
        return False


class _Grid(QWidget):
    """ყველა გვერდი ერთ ვიჯეტზე იხატება (ასობით გვერდზეც მსუბუქია); მაუსი — მონიშვნა და გადათრევა."""
    CW, CH = 150, 206              # უჯრა (სურათი + ნომერი)
    TW, TH = 128, 170              # სურათის მაქსიმალური ზომა
    GAP = 14
    DRAG_MIN = 8                   # ამაზე ნაკლები გადაადგილება — ჩვეულებრივი დაწკაპუნებაა

    def __init__(self, ed, cols):
        super().__init__()
        self.ed, self.cols = ed, cols
        self.setAcceptDrops(False)
        self.hover = -1
        self.drag = None
        self.src = {}              # გვერდი → სურათი (QPixmap, ეკრანის პიქსელებში)
        self.cache = {}            # (გვერდი, კუთხე) → პატარა სურათი
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)
        self.edge = QTimer(self)
        self.edge.timeout.connect(self._edge_scroll)

    def height_for(self, n):
        rows = max(1, -(-n // self.cols))
        return rows * (self.CH + self.GAP)

    def minimumSizeHint(self):
        return QSize(self.cols * (self.CW + self.GAP), self.height_for(self.ed.n))

    def sizeHint(self):
        return self.minimumSizeHint()

    def _left(self):
        shown = min(self.cols, max(1, self.ed.n))           # იმდენი უჯრა, რამდენი გვერდიცაა — ცენტრში
        return max(0, (self.width() - shown * (self.CW + self.GAP)) // 2)

    def cell_rect(self, pos):
        return QRectF(self._left() + (pos % self.cols) * (self.CW + self.GAP) + self.GAP / 2,
                      (pos // self.cols) * (self.CH + self.GAP) + self.GAP / 2, self.CW, self.CH)

    def slot_at(self, pt):
        """წერტილი → ბადის ადგილი (0 … n-1)."""
        col = min(self.cols - 1, max(0, int((pt.x() - self._left()) // (self.CW + self.GAP))))
        row = max(0, int(pt.y() // (self.CH + self.GAP)))
        return min(self.ed.n - 1, row * self.cols + col)

    def page_at(self, pt):
        """წერტილი უჯრის შიგნითაა? → გვერდის საწყისი ნომერი, თორემ -1."""
        if not self.ed.n:
            return -1
        pos = self.slot_at(pt)
        return self.ed.order[pos] if self.cell_rect(pos).contains(pt) else -1

    # ------------------------------------------------ სურათები
    def set_image(self, i, image):
        pm = QPixmap.fromImage(image)
        self.src[i] = pm
        for key in [k for k in self.cache if k[0] == i]:
            del self.cache[key]
        self.update()

    def thumb(self, i, deg):
        pm = self.cache.get((i, deg))
        if pm is None and i in self.src:
            dpr = self.devicePixelRatioF()
            pm = self.src[i]
            if deg:
                pm = pm.transformed(QTransform().rotate(deg), Qt.SmoothTransformation)
            pm = pm.scaled(round(self.TW * dpr), round(self.TH * dpr), Qt.KeepAspectRatio, Qt.SmoothTransformation)
            pm.setDevicePixelRatio(dpr)
            self.cache[(i, deg)] = pm
        return pm

    # ------------------------------------------------ ხატვა
    def paintEvent(self, e):
        ed = self.ed
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        clip = QRectF(e.rect())
        group = self.drag["group"] if self.drag and self.drag["on"] else ()
        for pos, i in enumerate(ed.order):
            r = self.cell_rect(pos)
            if not r.intersects(clip):
                continue
            dead = i in ed.sel
            picked = i in ed.pick and not dead
            hover = i == self.hover and not scrolling()
            deg = 0 if dead else ed.rot.get(i, 0)
            if i in group:
                border, fill, bw = P.BLUE, "#D6E4FB", 3
            elif dead:
                border, fill, bw = DEL_RED, "#FDECEC", 3
            elif picked:
                border, fill, bw = P.BLUE, "#E8F0FD", 3
            else:
                border, fill, bw = (P.BLUE if hover else P.BORDER), ("#F2F6FD" if hover else "#F7F9FC"), \
                    (2 if hover else 1)
            box = QRectF(r.x(), r.y(), self.CW, self.CH - 26).adjusted(bw / 2, bw / 2, -bw / 2, -bw / 2)
            p.fillPath(rrect(box, 12), QColor(P.bg(fill)))
            p.setPen(QPen(QColor(P.bg(border)), bw))
            p.setBrush(Qt.NoBrush)
            p.drawPath(rrect(box, 12))
            pm = self.thumb(i, deg)
            cx, cy = r.x() + self.CW / 2, r.y() + 12 + self.TH / 2
            if pm is not None:
                dpr = pm.devicePixelRatio()
                w, h = pm.width() / dpr, pm.height() / dpr
                p.setOpacity(0.45 if dead else 1.0)      # წასაშლელი — მკრთალი
                p.drawPixmap(QPointF(round(cx - w / 2), round(cy - h / 2)), pm)
                p.setOpacity(1.0)
            else:
                p.setFont(font(9))
                p.setPen(QColor(P.fg("#A3ADBA", fill)))
                p.drawText(QRectF(cx - 20, cy - 12, 40, 24), Qt.AlignCenter, "…")
            if dead or picked:                           # ნიშანი: ✓ — მონიშნული, ✕ — წასაშლელი
                badge = QRectF(r.x() + self.CW - 28, r.y() + 4, 24, 24)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(P.bg(DEL_RED if dead else P.BLUE)))
                p.drawEllipse(badge)
                icons.draw(p, "x" if dead else "check", badge.x() + 5, badge.y() + 5, 14, "#FFFFFF", 2.6)
            src, page = ed.pages_map[i]
            many = ed.is_merge()
            text = str(pos + 1)
            if many:
                text += f" · ფ.{ed.file_no(src)}, გვ.{page + 1}"
                p.setPen(Qt.NoPen)                       # რომელი ფაილის გვერდია — ფერადი ხაზი
                p.setBrush(QColor(P.bg(ed.sources[src]["color"])))
                p.drawRoundedRect(QRectF(r.x() + 18, r.y() + self.CH - 31, self.CW - 36, 4), 2, 2)
            elif pos != i:
                text += f" (იყო {i + 1})"
            if dead:
                text += " · წაიშლება"
            elif deg:
                text += " · " + ({90: "90°↻", 180: "180°", 270: "90°↺"} if many else
                                 {90: "90° მარჯვნივ", 180: "180°", 270: "90° მარცხნივ"})[deg]
            color = DEL_RED if dead else (P.BLUE if deg or picked or (pos != i and not many) else P.MUTED)
            p.setFont(font(9, True))
            p.setPen(QColor(P.fg(color, P.CARD)))
            p.drawText(QRectF(r.x() - 7, r.y() + self.CH - 24, self.CW + 14, 24), Qt.AlignCenter, text)
        p.end()

    # ------------------------------------------------ მაუსი
    def mousePressEvent(self, e):
        e.accept()
        if e.button() != Qt.LeftButton or self.ed.saving:
            return
        i = self.page_at(e.position())
        if i >= 0:
            self.drag = {"i": i, "from": e.globalPosition(), "at": e.globalPosition(), "on": False, "group": []}

    def mouseMoveEvent(self, e):
        d = self.drag
        if d is None:
            i = self.page_at(e.position())
            if i != self.hover:
                self.hover = i
                self.update()
            return
        d["at"] = e.globalPosition()
        if not d["on"]:
            delta = d["at"] - d["from"]
            if abs(delta.x()) + abs(delta.y()) < self.DRAG_MIN:
                return
            d["on"] = True
            i = d["i"]
            d["group"] = [x for x in self.ed.order if x in self.ed.pick] if i in self.ed.pick else [i]
            self.setCursor(Qt.SizeAllCursor)
            self.edge.start(40)
            self.update()
        self._drag_to()

    def _drag_to(self):
        d = self.drag
        order = self.ed.order
        target = order[self.slot_at(self.mapFromGlobal(d["at"]))]
        group = d["group"]
        if target in group:
            return
        # წინ გადათრევისას სამიზნის შემდეგ დგება, უკან — სამიზნის წინ
        forward = order.index(target) > order.index(d["i"])
        rest = [x for x in order if x not in group]
        k = rest.index(target) + (1 if forward else 0)
        self.ed.set_order(rest[:k] + group + rest[k:])

    def _edge_scroll(self):
        """გადათრევისას ზედა/ქვედა კიდესთან სია თავად გადაიხვევა — შორს გადასატანად."""
        d = self.drag
        if not d or not d["on"] or self.ed.closing:
            self.edge.stop()
            return
        sa = self.ed.sa
        y = sa.viewport().mapFromGlobal(d["at"]).y()
        step = -18 if y < 40 else (18 if y > sa.viewport().height() - 40 else 0)
        if step:
            sb = sa.verticalScrollBar()
            sb.setValue(sb.value() + step)
            self._drag_to()

    def mouseReleaseEvent(self, e):
        e.accept()
        d, self.drag = self.drag, None
        self.edge.stop()
        if d is None or self.ed.saving:
            return
        if d["on"]:
            self.setCursor(Qt.PointingHandCursor)
            self.update()
        elif self.page_at(e.position()) == d["i"]:
            self.ed.toggle(d["i"])

    def leaveEvent(self, e):
        if self.hover != -1:
            self.hover = -1
            self.update()


class _SourceChip(QWidget):
    """ერთი ფაილი სიაში: ფერი, ნომერი, სახელი. დაწკაპუნება — ამ ფაილის ყველა გვერდის მონიშვნა; ✕ — სიიდან."""

    def __init__(self, ed, src, number, removable, width):
        super().__init__()
        self.ed, self.src, self.number = ed, src, number
        self.down = self.hover = False
        info = ed.sources[src]
        self.color = info["color"]
        self.name = os.path.basename(info["orig"])
        self.n = info["n"]
        self.tip = info["orig"] + "\n(დაწკაპუნება — ამ ფაილის გვერდების მონიშვნა)"
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(width, 30)
        self.x = None
        if removable:
            self.x = CloseButton(lambda: ed.remove_source(src), self)
            self.x.tip = "სიიდან ამოღება (ფაილი არ იშლება)"
            self.x.move(width - 27, 3)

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
            self.ed.pick_source(self.src)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillPath(rrect(self.rect(), 8), QColor(P.bg("#EEF3FB" if self.hover else "#F3F5F9")))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(P.bg(self.color)))
        p.drawRoundedRect(QRectF(8, 8, 5, 14), 2.5, 2.5)
        f = font(9)
        p.setFont(f)
        tail = f"  ·  {self.n} გვ."
        tw = QFontMetrics(f).horizontalAdvance(tail)
        room = self.width() - 20 - tw - (32 if self.x else 8)
        text = elide(f"{self.number}. {self.name}", f, room)
        p.setPen(QColor(P.fg(P.TEXT, "#F3F5F9")))
        p.drawText(QRectF(20, 0, room, 30), Qt.AlignVCenter | Qt.AlignLeft, text)
        used = QFontMetrics(f).horizontalAdvance(text)
        p.setPen(QColor(P.fg(P.MUTED, "#F3F5F9")))
        p.drawText(QRectF(20 + used, 0, tw + 2, 30), Qt.AlignVCenter | Qt.AlignLeft, tail)
        p.end()


class _RoundBtn(QAbstractButton):
    """მრგვალი ლურჯი ღილაკი მსხვილი თეთრი ნახატით (ზომა და სტილი ერთნაირი ყველასთვის)."""
    D = 40          # ღილაკის დიამეტრი
    G = 18          # ნახატის ზომა (24-იანი ბადიდან)

    def __init__(self, cmd, tip):
        super().__init__()
        self.tip = tip
        self.setFixedSize(self.D, self.D)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.clicked.connect(lambda _=False: cmd())

    def glyph(self, p, c):
        raise NotImplementedError

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if not self.isEnabled():
            col = "#A9C2EE"
        elif self.isDown() or self.underMouse():
            col = P.BLUE_D
        else:
            col = P.BLUE
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(P.bg(col)))
        p.drawEllipse(QRectF(1, 1, self.D - 2, self.D - 2))
        self.glyph(p, self.D / 2)
        p.end()

    def pen(self):
        return QPen(QColor("#FFFFFF"), 2.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)


class _AddBtn(_RoundBtn):
    """პლუსი — ფაილის დამატება: ორი სიმეტრიული ხაზი ცენტრში."""

    def glyph(self, p, c):
        h = self.G / 2
        p.setPen(self.pen())
        p.drawLine(QPointF(c - h, c), QPointF(c + h, c))
        p.drawLine(QPointF(c, c - h), QPointF(c, c + h))


class _ResetBtn(_RoundBtn):
    """X — ფანჯრის დარესეტება (სიმეტრიული, იგივე სისქის თეთრი ხაზებით, როგორც პლუსი)."""

    def glyph(self, p, c):
        h = self.G / 2 * 0.85
        p.setPen(self.pen())
        p.drawLine(QPointF(c - h, c - h), QPointF(c + h, c + h))
        p.drawLine(QPointF(c + h, c - h), QPointF(c - h, c + h))


class _EditorDrop(QWidget):
    """ცარიელი რედაქტორი (მთავარი ეკრანიდან): ჩასაგდები/დასაწკაპუნებელი ველი."""

    def __init__(self, cmd):
        super().__init__()
        self.cmd, self.down = cmd, False
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(380)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        v = QVBoxLayout(self)
        v.addStretch(1)
        v.addWidget(IconView("doc_edit", 40, P.BLUE, ctx="#EAF1FD"), 0, Qt.AlignHCenter)
        v.addSpacing(10)
        self.label = Label("ჩააგდე დოკუმენტები აქ\n(PDF, DjVu — ან დააწკაპუნე ასარჩევად)", P.BLUE, "#EAF1FD", pt=11)
        self.label.setAlignment(Qt.AlignCenter)
        v.addWidget(self.label)
        v.addStretch(1)

    def mousePressEvent(self, e):
        self.down = e.button() == Qt.LeftButton
        e.accept()

    def mouseReleaseEvent(self, e):
        down, self.down = self.down, False
        e.accept()
        if down and self.rect().contains(e.position().toPoint()):
            self.cmd()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.fillPath(rrect(r, 12), QColor(P.bg("#EAF1FD")))
        p.setPen(QPen(QColor(P.bg("#9DBCF0")), 2, Qt.DashLine))
        p.drawPath(rrect(r, 12))
        p.end()


class _Notes(QWidget):
    """კომენტარები გვერდების ქვეშ — თხელი ხაზით გამოყოფილი, ჩარჩოსა და ფონის გარეშე (ჩარჩოიანი ველი
    შეტყობინების დასაწერ ველს ჰგავდა). ორი მოკლე სტრიქონი: 1) მონიშვნა/შეცდომა + ცვლილებები, 2) ციფრული ხელმოწერა.
    სიმაღლე მუდმივია — ტექსტის გამოჩენა/გაქრობა გვერდების სიას არ აძრავებს."""

    def __init__(self):
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        v.addWidget(Line())
        v.addSpacing(6)
        self.items = []
        fm = QFontMetrics(font(9))
        line_h = max(fm.height(), 14)
        for n in (2, 1):                     # პირველ სტრიქონში ორი ნაწილი, მეორეში — ერთი
            row = QHBoxLayout()
            row.setContentsMargins(2, 0, 2, 0)
            row.setSpacing(6)
            for k in range(n):
                if k:
                    row.addSpacing(14)
                ic = IconView("info", 12, P.MUTED)
                lb = Label("", P.MUTED, pt=9)
                # გრძელი ტექსტი ფანჯარას არ აგანიერებს; პირველი ნაწილი — ზუსტად ტექსტის სიგანით (set_notes)
                lb.setSizePolicy(QSizePolicy.Ignored if k == n - 1 else QSizePolicy.Fixed, QSizePolicy.Preferred)
                lb.setMinimumWidth(10)
                lb.setFixedHeight(line_h)
                row.addWidget(ic)
                row.addWidget(lb, 1 if k == n - 1 else 0)
                self.items.append((ic, lb))
            v.addLayout(row)
            v.addSpacing(3)
        self.setFixedHeight(1 + 6 + 2 * (line_h + 3))

    def set_notes(self, status=None, changes=None, warn=None):
        """თითო — (ხატულა, ფერი, ტექსტი) ან None."""
        for (ic, lb), note in zip(self.items, (status, changes, warn)):
            if note:
                icon, color, text = note
                ic.set_icon(icon)
                ic.color = color
                ic.update()
                lb.set_color(color)
                lb.setText(text)
                lb.setToolTip(text)
                if lb is self.items[0][1]:   # პირველი ნაწილი — ტექსტის სიგანით, მეორე იწყება მის შემდეგ
                    lb.setFixedWidth(QFontMetrics(lb.font()).horizontalAdvance(text) + 4)
            else:
                lb.setText("")
                lb.setToolTip("")
                if lb is self.items[0][1]:
                    lb.setFixedWidth(0)
            ic.setVisible(bool(note))
        self.layout().activate()


class PageEditor(ModernWindow):
    """path=None — ცარიელი (მთავარი ეკრანიდან). case_files — ქეისის სხვა დოკუმენტები (გასაერთიანებლად სწრაფი
    არჩევა); in_case=True — „საქაღალდეში“ მოუნიშნავისას შედეგი მხოლოდ პროგრამაში რჩება.
    on_done(შედეგი, ჩანაცვლებული საწყისი ფაილები, საქაღალდეში?)."""

    def __init__(self, win, path=None, on_done=None, case_files=(), in_case=None):
        cw = _Grid.CW + _Grid.GAP
        side = 220                  # მარჯვენა პანელი: ყველა მოქმედება ერთ სივრცეში
        # ფანჯრის ზომა მუდმივია — გახსნისას ერთხელ დგინდება მთავარი ფანჯრის ზომით და აღარ იცვლება.
        # ადრე სიმაღლე გვერდების რაოდენობას მისდევდა: ორ დოკუმენტზე ფანჯარა ძალიან პატარავდებოდა, ბევრზე — იზრდებოდა.
        cols = max(4, min(7, (min(win.width() - 100, 1500) - 60 - side - 12) // cw))
        self.LEFT_H = max(440, min(780, win.height() - 170))    # მარცხენა არის (ჩასაგდები / გვერდები) სიმაღლე
        super().__init__(win, "დოკუმენტის ცვლილება", "doc_edit", P.BLUE, width=cols * cw + 60 + side + 12)
        self.on_done = on_done
        self.in_case = bool(path) if in_case is None else in_case
        self.case_files = list(case_files)
        self.cols = cols
        self.sources = []           # {"path", "orig", "data", "n", "djvu", "color", "signed", "removed"}
        self.pages_map = []         # გვერდის ნომერი (id) → (ფაილი, გვერდი ფაილში)
        self.pick = set()           # მონიშნული გვერდები (მოქმედებისთვის)
        self.sel = set()            # წასაშლელი გვერდები
        self.rot = {}               # გვერდი → მობრუნება (გრადუსი, საათის ისრით)
        self.order = []             # გვერდების რიგი
        self.n = 0
        self.to_folder = True
        self.to_pdf = False
        self.compress = None        # შეკუმშვის დონე (COMPRESS_LEVELS) ან None
        self.split_after = None     # გვერდი, რომლის შემდეგაც ორად იყოფა
        self.saving = False
        self.loading = 0
        self._name_manual = False
        self._stop_render = False
        self._error = ""
        self._load_lock = threading.Lock()
        self._queued = []
        self.setAcceptDrops(True)

        B = self.body_layout
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(0)
        self.drop = _EditorDrop(self.add_dialog)
        ll.addWidget(self.drop)

        # ფაილების ჩიპები და გვერდების სია (მარცხენა არე)
        self.work = QWidget()
        wl = QVBoxLayout(self.work)
        wl.setContentsMargins(0, 0, 0, 0)
        wl.setSpacing(0)
        top = QHBoxLayout()
        top.setContentsMargins(0, 2, 0, 8)
        top.setSpacing(8)
        self.chips_box = QGridLayout()
        self.chips_box.setSpacing(6)
        self.chips = []
        top.addLayout(self.chips_box)
        top.addStretch(1)
        wl.addLayout(top)

        self.grid = _Grid(self, cols)
        self.sa = ScrollArea(self.grid, P.CARD)
        wl.addWidget(self.sa, 1)                # გვერდების სია იკავებს ყველა დარჩენილ სიმაღლეს

        # კომენტარები — ცალკე ველში, გვერდებისგან გამოყოფილი
        wl.addSpacing(8)
        self.notes = _Notes()
        wl.addWidget(self.notes)
        ll.addWidget(self.work)
        left.setFixedHeight(self.LEFT_H)      # სიმაღლე არ არის დამოკიდებული ფაილების/გვერდების რაოდენობაზე

        # მარჯვენა პანელი — ფაილები, გვერდები, შენახვა; ყველა ღილაკი ერთ ადგილას
        panel = QWidget()
        panel.setFixedWidth(side)
        pl = QVBoxLayout(panel)
        pl.setContentsMargins(0, 2, 0, 0)
        pl.setSpacing(6)

        def group(_title=None):
            pl.addSpacing(10)
            pl.addWidget(Line())
            pl.addSpacing(10)

        # ფაილის მიმატება — მხოლოდ დიდი ლურჯი პლუსი, კუთხეში (Gmail-ის „ახალი წერილის“ სტილში)
        plus_row = QHBoxLayout()
        plus_row.setContentsMargins(0, 2, 0, 0)
        self.add_btn = _AddBtn(self.add_menu, "ფაილის დამატება — გასაერთიანებლად (PDF, DjVu; ჩაგდებაც შეიძლება)")
        plus_row.addWidget(self.add_btn)
        plus_row.addSpacing(8)
        self.reset_btn = _ResetBtn(self.reset_window,
                                   "დარესეტება — ფანჯარა თავიდან იხსნება (დისკზე ფაილები არ იცვლება)")
        plus_row.addWidget(self.reset_btn)
        plus_row.addStretch(1)
        pl.addLayout(plus_row)

        group("გვერდები")
        self.all_btn = light_btn("ყველას მონიშვნა", self.pick_all, fg=P.NAVY, padx=12, pady=6)
        pl.addWidget(self.all_btn)
        # ხუთი ხატულა ერთ რიგში, შუაში — მარცხნივ/მარჯვნივ, წაშლა, შეკუმშვა, გაყოფა
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addStretch(1)
        self.act = []
        for icon, cmd, fg, tip in (
                ("rot_ccw", lambda: self.rotate_picked(270), P.NAVY, "მონიშნული გვერდების მობრუნება მარცხნივ (90°)"),
                ("rot_cw", lambda: self.rotate_picked(90), P.NAVY, "მონიშნული გვერდების მობრუნება მარჯვნივ (90°)"),
                ("trash", self.delete_picked, "#B42318",
                 "მონიშნული გვერდების წაშლა (შენახვამდე — ხელახლა დაწკაპუნებით ბრუნდება)")):
            b = light_btn("", cmd, icon=icon, fg=fg, padx=9, pady=7)
            b.tip = tip
            row.addWidget(b)
            self.act.append(b)
        self.compress_btn = light_btn("", self.compress_menu, icon="compress", fg=P.NAVY, padx=9, pady=7)
        self.compress_btn.tip = "PDF-ის შეკუმშვა — მეხსიერების ზომის შემცირება (სურათების გაჭრით)"
        row.addWidget(self.compress_btn)
        self.split_btn = light_btn("", self.split_pick, icon="split", fg=P.NAVY, padx=9, pady=7)
        self.split_btn.tip = "გაყოფა ორად — მონიშნული გვერდის შემდეგ ორი ახალი PDF (ორიგინალი რჩება)"
        row.addWidget(self.split_btn)
        row.addStretch(1)
        pl.addLayout(row)

        group("შენახვა")
        self.folder_chk = Check("შენახვა ძველი დოკუმენტის ნაცვლად")
        self.folder_chk.setFont(font(8))
        self.folder_chk.setChecked(True)
        self.folder_chk.toggled.connect(self._set_folder)
        pl.addWidget(self.folder_chk)
        # ყველა მოსანიშნი და ახალი ფაილის სახელი — ერთ ადგილას, „შენახვის“ ქვეშ
        self.pdf_chk = Check("PDF-ად გადაქცევა")
        self.pdf_chk.setFont(font(8))
        self.pdf_chk.toggled.connect(self._set_pdf)
        pl.addWidget(self.pdf_chk)
        self.name_row = QWidget()
        nr = QHBoxLayout(self.name_row)
        nr.setContentsMargins(0, 4, 0, 0)
        nr.setSpacing(6)
        self.name_edit = LineField(pt=9, expand=True)
        self.name_edit.setPlaceholderText("ფაილის სახელი")
        self.name_edit.setToolTip("ახალი ფაილის სახელი")
        self.name_edit.edited.connect(lambda: setattr(self, "_name_manual", True))
        nr.addWidget(self.name_edit, 1)
        self.ext_label = Label(".pdf", P.MUTED, pt=9)
        nr.addWidget(self.ext_label)
        pl.addWidget(self.name_row)
        pl.addStretch(1)
        self.clear_btn = light_btn("ცვლილებების მოხსნა", self.clear_changes, fg=P.NAVY, padx=12, pady=7)
        pl.addWidget(self.clear_btn)
        self.save_btn = Button("შენახვა", self.save, "check", padx=14, pady=7)
        pl.addWidget(self.save_btn)

        split = QWidget()
        sl = QHBoxLayout(split)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(12)
        sl.addWidget(left, 1)
        sl.addWidget(panel)
        B.addWidget(split)

        self.work.setVisible(bool(path))
        self.drop.setVisible(not path)
        self._set_info()
        self.show_window()
        if path:
            self.add_files([path])

    def _check_label(self, text, check):
        lb = Label(text, P.TEXT, pt=9)
        lb.setCursor(Qt.PointingHandCursor)
        lb.mousePressEvent = lambda e: e.accept()
        lb.mouseReleaseEvent = lambda e: (None if self.saving or not lb.rect().contains(e.position().toPoint())
                                          else check.flip())
        return lb

    # ------------------------------------------------ ფაილების დამატება
    def add_menu(self):
        if self.saving:
            return
        have = {path_key(s["orig"]) for s in self._active()}
        others = [p for p in self.case_files if path_key(ud.original_of(p)) not in have and os.path.exists(p)]
        if not others:
            self.add_dialog()
            return
        menu = PopMenu(self.win)
        for p in others[:10]:
            menu.add_command("ქეისიდან: " + os.path.basename(ud.original_of(p)),
                             lambda p=p: self.add_files([p]), "doc", P.BLUE)
        menu.add_separator()
        menu.add_command("სხვა ფაილი კომპიუტერიდან…", self.add_dialog, "folder")
        menu.popup_under(self.add_btn)

    def add_dialog(self):
        if self.saving:
            return
        first = self._active()
        init = os.path.dirname(first[0]["orig"]) if first else \
            (self.win.settings.get("last_in") or os.path.expanduser("~"))
        paths, _ = QFileDialog.getOpenFileNames(self.win, "აირჩიეთ დოკუმენტები", init, "PDF / DjVu (*.pdf *.djvu *.djv)")
        if paths and not self.closing:
            self.add_files([os.path.normpath(p) for p in paths])

    def add_files(self, paths):
        have = {path_key(s["orig"]) for s in self._active()} | {path_key(ud.original_of(p)) for p in self._queued}
        new = []
        for p in expand_paths(paths, engine.SUPPORTED):
            k = path_key(ud.original_of(p))
            if k not in have:
                have.add(k)
                new.append(p)
        if not new or self.saving:
            return
        self._error = ""
        self._queued += new
        self.loading += len(new)
        self.drop.setVisible(False)
        self.work.setVisible(True)
        self._set_info()
        self._refit()
        threading.Thread(target=self._load, args=(new, self.devicePixelRatioF()), daemon=True).start()

    def _load(self, paths, dpr):
        """ფონური ნაკადი: ფაილის წაკითხვა (Google Drive-ზე შეიძლება გაგრძელდეს), მერე გვერდების სურათები."""
        with self._load_lock:                   # რიგი — როგორც დაემატა
            for path in paths:
                if self._stop_render:
                    return
                try:
                    with open(path, "rb") as fh:
                        data = fh.read()        # ფაილი მეხსიერებაში — დისკზე „გახსნილი“ არ რჩება
                    djvu, signed = _is_djvu(path), False
                    if djvu:
                        import djvu_rs
                        n = djvu_rs.Document.from_bytes(data).page_count()
                    else:
                        import pymupdf as fitz
                        with engine.PDF_LOCK:
                            d = fitz.open(stream=data, filetype="pdf")
                            if d.needs_pass:
                                raise ValueError("PDF პაროლით არის დაცული")
                            n = d.page_count
                            try:
                                signed = d.get_sigflags() > 0
                            except Exception:
                                pass
                            d.close()
                    if not n:
                        raise ValueError("ფაილში გვერდი არ არის")
                except Exception as e:
                    log_error(traceback.format_exc())
                    self.win.after(0, lambda p=path, e=e: self._load_failed(p, e))
                    continue
                box = []
                done = threading.Event()
                info = {"path": path, "orig": ud.original_of(path), "data": data, "n": n, "djvu": djvu,
                        "signed": signed, "removed": False}

                def add(info=info, box=box, done=done):
                    box.append(None if self.closing else self._add_source(info))
                    done.set()
                self.win.after(0, add)
                while not done.wait(0.2):
                    if self._stop_render:
                        return
                if not box or box[0] is None:
                    return
                self._render(box[0], data, djvu, n, dpr)

    def _load_failed(self, path, e):
        if self.closing:
            return
        self.loading -= 1
        self._queued = [p for p in self._queued if p != path]
        self._error = f"{os.path.basename(path)} — ვერ გაიხსნა: {str(e)[:60]}"
        self._set_info()

    def _add_source(self, info):
        self.loading -= 1
        self._queued = [p for p in self._queued if p != info["path"]]
        src = len(self.sources)
        info["color"] = SRC_COLORS[src % len(SRC_COLORS)]
        self.sources.append(info)
        first_id = len(self.pages_map)
        self.pages_map += [(src, i) for i in range(info["n"])]
        ids = list(range(first_id, len(self.pages_map)))
        self.order += ids
        self.n = len(self.order)
        self._rebuild_chips()
        self._changed()
        self._refit()
        return first_id

    def _render(self, first_id, data, djvu, n, dpr):
        """გვერდების პატარა სურათები → მთავარ ნაკადში. სურათი TH×TH კვადრატში ეტევა — მობრუნებისას გვერდულ
        გვერდსაც სრული ზომა რჩება."""
        from PIL import Image
        box = round(max(_Grid.TW, _Grid.TH) * dpr)
        try:
            if djvu:
                import djvu_rs
                doc = djvu_rs.Document.from_bytes(data)

                def get(i):
                    pg = doc.page(i)
                    dpi = max(4, int(pg.dpi * box / max(1, pg.width, pg.height) * 1.5))
                    return pg.render(dpi=dpi).to_pil()
            else:
                import pymupdf as fitz
                with engine.PDF_LOCK:
                    doc = fitz.open(stream=data, filetype="pdf")

                def get(i):
                    with engine.PDF_LOCK:
                        pg = doc[i]
                        r = pg.rect
                        z = box / max(1, r.width, r.height) * 1.5
                        pix = pg.get_pixmap(matrix=fitz.Matrix(z, z), alpha=False)
                        return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            for i in range(n):
                if self._stop_render:
                    return
                try:
                    im = get(i).convert("RGB")
                    im.thumbnail((box, box), Image.LANCZOS)
                    qim = QImage(im.tobytes("raw", "RGB"), im.width, im.height, 3 * im.width,
                                 QImage.Format_RGB888).copy()
                    self.win.after(0, lambda i=first_id + i, q=qim:
                                   None if self.closing else self.grid.set_image(i, q))
                except Exception:
                    log_error(traceback.format_exc())
        except Exception:
            log_error(traceback.format_exc())

    def remove_source(self, src):
        if self.saving:
            return
        self.sources[src]["removed"] = True
        self.sources[src]["data"] = b""
        gone = {i for i in self.order if self.pages_map[i][0] == src}
        self.order = [i for i in self.order if i not in gone]
        self.sel -= gone
        self.pick -= gone
        for i in gone:
            self.rot.pop(i, None)
        self.n = len(self.order)
        if not self._active() and not self.loading:
            self.work.setVisible(False)
            self.drop.setVisible(True)
        self._rebuild_chips()
        self._changed()
        self._refit()

    # ------------------------------------------------ ფაილები
    def _active(self):
        return [s for s in self.sources if not s["removed"]]

    def is_merge(self):
        return len(self._active()) > 1

    def file_no(self, src):
        return 1 + sum(1 for s in self.sources[:src] if not s["removed"])

    def _rebuild_chips(self):
        for c in self.chips:
            c.hide()
            self.chips_box.removeWidget(c)
            c.deleteLater()
        self.chips = []
        active = [i for i, s in enumerate(self.sources) if not s["removed"]]
        per_row = 2 if len(active) < 7 else 3
        room = self.W - 32 - 180
        width = min(360, (room - 6 * (per_row - 1)) // per_row)
        for k, src in enumerate(active):
            # ქეისიდან გახსნილი ფაილი სიიდან არ ამოდის; მთავარიდან — ნებისმიერი
            chip = _SourceChip(self, src, k + 1, not (self.in_case and src == 0), width)
            self.chips_box.addWidget(chip, k // per_row, k % per_row)
            self.chips.append(chip)

    def pick_source(self, src):
        if self.saving:
            return
        mine = {i for i in self.order if self.pages_map[i][0] == src and i not in self.sel}
        self.pick = set() if mine == self.pick else mine
        self._changed()
        if mine:
            first = min(self.order.index(i) for i in mine)
            self.sa.scroll_to(first // self.cols * (_Grid.CH + _Grid.GAP))

    def _refit(self):
        """ფანჯრის ზომა მუდმივია (LEFT_H); გვერდების სია ავსებს დარჩენილ ადგილს — ფაილების ჩიპები თუ
        მრავლდება, მხოლოდ სია მოკლდება, ფანჯარა კი არ იცვლება."""
        self.grid.updateGeometry()
        if self.isVisible() and not self.closing:
            QTimer.singleShot(0, lambda: None if self.closing else self._place())

    # ------------------------------------------------ მონიშვნა და მოქმედებები
    def toggle(self, i):
        if self.saving:
            return
        if i in self.sel:                        # წასაშლელი — დაწკაპუნებით ბრუნდება
            self.sel.discard(i)
        elif i in self.pick:
            self.pick.discard(i)
        else:
            self.pick.add(i)
        self._changed()

    def pick_all(self):
        if self.saving or not self.n:
            return
        live = [i for i in self.order if i not in self.sel]
        self.pick = set() if live and all(i in self.pick for i in live) else set(live)
        self._changed()

    def rotate_picked(self, deg):
        """მობრუნება — მხოლოდ მონიშნულ გვერდებზე (მონიშვნა რჩება: შეიძლება კიდევ მობრუნდეს)."""
        if self.saving:
            return
        for i in sorted(self.pick):
            if i in self.sel:
                continue
            d = (self.rot.get(i, 0) + deg) % 360
            if d:
                self.rot[i] = d
            else:
                self.rot.pop(i, None)
        self._changed()

    def delete_picked(self):
        if self.saving or not self.pick:
            return
        dead = self.sel | self.pick
        for src, s in enumerate(self.sources):
            if not s["removed"] and all(i in dead for i in self.order if self.pages_map[i][0] == src):
                self._error = ("ყველა გვერდს ვერ წაშლით — ერთი მაინც უნდა დარჩეს" if not self.is_merge() else
                               "ფაილის ყველა გვერდს ვერ წაშლით — მთლიანად ამოსაღებად გამოიყენეთ ✕ მის სახელთან")
                self._set_info()
                return
        self.sel = dead
        self.pick = set()
        self._changed()

    def reset_window(self):
        """ფანჯრის დარესეტება — ყველაფერი თავიდან, როგორც ახლად გახსნისას."""
        if self.saving:
            return
        if self._active() and not ask_yes_no(self.win, "დარესეტება",
                                             "ფანჯარაში ჩაგდებული დოკუმენტები და ჯერ შეუნახავი ცვლილებები "
                                             "წაიშლება. გავაგრძელო?"):
            return
        self._stop_render = True
        args = dict(on_done=self.on_done, case_files=self.case_files, in_case=self.in_case)
        self.close_window(instant=True)
        PageEditor(self.win, **args)

    def compress_menu(self):
        if self.saving or not self._active():
            return
        pm = PopMenu(self.win)
        for key in ("high", "mid", "low"):
            label = COMPRESS_NAMES[key] + f" (≈{COMPRESS_LEVELS[key][0]} DPI)"
            pm.add_command(label, lambda k=key: self._set_compress(k), icon="compress")
        pm.add_separator()
        pm.add_command("შეკუმშვის გარეშე", lambda: self._set_compress(None), icon="x")
        pm.popup_under(self.compress_btn)

    def _set_compress(self, level):
        if self.saving:
            return
        self.compress = level
        self._changed()

    def split_pick(self):
        """გაყოფა: მონიშნული გვერდის შემდეგ ორ ფაილად. ერთი გვერდი უნდა იყოს მონიშნული."""
        if self.saving:
            return
        if self.split_after is not None:
            self.split_after = None
            return self._changed()
        if len(self._active()) > 1:
            self._error = "გაყოფა მხოლოდ ერთ ფაილზე — ჯერ გაერთიანება ან ცალკე ფაილის გახსნა"
        elif len(self.pick) != 1:
            self._error = "გასაყოფად მონიშნეთ ერთი გვერდი — ორად გაიყოფა მის შემდეგ"
        else:
            self.split_after = next(iter(self.pick))
            self.pick = set()
        self._set_info()

    def _split_pos(self):
        live = [i for i in self.order if i not in self.sel]
        return live.index(self.split_after) + 1

    def clear_changes(self):
        self.compress, self.split_after = None, None
        self.sel, self.rot, self.pick = set(), {}, set()
        self.order = sorted(self.order)
        self._changed()

    def set_order(self, order):
        if order != self.order:
            self.order = order
            self._changed()

    def _changed(self):
        self._error = ""
        self.grid.update()
        self._set_info()

    def _rotations(self):
        """შესანახი მობრუნებები — წასაშლელი გვერდების გარეშე."""
        return {i: d for i, d in self.rot.items() if i not in self.sel}

    def _reordered(self):
        left = [p for p in self.order if p not in self.sel]
        return left != sorted(left)

    def _set_folder(self, value):
        self.to_folder = bool(value)
        self._set_info()

    def _set_pdf(self, value):
        self.to_pdf = bool(value)
        self._set_info()

    def _pending_copy(self):
        """პროგრამაში უკვე შეცვლილი ასლი + „საქაღალდეში“ — ახალი ცვლილების გარეშეც შეინახება."""
        a = self._active()
        return self.to_folder and len(a) == 1 and a[0]["orig"] != a[0]["path"]

    def _mode(self):
        """"merge" — რამდენიმე ფაილი; "convert" — DjVu → PDF; "edit" — იმავე ფაილის ცვლილება."""
        a = self._active()
        if len(a) > 1:
            return "merge"
        if a and self.split_after is not None:
            return "split"
        return "convert" if a and a[0]["djvu"] and self.to_pdf else "edit"

    def _default_name(self):
        a = self._active()
        if not a:
            return ""
        return os.path.splitext(os.path.basename(a[0]["orig"]))[0]

    def _name(self):
        n = re.sub(r'[\\/:*?"<>|]', "_", self.name_edit.text()).strip().rstrip(".")
        if n.lower().endswith(".pdf"):
            n = n[:-4].rstrip()
        return n or self._default_name() or "დოკუმენტი"

    def _has_work(self):
        mode = self._mode()
        if mode != "edit":
            return True
        return bool(self.sel or self._rotations() or self._reordered() or self._pending_copy() or self.compress)

    def _set_info(self):
        a = self._active()
        if self.split_after is not None and (len(a) > 1 or self.split_after in self.sel
                                             or self.split_after not in self.order):
            self.split_after = None          # გაყოფის წერტილი აღარ ვარგა (წაიშალა / ფაილები შეიცვალა)
        k, r, m = len(self.sel), len(self._rotations()), len(self.pick)
        moved = self._reordered()
        mode = self._mode()
        status = changes = warn = None
        if self._error:
            status = ("x_circle", "#B42318", self._error)
        elif self.loading:
            status = ("clock", P.MUTED, "ფაილი იხსნება…")
        elif m:
            status = ("check", P.BLUE, f"მონიშნულია {m} გვერდი {self.n}-დან")
        parts = []
        if mode == "convert":
            parts.append("გადავა PDF-ად")
        if k:
            parts.append(f"წაიშლება {k}")
        if r:
            parts.append(f"მობრუნდება {r}")
        if moved:
            parts.append("რიგი შეცვლილია")
        if self.compress:
            parts.append(f"შეიკუმშება ({COMPRESS_NAMES[self.compress]})")
        if self.split_after is not None:
            parts.append(f"გაიყოფა გვერდის {self._split_pos()} შემდეგ")
        if parts:
            changes = ("edit", P.TEXT, "ცვლილებები: " + " · ".join(parts))

        single_djvu = len(a) == 1 and a[0]["djvu"]
        self.pdf_chk.setVisible(single_djvu)
        self.name_row.setVisible(mode != "edit")
        if not self._name_manual:
            self.name_edit.set_value(self._default_name())

        # მოკლე ტექსტი — პანელში ჯდება, გაერთიანებისასაც
        if mode == "merge":
            t = "შენახვა ძველების ნაცვლად" if self.to_folder else "ძველები უცვლელი რჩება"
        else:
            t = "შენახვა ძველი დოკუმენტის ნაცვლად" if self.to_folder else "ძველი დოკუმენტი უცვლელი რჩება"
        self.folder_chk.setText(t)
        self.folder_chk.setVisible(mode != "split")       # გაყოფისას შედეგი ყოველთვის გვერდით ფაილებად იწერება

        signed = [s for s in a if s["signed"]]
        if signed:
            warn = ("warn", "#B54708", os.path.basename(signed[0]["orig"]) + " — ციფრულად ხელმოწერილია: "
                    "ცვლილების შემდეგ ხელმოწერა ნამდვილად აღარ ჩაითვლება.")
        self.notes.set_notes(status, changes, warn)

        busy = self.saving
        for b in self.act:
            b.setEnabled(bool(m) and not busy)
        live = [i for i in self.order if i not in self.sel]
        self.all_btn.setText("მონიშვნის მოხსნა" if live and all(i in self.pick for i in live) else "ყველას მონიშვნა")
        self.all_btn.setEnabled(bool(self.n) and not busy)
        djvu_only = mode == "edit" and bool(a) and a[0]["djvu"]     # DjVu უკვე შეკუმშულია — ეს ღილაკი არ ვრცელდება
        self.compress_btn.setEnabled(bool(self.n) and not busy and not djvu_only)
        self.split_btn.setEnabled(bool(self.n) and not busy and len(a) == 1)
        self.add_btn.setEnabled(not busy)
        self.reset_btn.setEnabled(bool(a) and not busy)
        self.save_btn.setEnabled(bool(a) and self._has_work() and not busy and not self.loading)
        self.clear_btn.setEnabled(bool(k or r or m or moved or self.compress or self.split_after is not None)
                                  and not busy)

    # ------------------------------------------------ შენახვა
    def save(self):
        a = self._active()
        if self.saving or self.loading or not a or not self._has_work():
            return
        mode = self._mode()
        rot = self._rotations()
        moved = self._reordered()
        cut = None
        if mode == "split":
            live = [i for i in self.order if i not in self.sel]
            cut = live.index(self.split_after) + 1
            if cut >= len(live):
                self._error = "ეს ბოლო გვერდია — გაყოფა ცარიელ ფაილს შექმნიდა"
                self._set_info()
                return
        if mode != "split" and self.to_folder and any(s["signed"] for s in a) and not ask_yes_no(
                self.win, "ციფრული ხელმოწერა", "ფაილი ციფრულად ხელმოწერილია. ცვლილების შემდეგ ხელმოწერა ნამდვილად "
                "აღარ ჩაითვლება.\n\nმაინც შევცვალო საქაღალდეში?"):
            return
        dest = None
        if mode == "merge" and not self.in_case:
            # დაკომბინებული ფაილი — სად შეინახოს; ნაგულისხმევად პირველი დოკუმენტის საქაღალდეა
            dest = QFileDialog.getExistingDirectory(self.win, "დაკომბინებული ფაილის შესანახი საქაღალდე",
                                                    os.path.dirname(a[0]["orig"]))
            if not dest:
                return
            dest = os.path.normpath(dest)
        self.saving = True
        self.save_btn.setText("ინახება…")
        self._set_info()
        to_folder, in_case = self.to_folder, self.in_case
        name = self._name()
        level = self.compress
        src0 = self.sources.index(a[0])
        sources = [(s["data"], s["djvu"]) for s in self.sources]
        origs = [s["orig"] for s in a]
        plan = [(*self.pages_map[i], rot.get(i, 0)) for i in self.order if i not in self.sel]
        # იმავე ფაილის ცვლილება — საწყისი ნომრებით (DjVu DjVu-დ რჩება)
        pages = sorted(self.pages_map[i][1] for i in self.sel)
        edit_rot = {self.pages_map[i][1]: d for i, d in rot.items()}
        order = [self.pages_map[i][1] for i in self.order] if moved else None
        path = self.sources[src0]["path"]
        counts = (len(self.sel), len(rot), moved)
        stats = {"sizes": None, "outs": []}

        def job():
            try:
                orig = origs[0]
                folder = os.path.dirname(orig)
                ext = os.path.splitext(orig)[1]
                if mode == "edit":
                    if to_folder:
                        out = orig
                    elif in_case:
                        out = ud.new_edited_path(path)
                    else:
                        out = free_path(os.path.join(folder, os.path.splitext(os.path.basename(orig))[0]
                                                     + " (შეცვლილი)" + ext))
                    stats["sizes"] = edit_file(path, pages, edit_rot, order, out, level)[2]
                elif mode == "split":
                    # ორი ახალი ფაილი, გვერდით — ორიგინალი უცვლელი რჩება (ასლი არ სჭირდება)
                    data = build_pdf(sources, plan)
                    pa, pb = split_pdf(data, cut)
                    stats["sizes"] = (len(pa) + len(pb), 0)
                    if level:
                        pa, pb = compress_bytes(pa, level), compress_bytes(pb, level)
                        stats["sizes"] = (stats["sizes"][0], len(pa) + len(pb))
                    for k, body in enumerate((pa, pb), 1):
                        dst = free_path(os.path.join(folder, f"{name} ({k}).pdf"))
                        engine.forget(dst)
                        _write(dst, body)
                        stats["outs"].append(dst)
                    out = stats["outs"][0]
                else:
                    data = build_pdf(sources, plan)
                    if level:
                        plain = len(data)
                        data = compress_bytes(data, level)
                        stats["sizes"] = (plain, len(data))
                    target = dest or folder          # გაერთიანებისას — არჩეული საქაღალდე
                    if to_folder:
                        out = free_path(os.path.join(target, name + ".pdf"), origs)
                        for p in origs:
                            _backup(p)                  # ყველა ასლი ჯერ — მერე ვწერთ და ვშლით
                    else:
                        want = name
                        if path_key(os.path.join(target, name + ".pdf")) in {path_key(p) for p in origs}:
                            want += " (გაერთიანებული)" if mode == "merge" else " (შეცვლილი)"
                        if in_case:
                            # სავარაუდო სახელი სხვა არსებულ ფაილს არ უნდა დაემთხვეს (მერე „საქაღალდეში“
                            # შენახვისას ის გადაიწერებოდა)
                            out = ud.new_edited_path(free_path(os.path.join(target, name + ".pdf"), origs))
                        else:
                            out = free_path(os.path.join(target, want + ".pdf"))
                    for p in origs + [path, out]:
                        engine.forget(p)                # Windows-ზე გახსნილი ფაილი არ „ეჭიდებოდეს“
                    _write(out, data)
            except Exception as e:
                log_error(traceback.format_exc())
                self.win.after(0, lambda e=e: self._failed(e))
                return
            self.win.after(0, lambda: self._saved(mode, out, origs, counts, to_folder, stats, level))
        # დამუშავების ფონური ნაკადის რიგში (პირველად): ამ დროს დოკუმენტს სხვა არავინ კითხულობს
        self.win.worker.submit(job, priority=-1)

    def _failed(self, e):
        self.saving = False
        self.save_btn.setText("შენახვა")
        self._set_info()
        if isinstance(e, PermissionError):
            msg = ("ფაილი ვერ შეინახა — ის სხვა პროგრამაშია გახსნილი (მაგ. PDF-ის ან DjVu-ს წამკითხველში).\n"
                   "დახურეთ და თავიდან სცადეთ.")
        else:
            msg = "ცვლილება ვერ შეინახა:\n" + str(e)
        show_error(self.win, "დოკუმენტის ცვლილება", msg)

    def _saved(self, mode, out, origs, counts, folder, stats=None, level=None):
        k, r, moved = counts
        self.saving = False
        stats = stats or {"sizes": None, "outs": []}
        if mode == "split":
            self.close_window()
            names = "  ·  ".join(os.path.basename(p) for p in stats["outs"])
            tail = "  — ორიგინალი უცვლელია" + (". ქეისში ფაილი ხელახლა გახსენით." if self.in_case else ".")
            Toast("✔  გაიყო ორად — შენახულია საქაღალდეში", names + tail, P.GREEN, auto_close=8)
            return
        stuck = []
        if folder and mode != "edit":           # ცალკეული/ძველი ფაილები — ახლის ნაცვლად
            for p in origs:
                if path_key(p) != path_key(out):
                    engine.forget(p)
                    if not remove_file(p):
                        stuck.append(os.path.basename(p))
        self.close_window()
        parts = []
        if mode == "merge":
            parts.append(f"გაერთიანდა {len(origs)} ფაილი")
        elif mode == "convert":
            parts.append("გადავიდა PDF-ად")
        if k:
            parts.append(f"წაიშალა {k} გვერდი")
        if r:
            parts.append(f"მობრუნდა {r} გვერდი")
        if moved:
            parts.append("გადალაგდა")
        if level and stats.get("sizes"):
            before, after = stats["sizes"]
            if after < before:
                parts.append(f"შეკუმშულია: {before / 1048576:.1f} მბ → {after / 1048576:.1f} მბ")
            else:
                parts.append("შეკუმშვამ ზომა ვერ შეამცირა — ფაილი უცვლელია")
        in_program = not folder and self.in_case
        where = "შენახულია მხოლოდ პროგრამაში" if in_program else "შენახულია საქაღალდეში"
        name = os.path.basename(ud.original_of(out))
        Toast("✔  " + where, name + (f" — {', '.join(parts)}" if parts else "")
              + (". დოკუმენტი თავიდან იკითხება." if self.in_case else "."), P.GREEN, auto_close=7)
        if self.on_done:
            try:
                self.on_done(out, origs, folder)
            except Exception:
                log_error(traceback.format_exc())
        if stuck:
            show_error(self.win, "ძველი ფაილი ვერ წაიშალა",
                       "ახალი ფაილი შეინახა, მაგრამ ეს ძველი ფაილ(ებ)ი სხვა პროგრამაშია გახსნილი და დარჩა:\n\n• "
                       + "\n• ".join(stuck) + "\n\nდახურეთ წამკითხველი და წაშალეთ ხელით.")

    # ------------------------------------------------ ფანჯარა
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls() and not self.saving:
            e.acceptProposedAction()

    def dragMoveEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        paths = [os.path.normpath(u.toLocalFile()) for u in e.mimeData().urls() if u.isLocalFile()]
        e.acceptProposedAction()
        QTimer.singleShot(0, lambda: None if self.closing else self.add_files(paths))

    def close_window(self, result=None, instant=False):
        if self.saving:
            return
        self._stop_render = True
        super().close_window(result, instant)

    def mouseReleaseEvent(self, e):
        e.accept()

    def keyPressEvent(self, e):
        if ctrl_action(e) == "all" and not self.name_edit.hasFocus():
            self.pick_all()
            e.accept()
            return
        super().keyPressEvent(e)
