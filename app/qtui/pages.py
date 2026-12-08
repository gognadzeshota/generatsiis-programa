# -*- coding: utf-8 -*-
"""დოკუმენტის გვერდების რედაქტორი (PDF და DjVu): ყველა გვერდი პატარა სურათად. დაწკაპუნება — მონიშვნა;
ზედა ზოლის მოქმედებები მხოლოდ მონიშნულებს ეხება (მობრუნება 90°-ით, წაშლა); გადათრევა — რიგის შეცვლა
(მონიშნულის გადათრევა ყველა მონიშნულს გადაიტანს). „საქაღალდეშიც შევინახო“: მონიშნული — საწყისი ფაილი
გადაიწერება; მოუნიშნავი — შეცვლილი ფაილი ერთჯერადია (ud.new_edited_path) და დახურვისას იშლება.
ყველაფერი ადგილობრივად (PDF — PyMuPDF, DjVu — djvuedit.py). ლოგიკა v60-ისაა."""
import os
import threading
import time
import traceback

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap, QTransform
from PySide6.QtWidgets import QHBoxLayout, QWidget

import engine
import userdata as ud

from . import icons
from . import palette as P
from .extras import RCheck
from .fields import ctrl_action
from .widgets import Button, Label, ScrollArea, font, light_btn, rrect, scrolling
from .windows import ModernWindow, Toast, show_error
from .work import log_error

DEL_RED = "#E5484D"


def edit_file(path, pages, rotate=None, order=None, out_path=None):
    """გვერდების წაშლა, მობრუნება და გადალაგება. rotate — {გვერდი: გრადუსი საათის ისრით}, order — ახალი რიგი;
    ნომრები ყველგან ძველი ფაილისაა. out_path — სად ჩაიწეროს (ნაგულისხმევად path-ის ადგილას).
    ბრუნავს (წაშლილი, მობრუნებული) გვერდების რაოდენობას."""
    pages = sorted(set(pages))
    rotate = {i: d % 360 for i, d in (rotate or {}).items() if d % 360 and i not in pages}
    out_path = out_path or path
    with open(path, "rb") as fh:
        data = fh.read()
    old = None                                # გადასაწერი ფაილის ძველი შიგთავსი — სარეზერვო ასლისთვის
    if os.path.exists(out_path):
        with open(out_path, "rb") as fh:
            old = fh.read()
    # ასლი — შემთხვევით წაშლილი/მობრუნებული გვერდი რომ დაბრუნდეს
    try:
        # ახალი ან ერთჯერადი (მხოლოდ პროგრამის) ფაილის სარეზერვო ასლი არ კეთდება
        if old is None or ud.original_of(out_path) != out_path:
            raise FileNotFoundError
        bdir = ud.BACKUP_DIR
        os.makedirs(bdir, exist_ok=True)
        with open(os.path.join(bdir, time.strftime("%Y%m%d-%H%M%S_") + os.path.basename(path)), "wb") as fh:
            fh.write(old)
        ud.prune_backups()
    except OSError:
        pass
    if path.lower().endswith((".djvu", ".djv")):
        import djvuedit
        if pages or rotate or order:
            out = djvuedit.edit_pages(data, pages, rotate, order)
        else:
            out = data                        # მხოლოდ პროგრამის ასლის საქაღალდეში გადატანა
    else:
        import pymupdf as fitz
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
    engine.forget(path)                       # ძველი ასლი ქეშიდან (Windows-ზე ფაილს აღარ „ეჭიდება“)
    engine.forget(out_path)
    tmp = out_path + ".tmp_generacia"
    with open(tmp, "wb") as fh:
        fh.write(out)
    try:
        os.replace(tmp, out_path)
    except OSError:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    engine.forget(out_path)                   # შუალედში (წაკითხვისას) ქეშში მოხვედრილი ძველი ასლიც
    return len(pages), len(rotate)


def _is_djvu(path):
    return path.lower().endswith((".djvu", ".djv"))


class _Grid(QWidget):
    """ყველა გვერდი ერთ ვიჯეტზე იხატება (ასობით გვერდზეც მსუბუქია); მაუსი — მონიშვნა და გადათრევა."""
    CW, CH = 150, 206              # უჯრა (სურათი + ნომერი)
    TW, TH = 128, 170              # სურათის მაქსიმალური ზომა
    GAP = 14
    DRAG_MIN = 8                   # ამაზე ნაკლები გადაადგილება — ჩვეულებრივი დაწკაპუნებაა

    def __init__(self, ed, cols):
        super().__init__()
        self.ed, self.cols = ed, cols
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
        return max(0, (self.width() - self.cols * (self.CW + self.GAP)) // 2)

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
            text = str(pos + 1)
            if pos != i:
                text += f" (იყო {i + 1})"
            if dead:
                text += " · წაიშლება"
            elif deg:
                text += " · " + {90: "90° მარჯვნივ", 180: "180°", 270: "90° მარცხნივ"}[deg]
            color = DEL_RED if dead else (P.BLUE if deg or picked or pos != i else P.MUTED)
            p.setFont(font(9, True))
            p.setPen(QColor(P.fg(color, P.CARD)))
            p.drawText(QRectF(r.x() - 6, r.y() + self.CH - 24, self.CW + 12, 24), Qt.AlignCenter, text)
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


class PageEditor(ModernWindow):
    def __init__(self, win, path, on_done):
        cw = _Grid.CW + _Grid.GAP
        cols = max(4, min(6, (min(win.width() - 160, 1040) - 60) // cw))
        super().__init__(win, "გვერდების რედაქტირება", "pages", P.BLUE, width=cols * cw + 60,
                         subtitle=os.path.basename(path))
        self.path, self.on_done = path, on_done
        self.pick = set()           # მონიშნული გვერდები (მოქმედებისთვის)
        self.sel = set()            # წასაშლელი გვერდები
        self.rot = {}               # გვერდი → მობრუნება (გრადუსი, საათის ისრით)
        self.order = []             # გვერდების რიგი (საწყისი ნომრები)
        self.n = 0
        self.to_folder = False
        self.saving = False
        self._stop_render = False
        self._error = ""
        self._data = b""

        try:
            self.n = self._count()
        except Exception as e:
            self._error = "ფაილი ვერ გაიხსნა: " + str(e)[:80]
        self.order = list(range(self.n))

        # ზედა ზოლი: მონიშვნა + მოქმედებები მონიშნულ გვერდებზე
        bar = QHBoxLayout()
        bar.setContentsMargins(0, 2, 0, 8)
        bar.setSpacing(8)
        self.all_btn = light_btn("ყველას მონიშვნა", self.pick_all, fg=P.NAVY, padx=12, pady=6)
        self.all_btn.setFixedWidth(160)
        bar.addWidget(self.all_btn)
        self.act = []
        for text, icon, cmd, fg, tip in (
                ("მარცხნივ", "rot_ccw", lambda: self.rotate_picked(270), P.NAVY,
                 "მონიშნული გვერდების მობრუნება მარცხნივ (90°)"),
                ("მარჯვნივ", "rot_cw", lambda: self.rotate_picked(90), P.NAVY,
                 "მონიშნული გვერდების მობრუნება მარჯვნივ (90°)"),
                ("წაშლა", "trash", self.delete_picked, "#B42318",
                 "მონიშნული გვერდების წაშლა (შენახვამდე — ხელახლა დაწკაპუნებით ბრუნდება)")):
            b = light_btn(text, cmd, icon=icon, fg=fg, padx=12, pady=6)
            b.tip = tip
            bar.addWidget(b)
            self.act.append(b)
        bar.addStretch(1)
        self.info = Label("", P.MUTED, pt=9)
        bar.addWidget(self.info)
        self.body_layout.addLayout(bar)

        self.grid = _Grid(self, cols)
        self.sa = ScrollArea(self.grid, P.CARD)
        # სიმაღლე — გვერდების რაოდენობის მიხედვით (ცოტა გვერდზე ცარიელი არე არ რჩება), მაქსიმუმ ფანჯრამდე
        self.sa.setFixedHeight(max(150, min(self.grid.height_for(self.n) + 8, min(win.height() - 40, 800) - 210)))
        self.body_layout.addWidget(self.sa)

        opt = QHBoxLayout()
        opt.setContentsMargins(0, 8, 0, 2)
        opt.setSpacing(8)
        self.folder_chk = RCheck(False, self._set_folder)
        opt.addWidget(self.folder_chk)
        text = Label("ცვლილებები საქაღალდეშიც შევინახო (ძველი ფაილის ნაცვლად)", P.TEXT, pt=9)
        text.setCursor(Qt.PointingHandCursor)
        text.mouseReleaseEvent = lambda e: (None if self.saving or not text.rect().contains(e.position().toPoint())
                                            else self.folder_chk.flip())
        text.mousePressEvent = lambda e: e.accept()
        opt.addWidget(text)
        opt.addStretch(1)
        self.body_layout.addLayout(opt)

        foot = self.footer()
        self.changes = Label("", P.TEXT, pt=9)
        foot.addWidget(self.changes)
        foot.addStretch(1)
        self.clear_btn = light_btn("ცვლილებების მოხსნა", self.clear_changes, fg=P.NAVY, padx=12, pady=7)
        foot.addWidget(self.clear_btn)
        foot.addWidget(light_btn("გაუქმება", self.close_window, fg=P.NAVY, padx=14, pady=7))
        self.save_btn = Button("შენახვა", self.save, "check", padx=14, pady=7)
        foot.addWidget(self.save_btn)

        self._set_info()
        self.show_window()
        if self.n:
            threading.Thread(target=self._render_all, args=(self.devicePixelRatioF(),), daemon=True).start()

    # ------------------------------------------------ ფაილი
    def _count(self):
        with open(self.path, "rb") as fh:
            self._data = fh.read()                # ფაილი მეხსიერებაში — დისკზე „გახსნილი“ არ რჩება
        if _is_djvu(self.path):
            import djvu_rs
            return djvu_rs.Document.from_bytes(self._data).page_count()
        import pymupdf as fitz
        d = fitz.open(stream=self._data, filetype="pdf")
        if d.needs_pass:
            raise ValueError("PDF პაროლით არის დაცული")
        n = d.page_count
        d.close()
        return n

    def _render_all(self, dpr):
        """ფონური ნაკადი: გვერდების პატარა სურათები → მთავარ ნაკადში. სურათი TH×TH კვადრატში ეტევა —
        მობრუნებისას გვერდულ გვერდსაც სრული ზომა რჩება."""
        from PIL import Image
        box = round(max(_Grid.TW, _Grid.TH) * dpr)
        try:
            if _is_djvu(self.path):
                import djvu_rs
                doc = djvu_rs.Document.from_bytes(self._data)

                def get(i):
                    pg = doc.page(i)
                    dpi = max(4, int(pg.dpi * box / max(1, pg.width, pg.height) * 1.5))
                    return pg.render(dpi=dpi).to_pil()
            else:
                import pymupdf as fitz
                doc = fitz.open(stream=self._data, filetype="pdf")

                def get(i):
                    pg = doc[i]
                    r = pg.rect
                    z = box / max(1, r.width, r.height) * 1.5
                    pix = pg.get_pixmap(matrix=fitz.Matrix(z, z), alpha=False)
                    return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            for i in range(self.n):
                if self._stop_render:
                    return
                try:
                    im = get(i).convert("RGB")
                    im.thumbnail((box, box), Image.LANCZOS)
                    qim = QImage(im.tobytes("raw", "RGB"), im.width, im.height, 3 * im.width,
                                 QImage.Format_RGB888).copy()
                    self.win.after(0, lambda i=i, q=qim: None if self.closing else self.grid.set_image(i, q))
                except Exception:
                    log_error(traceback.format_exc())
        except Exception:
            log_error(traceback.format_exc())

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
        live = [i for i in range(self.n) if i not in self.sel]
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
        if len(self.sel | self.pick) >= self.n:
            self.info.set_color("#B42318")
            self.info.setText("ყველა გვერდს ვერ წაშლით — ერთი მაინც უნდა დარჩეს")
            return
        self.sel |= self.pick
        self.pick = set()
        self._changed()

    def clear_changes(self):
        self.sel, self.rot, self.pick = set(), {}, set()
        self.order = sorted(self.order)
        self._changed()

    def set_order(self, order):
        if order != self.order:
            self.order = order
            self._changed()

    def _changed(self):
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

    def _pending_copy(self):
        """პროგრამაში უკვე შეცვლილი ასლი + „საქაღალდეშიც“ — ახალი ცვლილების გარეშეც შეინახება."""
        return self.to_folder and ud.original_of(self.path) != self.path

    def _set_info(self):
        k, r, m = len(self.sel), len(self._rotations()), len(self.pick)
        moved = self._reordered()
        if self._error:
            self.info.set_color("#B42318")
            self.info.setText(self._error)
        elif m:
            self.info.set_color(P.BLUE)
            self.info.setText(f"მონიშნულია {m} გვერდი {self.n}-დან")
        else:
            self.info.set_color(P.MUTED)
            self.info.setText(f"{self.n} გვერდი · დაწკაპუნება — მონიშვნა, გადათრევა — რიგი")
        parts = []
        if k:
            parts.append(f"წაიშლება {k}")
        if r:
            parts.append(f"მობრუნდება {r}")
        if moved:
            parts.append("რიგი შეცვლილია")
        self.changes.setText(("ცვლილებები: " + " · ".join(parts)) if parts else "")
        busy = self.saving
        for b in self.act:
            b.setEnabled(bool(m) and not busy)
        live = [i for i in range(self.n) if i not in self.sel]
        self.all_btn.setText("მონიშვნის მოხსნა" if live and all(i in self.pick for i in live) else "ყველას მონიშვნა")
        self.all_btn.setEnabled(bool(self.n) and not busy)
        self.save_btn.setEnabled(bool(k or r or moved or self._pending_copy()) and k < self.n and not busy)
        self.clear_btn.setEnabled(bool(k or r or m or moved) and not busy)

    # ------------------------------------------------ შენახვა
    def save(self):
        rot = self._rotations()
        moved = self._reordered()
        if self.saving or not (self.sel or rot or moved or self._pending_copy()) or len(self.sel) >= self.n:
            return
        self.saving = True
        self.save_btn.setText("ინახება…")
        self._set_info()
        pages = sorted(self.sel)
        order = list(self.order) if moved else None
        to_folder = self.to_folder

        def job():
            try:
                out = ud.original_of(self.path) if to_folder else ud.new_edited_path(self.path)
                n = edit_file(self.path, pages, rot, order, out)
            except Exception as e:
                log_error(traceback.format_exc())
                self.win.after(0, lambda e=e: self._failed(e))
                return
            self.win.after(0, lambda: self._saved(n, out, moved, to_folder))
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
        show_error(self.win, "გვერდების რედაქტირება", msg)

    def _saved(self, counts, out, moved, folder):
        k, r = counts
        self.saving = False
        self.close_window()
        parts = []
        if k:
            parts.append(f"წაიშალა {k} გვერდი")
        if r:
            parts.append(f"მობრუნდა {r} გვერდი")
        if moved:
            parts.append("გადალაგდა")
        where = "შენახულია საქაღალდეში" if folder else "შენახულია მხოლოდ პროგრამაში"
        Toast("✔  " + where, os.path.basename(self.path) + (f" — {', '.join(parts)}" if parts else "")
              + ". დოკუმენტი თავიდან იკითხება.", P.GREEN, auto_close=6)
        try:
            self.on_done(out)
        except Exception:
            log_error(traceback.format_exc())

    # ------------------------------------------------ ფანჯარა
    def close_window(self, result=None, instant=False):
        if self.saving:
            return
        self._stop_render = True
        super().close_window(result, instant)

    def mouseReleaseEvent(self, e):
        e.accept()                  # გარეთ დაწკაპუნებით არ იხურება (მონიშვნა არ დაიკარგოს)

    def keyPressEvent(self, e):
        if ctrl_action(e) == "all":
            self.pick_all()
            e.accept()
            return
        super().keyPressEvent(e)
