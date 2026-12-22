# -*- coding: utf-8 -*-
"""ხელით შესწორებული ბრუნვა → ლექსიკონი. მისამართის ველის სტატუსის მარჯვნივ რბილად ჩნდება წიგნის ხატულა
(ადგილი ყოველთვის დაჯავშნულია); დაჭერით — ფანჯარა, სადაც ჩანს, რა ჩაიწერება, საჭიროებისას სწორდება."""
import difflib
import re
import traceback

from PySide6.QtCore import QObject, Qt, QTimer, QVariantAnimation
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

import engine
import lexicon
from georgian import fix_symbols

from . import palette as P
from .fields import Check, LineField
from .widgets import Button, Label, Line, light_btn
from .windows import ModernWindow
from .work import log_error

KA_WORD = r"[ა-ჰ][ა-ჰ\-]*"


def candidates(auto, cur):
    """ავტომატურად ჩაწერილი და ხელით შესწორებული მისამართის შედარება სიტყვა-სიტყვით: [(სიტყვა, ახალი
    ნათესაობითი)]. საწყისი ფორმა — engine.RECENT_GEN-დან, თორემ „…ის“-დან მიახლოებით (ფანჯარაში სწორდება)."""
    auto, cur = (auto or "").strip(), (cur or "").strip()
    if not auto or not cur or auto == cur:
        return []

    def clean(t):
        return t.strip(",.;:„“\"()").rpartition(".")[2]
    a, c = auto.split(), cur.split()
    out = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, c, autojunk=False).get_opcodes():
        if op != "replace" or i2 - i1 != j2 - j1:
            continue
        for x, y in zip(a[i1:i2], c[j1:j2]):
            x, y = clean(x), clean(y)
            if not x or not y or x == y or not re.fullmatch(KA_WORD, y):
                continue
            nom = engine.RECENT_GEN.get(x)
            if not nom and re.search(r"(ის|ს)$", x):
                nom = re.sub(r"ის$", "ი", x) if x.endswith("ის") else x[:-1]
            if not nom or lexicon.lookup(nom) == y or (nom, y) in out:
                continue
            out.append((nom, y))
    return out


def refresh_address(form):
    """ლექსიკონი შეიცვალა → უკვე ჩაწერილი მისამართი თავიდან ბრუნდება (ადრე ცვლილება მხოლოდ დოკუმენტების ხელახლა
    დამუშავებაზე ჩანდა). ხელით შესწორებულ მისამართს არ ეხება."""
    try:
        res = getattr(form, "result", None)
        extra = getattr(form, "extra", None) or (res[1] if isinstance(res, tuple) else None) or {}
        raw, field = extra.get("addr_raw"), getattr(form, "fields", {}).get("address")
        if not raw or field is None or not form.auto_addr or field.text() != form.auto_addr:
            return
        new = fix_symbols(engine.address_to_locative(raw))
        if new != form.auto_addr:
            form.auto_addr = new
            field.set_value(new)
    except Exception:
        log_error(traceback.format_exc())


class LexSlot(QObject):
    """მისამართის ველის ლექსიკონის ხატულა. auto_fn — პროგრამის ჩაწერილი მისამართი."""

    def __init__(self, win, field, auto_fn):
        super().__init__(field)
        self.win, self.field, self.auto_fn = win, field, auto_fn
        self.pairs = []
        self.on = False
        self.btn = Button("", self.open, "book", bg="#EAF1FD", active="#DCE6F6", fg=P.BLUE, padx=6, pady=4)
        self.btn.alpha = 0.0
        self.btn.setEnabled(False)
        self.an = None
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.check)
        field.textChanged.connect(lambda _t: self.timer.start(700))       # აკრეფისას — პაუზის შემდეგ
        field.editingFinished.connect(self.check)

    def _fade(self, to, ms, delay=0, done=None):
        if self.an is not None:
            self.an.stop()
        an = QVariantAnimation(self)
        an.setDuration(ms)
        an.setStartValue(float(self.btn.alpha))
        an.setEndValue(float(to))
        an.valueChanged.connect(self.btn.set_alpha)
        if done:
            an.finished.connect(done)
        self.an = an
        if delay:
            QTimer.singleShot(delay, lambda: an.start() if self.an is an else None)
        else:
            an.start()

    def check(self):
        try:
            done = self.win.lex_done
            self.pairs = [p for p in candidates(self.auto_fn(), self.field.text()) if p not in done]
            if self.pairs:
                self.btn.tip = ("ბრუნვა ხელით შეასწორეთ — დავამატო ლექსიკონში?\n"
                                + "\n".join(f"„{n}“ → „{g}“" for n, g in self.pairs))
                if not self.on:
                    self.on = True
                    self.btn.set_icon_name("book")
                    self.btn.fg, self.btn.bg = P.BLUE, "#EAF1FD"
                    self.btn.setEnabled(True)
                    self._fade(1.0, 420)
            else:
                self.hide()
        except Exception:
            log_error(traceback.format_exc())

    def hide(self, ok=False):
        if not self.on:
            return
        self.on = False
        self.btn.tip = ""
        self.btn.setEnabled(False)
        if ok:                                     # დაემატა — წამით მწვანე ნიშანი, შემდეგ რბილად ქრება
            self.btn.set_icon_name("check")
            self.btn.fg, self.btn.bg = P.GREEN, "#E3F4EA"
            self.btn.setEnabled(True)
            self._fade(0.0, 500, delay=900, done=lambda: None if self.on else self.btn.setEnabled(False))
        else:
            self._fade(0.0, 320)

    def open(self):
        if self.on and self.pairs:
            LexAddDialog(self.win, self, list(self.pairs))


class LexAddDialog(ModernWindow):
    W_DIALOG = 560

    def __init__(self, win, slot, pairs):
        super().__init__(win, "ლექსიკონში დამატება", "lexicon", P.BLUE, width=self.W_DIALOG,
                         subtitle="რა ჩაიწერება ლექსიკონში")
        self.slot, self.pairs = slot, pairs
        foot = self.footer()
        foot.addStretch(1)
        foot.addWidget(light_btn("გაუქმება", self.close_window, padx=14, pady=7))
        foot.addWidget(Button("დამატება", self.submit, "plus", bg=P.GREEN, active=P.GREEN_D, pt=12, bold=True,
                              padx=22, pady=7))
        b = self.body_layout
        text_w = self.W_DIALOG - 34
        intro = Label("შემდეგში პროგრამა ამ სიტყვას თავად დაწერს ასე. თუ საწყისი ფორმა არასწორადაა ამოცნობილი, "
                      "შეასწორეთ.", P.MUTED, pt=9, wrap=True)
        intro.setFixedWidth(text_w)
        b.addSpacing(6)
        b.addWidget(intro)
        self.rows = []
        for i, (nom, gen) in enumerate(pairs):
            if i:
                b.addSpacing(8)
                b.addWidget(Line())
            b.addSpacing(6)
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(8)
            use = Check("")
            use.setChecked(True)
            use.clicked.connect(lambda _=False: self._refresh())
            if len(pairs) > 1:
                h.addWidget(use, 0, Qt.AlignBottom)
            ents = []
            for j, (value, caption) in enumerate(((nom, "სიტყვა (ვინ? რა?)"), (gen, "ნათესაობითი (ვისი? რისი?)"))):
                if j:
                    h.addWidget(Label("→", P.MUTED, pt=12, bold=True), 0, Qt.AlignBottom)
                col = QVBoxLayout()
                col.setSpacing(1)
                col.addWidget(Label(caption, P.MUTED, pt=9))
                e = LineField(20)
                e.set_value(value)
                e.history.reset()
                e.textChanged.connect(lambda _t: self._refresh())
                e.returnPressed.connect(self.submit)
                col.addWidget(e)
                h.addLayout(col)
                ents.append(e)
            h.addStretch(1)
            b.addWidget(row)
            note = Label(" ", "#B54708", pt=9)
            b.addSpacing(4)
            b.addWidget(note)
            prev = Label(" ", P.NAVY, wrap=True)
            prev.setFixedWidth(text_w)
            b.addSpacing(4)
            b.addWidget(prev)
            self.rows.append({"use": use, "w": ents[0], "g": ents[1], "note": note, "prev": prev})
        self._refresh()
        self.show_window()
        QTimer.singleShot(60, lambda: self.rows[0]["g"].setFocus() if self.rows and not self.closing else None)

    def _refresh(self):
        for r in getattr(self, "rows", []):
            w, g = r["w"].text().strip(), r["g"].text().strip()
            old = lexicon.lookup(w) if w else None
            r["note"].setText(f"ლექსიკონში ახლა წერია „{old}“ — შეიცვლება." if old and old != g else " ")
            on = r["use"].isChecked()
            r["prev"].setText(f"დოკუმენტში:  „{g} ქუჩის №5-ში“  ·  „{g} ქუჩაზე“" if g and on else " ")

    def submit(self):
        todo = []
        for r in self.rows:
            if not r["use"].isChecked():
                continue
            w, g = r["w"].text().strip(), r["g"].text().strip()
            if not re.fullmatch(KA_WORD, w) or not re.fullmatch(KA_WORD, g):
                e = r["w" if not re.fullmatch(KA_WORD, w) else "g"]
                e.setFocus()
                e.red = True
                e.update()
                QTimer.singleShot(1600, lambda e=e: self._unred(e))
                return
            todo.append((w, g))
        for w, g in todo:
            lexicon.put(w, g)
        self.win.lex_done.update(self.pairs)          # იგივე შეთავაზება ამ სესიაში აღარ გამოჩნდება
        self.win.lex_done.update(todo)
        if todo:
            self.win.lexicon_changed()
        self.slot.hide(ok=bool(todo))
        self.close_window()

    def _unred(self, e):
        if not self.closing:
            e.red = False
            e.update()
