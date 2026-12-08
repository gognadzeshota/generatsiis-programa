# -*- coding: utf-8 -*-
"""ბრუნვების ლექსიკონის ფანჯარა — სიტყვა → ნათესაობითი (+ ადგილობითი). ლექსიკონის ფორმა წესზე მაღლა დგას
(lexicon.py). ზემოთ — დამატება/შესწორება (ახალ სიტყვაზე ფორმას პროგრამა სთავაზობს), ქვემოთ — ჩანაწერები ძებნით;
წაშლის შემდეგ 10 წამი „დაბრუნება“. ცვლილება მაშინვე ინახება. ლოგიკა v60-ის Tk ინტერფეისისაა."""
import os
import re

from PySide6.QtCore import QTimer, Qt, QVariantAnimation
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

import engine
import lexicon
import quchebi

from . import palette as P
from .extras import UndoRing
from .fields import LineField
from .widgets import Button, IconView, Label, Line, ScrollArea, light_btn, rrect
from .windows import ModernWindow, Toast, ask_yes_no, show_error, show_info

WIDTH = 820
KA_TEXT = r"[ა-ჰ][ა-ჰ\-. ]*"


class _EntryRow(QWidget):
    """ერთი ჩანაწერი: სიტყვა → ნათესაობითი · ადგილობითი; მარჯვნივ „შესწორება“ და „წაშლა“."""

    def __init__(self, dlg, word, gen, loc):
        super().__init__()
        self.word, self.gen, self.loc = word, gen, loc
        self.selected = False
        self.flash_t = 0.0
        self._an = None
        h = QHBoxLayout(self)
        h.setContentsMargins(8, 2, 6, 2)
        h.setSpacing(0)
        for text, color, pt, w in ((word, P.TEXT, 11, 220), ("→", P.MUTED, 10, 34), (gen, P.NAVY, 11, 220),
                                   (loc, P.MUTED, 10, 0)):
            lb = Label(text, color, pt=pt)
            if w:
                lb.setFixedWidth(w)
                h.addWidget(lb)
            else:
                lb.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
                h.addWidget(lb, 1)
        eb = Button("", lambda: dlg.edit(self.word, self.gen, self.loc), "edit", bg="#F3F5F9", active="#E4ECFB",
                    fg=P.BLUE, padx=7, pady=4)
        eb.tip = "შესწორება"
        h.addWidget(eb)
        h.addSpacing(4)
        db = Button("", lambda: dlg.delete(self.word), "trash", bg="#F3F5F9", active="#FBE4E4", fg="#B42318",
                    padx=7, pady=4)
        db.tip = "წაშლა"
        h.addWidget(db)

    def matches(self, q):
        return not q or q in self.word or q in self.gen or q in (self.loc or "")

    def set_selected(self, on):
        if on != self.selected:
            self.selected = on
            self.update()

    def flash(self):
        """ახალი/შესწორებული სტრიქონი წამიერად ფერდება და რბილად ქრება."""
        an = QVariantAnimation(self)
        an.setDuration(1500)
        an.setStartValue(1.0)
        an.setKeyValueAt(0.2, 1.0)
        an.setEndValue(0.0)

        def step(v):
            self.flash_t = v
            self.update()
        an.valueChanged.connect(step)
        an.start()
        self._an = an

    def paintEvent(self, e):
        color = None
        if self.flash_t > 0:
            color = P.mix(P.bg(P.CARD), P.bg("#DCE8FD"), self.flash_t)
        elif self.selected:
            color = P.bg("#EEF4FF")
        if color:
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing)
            p.fillPath(rrect(self.rect(), 7), QColor(color))
            p.end()


class LexiconDialog(ModernWindow):
    UNDO_SEC = 10
    FIRST_ROWS = 16        # რამდენი სტრიქონი იგება გახსნისას (ხილულ არეს ავსებს)
    CHUNK_ROWS = 12        # დანარჩენი — ნაწილ-ნაწილ, რომ ფანჯარა მაშინვე გაიხსნას

    def __init__(self, win, word=None, gen=None):
        super().__init__(win, "ბრუნვების ლექსიკონი", "lexicon", P.BLUE, width=WIDTH)
        self.rows = []
        self._pending = []
        self._more_timer = QTimer(self)
        self._more_timer.setInterval(15)
        self._more_timer.timeout.connect(self._build_more)
        self._editing = None
        self._gen_auto = True
        self._setting_gen = False
        self.ring = None

        foot = self.footer()
        foot.addWidget(light_btn("ექსპორტი…", self.export, icon="upload"))
        foot.addWidget(light_btn("იმპორტი…", self.import_, icon="download"))
        foot.addStretch(1)
        self.ring_slot = QWidget()                      # „დაბრუნების“ რგოლის ადგილი ყოველთვის დაჯავშნულია
        self.ring_slot.setFixedSize(UndoRing.SIZE, UndoRing.SIZE)
        foot.addWidget(self.ring_slot)
        foot.addWidget(light_btn("საწყისის აღდგენა", self.restore_seed, icon="undo"))
        foot.addWidget(Button("დახურვა", self.close_window, pt=12, bold=True, padx=22, pady=7))

        b = self.body_layout
        b.addWidget(Label("დამატება", P.BLUE, pt=12, bold=True))
        b.addSpacing(6)
        row = QHBoxLayout()
        row.setSpacing(10)
        entries = []
        for caption in ("სიტყვა ან სახელი (ვინ? რა?)", "ნათესაობითი (ვისი?)", "ადგილობითი (სად?) — თუ საჭიროა"):
            col = QVBoxLayout()
            col.setSpacing(1)
            col.addWidget(Label(caption, P.MUTED, pt=9))
            e = LineField(19)
            e.returnPressed.connect(self.submit)
            col.addWidget(e)
            row.addLayout(col)
            entries.append(e)
        self.e_word, self.e_gen, self.e_loc = entries
        self.btn_add = Button("დამატება", self.submit, "plus", padx=14, pady=6)
        self.btn_add.setFixedWidth(130)
        row.addWidget(self.btn_add, 0, Qt.AlignBottom)
        self.btn_cancel = Button("", self.cancel_edit, "x", bg="#E6EBF2", active="#D5DCE6", fg=P.TEXT, padx=8,
                                 pady=6)
        self.btn_cancel.tip = "შესწორების გაუქმება"
        self.btn_cancel.alpha = 0.0
        self.btn_cancel.setEnabled(False)
        row.addWidget(self.btn_cancel, 0, Qt.AlignBottom)
        row.addStretch(1)
        b.addLayout(row)
        b.addSpacing(6)
        # სტრიქონი ყოველთვის დგას (ცარიელიც) — ტექსტის გაჩენა ქვემოთ სიას აღარ წევს
        self.preview = Label(" ", P.MUTED, pt=9)
        self.preview.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        b.addWidget(self.preview)
        self.e_word.textChanged.connect(lambda _t: self._word_changed())
        self.e_gen.textChanged.connect(lambda _t: self._gen_changed())
        self.e_loc.textChanged.connect(lambda _t: self._preview())

        b.addSpacing(10)
        b.addWidget(Line())
        b.addSpacing(8)
        head = QHBoxLayout()
        head.setSpacing(0)
        head.addWidget(Label("ჩანაწერები", P.NAVY, pt=12, bold=True))
        head.addSpacing(10)
        self.count = Label("", P.MUTED, pt=9)
        head.addWidget(self.count)
        head.addStretch(1)
        head.addWidget(IconView("search", 14, P.MUTED))
        head.addSpacing(5)
        self.q = LineField(18, pt=10)
        self.q.textChanged.connect(lambda _t: self._filter())
        head.addWidget(self.q)
        b.addLayout(head)
        b.addSpacing(6)

        body = QWidget()
        self.list = QVBoxLayout(body)
        self.list.setContentsMargins(0, 0, 6, 0)
        self.list.setSpacing(1)
        self.list.addStretch(1)
        self.sa = ScrollArea(body, P.CARD)
        self.sa.setFixedHeight(max(160, min(720, win.height() - 40) - 310))
        b.addWidget(self.sa)

        self.rebuild()
        if word:
            self.edit(word, gen)
        self.show_window()
        QTimer.singleShot(60, lambda: None if self.closing else self.e_word.setFocus())

    # ------------------------------------------------ სია
    def rebuild(self, flash=None):
        keep = self.sa.verticalScrollBar().value()           # წაშლისას სია ადგილზე რჩება
        for r in self.rows:
            r.hide()
            self.list.removeWidget(r)
            r.deleteLater()
        self.rows = []
        self._more_timer.stop()
        self._pending = list(lexicon.items3())
        total = len(self._pending)
        # შესწორება/წაშლის შემდეგ სია ერთიანად იგება — გადახვევის ადგილი და ახალი სტრიქონი საჭიროა
        self._add_rows(total if flash or keep else self.FIRST_ROWS)
        if self._pending and self.is_open:
            self._more_timer.start()
        try:
            extra = f"  ·  + ქუჩების ცნობარი: {quchebi.count()}"
        except Exception:
            extra = ""
        self.count.setText(f"{total} ჩანაწერი" + extra)

        def after():
            if self.closing:
                return
            sb = self.sa.verticalScrollBar()
            sb.setValue(min(keep, sb.maximum()))
            if flash:
                r = next((x for x in self.rows if x.word == flash), None)
                if r is not None:
                    if r.y() < sb.value() or r.y() + r.height() > sb.value() + self.sa.viewport().height():
                        self.sa.scroll_to(r.y() - self.sa.viewport().height() // 2)
                    r.flash()
        QTimer.singleShot(30, after)

    def opened(self):
        # დანარჩენი სტრიქონები — ფანჯრის გამოჩენის შემდეგ, რომ ამოსვლა არ შეფერხდეს
        if self._pending:
            self._more_timer.start()

    def _add_rows(self, n):
        part, self._pending = self._pending[:n], self._pending[n:]
        q = self.q.text().strip()
        for w, g, lc in part:
            r = _EntryRow(self, w, g, lc)
            r.set_selected(w == self._editing)
            self.list.insertWidget(self.list.count() - 1, r)
            r.setVisible(r.matches(q))
            self.rows.append(r)

    def _build_more(self):
        if not self.closing:
            self._add_rows(self.CHUNK_ROWS)
        if self.closing or not self._pending:
            self._more_timer.stop()

    def _filter(self, reset=True):
        q = self.q.text().strip()
        for r in self.rows:
            r.setVisible(r.matches(q))
        if reset:
            self.sa.to_top()

    # ------------------------------------------------ დამატება / შესწორება
    def _word_changed(self):
        w = self.e_word.text().strip()
        if self._gen_auto:
            # რამდენიმე სიტყვა — ბრუნდება ბოლო; ჯერ ქუჩების ცნობარი, მერე წესი
            parts = w.split()
            lw = parts[-1] if parts else ""
            gl = (quchebi.genitive(lw) or engine.street_gen_rule(lw)) if lw else ""
            g = lexicon.lookup(w) or (" ".join(parts[:-1] + [gl]) if lw else "")
            self._set_gen(g)
        self._add_button((bool(w) and lexicon.lookup(w) is not None) or bool(self._editing))
        self._preview()

    def _set_gen(self, text):
        self._setting_gen = True
        self.e_gen.set_value(text)
        self._setting_gen = False

    def _add_button(self, saving):
        self.btn_add.setText("შენახვა" if saving else "დამატება")
        self.btn_add.set_icon_name("check" if saving else "plus")

    def _gen_changed(self):
        if not self._setting_gen:
            self._gen_auto = not self.e_gen.text().strip()
        self._preview()

    def _preview(self):
        g = self.e_gen.text().strip()
        lc = self.e_loc.text().strip()
        t = f"დოკუმენტში:  „{g} ქუჩის №5-ში“  ·  „გიორგი {g} (პ.ნ.: …)“" if g else " "
        if g and lc:
            t += f"  ·  „ქ. თბილისში, {lc}, …“"
        self.preview.setText(t)

    def _cancel_shown(self, on):
        self.btn_cancel.setEnabled(on)
        self.btn_cancel.set_alpha(1.0 if on else 0.0)

    def edit(self, w, g=None, lc=None):
        self._editing = w
        self._gen_auto = False
        self.e_word.set_value(w)
        self._set_gen(g or lexicon.lookup(w) or "")
        self.e_loc.set_value(lc if lc is not None else (lexicon.lookup_loc(w) or ""))
        self._add_button(True)
        self._cancel_shown(True)
        for r in self.rows:
            r.set_selected(r.word == w)
        self.e_gen.setFocus()
        self.e_gen.setCursorPosition(len(self.e_gen.text()))

    def cancel_edit(self):
        self._editing = None
        self._gen_auto = True
        for e in (self.e_word, self.e_gen, self.e_loc):
            e.set_value("")
        self._cancel_shown(False)
        for r in self.rows:
            r.set_selected(False)
        self._word_changed()
        self.e_word.setFocus()

    def submit(self):
        w, g, lc = (re.sub(r"\s+", " ", e.text().strip()) for e in (self.e_word, self.e_gen, self.e_loc))
        if not w or not g:
            (self.e_word if not w else self.e_gen).setFocus()
            return

        def ok(x):
            return re.fullmatch(KA_TEXT, x)
        if not ok(w) or not ok(g) or (lc and not ok(lc)):
            show_info(self.win, "ლექსიკონი", "ჩაწერეთ ქართული ასოებით.")
            return
        if self._editing and self._editing != w:
            lexicon.remove(self._editing)
        lexicon.put(w, g, lc)
        self.cancel_edit()
        self.q.set_value("")
        self.rebuild(flash=w)
        self.win.lexicon_changed()

    # ------------------------------------------------ წაშლა / დაბრუნება
    def delete(self, w):
        g, lc = lexicon.lookup(w), lexicon.lookup_loc(w)
        lexicon.remove(w)
        if self._editing == w:
            self.cancel_edit()
        self.rebuild()
        self.win.lexicon_changed()
        self._offer_undo(w, g, lc)

    def _offer_undo(self, w, g, lc=None):
        self._end_undo()

        def restore():
            lexicon.put(w, g, lc or "")
            self._end_undo()
            self.rebuild(flash=w)
            self.win.lexicon_changed()
        ring = UndoRing(self.ring_slot, None, self.UNDO_SEC, restore, self._end_undo,
                        tip="წაშლილი ჩანაწერის დაბრუნება",
                        colors=(P.bg("#D6E2F5"), P.fg(P.BLUE, P.CARD), P.fg(P.BLUE, P.CARD)))
        ring.set_alpha(1.0)
        self.ring = ring

    def _end_undo(self):
        ring, self.ring = self.ring, None
        if ring is not None:
            ring.timer.stop()
            ring.hide()
            ring.deleteLater()

    # ------------------------------------------------ ექსპორტი / იმპორტი / აღდგენა
    def export(self):
        init = os.path.join(os.path.expanduser("~"), "Documents", "ბრუნვების ლექსიკონი.json")
        p, _ = QFileDialog.getSaveFileName(self.win, "ლექსიკონის ექსპორტი", init, "ლექსიკონი (*.json)")
        if not p:
            return
        p = os.path.normpath(p)
        if not os.path.splitext(p)[1]:
            p += ".json"
        try:
            n = lexicon.export_to(p)
        except OSError as e:
            show_error(self.win, "ექსპორტი", f"ფაილი ვერ შეინახა:\n{e}")
            return
        Toast("ლექსიკონი შენახულია", f"{n} ჩანაწერი → {os.path.basename(p)}\n"
              "ფაილი კოლეგას გაუგზავნეთ — მან „იმპორტი…“-ით დაამატოს.", P.GREEN, auto_close=8)

    def import_(self):
        p, _ = QFileDialog.getOpenFileName(self.win, "ლექსიკონის იმპორტი", os.path.expanduser("~"),
                                           "ლექსიკონი (*.json)")
        if not p:
            return
        try:
            rows = lexicon.read_import(os.path.normpath(p))
        except (OSError, ValueError) as e:
            show_error(self.win, "იმპორტი", f"ფაილი ვერ წავიკითხე — ბრუნვების ლექსიკონი არ არის.\n\n{e}")
            return
        cur = {a: b for a, b, _c in lexicon.items3()}
        new = sum(1 for a, _b, _c in rows if a not in cur)
        chg = sum(1 for a, b, _c in rows if a in cur and cur[a] != b)
        if not new and not chg:
            show_info(self.win, "იმპორტი", "ახალი ან განსხვავებული ჩანაწერი ფაილში არ არის.")
            return
        if not ask_yes_no(self.win, "იმპორტი", f"დაემატება: {new}\nშეიცვლება: {chg} (ფაილის ფორმით)\n\nგავაგრძელო?"):
            return
        added, changed = lexicon.merge(rows)
        self.rebuild()
        self.win.lexicon_changed()
        Toast("ლექსიკონი განახლდა", f"დაემატა {added}, შეიცვალა {changed}.", P.GREEN, auto_close=6)

    def restore_seed(self):
        if not ask_yes_no(self.win, "ლექსიკონი", "ლექსიკონი დაუბრუნდეს საწყის ჩანაწერებს?\n"
                          "თქვენ მიერ დამატებული და შესწორებული ჩანაწერები წაიშლება."):
            return
        lexicon.reset_to_seed()
        self._end_undo()
        self.cancel_edit()
        self.rebuild()
        self.win.lexicon_changed()
