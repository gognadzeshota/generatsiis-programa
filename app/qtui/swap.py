# -*- coding: utf-8 -*-
"""ბრძანება — მხარის ჩანაცვლება (სარგებლობა): მოიჯარის (მოსარგებლის) შეცვლა ხელშეკრულებაში.
წყაროები: ამონაწერი, განცხადების თავფურცელი (+ ხელნაწერი ფორმა), სკანირებული ხელშეკრულება (ადასტურებს).
ლოგიკა v60-ის Tk ინტერფეისის ასლია — engine/render უცვლელია."""
import os
import re
import traceback

from PySide6.QtCore import QTimer
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

import engine
import georgian
import render
import userdata as ud
from georgian import fix_symbols, parse_date

from . import palette as P
from .case import MANUAL, CaseScreen, FormCard, PreviewBox, ask_docx_path
from .docs import DocsPanel
from .extras import BottomBanner
from .fields import Chip, ComboField, LineField, TextArea, set_status
from .lexadd import LexSlot
from .stages import LETTER_COLOR
from .widgets import Button, Label, Line, ScrollArea, Surface
from .windows import ask_yes_no, show_error, show_info
from .work import log_error

SWAP_GROUPS = {   # key: (სათაური, ფერი, [(ველი, წარწერა)])
    "contract": ("ხელშეკრულება", "#2E6BD9", [
        ("contract_date", "ხელშეკრულების (ბრძანების) თარიღი"),
        ("contract_num", "ხელშეკრულების (ბრძანების) ნომერი"),
        ("role", "მხარის სტატუსი  (მოიჯარედ…)")]),
    "app": ("განცხადება", LETTER_COLOR, [
        ("cover_date", "განცხადების თარიღი"),
        ("qn", "განცხადების ნომერი  (QN… ან …-61)")]),
    "property": ("ქონება", "#0E9F8E", [
        ("code", "საკადასტრო კოდი"),
        ("address", "მისამართი  (ბრძანებაში ჩასაწერი ფორმით)")]),
    "cur": ("ამჟამინდელი მოსარგებლე", "#D9822B", [
        ("cur_name", "სახელი, გვარი / დასახელება"),
        ("cur_id", "პირადი ნომერი / საიდენტიფიკაციო კოდი")]),
    "new": ("მომავალი მოსარგებლე", "#1E7A45", [
        ("new_name", "სახელი, გვარი / დასახელება"),
        ("new_id", "პირადი ნომერი / საიდენტიფიკაციო კოდი")]),
}
#   ბარათის ადგილი ბადეში: (სტრიქონი, სვეტი, რამდენ სვეტზე)
GROUP_CELL = {"contract": (0, 0, 1), "app": (0, 1, 1), "property": (1, 0, 2), "cur": (2, 0, 1), "new": (2, 1, 1)}
NAME_KEYS = ("cur_name", "new_name")


class SwapScreen(CaseScreen):
    def __init__(self, win, key="swap"):
        self.result = None
        self.extra = {}
        self.gen = 0
        self.jobs = 0
        self.filling = False
        self.more_manual = False
        self.restore_manual = None
        self.restore_more = None
        self.auto_addr = ""
        self.lex = None
        super().__init__(win, key)
        self.proc_timer = QTimer(self)
        self.proc_timer.setSingleShot(True)
        self.proc_timer.timeout.connect(self.process)
        self.clear_fields()

    # ================================================================ აგება
    def build_content(self, v, color):
        body = QHBoxLayout()
        body.setContentsMargins(14, 12, 14, 12)
        body.setSpacing(14)
        v.addLayout(body, 1)
        self.docs = DocsPanel(self.win, "ამონაწერი, თავფურცელი, ხელშეკრულება", "ამონაწერი, თავფურცელი, ხელშეკრულება",
                              self.schedule, color=color)
        self.docs.setFixedWidth(350)
        body.addWidget(self.docs)

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        form = QWidget()
        grid = QGridLayout(form)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(10)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        self.fields, self.chips = {}, {}
        for gkey, (row_i, col, span) in GROUP_CELL.items():
            grid.addWidget(self._group(gkey), row_i, col, 1, span)
        card = FormCard("ბრძანების ტექსტი", P.NAVY)
        card.v.addSpacing(6)
        self.preview_box = PreviewBox()
        card.v.addWidget(self.preview_box)
        grid.addWidget(card, 3, 0, 1, 2)
        grid.setRowStretch(4, 1)
        self.scroll = ScrollArea(form, P.BG)
        rl.addWidget(self.scroll)
        self.banner = BottomBanner(right, rl)
        body.addWidget(right, 1)

        # ---------- ქვედა ზოლი
        v.addWidget(Line())
        bottom = Surface(P.CARD)
        b = QHBoxLayout(bottom)
        b.setContentsMargins(14, 10, 16, 10)
        b.addStretch(1)
        self.btn_gen = Button("ბრძანების შექმნა", self.generate, bg=P.GREEN, active=P.GREEN_D, pt=12, bold=True,
                              padx=26, pady=10)
        b.addWidget(self.btn_gen)
        v.addWidget(bottom)

    def _group(self, gkey):
        title, ccolor, fields = SWAP_GROUPS[gkey]
        card = FormCard(title, ccolor)
        card.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        for k, label in fields:
            card.v.addSpacing(8)
            card.v.addWidget(Label(label, P.MUTED, pt=9))
            card.v.addSpacing(1)
            row = QHBoxLayout()
            row.setSpacing(8)
            if k == "role":
                e = ComboField()
                e.set_values(list(dict.fromkeys(engine.USE_ROLES.values())))
            else:
                e = LineField(expand=k == "address")
            chip = Chip()
            row.addWidget(e, 1 if k == "address" else 0)
            row.addWidget(chip)
            if k == "address":                      # ველი | სტატუსი | ლექსიკონის ხატულა
                self.lex = LexSlot(self.win, e, lambda: self.auto_addr)
                row.addWidget(self.lex.btn)
            else:
                row.addStretch(1)
            e.edited.connect(lambda kk=k: self._edited(kk))
            (e.edit if k == "role" else e).textChanged.connect(lambda _t: self._preview())
            card.v.addLayout(row)
            self.fields[k], self.chips[k] = e, chip
        if gkey == "app":
            card.v.addSpacing(10)
            card.v.addWidget(Label("სხვა განცხადებები  (თარიღი ; ნომერი — თითო ხაზზე)", P.MUTED, pt=9, wrap=True))
            card.v.addSpacing(1)
            self.more = TextArea(2)
            self.more.setFixedWidth(QFontMetrics(self.more.font()).horizontalAdvance("0") * 34 + 16)
            self.more.textChanged.connect(self._more_changed)
            card.v.addWidget(self.more)
        card.v.addStretch(1)
        return card

    # ================================================================ „ახალი ქეისი“ / „დაბრუნება“
    def _manual_values(self):
        return {k: e.text() for k, e in self.fields.items() if self.chips[k].text == MANUAL}

    def snapshot(self):
        files = [(f["path"], f["kind"]) for f in self.docs.files]
        return {"files": files, "has_files": bool(files), "manual": self._manual_values(),
                "more": self.more.toPlainText().strip() if self.more_manual else None}

    def before_clear(self):
        self.banner.hide_banner()

    def fade_items(self):
        labels = [self.preview_box.label, self.more]
        return list(self.fields.values()), list(self.chips.values()), labels, self.docs.fade_effects()

    def _new_case(self):
        self.gen += 1
        self.proc_timer.stop()
        self.docs.clear()
        self.result, self.extra = None, {}
        self.restore_manual = self.restore_more = None
        self.clear_fields()

    def _restore_case(self, snap):
        self._new_case()
        self.restore_manual = dict(snap["manual"])
        self.restore_more = snap["more"]
        self.docs.show_added(snap["files"])
        for p, k in snap["files"]:
            if k == "pending":
                self.docs._classify(p, 0)
        self.schedule(150)

    # ================================================================ დამუშავება
    def schedule(self, delay=900):
        self.proc_timer.stop()
        self.gen += 1
        if self.docs.pending():
            return
        self.proc_timer.start(delay)

    def process(self):
        self.proc_timer.stop()
        if not self.docs.files:
            self.result, self.extra = None, {}
            self.clear_fields()
            return
        gen = self.gen
        paths = self.docs.paths()
        kinds = {f["path"]: f["kind"] for f in self.docs.files}
        win = self.win
        self.jobs += 1

        def work():
            if gen != self.gen:
                win.after(0, self._job_finished)
                return
            try:
                fld, extra = engine.process_swap(paths, kinds, log=lambda m: None)
            except Exception:
                tb = traceback.format_exc()
                log_error(tb)
                win.after(0, lambda: self._failed(tb, gen))
                return
            win.after(0, lambda: self._done(fld, extra, gen))
        win.worker.submit(work)

    def _job_finished(self):
        self.jobs = max(0, self.jobs - 1)

    def _done(self, fld, extra, gen):
        self._job_finished()
        if gen == self.gen:
            self.fill(fld, extra)

    def _failed(self, tb, gen):
        self._job_finished()
        if gen == self.gen:
            show_error(self.win, "შეცდომა", tb[-800:])

    def busy(self):
        return bool(self.jobs or self.proc_timer.isActive() or self.docs.pending())

    # ================================================================ ფორმა
    def _status(self, k, st, tip, n=0):
        txt = {"ok": f"✔ {n} წყარო", "single": "⚠ 1 წყარო", "conflict": "⚠ განსხვავება",
               "missing": "✖ შეავსეთ", "manual": MANUAL, "empty": ""}[st]
        set_status(self.fields[k], self.chips[k], st, txt)
        self.chips[k].tip = tip

    def _set_more(self, text):
        self.filling = True
        self.more.setPlainText(text)
        self.filling = False

    def clear_fields(self):
        self.auto_addr = ""
        for k, e in self.fields.items():
            e.set_value("")
            self._status(k, "empty", "")
        self._set_more("")
        self.more_manual = False
        self.banner.hide_banner()
        if self.lex:
            self.lex.hide()
        self._preview()

    def fill(self, fld, extra):
        self.result, self.extra = fld, extra
        manual = self._manual_values()                 # ხელით შეცვლილი ველი არ იკარგება
        manual.update(self.restore_manual or {})       # „დაბრუნება“ (ახალი ქეისის გაუქმება)
        self.restore_manual = None
        more_manual = self.more.toPlainText().strip() if self.more_manual else None
        if more_manual is None:
            more_manual = self.restore_more
        self.restore_more = None
        for k, e in self.fields.items():
            f = fld[k]
            val = f.best() or ""
            # სახელები fix_symbols-ზე არ გადის (იურიდიული პირის დასახელებაში „N“ არ უნდა შეიცვალოს)
            if k not in NAME_KEYS:
                val = fix_symbols(val)
            if k == "address":
                self.auto_addr = val                   # (ლექსიკონი: ხელით შესწორების ამოცნობა)
            e.set_value(val)
            tip = "\n".join(f"{s}:  {v}" for v, s in f.cands) or "ვერცერთ დოკუმენტში ვერ მოიძებნა"
            self._status(k, f.status(), tip, len(f.cands))
        self._set_more("\n".join(f"{d} ; {q}" for d, q in extra.get("apps", [])[1:]))
        self.more_manual = False
        for k, val in manual.items():
            self.fields[k].set_value(val)
            self._status(k, "manual", "შეცვლილია ხელით (ხელახალი დამუშავებისას შენარჩუნდა)")
        if more_manual is not None:
            self._set_more(more_manual)
            self.more_manual = True
        warnings = extra.get("warnings", [])
        if warnings:
            self.banner.show_lines(warnings)
        else:
            self.banner.hide_banner()
        self._preview()
        self.scroll.to_top()

    def _edited(self, key):
        self._status(key, "manual", "შეცვლილია ხელით")
        self._preview()

    def _more_changed(self):
        if not self.filling:
            self.more_manual = True
        self._preview()

    # ================================================================ მნიშვნელობები / გადახედვა
    def apps(self):
        """[(თარიღი, ნომერი)] — პირველი ძირითადი ველებიდან, დანარჩენი „სხვა განცხადებებიდან“."""
        from .send import SendScreen
        return SendScreen.apps(self)

    def values(self):
        v = {k: e.text().strip() for k, e in self.fields.items()}
        v["apps"] = self.apps()
        return v

    def preview_persons(self):
        """ლექსიკონი შეიცვალა — პირების ბრუნვა გადახედვაში მაშინვე ახლდება."""
        self._preview()

    def _preview(self):
        if not hasattr(self, "preview_box") or not hasattr(self, "more") or len(self.fields) < 11:
            return                                   # ფორმა ჯერ შენდება
        try:
            c = render.build_swap_context(self.values())
        except Exception:
            return

        def dots(x):
            return x or "…"
        others = c["სხვა_განცხადებები"]
        apps = f"{dots(c['განცხადების_თარიღი'])} №{dots(c['განცხადების_ნომერი'])}"
        for i, g in enumerate(others):
            apps += (" და " if i == len(others) - 1 else ", ") + f"{g['თარიღი']} №{g['ნომერი']}"
        word = "განცხადებების" if others else "განცხადების"
        cur, new = dots(c["ამჟამინდელი_მოსარგებლე"]), dots(c["მომავალი_მოსარგებლე"])
        self.preview_box.label.setText(
            f"{dots(c['მისამართი'])} არსებულ მიწის ნაკვეთზე (ს.კ.: {dots(c['საკადასტრო_კოდი'])}) … "
            f"{dots(c['ხელშეკრულების_თარიღი'])} №{dots(c['ხელშეკრულების_ნომერი'])} ბრძანებით (ხელშეკრულებით) წარმოშობილ "
            f"სახელშეკრულებო ურთიერთობაში {dots(c['მხარის_სტატუსი'])} {cur} ნაცვლად, {new} განსაზღვრის თაობაზე\n\n"
            f"…ასევე, {dots(c['მხარეები'])} {apps} {word} გათვალისწინებით,\n\n"
            f"1. … ნაცვლად განისაზღვროს {dots(c['მომავალი_მოსარგებლე_სახ'])} …\n"
            f"3. დაევალოს {dots(c['მომავალი_მოსარგებლე_მიც'])} წინამდებარე ბრძანების … რეგისტრაცია.")

    # ================================================================ შექმნა
    def validate(self, v):
        probs = []
        cd = parse_date(v["contract_date"])
        if not cd:
            probs.append("ხელშეკრულების თარიღი ცარიელია ან არასწორია")
        if not render.num(v["contract_num"]):
            probs.append("ხელშეკრულების ნომერი ცარიელია")
        if not v["role"]:
            probs.append("მხარის სტატუსი (მოიჯარედ…) ცარიელია")
        if not re.fullmatch(engine.CAD, render.num(v["code"])):
            probs.append("საკადასტრო კოდი ცარიელია ან უჩვეულო ფორმატისაა")
        if not v["address"]:
            probs.append("მისამართი ცარიელია")
        for who, nk, ik in (("ამჟამინდელი", "cur_name", "cur_id"), ("მომავალი", "new_name", "new_id")):
            if not v[nk]:
                probs.append(f"{who} მოსარგებლის სახელი ცარიელია")
            if len(re.sub(r"\D", "", v[ik])) not in (9, 11) or re.sub(r"\D", "", v[ik]) != v[ik].replace(" ", ""):
                probs.append(f"{who} მოსარგებლის პირადი ნომერი / საიდენტიფიკაციო კოდი უნდა იყოს 11 ან 9 ციფრი")
        if v["cur_id"] and v["cur_id"] == v["new_id"]:
            probs.append("ამჟამინდელი და მომავალი მოსარგებლე ერთი და იგივე პირია — გადაამოწმეთ")
        for i, (d, q) in enumerate(v["apps"], 1):
            nm = "განცხადების" if i == 1 else f"{georgian.ordinal(i)} განცხადების"
            dd = parse_date(d)
            if not dd:
                probs.append(f"{nm} თარიღი ცარიელია ან არასწორია")
            elif cd and dd < cd:
                probs.append(f"{nm} თარიღი ხელშეკრულების თარიღზე ადრეა — გადაამოწმეთ")
            qq = render.num(q).replace(" ", "")
            if not qq or engine.app_num(qq) != qq:
                probs.append(f"{nm} ნომერი ცარიელია ან უჩვეულო ფორმატისაა (მოსალოდნელია QN… ან …-61)")
        return probs

    def _out_dir(self):
        """ქეისის საქაღალდე (ამონაწერის/თავფურცლის): თუ მასში ან ზემოთ არის „4. …“/„ბრძანებ…“ ქვესაქაღალდე — ის."""
        src = next((f["path"] for k in ("extract", "cover", "contract") for f in self.docs.files
                    if f["kind"] == k), None)
        if src:
            sdir = os.path.dirname(ud.original_of(src))
            for base in (sdir, os.path.dirname(sdir)):
                try:
                    subs = sorted(e for e in os.listdir(base) if os.path.isdir(os.path.join(base, e)))
                except Exception:
                    continue
                for e in subs:
                    if "ბრძანებ" in e or re.match(r"^\s*4\s*[.)\-_ ]", e):
                        return os.path.join(base, e)
            return sdir
        return self.win.settings.get("swap_out_dir") or os.path.join(os.path.expanduser("~"), "Documents")

    def generate(self):
        if self.busy():
            show_info(self.win, "ბრძანება", "დოკუმენტები ჯერ კიდევ მუშავდება — მოიცადეთ რამდენიმე წამი.")
            return
        v = self.values()
        probs = self.validate(v)
        if probs and not ask_yes_no(self.win, "გადაამოწმეთ",
                                    "ყურადღება:\n\n• " + "\n• ".join(probs) + "\n\nმაინც შევქმნა ბრძანება?"):
            return
        safe = re.sub(r'[\\/:*?"<>|]', "_", f"ბრძანება - მხარის ჩანაცვლება - {render.num(v['code']) or 'ს.კ'}")
        path = ask_docx_path(self.win, "ბრძანების შენახვა", os.path.join(self._out_dir(), safe + ".docx"))
        if not path:
            return
        self.win.settings["swap_out_dir"] = os.path.dirname(path)
        ud.save_settings(self.win.settings)
        try:
            render.render_swap(ud.user_tpl("swap"), path, v)
        except render.TemplateError as e:
            show_error(self.win, "შაბლონის შეცდომა", "შაბლონში {{ }} ან {% %} ჩანაწერი დაზიანებულია.\n\n"
                       f"დეტალები: {e}\n\nგაასწორეთ შაბლონი ან აღადგინეთ საწყისი.")
            return
        except PermissionError:
            show_error(self.win, "შეცდომა", "ფაილი ვერ შეინახა — შესაძლოა Word-ში უკვე ღიაა. დახურეთ და სცადეთ თავიდან.")
            return
        except Exception:
            log_error(traceback.format_exc())
            show_error(self.win, "შეცდომა", traceback.format_exc()[-800:])
            return
        ud.open_path(path)
