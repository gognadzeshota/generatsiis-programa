# -*- coding: utf-8 -*-
"""დოკუმენტების ამოცნობა და რეკვიზიტების ამოღება."""
import io
import os
import re
import sys

import pymupdf
from PIL import Image

from georgian import fix_text, parse_date, DATE_RE, month_from_word

# საკადასტრო კოდი: ახალი ფორმატი 01.19.28.001.281 (+ .01.503 ბინისთვის) და 2014 წლამდელი
# ოთხნაწილიანი 72.12.01.871 (ადრე ეს უკანასკნელი არ იცნობოდა — ძველი ქეისების კოდი ცარიელი რჩებოდა)
CAD = r'(?:\d{2}\.\d{2}\.\d{2}\.\d{3}\.\d{3}(?:\.\d{2}\.\d{3})?|(?<!\d)\d{2}\.\d{2}\.\d{2}\.\d{3}(?!\.?\d))'
CAD_RE = re.compile(CAD)

APP_DIR = os.path.dirname(os.path.abspath(sys.argv[0] if getattr(sys, "frozen", False) else __file__))
TESSDATA = os.path.join(APP_DIR, "tessdata")


# ---------------------------------------------------------------- OCR
import threading
_api = None
# Tesseract-ის ერთი ეგზემპლარი ერთდროულად მხოლოდ ერთ სურათს ამუშავებს. ორი ნაკადიდან ერთდროული
# გამოძახება პროგრამას „უხმოდ“ თიშავდა (segfault) — ამიტომ ყველა OCR ამ საკეტით მიდის.
OCR_LOCK = threading.Lock()
# PyMuPDF ნაკადებისთვის უსაფრთხო არ არის: დამუშავება და გვერდების რედაქტორის სურათები ერთდროულად
# რომ ხატავდეს, პროგრამა შეიძლება „უხმოდ“ გაითიშოს — ყველა გამოძახება ამ საკეტით.
PDF_LOCK = threading.RLock()


def ocr_image(img: Image.Image, want_boxes=False):
    """ქართული OCR (ადგილობრივად, ინტერნეტის გარეშე)."""
    return ocr_image_conf(img, want_boxes)[0]


def ocr_image_conf(img, want_boxes=False):
    """OCR + Tesseract-ის საშუალო სიზუსტე (0–100). სწორად მიმართულ გვერდზე ~85–95-ია,
    გვერდულად/თავდაყირა სკანზე ~20–30 — ამით ვარჩევთ სწორ მობრუნებას."""
    with OCR_LOCK:
        r = _ocr_image(img, want_boxes)
        try:
            conf = int(_api.MeanTextConf())
        except Exception:
            conf = 0
        return r, conf


def _ocr_image(img, want_boxes=False):
    global _api
    import tesserocr
    if _api is None:
        _api = tesserocr.PyTessBaseAPI(path=_tessdata_path().replace("\\", "/") + "/", lang="kat",
                                       psm=tesserocr.PSM.SINGLE_COLUMN)
    _api.SetImage(img)
    text = _api.GetUTF8Text()
    if not want_boxes:
        return text
    words = []
    ri = _api.GetIterator()
    level = tesserocr.RIL.WORD
    if ri:
        while True:
            try:
                w = ri.GetUTF8Text(level)
                bb = ri.BoundingBox(level)
                if w and bb:
                    words.append((w, bb))
            except Exception:
                pass
            if not ri.Next(level):
                break
    return text, words


def _tessdata_path():
    """Tesseract-ს Windows-ზე ქართულ ასოებიან გზასთან (მაგ. C:\\Users\\ნინო) პრობლემა აქვს —
    ასეთ შემთხვევაში მოდელს ვაკოპირებთ C:\\Users\\Public-ში."""
    if TESSDATA.isascii() or not sys.platform.startswith("win"):
        return TESSDATA
    import shutil
    dst = os.path.join(os.environ.get("PUBLIC", r"C:\Users\Public"), "brdzaneba_tessdata")
    src = os.path.join(TESSDATA, "kat.traineddata")
    tgt = os.path.join(dst, "kat.traineddata")
    if not os.path.exists(tgt) or os.path.getsize(tgt) != os.path.getsize(src):
        os.makedirs(dst, exist_ok=True)
        shutil.copyfile(src, tgt)
    return dst


# გ15: მთლიანი დოკუმენტის OCR-ის მიმდინარეობა ინტერფეისისთვის: fn(path, წაკითხული გვერდები, სულ
# სკანირებული გვერდები, starting) — starting=True: ახალი გვერდის კითხვა დაიწყო. ფონური ნაკადიდან იძახება.
on_progress = None


def _report(path, done, total, starting=False):
    cb = on_progress
    if cb:
        try:
            cb(path, done, total, starting)
        except Exception:
            pass


def render_page(page, dpi=200):
    from PIL import ImageOps
    with PDF_LOCK:
        pix = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY)
        png = pix.tobytes("png")
    img = Image.open(io.BytesIO(png))
    h = img.histogram()
    if sum(h[:100]) / max(1, sum(h)) < 0.01:             # ძალიან მკრთალი სკანი → კონტრასტის გაძლიერება
        img = ImageOps.autocontrast(img, cutoff=1)        # (ჩვეულებრივ სკანს არ ვეხებით — OCR-ს აუარესებს)
    return img


def _geo(t):
    return sum(1 for c in (t or "") if "ა" <= c <= "ჰ")


# ---------------------------------------------------------------- Document
class Doc:
    def __init__(self, path):
        self.path = path
        self.name = os.path.basename(path)
        if path.lower().endswith((".djvu", ".djv")):
            # DjVu → PDF მეხსიერებაში (ხარისხის დაკარგვის გარეშე), შემდეგ ჩვეულებრივად
            import djvu_rs
            data = djvu_rs.Document.open(path).to_pdf(dpi=0, jpeg_quality=None)
            with PDF_LOCK:
                self.pdf = pymupdf.open(stream=data, filetype="pdf")
        else:
            with PDF_LOCK:
                self.pdf = pymupdf.open(path)
        with PDF_LOCK:
            raw = [p.get_text(sort=True) for p in self.pdf]
        self.pages = [fix_text(t) for t in raw]
        # სკანი უცხო (გაფუჭებული) უხილავი ტექსტური ფენით: ტექსტს ვუგულებელვყოფთ და გვერდს OCR წაიკითხავს
        self.junk = set()
        for i, t in enumerate(self.pages):
            if self._junk_layer(i, t):
                self.pages[i] = ""
                self.junk.add(i)
        self.ocr = {}            # page index -> text
        self.boxes = {}          # page index -> (words, image)
        self.angle = {}          # page index -> მობრუნების კუთხე, რომლითაც OCR წაიკითხა
        self.ocr_hi = {}         # page index -> მაღალი გარჩევადობის OCR (მხოლოდ საჭიროებისას)
        self.kind = None

    def _junk_layer(self, i, t):
        """სკანირებულ გვერდს (მთელ გვერდზე სურათი) ზოგჯერ სკანერი უხილავ „ტექსტურ ფენას“ ამატებს, რომელშიც
        ქართული ასოების ნაცვლად უაზრო სიმბოლოებია (ნოტარიუსის მინდობილობა „დანართი.pdf“: 3 გვერდზე ქართული
        ასო 0 ცალი, ლათინური/სასვენი ნიშნები — ათასობით). ადრე ასეთ ფაილს პროგრამა ტექსტურად თვლიდა,
        OCR-ს არ უშვებდა და ტიპად „სხვა“ რჩებოდა. ახლა: ტექსტი ≥ 80 ნიშანია, ასოებს შორის ქართული 20%-ზე
        ნაკლებია და გვერდს სურათი ფარავს (≥ 50%) → ფენა უვარგისია. ჩვეულებრივი ტექსტური PDF (სურათის გარეშე)
        და კარგი ქართული ფენის მქონე სკანი (ქართული ≈ 95–100%) ამას არ ეხება."""
        t = t or ""
        if len(t.strip()) < 80:
            return False
        alpha = sum(1 for c in t if c.isalpha())
        if alpha < 30 or _geo(t) / alpha >= 0.2:
            return False
        try:
            with PDF_LOCK:
                pg = self.pdf[i]
                area = max(1.0, pg.rect.width * pg.rect.height)
                cover = max([max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1]) / area
                             for b in (im["bbox"] for im in pg.get_image_info())] or [0.0])
        except Exception:
            return False
        return cover >= 0.5

    @property
    def text(self):
        return "\n".join(self.pages)

    def _scan_total(self):
        n = getattr(self, "_scan_n", None)
        if n is None:
            try:
                n = sum(1 for i in range(len(self.pages)) if self.page_is_scan(i))
            except Exception:
                n = 1
            self._scan_n = n = max(1, n)
        return n

    def page_is_scan(self, i):
        if len(self.pages[i].strip()) >= 80:
            return False
        with PDF_LOCK:
            return self.pdf[i].get_images()

    def ocr_page(self, i, boxes=False):
        if i in self.ocr and not boxes:
            return self.ocr[i]
        if boxes and i in self.boxes:
            return (self.ocr[i],) + self.boxes[i]
        total = max(self._scan_total(), len(self.ocr) + (i not in self.ocr))
        _report(self.path, len(self.ocr), total, True)
        img = render_page(self.pdf[i])
        r, conf = ocr_image_conf(img, want_boxes=boxes)
        txt = r[0] if boxes else r
        if _geo(txt) < 60 or conf < 70:
            # გვერდი შეიძლება მობრუნებული იყოს (გვერდულად ან თავდაყირა სკანი). ვცდით ყველა კუთხეს და
            # ვირჩევთ Tesseract-ის სიზუსტით. ადრე იღებოდა პირველი კუთხე, რომელშიც ქართული ასოები ჩანდა —
            # არასწორ კუთხეზე კი Tesseract „ქართულ“ უაზრობას კითხულობს (მაგ. „მშ'ტ0მ'(50I01…“),
            # ამიტომ საკუთრების მოწმობა და ოქმი ხშირად ვერ იკითხებოდა.
            best = None
            for ang in (90, 270, 180):
                im2 = img.rotate(ang, expand=True)
                r2, c2 = ocr_image_conf(im2, want_boxes=boxes)
                t2 = r2[0] if boxes else r2
                if _geo(t2) >= 60 and (best is None or c2 > best[3]):
                    best = (im2, r2, t2, c2, ang)
                if c2 >= 85 and _geo(t2) >= 150:      # აშკარად სწორია — დანარჩენს აღარ ვცდით
                    break
            if best and best[3] >= conf + 15:
                img, r, txt = best[0], best[1], best[2]
                self.angle[i] = best[4]
        self.ocr[i] = txt
        _report(self.path, len(self.ocr), total)
        if boxes:
            self.boxes[i] = (r[1], img)
        return (r + (img,)) if boxes else r

    def ocr_page_hi(self, i, dpi=400):
        """გვერდის ხელახალი OCR მაღალი გარჩევადობით (იმავე მობრუნებით). 200 dpi-ზე Tesseract ზოგჯერ
        სტრიქონის ბოლოს სხვა შრიფტით ნაბეჭდ სიტყვას კარგავს (მინდობილობაში „ალექსანდრე ჩუტკერაშვილს“ →
        „ალექსანდრე“) — მხოლოდ ასეთ საეჭვო შემთხვევაში ვიძახებთ, რადგან ~4-ჯერ ნელია."""
        if i not in self.ocr_hi:
            self.ocr_page(i)                              # მობრუნების კუთხე ჩვეულებრივი წაკითხვიდან
            img = render_page(self.pdf[i], dpi=dpi)
            ang = self.angle.get(i, 0)
            if ang:
                img = img.rotate(ang, expand=True)
            self.ocr_hi[i] = ocr_image(img)
        return self.ocr_hi[i]

    def all_text(self, ocr_limit=0):
        """ტექსტური ფენა + (საჭიროებისას) OCR პირველი რამდენიმე სკანირებული გვერდისთვის."""
        parts = []
        n = 0
        for i, t in enumerate(self.pages):
            if self.page_is_scan(i) and n < ocr_limit:
                parts.append(self.ocr_page(i)); n += 1
            else:
                parts.append(t)
        return "\n".join(parts)


_DOC_CACHE = {}
_CACHE_LOCK = threading.RLock()


def get_doc(path):
    """იგივე ფაილი ხელახლა აღარ იკითხება/OCR-დება (ქეში ფაილის ცვლილების დრომდე)."""
    try:
        key = (path, os.path.getmtime(path), os.path.getsize(path))
    except OSError:
        key = (path, 0, 0)
    with _CACHE_LOCK:
        d = _DOC_CACHE.get(key)
        if d is None:
            d = Doc(path)
            _DOC_CACHE[key] = d
            if len(_DOC_CACHE) > 40:                      # მეხსიერების დაზოგვა
                _DOC_CACHE.pop(next(iter(_DOC_CACHE)))
        return d


def forget(path):
    """ფაილი შეიცვალა (გვერდების წაშლა) — მისი გახსნილი ასლები ქეშიდან ამოდის და იხურება. Windows-ზე გახსნილ
    PDF-ს PyMuPDF ფაილს „ეჭიდება“ და ახალი ვერსია მის ადგილას ვერ ჩაიწერებოდა."""
    with _CACHE_LOCK:
        for key in [k for k in _DOC_CACHE if k[0] == path]:
            d = _DOC_CACHE.pop(key)
            try:
                with PDF_LOCK:
                    d.pdf.close()
            except Exception:
                pass


def cached_doc(path):
    """უკვე გახსნილი დოკუმენტი ქეშიდან (ახლის გახსნის გარეშე) ან None — ძებნისთვის (Ctrl+F):
    მთავარი ნაკადიდან PDF-ის ახლიდან გახსნა ფონურ დამუშავებას არ უნდა შეეჯახოს."""
    with _CACHE_LOCK:
        for (p, _, _), d in reversed(list(_DOC_CACHE.items())):
            if p == path:
                return d
    return None


def classify_path(path):
    d = get_doc(path)
    if getattr(d, "_class", None) is None:
        d._class = classify(d)
    return d._class


# განცხადების ნომერი: ძველი ფორმა „QN11167441“, ახალი — „…-61“-ით მთავრდება („10/01263221552-61“,
# წინსართი „10/“ შეიძლება არ იყოს). ბოლოსართის გარეშე ნომერი (მაგ. ურბანულის „16-01263143197“) არ ითვლება.
APP_NUM = r"(?:QN\s*\d{5,}|(?:\d{1,3}\s*/\s*)?\d{8,}\s*-\s*\d{2}(?!\d))"
APP_NUM_RE = re.compile(APP_NUM)


def app_num(x):
    """განცხადების ნომერი ერთიან ფორმაში (ჰარების გარეშე) ან None."""
    m = APP_NUM_RE.search(x or "")
    return re.sub(r"\s+", "", m.group(0)) if m else None


def app_num_date(x):
    """განცხადების ახალი ფორმის ნომერი თარიღს თავად შეიცავს: „19/01263083512-61“ → 01 | 26 (წელი) | 308 (წლის დღე) | …
    → 04.11.2026. აბრუნებს „dd.mm.yyyy“ ან None (QN ნომერში თარიღი არ არის)."""
    import datetime
    m = re.fullmatch(r"(?:\d{1,3}/)?01(\d{2})(\d{3})\d{3,}-\d{2}", re.sub(r"\s+", "", x or ""))
    if not m:
        return None
    y, day = 2000 + int(m.group(1)), int(m.group(2))
    if day < 1:
        return None
    d = datetime.date(y, 1, 1) + datetime.timedelta(days=day - 1)
    if d.year != y or d > datetime.date.today() + datetime.timedelta(days=1):     # დღე 366+ ან მომავალი — ეს თარიღი არ არის
        return None
    return d.strftime("%d.%m.%Y")


def squash(t):
    return re.sub(r"\s+", "", t or "")


def norm(t):
    return re.sub(r"\s+", " ", t or "").strip()


# ---------------------------------------------------------------- classification
KINDS = {
    "contract": "ხელშეკრულება / ოქმი",
    "cover": "განცხადების თავფურცელი",
    "letter": "ურბანული სააგენტოს წერილი",
    "extract": "ამონაწერი რეესტრიდან",
    "poa": "მინდობილობა",
    "order": "ხელმოწერილი ბრძანება",
    "other": "სხვა / არ გამოიყენება",
}


SUPPORTED = (".pdf", ".djvu", ".djv")


def classify(doc: Doc):
    s = squash(doc.text)
    if len(s) >= 100:
        return _classify_text(s)
    # სკანი — ვკითხულობთ პირველ გვერდებს, სანამ ტიპს ვიცნობთ (ადრე ჩერდებოდა პირველივე გვერდზე,
    # რომელზეც ქართული ტექსტი იყო — თუნდაც ის გვერდი ტიპს არ აჩენდა)
    kind = "other"
    for n in (1, 2, 3):
        kind = _classify_text(squash(doc.all_text(ocr_limit=n)))
        if kind != "other":
            break
    return kind


def _classify_text(s):
    if "საჯარორეესტრიდან" in s and ("განყოფილება" in s or "საკადასტროკოდი" in s):
        return "extract"
    # ხელმოწერილი ბრძანება — თავფურცელზე, ხელშეკრულებასა და წერილზე ადრე ვამოწმებთ: მის ტექსტში
    # QN, „დაინტერესებული პირი“, „აუქციონი“ და „ურბანული განვითარების სააგენტოც“ წერია, თუმცა „ვბრძანებ“ მხოლოდ ბრძანებაშია
    if "ვბრძანებ" in s and ("ბრძანება:" in s or "ბრძანება" in s[:400]):
        return "order"
    if re.search(r"QN\d{5,}", s) and ("განხილვისსაგანი" in s or "დაინტერესებულიპირი" in s):
        return "cover"
    # ახალი ფორმის თავფურცელი: „ნომერი: 10/01263221552-61“, „განცხადების შემომტანი“
    if "განმცხადებელი(დაინტერესებულიპირი)" in s and ("განცხადებისშემომტანი" in s or re.search(r"ნომერი:(?:\d{1,3}/)?\d{8,}-\d{2}", s)):
        return "cover"
    if "წერილისნომერი" in s or "ურბანულიგანვითარების" in s:
        return "letter"
    if "მინდობილობ" in s or "რნმუნებულ" in _kw(s):         # _kw — OCR-ის წ/ნ აღრევაც ითვლება
        return "poa"
    if "აუქციონ" in s or "ოქმი(ადმინისტრაციულიდაპირება)" in s or "საკუთრებისდამადასტურებელიმონმობა" in _kw(s):
        return "contract"
    # სარგებლობის (იჯარის, უზუფრუქტის…) ბრძანება/ხელშეკრულება — „მხარის ჩანაცვლების“ ქეისი. ადრე „სხვად“ ითვლებოდა
    if (re.search(r"იჯარ|უზუფრუქტ|ქირავნობ|თხოვებ|სარგებლობისუფლებით", s) and "ვბრძანებ" in s) or \
            re.search(r"(?:იჯარის|უზუფრუქტის|ქირავნობის|თხოვების)ხელშეკრულება", s[:600]):
        return "contract"
    return "other"


# ---------------------------------------------------------------- field container
PRIORITY = {"ოქმი", "საკუთრების მოწმობა", "ამონაწერი (ოქმის ჩანაწერი)"}


class F:
    """ამოღებული ველი: მნიშვნელობა + წყაროები + შენიშვნა."""
    def __init__(self):
        self.cands = []          # (value, source)
        self.quiet = []          # ტექსტები: სკანიდან წაკითხული განსხვავებული მნიშვნელობა — უხმო შენიშვნა
        self.forced = None       # თუ დაყენებულია — ჩასაწერი მნიშვნელობა (მისამართი: ამონაწერი)

    def add(self, value, source):
        if value:
            self.cands.append((str(value).strip(), source))

    def add_if_same(self, value, source):
        """წყარო მხოლოდ ადასტურებს (მაგ. ურბანულის წერილი, სადაც სხვა საკითხებიც წერია, ან სკანის OCR):
        ემატება მხოლოდ მაშინ, თუ ემთხვევა უკვე ნაპოვნ მნიშვნელობას. განსხვავებული მნიშვნელობა
        ადრე უჩუმრად იკარგებოდა — ახლა ინახება უხმო შენიშვნად (ველზე ✔-ს არ აფუჭებს, მინიშნებაში ჩანს)."""
        if value and self.cands and str(value).strip() == self.best():
            self.cands.append((str(value).strip(), source))
            return True
        if value and not self.cands:
            self.cands.append((str(value).strip(), source))
            return True
        if value:
            v = str(value).strip()
            self.quiet.append(f"{source}: სკანიდან წაიკითხა „{v}“" if "სკანი" in source
                              else f"{source}: „{v}“ — განსხვავდება")
        return False

    def over_scan(self, value, source):
        """ტექსტური დოკუმენტი სკანის OCR-ზე სანდოა: თუ აქამდე მხოლოდ სკანიდან წაკითხული მნიშვნელობაა და ის
        განსხვავდება, იწერება ტექსტისა, სკანისა კი შენიშვნად რჩება."""
        v = str(value or "").strip()
        if v and self.cands and all("სკანი" in s for _, s in self.cands) and v != self.best():
            self.quiet += [f"{s}: სკანიდან წაიკითხა „{x}“" for x, s in self.cands]
            self.cands = []
        self.add_if_same(v, source)

    def best(self):
        if self.forced:
            return self.forced
        if not self.cands:
            return None
        pool = [c for c in self.cands if c[1] in PRIORITY] or self.cands
        counts = {}
        for v, _ in pool:
            counts[v] = counts.get(v, 0) + 1
        # პრიორიტეტული წყარო (ოქმი, საკუთრების მოწმობა); თანაბრობისას — პირველი
        return max(pool, key=lambda c: counts[c[0]])[0]

    def status(self):
        if not self.cands:
            return "missing"
        vals = {v for v, _ in self.cands}
        if len(vals) > 1:
            return "conflict"
        return "ok" if len(self.cands) > 1 else "single"

    def info(self):
        return "; ".join(f"{s}: {v}" for v, s in self.cands)

    def tip(self):
        """მინიშნება ველის სტატუსზე: წყაროები + (თუ არის) სკანიდან წაკითხული განსხვავებული მნიშვნელობა."""
        lines = [f"{s}:  {v}" for v, s in self.cands] or ["ვერცერთ დოკუმენტში ვერ მოიძებნა"]
        lines += [f"ℹ {q}" for q in self.quiet]
        return "\n".join(lines)


def area_key(x):
    """ფართობი ერთიან ფორმაში („45.5“ → „45.50“). OCR/ტექსტის „1,234.50“, „45.00.“, „45,5“ — არ აგდებს შეცდომას
    (ადრე float() ასეთ მნიშვნელობაზე მთელ დამუშავებას აჩერებდა). ვერ წაკითხვისას — None."""
    t = str(x or "").strip().strip(".,")
    if not t:
        return None
    if "," in t and "." in t:                # 1,234.50 → 1234.50
        t = t.replace(",", "")
    t = t.replace(",", ".")
    if t.count(".") > 1:                      # 1.234.50 → 1234.50
        head, _, tail = t.rpartition(".")
        t = head.replace(".", "") + "." + tail
    try:
        return f"{float(t):.2f}"
    except ValueError:
        return None


def dkey(s):
    t = parse_date(s)
    return f"{t[2]:02d}.{t[1]:02d}.{t[0]}" if t else None


# ---------------------------------------------------------------- parsers
def parse_extract(doc: Doc):
    t = doc.text
    n = norm(t)
    r = {"file": doc.name}
    codes = CAD_RE.findall(n)
    r["code"] = codes[0] if codes else None
    m = re.search(r"წინა\s*ნომერი\s*:\s*((?:%s\s*;?\s*)+)" % CAD, n)
    r["prev"] = CAD_RE.findall(m.group(1)) if m else []
    m = re.search(r"მომზადების\s*თარიღი.*?(\d{2}/\d{2}/\d{4}\s+\d{2}:\d{2}:\d{2}).*?(\d{2}/\d{2}/\d{4}\s+\d{2}:\d{2}:\d{2})", n)
    r["prep"] = m.group(2) if m else None
    m = re.search(r"ფართობი\s*:\s*([\d.,]+)", n)
    r["area"] = m.group(1).replace(",", ".") if m else None
    m = re.search(r"მისამართი\s*:\s*(.+?)(?:\n\s*\n|მესაკუთრის\s*განყოფილება|შენობა-ნაგებობ)", t, re.S)
    if m:
        a = re.sub(r"%s\s*;?" % CAD, " ", m.group(1))       # „წინა ნომრის“ სვეტიდან შერეული კოდები
        a = re.sub(r"\?\s*(?=\d)", "№", a)                    # დაზიანებული „№“ ამონაწერში ჩანს როგორც „?“
        r["address"] = norm(a).replace(" ,", ",")
    else:
        r["address"] = None
    # მესაკუთრეები (ფიზიკური და/ან იურიდიული პირები): „მესაკუთრეები:“ … „მესაკუთრე: აღწერა:“
    owners = []
    mo = re.search(r"მესაკუთრ(?:ეები|ე)\s*:\s*\n(.*?)(?:\n\s*მესაკუთრე\s*:|\n\s*იპოთეკა|\Z)", t, re.S)
    block = mo.group(1) if mo else t
    for m in re.finditer(r"([^\n,:]+?)\s*,\s*(?:P/N|პ/ნ|ს/ნ|S/N|ID(?:\s*ნომერი)?|საიდ\S*\s*ნომერი)\s*:?\s*(\d{9,11})", block):
        name = norm(m.group(1))
        if (name, m.group(2)) not in owners:
            owners.append((name, m.group(2)))
    r["owners"] = owners
    # „შეზღუდული სარგებლობა“ და „ვალდებულება“: თითო ჩანაწერი იწყება „განცხადების … რეგისტრაცია“-თი.
    # სარეგისტრაციო ნომერი იწყება 88-ით ან 89-ით.
    obligations = []          # [{"num", "text", "section"}]

    def entries(sec, section):
        starts = [m.start() for m in re.finditer(r"განცხადების\s+(?:[^\n]*\n\s*)?რეგისტრაცია", sec)] or [0]
        starts.append(len(sec))
        for a_, b_ in zip(starts, starts[1:]):
            chunk = sec[a_:b_]
            for num in dict.fromkeys(re.findall(r"\b8[89]\d{10}\b", chunk)):
                obligations.append({"num": num, "text": chunk, "section": section})

    h_obl = re.search(r"\n\s*ვალდებულება\s*\n", t)
    h_res = re.search(r"\n\s*შეზღუდული\s*სარგებლობა\s*\n", t)
    if h_obl:
        sec = t[h_obl.end():]
        end = re.search(r"ყადაღა|მოვალეთა\s*რეესტრი", sec)
        entries(sec[:end.start()] if end else sec, "ვალდებულება")
    if h_res:
        stop = h_obl.start() if (h_obl and h_obl.start() > h_res.end()) else None
        sec = t[h_res.end():stop] if stop else t[h_res.end():]
        if not stop:
            end = re.search(r"ყადაღა|მოვალეთა\s*რეესტრი", sec)
            sec = sec[:end.start()] if end else sec
        entries(sec, "შეზღუდული სარგებლობა")
    r["obligations"] = obligations
    r["all_text"] = t
    # „უფლების დამადასტურებელი დოკუმენტი“ / ვალდებულება: ოქმის და მოწმობის ნომრები (ტექსტური ფენა — საიმედო)
    n = norm(t)
    r["protocols"] = list(dict.fromkeys(
        (m.group(1), m.group(2).replace("/", "."))
        for m in re.finditer(r"ოქმი[^N№]{0,120}?[N№]\s*[ეE]\s*-?\s*(\d{1,4}-\d{1,3}-\d{3,6})\s*,?\s*დამოწმების\s*თარიღი\s*:?\s*(\d{2}/\d{2}/\d{4})", n)))
    r["certs"] = list(dict.fromkeys(
        (m.group(1), m.group(2).replace("/", "."))
        for m in re.finditer(r"მოწმობა[^N№]{0,40}?[N№]\s*(\d{2,9})\s*,\s*დამოწმების\s*თარიღი\s*:?\s*(\d{2}/\d{2}/\d{4})", n)))
    return r


def parse_cover(doc: Doc):
    """განცხადების თავფურცელი — ორი ფორმა:
    ძველი: „დაინტერესებული პირი : სახელი 0100…“, „განცხადება №: QN11132440“;
    ახალი: ზედა მარჯვენა კუთხეში „ნომერი: 10/01263221552-61“, „თარიღი: 18.11.2026 13:09“,
           „განმცხადებელი (დაინტერესებული პირი)“ … „საიდენტიფიკაციო კოდი : 400145222“
           (კურიერი/შემომტანი განმცხადებლად არ ითვლება)."""
    t = doc.text
    if len(squash(t)) < 60:                   # სკანირებული თავფურცელი
        t = doc.all_text(ocr_limit=1)
    r = {"file": doc.name}
    if "QN" in t or "დაინტერესებული პირი :" in t:
        m = DATE_RE.search(t)
        r["date"] = m.group(0) if m else None
        m = re.search(r"QN\s*\d{5,}", t)
        r["qn"] = m.group(0).replace(" ", "") if m else None
        apps = []
        for m in re.finditer(r"([ა-ჰ][ა-ჰ \-\.\"„“”']+?)[ \t]+(\d{11}|\d{9})\b", t):
            if m.group(2) not in {p for _, p in apps}:
                apps.append((norm(m.group(1)), m.group(2)))
        r["applicants"] = apps
        r["form"] = "old"
        return r
    m = re.search(r"ნომერი\s*:\s*(%s)" % APP_NUM, t)
    r["qn"] = app_num(m.group(1)) if m else app_num(t)
    m = re.search(r"თარიღი\s*:\s*(\d{1,2}[./\-]\d{1,2}[./\-]\d{4})", t)
    r["date"] = dkey(m.group(1)) if m else None
    sec = t
    i = t.find("დაინტერესებული პირი")
    if i >= 0:
        j = min([k for k in (t.find("განცხადების შემომტანი", i), t.find("განცხადება/ნომენკლატურა", i)) if k > 0] or [len(t)])
        sec = t[i:j]
    apps = []
    for m in re.finditer(r"([ა-ჰ][ა-ჰ \-\.\"„“”'()]+?)\s+(?:საიდენტიფიკაციო\s+კოდი|პირადი\s+ნომერი|ს/ნ|პ/ნ)\s*:?\s*(\d{11}|\d{9})\b", sec):
        name = norm(m.group(1)).replace("დაინტერესებული პირი)", "").strip(" ()")
        if m.group(2) not in {p for _, p in apps} and name:
            apps.append((name, m.group(2)))
    r["applicants"] = apps
    r["form"] = "new"
    return r


ORDER_NUM_RE = re.compile(r"ბრძანება\s*[:№]\s*([ა-ჰ]\s*\d{1,3}\s*\.\s*\d{5,})")


def parse_order(doc: Doc):
    """ხელმოწერილი ბრძანება (PDF ელექტრონული დოკუმენტბრუნვიდან).
    სათაური: „ბრძანება:ბ61. 01263234“, „თარიღი:19/11/2026“; ტექსტში — „… ოღლის (პ.ნ.: …) 2026 წლის
    29 ოქტომბრის №QN11167441 განცხადებისა …“ და „ს.კ.: 01.19.14.003.233“."""
    t = doc.text
    if len(squash(t)) < 100:                 # სკანირებული ბრძანება — OCR
        t = doc.all_text(ocr_limit=2)
    n = norm(t)
    r = {"file": doc.name, "num": None, "date": None, "apps": [], "applicant": None, "code": None, "new_code": None,
         "calc": set()}                     # calc — ნომრები, რომელთა თარიღი ბრძანებაში არ წერია და ნომრიდანაა გამოთვლილი
    m = ORDER_NUM_RE.search(n) or re.search(r"№\s*(ბ\s*\d{1,3}\s*\.\s*\d{5,})", n)
    if m:
        r["num"] = re.sub(r"\s+", "", m.group(1))
    m = re.search(r"თარიღი\s*:\s*(\d{1,2}[./\-]\d{1,2}[./\-]\d{4})", n)
    if m:
        r["date"] = dkey(m.group(1))
    # განცხადება(ებ)ი: „2026 წლის 29 ოქტომბრის №QN11167441“ — ბრძანება შეიძლება რამდენიმე განცხადებაზე იყოს
    # ახალი ფორმის ნომერი (10/…-61) მხოლოდ მაშინ ითვლება განცხადებად, თუ მას „და“, მძიმე ან „განცხადებ…“
    # მოსდევს — თორემ ურბანულის წერილის ნომერიც („№16-01263143197 კორესპონდენციის“) მოხვდებოდა
    # „№“ ზოგ ბრძანებაში საერთოდ არ წერია („2025 წლის 28 იანვრის QN11075201 განცხადებისა“) — ადრე ასეთი
    # ბრძანებიდან განცხადების თარიღი/ნომერი ვერ იკითხებოდა, ამიტომ „№“ არასავალდებულოა
    for m in re.finditer(r"(\d{4}\s*წლის\s*\d{1,2}\s*[ა-ჰ]+)\s*№?\s*(QN\s*\d{5,}|%s(?=\s*(?:,|და\s|განცხადებ)))" % APP_NUM, n):
        d, q = dkey(m.group(1)), re.sub(r"\s+", "", m.group(2))
        if d and q not in {x[1] for x in r["apps"]}:
            r["apps"].append((d, q))
    # ბრძანებაში განცხადების თარიღი შეიძლება საერთოდ არ ეწეროს („… (პ.ნ.: …) №19/01263083512-61 განცხადებისა“) —
    # ადრე ასეთი განცხადება მთლიანად იკარგებოდა (ნომერიც). ნომერი მაინც აიღება, თარიღი კი ახალი ფორმის
    # ნომრიდან გამოითვლება; QN-ზე თარიღი ცარიელი რჩება
    found = {q: d for d, q in r["apps"]}
    order = []
    for m in re.finditer(r"(?<![\d/])(QN\s*\d{5,}|%s)(?=\s*(?:,|და\s|განცხადებ))" % APP_NUM, n):
        q = re.sub(r"\s+", "", m.group(1))
        if q in order:
            continue
        order.append(q)
        if q not in found:
            found[q] = app_num_date(q) or ""
            r["calc"].add(q)
    r["apps"] = [(d, q) for d, q in r["apps"] if q not in order] + [(found[q], q) for q in order]
    # განმცხადებელი — ის, ვინც ბრძანებაშია (ნათესაობით ბრუნვაში, როგორც ბრძანებაში წერია)
    m = re.search(r"ასევე,\s*(.{3,300}?)\s*(?:\d{4}\s*წლის\s*\d{1,2}\s*[ა-ჰ]+\s*)?№?\s*%s" % APP_NUM, n)
    if m:
        r["applicant"] = m.group(1).strip(" ,")
    m = re.search(r"ს\.კ\.\s*:?\s*(%s)" % CAD, n)
    if m:
        r["code"] = m.group(1)
    m = re.search(r"ფორმირებულია\s*№?\s*(%s)" % CAD, n)
    if m:
        r["new_code"] = m.group(1)
    return r


def process_send(paths, kinds=None, log=print):
    """მესამე ეტაპი — წერილი განმცხადებელს ბრძანების გაგზავნაზე.
    წყაროები: ხელმოწერილი ბრძანება (ძირითადი) და, თუ ჩააგდეს, განცხადების თავფურცელი (დამადასტურებელი)."""
    docs = []
    for p in paths:
        try:
            d = get_doc(p)
        except Exception as e:
            log(f"ვერ გაიხსნა: {os.path.basename(p)} ({e})")
            continue
        d.kind = (kinds or {}).get(p) or classify_path(p)
        docs.append(d)
    fld = {k: F() for k in ("order_num", "order_date", "cover_date", "qn")}
    extra = {"apps": [], "applicant": None, "code": None, "new_code": None, "warnings": [], "order_path": None}
    orders = [d for d in docs if d.kind == "order"]
    for d in orders:
        o = parse_order(d)
        extra["order_path"] = extra["order_path"] or d.path
        fld["order_num"].add(o["num"], "ბრძანება")
        fld["order_date"].add(o["date"], "ბრძანება")
        if o["apps"]:
            fld["cover_date"].add(o["apps"][0][0], "განცხადების ნომრიდან გამოთვლილი (ბრძანებაში თარიღი არ წერია)"
                                  if o["apps"][0][1] in o["calc"] else "ბრძანება")
            fld["qn"].add(o["apps"][0][1], "ბრძანება")
        for a in o["apps"]:
            if a[1] not in {x[1] for x in extra["apps"]}:
                extra["apps"].append(a)
        for k in ("applicant", "code", "new_code"):
            extra[k] = extra[k] or o[k]
    for d in docs:
        if d.kind == "cover":
            c = parse_cover(d)
            if c.get("qn"):
                # თავფურცელი ადასტურებს იმ განცხადებას, რომლის ნომერიც მასზეა
                known = {q: dd for dd, q in extra["apps"]}
                if not extra["apps"]:
                    fld["qn"].add(c["qn"], "თავფურცელი")
                    fld["cover_date"].add(dkey(c.get("date")), "თავფურცელი")
                    extra["apps"].append((dkey(c.get("date")), c["qn"]))
                elif c["qn"] == extra["apps"][0][1]:
                    fld["qn"].add(c["qn"], "თავფურცელი")
                    if any("გამოთვლილი" in s for _, s in fld["cover_date"].cands):
                        fld["cover_date"].forced = dkey(c.get("date"))      # თავფურცელი გამოთვლილ თარიღზე სანდოა
                    fld["cover_date"].add(dkey(c.get("date")), "თავფურცელი")
                elif c["qn"] not in known:
                    extra["warnings"].append(f"თავფურცელზე მითითებული განცხადება №{c['qn']} ბრძანებაში არ მოიხსენიება — "
                                             "გადაამოწმეთ, ამავე ქეისის თავფურცელია თუ არა.")
    if len(orders) > 1:
        nums = {parse_order(d)["num"] for d in orders if parse_order(d)["num"]}
        if len(nums) > 1:
            extra["warnings"].append("ჩაგდებულია რამდენიმე სხვადასხვა ბრძანება (" + ", ".join(sorted(nums))
                                     + ") — წერილი ერთ ბრძანებაზე იწერება; დატოვეთ მხოლოდ საჭირო.")
    if not orders:
        extra["warnings"].append("ხელმოწერილი ბრძანება ვერ მოიძებნა — ჩააგდეთ ბრძანების PDF "
                                 "(ან ფაილის ტიპის ნიშანზე დაწკაპუნებით აირჩიეთ „ბრძანება“).")
    # „ბრძანება N განცხადებაზეა“ აღარ იწერება: ეს ინფორმაციაა და არა გაფრთხილება — „სხვა განცხადებების“ ველში ისედაც ჩანს
    for d in docs:
        if d.kind == "other":
            extra["warnings"].append(f"დოკუმენტის ტიპი ვერ განისაზღვრა: {d.name}. ფაილის ტიპის ნიშანზე დაწკაპუნებით აირჩიეთ სწორი ტიპი.")
    return fld, extra


# ---------------------------------------------------------------- მხარის ჩანაცვლება (სარგებლობა)
# სარგებლობის მხარე (ამონაწერის „სარგებლობის“ განყოფილება) → ბრძანებაში ჩასაწერი ფორმა („… მოიჯარედ … ნაცვლად“)
USE_ROLES = {"მოიჯარე": "მოიჯარედ", "უზუფრუქტუარი": "უზუფრუქტუარად", "მოსარგებლე": "მოსარგებლედ",
             "მონათხოვრე": "მონათხოვრედ", "აღნაგობის უფლების მქონე": "აღნაგობის უფლების მქონედ",
             "აღნაგობის მქონე": "აღნაგობის უფლების მქონედ"}
_ROLE_RE = re.compile(r"(%s|მეიჯარე|მესაკუთრე|მეუზუფრუქტე|გამქირავებელი|გამნათხოვრებელი)\s*:\s*([^;\n]{2,160}?)\s*;"
                      % "|".join(USE_ROLES))
_ID_TAIL = re.compile(r"[,\s]*(?:P/N|პ/ნ|ს/ნ|S/N|ID(?:\s*ნომერი)?|საიდ\S*\s*(?:ნომერი|კოდი)|პირადი\s*ნომერი)?\s*:?\s*(\d{9}|\d{11})\s*$")


def parse_usage(text):
    """ამონაწერის „სარგებლობის“ განყოფილება → [{"reg", "role", "holders": [(სახელი, ნომერი)], "doc_num", "doc_date"}].
    ამონაწერში სვეტები ერთმანეთშია არეული (განცხადების ნომერი მარცხნივ, მხარეები მარჯვნივ), ამიტომ ჩანაწერებს
    ვყოფთ „განცხადების“ სიტყვით — ყოველი ჩანაწერი მისით იწყება. ერთ ნაკვეთზე რამდენიმე მოსარგებლე შეიძლება იყოს
    (მაგ. ბანკი და ფიზიკური პირი) — სწორს მერე ვარჩევთ თავფურცლის პირების მიხედვით."""
    m = re.search(r"\n\s*სარგებლობა\s*\n", text or "")
    if not m:
        return []
    sec = text[m.end():]
    end = re.search(r"\n\s*(?:ვალდებულება|შეზღუდული\s*სარგებლობა|ყადაღა)\s*[\n/]", sec)
    sec = sec[:end.start()] if end else sec
    starts = [x.start() for x in re.finditer(r"განცხადების", sec)] or [0]
    out = []
    for a, b in zip(starts, starts[1:] + [len(sec)]):
        chunk = sec[a:b]
        e = {"reg": None, "role": None, "holders": [], "doc_num": None, "doc_date": None, "doc_kind": None}
        r = re.search(r"\b8[89]\d{10}\b", chunk)
        e["reg"] = r.group(0) if r else None
        for rm in _ROLE_RE.finditer(chunk):
            if rm.group(1) not in USE_ROLES:
                continue
            raw = norm(rm.group(2))
            im = _ID_TAIL.search(raw)
            name, pid = (norm(raw[:im.start()]).strip(" ,"), im.group(1)) if im else (raw.strip(" ,"), None)
            e["role"] = e["role"] or rm.group(1)
            if name:
                e["holders"].append((name, pid))
        n = norm(chunk)
        dm = re.search(r"(ბრძანება|ხელშეკრულება|განკარგულება|გადაწყვეტილება|ოქმი)[^№N]{0,40}?[N№]\s*([^,]{1,40}?)\s*,\s*"
                       r"დამოწმების\s*თარიღი\s*:?\s*(\d{2}/\d{2}/\d{4})", n)
        if dm:
            e["doc_kind"] = dm.group(1)
            e["doc_num"] = re.sub(r"\s+", "", dm.group(2)).strip(".")
            e["doc_date"] = dkey(dm.group(3))
        if e["holders"]:
            out.append(e)
    return out


def _digits(t):
    return re.sub(r"\D", "", t or "")


def process_swap(paths, kinds=None, log=print):
    """„მხარის ჩანაცვლება (სარგებლობა)“ — ბრძანება მოსარგებლის (მოიჯარის…) შეცვლაზე.
    წყაროები: ამონაწერი (ხელშეკრულება, მისამართი, ს.კ., ამჟამინდელი მოსარგებლე), განცხადების თავფურცელი
    (ორივე მხარე, განცხადების ნომერი/თარიღი), სკანირებული ხელშეკრულება/ბრძანება (მხოლოდ ადასტურებს).
    ვინ ვინაა: თავფურცლის ორი პირიდან ის, ვინც ამონაწერის „სარგებლობაშია“ — ამჟამინდელი, მეორე — მომავალი;
    ამონაწერის გარეშე — ის, ვინც ხელშეკრულებაში წერია."""
    docs = []
    for p in paths:
        try:
            d = get_doc(p)
        except Exception as e:
            log(f"ვერ გაიხსნა: {os.path.basename(p)} ({e})")
            continue
        d.kind = (kinds or {}).get(p) or classify_path(p)
        docs.append(d)
    keys = ("contract_date", "contract_num", "address", "code", "role", "cur_name", "cur_id", "new_name", "new_id",
            "cover_date", "qn")
    fld = {k: F() for k in keys}
    extra = {"apps": [], "skipped": [], "warnings": [], "notes": [], "cover_path": None, "contract_path": None,
             "holders": []}
    warn = extra["warnings"].append

    # --- ამონაწერ(ებ)ი: უახლესი — პირველი
    exs = []
    for d in docs:
        if d.kind == "extract":
            r = parse_extract(d)
            r["usage"] = parse_usage(d.text)
            exs.append(r)
    exs.sort(key=lambda r: _dt(r.get("prep")) or 0, reverse=True)

    # --- თავფურცლები
    covers = []
    for d in docs:
        if d.kind == "cover":
            c = parse_cover(d)
            c["path"] = d.path
            c["ids"] = {_digits(p) for _, p in c.get("applicants", []) if p}
            covers.append(c)
    covers.sort(key=lambda c: parse_date(c.get("date") or "") or (0,))

    # --- ვინ არის ამჟამინდელი მოსარგებლე: თავფურცლის პირი, რომელიც ამონაწერის „სარგებლობაშია“
    use_ids = {}
    for r in exs:
        for e in r["usage"]:
            for nm, pid in e["holders"]:
                if pid:
                    use_ids.setdefault(pid, (nm, e, r))
    people = {}                                   # ნომერი → სახელი (თავფურცლიდან)
    for c in covers:
        for nm, pid in c.get("applicants", []):
            people.setdefault(_digits(pid), nm)
    cur = [pid for pid in people if pid in use_ids]
    contract_docs = [d for d in docs if d.kind in ("contract", "order")]
    ctexts = {}
    for d in contract_docs:
        t = d.text if len(squash(d.text)) >= 100 else d.all_text(ocr_limit=3)
        ctexts[d.path] = t
    if not cur and contract_docs:                 # ამონაწერი არ არის / ვერ ემთხვევა — ხელშეკრულებით
        for pid in people:
            if any(pid in _digits(t) for t in ctexts.values()):
                cur.append(pid)
    cur_id = cur[0] if cur else None
    if len(cur) > 1:
        warn("თავფურცლის ორივე პირი ამონაწერის სარგებლობის ჩანაწერშია — გადაამოწმეთ, ვინ ჩანაცვლდება.")
    new_ids = [pid for pid in people if pid != cur_id]

    # ამჟამინდელი მოსარგებლე
    if cur_id:
        nm, e, r = use_ids.get(cur_id, (None, None, None))
        if nm:
            fld["cur_name"].add(nm, "ამონაწერი")
            fld["cur_id"].add(cur_id, "ამონაწერი")
        fld["cur_name"].add(people.get(cur_id), "თავფურცელი")
        fld["cur_id"].add(cur_id, "თავფურცელი")
    elif exs and not any(r["usage"] for r in exs) and covers:
        # ამონაწერს „სარგებლობის“ განყოფილება არ აქვს (ან ვერ ამოიკითხა) — ადრე ამაზე გაფრთხილება არ იყო და
        # ორივე პირი უჩუმრად „მომავლად“ ითვლებოდა
        warn("ამონაწერში „სარგებლობის“ ჩანაწერი ვერ მოიძებნა — ამჟამინდელი მოსარგებლე ვერ დადგინდა; "
             "მხარეები ხელით მიუთითეთ.")
    elif exs and any(r["usage"] for r in exs):
        holders = [h for r in exs for e in r["usage"] for h in e["holders"]]
        extra["holders"] = holders
        if len(holders) == 1:                      # თავფურცელი არ არის — ერთადერთი მოსარგებლე ამონაწერიდან
            fld["cur_name"].add(holders[0][0], "ამონაწერი")
            fld["cur_id"].add(holders[0][1], "ამონაწერი")
            cur_id = holders[0][1]
        elif covers:
            warn("თავფურცლის პირებიდან არც ერთი არ ჩანს ამონაწერის სარგებლობის ჩანაწერში — მხარეები ხელით მიუთითეთ.")
    # მომავალი მოსარგებლე
    if new_ids:
        pid = new_ids[0]
        n_cov = sum(1 for c in covers if pid in c["ids"])
        for c in covers:
            if pid in c["ids"]:
                fld["new_name"].add(people[pid], "თავფურცელი" + (f" ({c.get('date')})" if n_cov > 1 else ""))
                fld["new_id"].add(pid, "თავფურცელი" + (f" ({c.get('date')})" if n_cov > 1 else ""))
        # „ორზე მეტი პირი“ მხოლოდ მაშინ, როცა ამჟამინდელი ცნობილია: ის გამოკლებულია და დარჩენილი მაინც რამდენიმეა.
        # ადრე ამჟამინდელის გარეშე (ორი პირი, ამონაწერი არ არის) ეს გაფრთხილება ტყუილად ამბობდა „ორზე მეტი“.
        if cur_id and len(new_ids) > 1:
            warn("თავფურცლებზე ორზე მეტი პირია — მომავალ მოსარგებლედ აღებულია "
                 f"{people[pid]}; საჭიროებისას შეცვალეთ.")

    # --- ხელშეკრულება, მისამართი, ს.კ. — ამონაწერის იმ ჩანაწერიდან, სადაც ამჟამინდელი მოსარგებლეა
    entry, ex = None, None
    for r in exs:
        for e in r["usage"]:
            if cur_id and any(p == cur_id for _, p in e["holders"]):
                entry, ex = entry or e, ex or r
    if entry is None and exs:
        ex = exs[0]
        if len(ex["usage"]) == 1:
            entry = ex["usage"][0]
    if entry:
        fld["contract_num"].add(entry["doc_num"], "ამონაწერი")
        fld["contract_date"].add(entry["doc_date"], "ამონაწერი")
        if entry["role"] in USE_ROLES:
            fld["role"].add(USE_ROLES[entry["role"]], "ამონაწერი")
        if len(ex["usage"]) > 1:
            extra["notes"].append("ამონაწერში რამდენიმე მოსარგებლეა — აღებულია ჩანაწერი, სადაც ამჟამინდელი მოსარგებლეა.")
    if ex:
        fld["code"].add(ex.get("code"), "ამონაწერი")
        if ex.get("address"):
            fld["address"].add(address_to_locative(ex["address"]), "ამონაწერი — გადაამოწმეთ ბრუნვა")
            extra["addr_raw"] = ex["address"]

    # --- სკანირებული ხელშეკრულება/ბრძანება — ადასტურებს (OCR-ის ნომრებს მხოლოდ თანხვედრისას ვიყენებთ)
    for d in contract_docs:
        t = ctexts.get(d.path) or ""
        sq, dg = squash(t), _digits(t)
        extra["contract_path"] = extra["contract_path"] or d.path
        src = "ხელშეკრულება" + (" (სკანი)" if len(squash(d.text)) < 100 else "")
        if cur_id and cur_id in dg:
            fld["cur_id"].add(cur_id, src)
            if fld["cur_name"].best() and fld["cur_name"].best().split()[-1][:-1] in sq:
                fld["cur_name"].add(fld["cur_name"].best(), src)
        code = fld["code"].best()
        codes = CAD_RE.findall(t)
        if code and code in codes:
            fld["code"].add(code, src)
        elif not code and codes:
            fld["code"].add(codes[0], src)
        cn = fld["contract_num"].best()
        if cn and squash(cn) in sq.replace("№", "").replace("N", ""):
            fld["contract_num"].add(cn, src)
        cd = fld["contract_date"].best()
        if cd:
            y, mo, dd = parse_date(cd)
            if re.search(r"(?<!\d)0?%d[./]0?%d[./]%d(?!\d)" % (dd, mo, y), t):
                fld["contract_date"].add(cd, src)
        if fld["role"].best() == "მოიჯარედ" and "იჯარ" in sq:
            fld["role"].add("მოიჯარედ", src)
        if not fld["role"].cands:
            for w, r_ in (("უზუფრუქტ", "უზუფრუქტუარად"), ("იჯარ", "მოიჯარედ"), ("აღნაგობ", "აღნაგობის უფლების მქონედ"),
                          ("თხოვებ", "მონათხოვრედ")):
                if w in sq:
                    fld["role"].add(r_, src)
                    break

    # --- განცხადებები: ძირითადი — უადრესი, სადაც ორივე მხარეა; მის შემდეგ შემოსული ამავე პირების განცხადებებიც
    # (მაგ. „წარმოადგინა იჯარის ხელშეკრულება“) ემატება. უფრო ადრინდელი (წინა, დასრულებული მოთხოვნა) — არა.
    pair = {x for x in (cur_id, new_ids[0] if new_ids else None) if x}
    joint = [c for c in covers if pair and pair <= c["ids"]]
    base = joint[0] if joint else None
    chosen = []
    for c in covers:
        if not c.get("qn"):
            continue
        mine = bool(c["ids"] & pair) or not pair
        if base is None:
            ok = mine
        else:
            ok = mine and (parse_date(c.get("date") or "") or (0,)) >= (parse_date(base.get("date") or "") or (0,))
        (chosen if ok else extra["skipped"]).append((c.get("date"), c["qn"]))
    if base:
        chosen.sort(key=lambda a: (a[1] != base["qn"], parse_date(a[0] or "") or (0,)))
    extra["apps"] = chosen
    if chosen:
        n_src = "თავფურცელი"
        fld["cover_date"].add(chosen[0][0], n_src)
        fld["qn"].add(chosen[0][1], n_src)
        extra["cover_path"] = next((c["path"] for c in covers if c["qn"] == chosen[0][1]), None)
    for d, q in extra["skipped"]:
        warn(f"განცხადება №{q}" + (f" ({d})" if d else "") + " უფრო ადრინდელია და ბრძანებაში არ ჩაიწერა — "
             "საჭიროების შემთხვევაში დაამატეთ „სხვა განცხადებების“ ველში.")
    if len(chosen) > 1:
        extra["notes"].append(f"ბრძანებაში {len(chosen)} განცხადება ჩაიწერა.")
    if not exs:
        warn("ამონაწერი ვერ მოიძებნა — ჩააგდეთ ამონაწერი; მის გარეშე ამჟამინდელი მოსარგებლე, ხელშეკრულება, მისამართი "
             "და საკადასტრო კოდი ვერ დგინდება ან დაუდასტურებელია.")
    if not covers:
        warn("განცხადების თავფურცელი ვერ მოიძებნა — მომავალი მოსარგებლე და განცხადება ხელით მიუთითეთ.")
    elif not new_ids:
        warn("თავფურცელზე მომავალი მოსარგებლე ვერ მოიძებნა — მიუთითეთ ხელით.")
    if cur_id and new_ids and not joint:
        warn("არც ერთ თავფურცელზე ორივე მხარე ერთად არ წერია — გადაამოწმეთ განცხადებები.")
    for d in docs:
        if d.kind == "other":
            warn(f"დოკუმენტის ტიპი ვერ განისაზღვრა: {d.name}. ფაილის ტიპის ნიშანზე დაწკაპუნებით აირჩიეთ სწორი ტიპი.")
    return fld, extra


def parse_letter(doc: Doc):
    """ურბანული სააგენტოს წერილი. ერთ წერილში შეიძლება რამდენიმე საკითხი იყოს —
    ამიტომ ვაგროვებთ ყველა ხელშეკრულებას / მისამართს / კოდს, ხოლო შესაბამისს მერე ვარჩევთ."""
    t = doc.text
    n = norm(t)
    r = {"file": doc.name}
    m = re.search(r"წერილის\s*ნომერი\s*:\s*([\d\-]+)", n)
    r["num"] = m.group(1) if m else None
    m = re.search(r"თარიღი\s*:\s*(\d{2}/\d{2}/\d{4})", n)
    r["date"] = m.group(1) if m else None
    r["contracts"] = [(m.group(1), re.sub(r"^[ეE]-?", "", m.group(2)).strip("-"))
                      for m in re.finditer(r"(\d{4}\s*წლის\s*\d{1,2}\s*[ა-ჰ]+)\s*გაფორმებული\s*№?\s*([ეE]-?[\d\-]+)", n)]
    r["places"] = []
    for m in re.finditer(r"(ქ\.\s*თბილისში\s*,.*?)\s+არსებული\s+([\d.,]+)\s*კვ", n):
        tail = n[m.end():m.end() + 250]
        r["places"].append({"address": norm(m.group(1)), "area": m.group(2).rstrip(".").replace(",", "."),
                            "codes": CAD_RE.findall(tail)})
    # ფართო ფორმა (მხოლოდ შესადარებლად): „… არსებულ 34.00 კვ.მ.“, „… მდებარე 66.00 კვ.მ.“ (ჩაწერის ფორმა სხვადასხვაა)
    r["places_all"] = []
    for m in re.finditer(r"(ქ\.\s*თბილისში\s*,.*?)\s+(?:არსებულ\w*|მდებარე)\s+([\d.,]+)\s*კვ", n):
        tail = n[m.end():m.end() + 250]
        r["places_all"].append({"address": norm(m.group(1)), "area": m.group(2).rstrip(".").replace(",", "."),
                                "codes": CAD_RE.findall(tail)})
    r["codes"] = CAD_RE.findall(n)
    r["text"] = squash(n)
    return r


def _cond(text_squashed):
    """მისასვლელის პირობა: (არის?, საკადასტრო კოდი)"""
    m = re.search(r"მოთხოვნისშემთხვევაში[№N]?(%s)საკადასტროკოდით" % CAD, text_squashed)
    if m:
        return True, m.group(1)
    i = text_squashed.find("მისასვლელ")
    if i >= 0:
        codes = CAD_RE.findall(text_squashed[max(0, i - 200):i])
        return True, codes[-1] if codes else None
    return False, None


def parse_contract(doc: Doc, log=print):
    r = {"file": doc.name}
    txt = doc.text
    s = squash(txt)
    # ოქმი (ტექსტური ფენა, სადაც ჰარები დაკარგულია)
    m = re.search(r"(\d{2}\.\d{2}\.\d{4})№?([EЕე])-?(\d+-\d+-\d+)", s)
    if m:
        r["protocol_date"] = m.group(1)
        r["protocol_num"] = m.group(3)
    m = re.search(r"ფართიკვმ(\d+(?:\.\d+)?)", s)
    r["protocol_area"] = m.group(1) if m else None
    r["protocol_address"] = None
    r["protocol_address_ocr"] = None
    for pi, pg in enumerate(doc.pages[:2]):
        i = pg.find("აუქციონის №")
        if i < 0:
            i = pg.find("ქონების მონაცემები")
        if i >= 0:
            m = re.search(r"მისამართი[ \t:]+([^\n]+)", pg[i:])
            if m:
                r["protocol_address"] = norm(m.group(1))
                # ზოგ ოქმში ტექსტურ ფენას ნომერი („46-“) საერთოდ არ აქვს (ეკრანზე ჩანს, ტექსტად — არა): ვკითხულობთ OCR-ით
                if _addr_incomplete(r["protocol_address"]) and not doc.page_is_scan(pi):
                    try:
                        raw = doc.ocr_page(pi)
                        ms = re.findall(r"მისამართ\w*\s*[:：]?\s*([^\n]+)", raw)
                        for cand in reversed(ms):          # პირველი „მისამართი“ განმცხადებლისაა, ქონების — ბოლო
                            if re.search(r"\d", cand) and re.search(r"[ა-ჰ]{4,}", cand):
                                r["protocol_address_ocr"] = norm(cand).strip(" ,.")
                                break
                    except Exception:
                        pass
                break
    m = re.search(r"საკადასტროკოდი(%s)" % CAD, s)
    r["protocol_code"] = m.group(1) if m else None
    # საკუთრების მოწმობა (ოქმისა და ხელშეკრულების ნომერი/თარიღები)
    idx = s.find("საფუძველიოქმი")
    if idx < 0:
        idx = s.find("შედგენისთარიღი")
    if idx >= 0:
        seg = s[max(0, idx - 150): idx + 250]
        m = re.search(r"[ეE]-(\d+-\d+-\d+)", seg)
        if m:
            r["cert_num"] = m.group(1)
        ds = sorted({x for x in re.findall(r"\d{2}/\d{2}/\d{4}", seg)},
                    key=lambda x: _dt(x))
        if len(ds) >= 2:
            r["cert_protocol_date"], r["cert_contract_date"] = ds[0], ds[-1]
    # საკუთრების მოწმობის ნომერი (მარცხენა ზედა კუთხე) და ქონების მონაცემები
    m = re.search(r"მოწმობა.{0,60}?ნომერი:?(\d{4,9})", s)
    r["cert_no"] = m.group(1) if m else None
    if not r["cert_no"]:            # მოწმობა სკანირებულია — ვკითხულობთ პირველ და ბოლო გვერდებს
        sc = [i for i in range(len(doc.pages)) if doc.page_is_scan(i)]
        for i in list(dict.fromkeys(sc[:1] + sc[-2:])):
            log(f"OCR: {doc.name}, გვ. {i + 1} (საკუთრების მოწმობა)…")
            raw = squash(doc.ocr_page(i))
            so = _kw(raw)
            m = re.search(r"მონმობა.{0,60}?ნომერი:?(\d{2,9})", so)
            if m:
                r["cert_no"] = m.group(1)
                seg = raw[m.start():m.start() + 900]
                m2 = re.search(r"([\d.]+)კვ", seg)
                r["scan_cert_area"] = m2.group(1) if m2 else None
                m2 = CAD_RE.search(seg)
                r["scan_cert_code"] = m2.group(0) if m2 else None
                # „16/07/2019; 25/07/2019 — ოქმის და ხელშეკრულების შედგენის თარიღი“: პირველი — ოქმის,
                # მეორე — ხელშეკრულების (ადრე მეორე თარიღი შეცდომით ოქმის თარიღად იწერებოდა)
                m2 = re.search(r"(\d{2}/\d{2}/\d{4})(?:\W{0,3}(\d{2}/\d{2}/\d{4}))?\W{0,3}ოქმის", seg)
                r["scan_protocol_date"] = m2.group(1) if m2 else None
                r["scan_contract_date"] = m2.group(2) if m2 else None
                break
    i = s.find("საკუთრებისდამადასტურებელიმოწმობა")
    if i >= 0:
        seg = s[i:i + 900]
        m = re.search(r"([\d.]+)კვ/მ", seg)
        r["cert_area"] = m.group(1) if m else None
        m = re.search(r"(%s)" % CAD, re.sub(r"N%s" % CAD, "", seg))
        r["cert_code"] = m.group(1) if m else None
    # მისამართი საკუთრების მოწმობიდან: „(მესაკუთრე და მისი მისამრთი)“-ის შემდეგ, „(შეზღუდვა…“-მდე.
    # ეძებს მთელ ტექსტში (მოწმობა ყოველთვის ბოლო გვერდზე არ არის), ამიტომ გვერდის ადგილზე არ არის დამოკიდებული.
    r["cert_address"] = None
    m = re.search(r"მესაკუთრე\s*და\s*მისი\s*მისამ\S*\)\s*(.+?)\s*\(\s*შეზღუდვა", norm(txt), re.S)
    if m:
        ca = re.sub(r"\s+", " ", m.group(1)).strip(" ,.")
        if ca:
            r["cert_address"] = ca
    r["contract_text"] = s
    # --- სკანირებული გვერდები: რომელია ოქმი, რომელი მოწმობა, რომელი ხელშეკრულების პირველი გვერდი
    r["page_types"] = {}
    scans_all = [i for i in range(len(doc.pages)) if doc.page_is_scan(i)][:12]
    for i in scans_all:
        log(f"OCR: {doc.name}, გვ. {i + 1}…")
        raw = doc.ocr_page(i)
        top = _kw(squash(raw[:700]))
        if "საკუთრებისდამადასტურებელიმონმობა" in top or "დამადასტურებელიმონმობა" in top:
            typ = "cert"
        elif "ადმინისტრაციულიდაპირება" in top or "გამარჯვებისდამადასტურებელი" in top:
            typ = "protocol"
        elif "ხელშეკრულება" in top and ("რიცხვ" in raw or "აუქციონ" in raw):
            typ = "contract"
        else:
            continue
        r["page_types"].setdefault(typ, i)
    if "protocol" in r["page_types"] and not r.get("protocol_num"):
        raw = doc.ocr_page(r["page_types"]["protocol"])
        head = raw[:900]
        m = re.search(r"(?<![\d.])(\d{1,4})\s*-\s*(\d{1,3})\s*-\s*(\d{3,6})(?![\d.])", head)
        r["scan_protocol_num"] = "-".join(m.groups()) if m else None
        # წელში ბოლო „1“-ს დახრილ შრიფტში OCR „!“-ად, „l“-ად ან „|“-ად კითხულობს („“28” ივნისი 201! წელი“) —
        # ადრე ასეთი თარიღი საერთოდ არ იკითხებოდა და ოქმის თარიღი ცარიელი რჩებოდა
        m = re.search(r"(\d{1,2})\W{0,4}([ა-ჰ]{4,})\W{0,3}([12]\d[\d!lI|]{2})", head)
        if m and month_from_word(m.group(2)):
            year = re.sub(r"[!lI|]", "1", m.group(3))
            r["scan_protocol_date2"] = f"{int(m.group(1)):02d}.{month_from_word(m.group(2)):02d}.{year}"
        elif DATE_RE.search(head[:200]):                  # ახალი ფორმა: თარიღი ციფრებით ზედა კუთხეში
            r["scan_protocol_date2"] = DATE_RE.search(head[:200]).group(0)
        m = CAD_RE.search(squash(raw))
        r["scan_protocol_code"] = m.group(0) if m else None
        m = re.search(r"ფართობით\s*([\d.,]+)\s*კვ", raw)
        r["scan_protocol_area"] = m.group(1).replace(",", ".") if m else None
        # „მდებარე: ქ. თბილისი, ხეხილსანერგე მეურნეობა“ — ადრე სკანირებული ოქმის მისამართი საერთოდ არ იკითხებოდა
        m = re.search(r"მდებარე\s*[:;]\s*(?:[^\sა-ჰ]{1,3}\s+)?((?:ქალაქი|ქ\.?)?\s*თბილისი\s*[,.]?\s*[ა-ჰ][^\n(]{3,120})", raw)
        if m:
            r["scan_address"] = re.sub(r"(?<=თბილისი)\s*[.]", ",", norm(m.group(1))).strip(" ,.")
    r["cond"], r["cond_code"] = _cond(s)
    r["old_form"] = _is_old_form(doc, r, s, scans_all)
    r["protocol_crop"] = None
    if r["old_form"]:                       # თარიღის სურათი ოქმიდან — ხელშეკრულების გვერდი არ არსებობს
        _, words, img = doc.ocr_page(r["page_types"]["protocol"], boxes=True)
        if any("რიცხვ" in w for w, _ in words):
            r["protocol_crop"] = crop_date(img, words, up=2.6)
    # სკანირებული ხელშეკრულება: OCR პირველ სკანირებულ გვერდზე
    r["ocr_num"] = None
    r["date_crop"] = None
    scans = [i for i in range(len(doc.pages)) if doc.page_is_scan(i)]
    if "contract" in r.get("page_types", {}):
        ci = r["page_types"]["contract"]
        scans = [ci] + [i for i in scans if i != ci]
    else:
        scans = [i for i in scans if i not in r.get("page_types", {}).values()]
    for i in scans[:3]:
        log(f"OCR: {doc.name}, გვ. {i + 1}…")
        text, words, img = doc.ocr_page(i, boxes=True)
        st = squash(text)
        if "ხელშეკრულება" not in st and "აუქციონ" not in st:
            continue
        m = re.search(r"(?<![\d.])(\d{2,4})-(\d{1,3})-(\d{3,6})(?![\d.])", text)
        if m and not r["ocr_num"]:
            r["ocr_num"] = m.group(0)
        if r["date_crop"] is None and any("რიცხვ" in w for w, _ in words):
            r["date_crop"] = crop_date(img, words)
        if r["ocr_num"] and r["date_crop"] is not None:
            break
    # მისასვლელის პირობა სკანშიც (თუ ტექსტურ ფენაში ვერ ვიპოვეთ)
    if not r["cond"]:
        for i in scans[:6]:
            log(f"OCR: {doc.name}, გვ. {i + 1}…")
            c, code = _cond(squash(doc.ocr_page(i)))
            if c:
                r["cond"], r["cond_code"] = c, code
                break
    return r


def _is_old_form(doc, r, text, scans):
    """ძველი ფორმის ქეისი (მაგ. 2011 წ.): აუქციონის პირობები თავად ოქმშია („ოქმი (ადმინისტრაციული დაპირება)“) და
    ცალკე ხელშეკრულება არ არსებობს. ფრთხილად: ყველა გვერდი სკანია და წაკითხულია, ოქმი ნაპოვნია, ხელშეკრულების
    კვალი (გვერდი, სათაური, მოწმობაში მეორე თარიღი) კი — არსად. ეჭვის შემთხვევაში — False (ახალი ფორმა)."""
    pt = r["page_types"]
    if "protocol" not in pt or "contract" in pt or len(text) >= 100 or len(scans) < len(doc.pages):
        return False
    if r.get("scan_contract_date") or r.get("cert_contract_date"):
        return False
    for i in scans:
        raw = doc.ocr_page(i)
        if _geo(raw) < 300:                                # ცუდად წაკითხული გვერდი შეიძლება სწორედ ხელშეკრულება იყოს
            return False
        lines = [x for x in raw.splitlines() if x.strip()][:10]
        if any("ხელშეკრულება" in squash(x) and len(x) < 60 for x in lines):       # სათაური „… ხელშეკრულება“
            return False
    return True


def crop_date(img, words, up=6):
    """ხელით ჩაწერილი თარიღის არე: სიტყვა „(რიცხვი, თვე, წელი)“-ს ზემოთ. up — რამდენი სტრიქონის სიმაღლე ზემოთ
    (ნაბეჭდ ოქმში ნაკლები: თარიღის ზემოთ ოქმის ნომერია)."""
    W, H = img.size
    anchor = None
    for w, bb in words:
        if "რიცხვ" in w:
            anchor = bb; break
    if anchor:
        x1, y1, x2, y2 = anchor
        h = y2 - y1
        box = (max(0, x1 - 6 * h), max(0, int(y1 - up * h)), min(W, x2 + 14 * h), min(H, y2 + h))
    else:
        box = (0, int(H * 0.08), int(W * 0.6), int(H * 0.25))
    return img.crop(box)


_VOW = "აეიოუ"


def nominative(word: str) -> str:
    """გვარი ბრუნვიდან სახელობითში: მაჭკალიშვილს→მაჭკალიშვილი, წვერავამ→წვერავა, მათიკაშვილმა→მათიკაშვილი."""
    w = word
    if w.endswith("სთან"):
        w = w[:-3]
    for suf, rep in (("შვილმა", "შვილი"), ("შვილის", "შვილი"), ("შვილს", "შვილი"),
                     ("ძემ", "ძე"), ("ძის", "ძე"), ("ძეს", "ძე")):
        if w.endswith(suf):
            return w[:-len(suf)] + rep
    if w.endswith("მა") and len(w) > 4 and w[-3] not in _VOW:
        return w[:-2] + "ი"
    if w.endswith("მ") and len(w) > 3 and w[-2] in _VOW:
        return w[:-1]
    if w.endswith("ის") and len(w) > 4 and w[-3] not in _VOW:
        return w[:-2] + "ი"
    if w.endswith("ს") and len(w) > 3:
        stem = w[:-1]
        return stem if stem[-1] in _VOW else stem + "ი"
    return w


def _kw(t):
    """OCR-ის ტიპური აღრევების (წ↔ნ, ზ↔ბ) გასწორება მხოლოდ საკვანძო სიტყვების საძიებლად."""
    return t.replace("წ", "ნ").replace("ზ", "ბ")


_REP_HEAD = re.compile(r"(მინდობილი|მინდობილ)\s*(პირ|მესაკუთრ)\S*\W{0,4}$|რნმუნებულ\S*\W{0,4}$|ნარმომადგენ\S*\W{0,4}$")
_PRIN_HEAD = re.compile(r"(მიმნდობ|მარნმუნებ|გამცემ)\S*\W{0,4}$")
_NAME_PN = re.compile(r"((?:[ა-ჰ]{2,}\s+)?[ა-ჰ]{2,})[\s.,:;]*\(([^(]{0,170}?)(?<!\d)(\d{11})(?!\d)")
_GRANT_W = re.compile(r"(ვაძლევ|ვანიჭებ|ანიჭებ|მიანიჭებ|მივანიჭე)\S*$")


def _poa_people(n, exclude, people):
    """ტექსტში „სახელი გვარი (… პ.ნ.)“ ადგილების შეფასება: + მინდობილი, − მიმნდობი/ნოტარიუსი."""
    k = _kw(n)
    for m in _NAME_PN.finditer(n):
        words = m.group(1).split()
        pn = m.group(3)
        if pn in exclude:
            continue
        st, en = m.start(), m.end()
        before, after = k[max(0, st - 90):st], k[en:en + 160]
        grant = re.search(r"(ვაძლევ|ანიჭებ|მიანიჭებ|მივანიჭე|უფლებამოსილებას)\S*\W{0,3}$", before)
        if len(words) == 2 and _GRANT_W.match(_kw(words[0])):
            # „ვაძლევ ალექსანდრე (…“ — გვარი OCR-მა დაკარგა; ზმნა სახელი არ არის
            words = words[1:]
            grant = True
        if len(words) == 1 and not (grant or _REP_HEAD.search(before)):
            continue                      # ერთი სიტყვა „(…პ.ნ.)“-მდე — მხოლოდ „ვაძლევ …“-ის შემდეგ
        last = words[-1]
        name = " ".join(words[:-1] + [nominative(last)])
        sc = 0
        if _REP_HEAD.search(before.rstrip(" :„“\"'«»,")) or _REP_HEAD.search(before):
            sc += 6
        if _PRIN_HEAD.search(before):
            sc -= 5
        if grant:
            sc += 4
        if len(words) > 1:
            if last.endswith("სთან"):
                sc -= 3
            elif last.endswith("ს") and not last.endswith("ის"):
                sc += 3                   # მიცემითი: ვის ენიჭება უფლება
            elif last.endswith("მა") or (last.endswith("მ") and last[-2] in _VOW):
                sc -= 3                   # მოთხრობითი: ვინ მომართა / ვინ გასცა
        # „მე გიორგი ქვაჩაძე (…) … ვაძლევ“, „რომ მე ნამდვილად …“ — პირველ პირში მოლაპარაკე მიმნდობია.
        # ადრე ასეთი პირი, თუ მინდობილი ვერ მოიძებნა, მინდობილად იწერებოდა.
        if re.search(r"(^|\W)(მე|ნამდვილად)\W{0,3}$", before):
            sc -= 6
        if re.search(r"^\W*(ანიჭებ|მივანიჭე|შემდეგ\s*უფლებამოსილ|შემდგომში\W*\W?მინდობილ)", after[:120].split(")", 1)[-1]):
            sc += 3
        if re.search(r"დირექტორ", after[:80]) or re.search(r"დირექტორ\S*\s*$", before[-40:]) \
                or re.search(r"^[^()]{0,120}\)\s*როგორც[^()]{0,60}(\([^()]{0,40}\))?\s*დირექტორ", after):
            sc -= 3
        if re.search(r"მომმართ", after[:200]):
            sc -= 2
        if "ნოტარიუს" in before[-40:]:
            sc -= 5
        p = people.setdefault(pn, {"names": {}, "score": 0})
        p["score"] += sc
        p["names"][name] = p["names"].get(name, 0) + 1
    return people


def parse_poa(doc: Doc, exclude=(), log=print):
    """მინდობილი პირის (წარმომადგენლის) ძებნა სკანირებულ მინდობილობაში.
    აბრუნებს კანდიდატებს ქულის მიხედვით: [(სახელი გვარი, პ.ნ., ქულა)].
    უარყოფითი ქულის პირი (მიმნდობი, ნოტარიუსი) კანდიდატად აღარ ბრუნდება — ადრე, როცა მინდობილი
    ვერ მოიძებნებოდა, ერთადერთ ნაპოვნ პირს, მიმნდობს, წერდა მინდობილად."""
    t = doc.text
    scan = len(squash(t)) < 100
    pages = min(len(doc.pages), 6)
    if scan:
        parts = []
        for i in range(pages):
            log(f"OCR: {doc.name}, გვ. {i + 1}…")
            parts.append(doc.ocr_page(i, boxes=True)[0])
        t = "\n".join(parts)
    people = _poa_people(norm(t), exclude, {})

    def ok(pp):
        good = [(p["score"], max(p["names"], key=lambda x: len(x.split()))) for p in pp.values() if p["score"] > 0]
        return good and max(good)[1].count(" ") >= 1

    if scan and not ok(people):
        # მინდობილი ვერ მოიძებნა ან მხოლოდ სახელია (გვარი დაიკარგა) → მაღალი გარჩევადობით ხელახლა
        hi = {}
        for i in range(pages):
            log(f"OCR (მაღალი გარჩევადობა): {doc.name}, გვ. {i + 1}…")
            try:
                _poa_people(norm(doc.ocr_page_hi(i)), exclude, hi)
            except Exception as e:
                log(f"ვერ წაიკითხა: {e}")
        for pn, p in hi.items():
            q = people.get(pn)
            if q is None:                             # OCR-ის ციფრის შეცდომა → იგივე პირი
                q = next((v for k2, v in people.items() if _similar_num(k2, pn)), None)
            if q is None:
                people[pn] = p
            else:
                q["score"] = max(q["score"], p["score"])
                for nm, c in p["names"].items():
                    q["names"][nm] = q["names"].get(nm, 0) + c + 1   # მაღალი გარჩევადობის ვარიანტს უპირატესობა
    cands = []
    for pn, p in people.items():
        if p["score"] < 0:
            continue
        # სრული სახელი (სახელი + გვარი) ცალკე სახელზე უკეთესია
        name = max(p["names"].items(), key=lambda x: (len(x[0].split()) > 1, x[1], -x[0].count("წ")))[0]
        cands.append((name, pn, p["score"]))
    cands.sort(key=lambda c: -c[2])
    return {"file": doc.name, "cands": cands, "crop": crop_pn(doc, cands[0][1]) if cands else None}


def crop_pn(doc, pn):
    """მინდობილობის ის ადგილი, სადაც მინდობილი პირის პირადი ნომერი წერია — თვალით შესამოწმებლად."""
    for i, (words, img) in sorted(doc.boxes.items()):
        for w, (x1, y1, x2, y2) in words:
            dg = re.sub(r"\D", "", w)
            if len(dg) >= 8 and (dg in pn or pn in dg or dg[-8:] == pn[-8:]):
                h = max(y2 - y1, 20)
                W, H = img.size
                return img.crop((int(W * 0.05), max(0, y1 - 3 * h), int(W * 0.95), min(H, y2 + 2 * h)))
    return None


# ---------------------------------------------------------------- whole case
_CONFLICT_LABELS = {"contract_date": "ხელშეკრულების თარიღი", "contract_num": "ხელშეკრულების ნომერი",
                    "protocol_date": "ოქმის თარიღი", "protocol_num": "ოქმის ნომერი", "area": "ფართობი",
                    "old_code": "თავდაპირველი საკადასტრო კოდი", "new_code": "ამჟამინდელი საკადასტრო კოდი"}


def process(paths, kinds=None, log=print, purpose="order"):
    """paths: ფაილები; kinds: {path: kind} (ხელით შესწორებული). აბრუნებს (fields, extra).
    purpose — რომელი ეკრანისთვის ვამუშავებთ: "order" (ბრძანება) ან "letter" (წერილი ურბანულს). ორივე ეკრანი ერთსა და იმავე
    დოკუმენტებს კითხულობს, მაგრამ წერილს არ სჭირდება მესაკუთრე, მინდობილობა, ოქმი და სარეგისტრაციო ნომერი — ამიტომ
    გაფრთხილება წყაროშივე მიება ეკრანს (warn(..., only=...)) და წერილზე ბრძანების გაფრთხილებები აღარ ჩნდება.
    (ადრე წერილის ეკრანი ტექსტს ორი სიტყვით ფილტრავდა და ბევრი უადგილო გაფრთხილება გადიოდა.)"""
    docs = []
    for p in paths:
        try:
            d = get_doc(p)
        except Exception as e:
            log(f"ვერ გაიხსნა: {os.path.basename(p)} ({e})")
            continue
        d.kind = (kinds or {}).get(p) or classify_path(p)
        docs.append(d)

    by = {}
    for d in docs:
        by.setdefault(d.kind, []).append(d)

    fld = {k: F() for k in ["contract_date", "contract_num", "protocol_date", "protocol_num",
                            "address", "area", "old_code", "new_code", "cover_date", "qn",
                            "letter_num", "letter_date", "oblig_num", "cond_code"]}
    extra = {"owners": [], "applicants": [], "cond": False, "date_crop": None,
             "poa_cands": [], "warnings": [], "docs": [(d.path, d.kind) for d in docs]}

    def warn(msg, only=None):
        """only — ეკრანები, რომლებსაც გაფრთხილება ეხება (None = ყველას)."""
        if only is None or purpose in only:
            extra["warnings"].append(msg)

    # --- ხელშეკრულებები წინასწარ: მათი საკადასტრო კოდით ვარჩევთ სწორ „ძველ“ ამონაწერს
    cparsed = [parse_contract(d, log=log) for d in by.get("contract", [])]
    ccodes = {c.get(k) for c in cparsed for k in ("protocol_code", "cert_code", "scan_cert_code", "scan_protocol_code")}
    ccodes.discard(None)

    # --- ამონაწერები: ძველი/ახალი
    ex = [parse_extract(d) for d in by.get("extract", [])]
    old = new = None
    extra["extract_count"] = len(ex)
    if len(ex) == 1:
        old = new = ex[0]
        if purpose == "letter":
            # წერილის შაბლონში ყოველთვის წერია „გაერთიანების შედეგად მოექცა …“ — ერთი ამონაწერისას ძველი და ახალი კოდი
            # ერთნაირია და ფრაზა აზრს კარგავს
            warn("ჩაგდებულია მხოლოდ ერთი ამონაწერი — ძველი და ახალი საკადასტრო კოდი ერთნაირია, წერილში კი წერია, რომ "
                 "ნაკვეთი გაერთიანების შედეგად მოექცა ახალ საკადასტრო ერთეულში. ჩააგდეთ ორივე ამონაწერი "
                 "(გაერთიანებამდელი და გაერთიანების შემდგომი).")
        else:
            warn("ჩაგდებულია მხოლოდ ერთი ამონაწერი — ძველი და ახალი საკადასტრო კოდი, ფართობი და მესაკუთრეები "
                 "ერთსა და იმავე ამონაწერიდანაა აღებული. თუ ნაკვეთი გაერთიანებულია, ჩააგდეთ მეორე ამონაწერიც.")
    elif len(ex) >= 2:
        pick_warns = []
        old, new = _pick_extracts(ex, ccodes, lambda m, only=None: pick_warns.append((m, only)))
        split = _split_codes(ex, old, ccodes)
        if split:
            # დაყოფა: „რამდენიმე ძველი ამონაწერის“ გაფრთხილება ცრუ იქნებოდა — დანარჩენი ამონაწერები ახალი ერთეულებია
            old = split["old"]
            new = next(e for e in ex if e["code"] == split["codes"][0]["code"])
            extra["split"] = split
        else:
            for m, only in pick_warns:
                warn(m, only)
    if old:
        fld["old_code"].add(old["code"], "ძველი ამონაწერი")
        fld["area"].add(area_key(old["area"]), "ძველი ამონაწერი")
    if new:
        fld["new_code"].add(new["code"], "ახალი ამონაწერი")
        extra["owners"] = new["owners"]
    if old and old.get("address"):
        extra["extract_address"] = old["address"]
    # ოქმის ნომერი/თარიღი ამონაწერის ტექსტიდან (ძველ ქეისებში ოქმი = ხელშეკრულება)
    ext_prot = (old or {}).get("protocols") or []
    extra["ext_protocols"] = ext_prot
    extra["ext_certs"] = ((old or {}).get("certs") or []) + [c for c in ((new or {}).get("certs") or [])
                                                             if c not in ((old or {}).get("certs") or [])]
    if len(ext_prot) == 1:
        pn, pd = ext_prot[0]
        fld["protocol_num"].add(pn, "ამონაწერი (ოქმის ჩანაწერი)")
        fld["contract_num"].add(pn, "ამონაწერი (ოქმის ჩანაწერი)")
        fld["protocol_date"].add(dkey(pd), "ამონაწერი (ოქმის ჩანაწერი)")

    # --- ხელშეკრულება
    c_ocr = None
    extra["page_types"] = {}
    contract_texts = []
    for c in cparsed:
        if c.get("protocol_num"):
            fld["protocol_num"].add(c["protocol_num"], "ოქმი")
            fld["contract_num"].add(c["protocol_num"], "ოქმი")
        fld["protocol_date"].add(dkey(c.get("protocol_date")), "ოქმი")
        fld["protocol_date"].add(dkey(c.get("cert_protocol_date")), "საკუთრების მოწმობა")
        fld["protocol_num"].add(c.get("cert_num"), "საკუთრების მოწმობა")
        fld["contract_num"].add(c.get("cert_num"), "საკუთრების მოწმობა")
        c_ocr = c_ocr or c.get("ocr_num")          # რამდენიმე ფაილისას მეორე პირველის შედეგს აღარ შლის
        sp = c.get("scan_protocol_num")
        if sp:
            if fld["protocol_num"].cands:
                if not fld["protocol_num"].add_if_same(sp, "ოქმი (სკანი)"):
                    extra.setdefault("notes", []).append(f"ოქმის სკანზე წაიკითხა „{sp}“ — გამოყენებულია ამონაწერის/ტექსტის ნომერი.")
                fld["contract_num"].add_if_same(sp, "ოქმი (სკანი)")
            else:
                fld["protocol_num"].add(sp, "ოქმი (სკანი)")
                fld["contract_num"].add(sp, "ოქმი (სკანი)")
        fld["protocol_date"].add_if_same(dkey(c.get("scan_protocol_date2")), "ოქმი (სკანი)")
        fld["old_code"].add_if_same(c.get("scan_protocol_code"), "ოქმი (სკანი)")
        fld["area"].add_if_same(area_key(c.get("scan_protocol_area")), "ოქმი (სკანი)")
        for typ, i in (c.get("page_types") or {}).items():
            extra["page_types"].setdefault(typ, i)
        fld["contract_date"].add(dkey(c.get("cert_contract_date")), "საკუთრების მოწმობა")
        fld["old_code"].add(c.get("protocol_code"), "ოქმი")
        fld["area"].add(area_key(c.get("protocol_area")), "ოქმი")
        if c.get("cert_no") and not extra.get("cert_no"):
            extra["cert_no"] = c["cert_no"]
        if c.get("protocol_address") and not extra.get("protocol_address"):
            extra["protocol_address"] = c["protocol_address"]
        if c.get("protocol_address_ocr") and not extra.get("protocol_address_ocr"):
            extra["protocol_address_ocr"] = c["protocol_address_ocr"]
        if c.get("scan_address") and not extra.get("scan_address"):
            extra["scan_address"] = c["scan_address"]
        if c.get("cert_address") and not extra.get("cert_address"):
            extra["cert_address"] = c["cert_address"]
        contract_texts.append(c.get("contract_text") or "")
        fld["old_code"].add(c.get("cert_code"), "საკუთრების მოწმობა")
        fld["old_code"].add_if_same(c.get("scan_cert_code"), "საკუთრების მოწმობა (სკანი)")
        fld["protocol_date"].add_if_same(dkey(c.get("scan_protocol_date")), "საკუთრების მოწმობა (სკანი)")
        fld["contract_date"].add_if_same(dkey(c.get("scan_contract_date")), "საკუთრების მოწმობა (სკანი)")
        fld["area"].add_if_same(area_key(c.get("scan_cert_area")), "საკუთრების მოწმობა (სკანი)")
        fld["area"].add(area_key(c.get("cert_area")), "საკუთრების მოწმობა")
        if c.get("cond"):
            extra["cond"] = True
            fld["cond_code"].add(c.get("cond_code"), "ხელშეკრულება/ოქმი")
        if c.get("date_crop") is not None and extra.get("date_crop") is None:
            extra["date_crop"] = c["date_crop"]
    if contract_texts:
        extra["contract_text"] = "".join(contract_texts)

    # მოწმობის ნომერი: სკანიდან წაკითხული შევადაროთ ამონაწერში ჩაწერილს
    ec = [n for n, _ in extra.get("ext_certs", [])]
    if ec and by.get("contract"):
        cn = extra.get("cert_no")
        if cn not in ec:
            close = [x for x in ec if cn and _similar_num(cn, x)]
            if close:
                extra["cert_no"] = close[0]
            elif not cn and len((old or {}).get("certs") or []) == 1:
                extra["cert_no"] = old["certs"][0][0]
    # ხელშეკრულების თარიღი ვერ მოიძებნა და ხელშეკრულების გვერდიც არ არის → ოქმის თარიღი (ძველი ქეისები)
    if (by.get("contract") and not fld["contract_date"].cands and fld["protocol_date"].cands
            and "contract" not in extra.get("page_types", {}) and extra.get("date_crop") is None):
        # ძველ ქეისებში ხელშეკრულება „ოქმად“ იწოდება — ოქმის ნომერი და თარიღი = ხელშეკრულებისა
        for v, src in fld["protocol_date"].cands:
            if v == fld["protocol_date"].best():
                fld["contract_date"].add(v, src + " — ოქმი = ხელშეკრულება")

    # ძველი ფორმა: ხელშეკრულება თავად ოქმია (რომელიმე სხვა ფაილში ხელშეკრულების გვერდი თუ არის — ახალი ფორმაა)
    extra["old_form"] = (any(c["old_form"] for c in cparsed) and "contract" not in extra["page_types"]
                         and extra["date_crop"] is None and not any(c.get("protocol_num") for c in cparsed))
    if extra["old_form"]:
        extra["date_crop"] = next((c["protocol_crop"] for c in cparsed if c["protocol_crop"] is not None), None)

    # --- წერილი: მხოლოდ ადასტურებს ოქმის/მოწმობის/ამონაწერის მონაცემებს
    letter_addr = None
    letter_place = None
    for d in by.get("letter", []):
        l = parse_letter(d)
        fld["letter_num"].add(l["num"], "წერილი")
        fld["letter_date"].add(dkey(l["date"]), "წერილი")
        cnum = fld["contract_num"].best()
        for cd, cn in l["contracts"]:
            if not cnum or cn == cnum:
                if extra["old_form"]:           # „ხელშეკრულება“ წერილში იგივე ოქმია — ოქმის ველებსაც ადასტურებს
                    # დღე ან თვე განსხვავდება → ხელშეკრულება ოქმისგან ცალკე გაფორმდა (წელი OCR-ის შეცდომა შეიძლება იყოს)
                    pd, ld = fld["protocol_date"].best(), dkey(cd)
                    if pd and ld and pd[:5] != ld[:5]:
                        extra["old_form"] = False
                    else:
                        fld["protocol_date"].over_scan(ld, "წერილი")
                        fld["protocol_num"].add_if_same(cn, "წერილი")
                f = fld["contract_date"]        # „ოქმი = ხელშეკრულება“ მხოლოდ ვარაუდია — წერილის თარიღი მასზე სანდოა
                (f.over_scan if all("ოქმი = " in s for _, s in f.cands) else f.add_if_same)(dkey(cd), "წერილი")
                fld["contract_num"].add_if_same(cn, "წერილი")
                break
        oc, nc, ar = fld["old_code"].best(), fld["new_code"].best(), fld["area"].best()
        if oc and oc in l["codes"]:
            fld["old_code"].add_if_same(oc, "წერილი")
        if nc and nc in l["codes"]:
            fld["new_code"].add_if_same(nc, "წერილი")
        for c in (extra.get("split") or {}).get("codes", []):
            if c["code"] in l["codes"]:
                c["letter"] = True
        # შესაბამისი მისამართი: ის ფრაზა, რომლის ფართობი/კოდი ჩვენსას ემთხვევა
        key = _addr_key(extra.get("extract_address") or extra.get("protocol_address") or extra.get("cert_address") or "")
        for pl in l.get("places_all", []):          # შედარებისთვის (წ-1): ფართობით/კოდით შესაბამისი ადგილი
            if not letter_place and ((ar and _same_area(pl["area"], ar)) or (oc and oc in pl["codes"])):
                letter_place = pl["address"]
        for pl in l["places"]:
            area_ok = ar and _same_area(pl["area"], ar)
            code_ok = oc and oc in pl["codes"]
            addr_ok = key and key in squash(pl["address"])
            if (area_ok or code_ok) and (addr_ok or not key):
                letter_addr = pl["address"]
                if area_ok:
                    fld["area"].add_if_same(ar, "წერილი")
                break

    # --- მისამართი (წ-1): წყაროები რიგით — ძველი ამონაწერი, ოქმი, საკუთრების მოწმობა. ჩასაწერი ტექსტი პირველიდანაა
    # (ამონაწერი), დანარჩენები მას ადარდება მნიშვნელობით. ერთი წყარო მისამართისთვის არასაკმარისია („⚠ 1 წყარო“).
    srcs = [(lb, raw) for lb, raw in (("ამონაწერი", extra.get("extract_address")),
                                      ("ოქმი", extra.get("protocol_address")),
                                      ("ოქმი (სკანიდან)", extra.get("protocol_address_ocr")),
                                      ("საკუთრების მოწმობა", extra.get("cert_address")),
                                      ("ურბანულის წერილი", letter_place),
                                      ("ოქმი (სკანი)", extra.get("scan_address"))) if raw]
    base = next(((lb, raw) for lb, raw in srcs if not _addr_incomplete(raw)), None)
    base_addr = base[1] if base else None
    # v40: ძველ ამონაწერში მისამართს „მიმდებარედ“ ახლავს → წერილშიც „…-ის მიმდებარედ“ (და არა „…-ში“), მაშინაც კი,
    # თუ ოქმში/წერილის ფორმულირებაში ეს სიტყვა არ წერია. ადრე ოქმის ფორმა იმარჯვებდა: „მოსკოვის გამზირის №38-ში“
    near_old = bool(re.search(r"მიმდებარედ\s*\.?\s*$", extra.get("extract_address") or ""))
    if near_old and base_addr and not re.search(r"მიმდებარედ\s*\.?\s*$", base_addr):
        base_addr = base_addr.rstrip(" .,") + " მიმდებარედ"
        if letter_addr and "მიმდებარედ" not in letter_addr:
            letter_addr = None                      # წერილის ფორმულირებას „მიმდებარედ“ აკლია — ვაგებთ თავად
        extra.setdefault("notes", []).append("ძველ ამონაწერში მისამართს „მიმდებარედ“ ახლავს — წერილშიც ასე ჩაიწერა.")
    if base_addr:
        addr_val = letter_addr or address_to_locative(base_addr)
        extra["addr_raw"] = None if letter_addr else base_addr      # ლექსიკონის შეცვლისას ეკრანი მისამართს აქედან აახლებს
        fa = fld["address"]
        for lb, raw in srcs:
            if base and raw == base[1] and lb == base[0]:
                fa.add(addr_val, lb)
                continue
            r = _addr_cmp(base[1], raw)
            if r == "same":
                fa.add(addr_val, lb)
            elif r == "partial" or _addr_incomplete(raw):
                if lb == "ოქმი" and extra.get("protocol_address_ocr"):
                    continue                       # ნომერი OCR-ით წაიკითხა — ცალკე წყაროა
                fa.quiet.append(f"{lb}: მისამართი სრულად არ იკითხება („{raw}“) — შედარებაში არ მონაწილეობს")
            elif "სკანი" in lb:            # OCR-ის განსხვავება — უხმო შენიშვნა (წ-2)
                fa.quiet.append(f"{lb}: სკანიდან წაიკითხა „{raw}“")
            else:
                # განსხვავება ველის ჩიპზე („⚠ განსხვავება“ + წყაროები მინიშნებაში) ჩანს — ზოლში აღარ იწერება
                fa.add(raw if lb == "ურბანულის წერილი" else address_to_locative(raw), lb)
        if fa.status() == "conflict":
            fa.forced = addr_val

    # OCR-ით წაკითხულ ნომერს ვიყენებთ მხოლოდ მაშინ, თუ სხვა წყარო არ გვაქვს
    # (სკანზე „N-885“ ხშირად „719“-ად იკითხება), ან თუ ემთხვევა.
    # წ-3: ერთი ციფრის განსხვავება (ზედმეტი/დაკარგული/შეცვლილი) OCR-ის შეცდომაა და დადასტურებად ითვლება;
    # უფრო დიდი განსხვავება — მხოლოდ უხმო შენიშვნა.
    if c_ocr:
        cb = fld["contract_num"].best()
        if not cb or c_ocr == cb:
            fld["contract_num"].add(c_ocr, "ხელშეკრულება (სკანი)")
        elif _near_num(c_ocr, cb):
            fld["contract_num"].add(cb, "ხელშეკრულება (სკანი)")
            fld["contract_num"].quiet.append(f"ხელშეკრულება (სკანი): სკანიდან წაიკითხა „{c_ocr}“ — ერთი ციფრით განსხვავდება, OCR-ის უზუსტობად ჩაითვალა")
        else:
            fld["contract_num"].quiet.append(f"ხელშეკრულება (სკანი): სკანიდან წაიკითხა „{c_ocr}“")

    # --- ვალდებულების ნომერი: ძველი ამონაწერიდან; სწორია ის, სადაც ხელშეკრულების/ოქმის
    #     ნომერი ან საკუთრების მოწმობის ნომერი წერია. ახალ ამონაწერშიც უნდა იძებნებოდეს.
    extra["oblig_cands"] = []
    extra["oblig_verified"] = False
    src = old if (old and old["obligations"]) else new
    if src and src["obligations"]:
        cnum = fld["contract_num"].best() or ""
        cdig = re.sub(r"\D", "", cnum)
        cert = extra.get("cert_no") or ""
        scored = []
        for o in src["obligations"]:
            sq = squash(o["text"])
            dg = re.sub(r"\D", "", o["text"])
            sc = 0
            why = []
            # ზუსტი იდენტიფიკაცია — მხოლოდ ნომრით
            if (cnum and cnum in sq) or (len(cdig) >= 8 and cdig in dg):
                sc += 10; why.append("ხელშეკრულების/ოქმის ნომერი " + cnum)
            if cert and re.search(r"(?<!\d)%s(?!\d)" % re.escape(cert), sq):
                sc += 10; why.append("საკუთრების მოწმობა N" + cert)
            # დამხმარე ნიშნები (მხოლოდ რიგითობისთვის, დასადასტურებლად არა)
            if "კონფიგურაციით" in sq:
                sc += 3
            if o.get("section") == "ვალდებულება":
                sc += 1
            scored.append((sc, o["num"], why))
        scored.sort(key=lambda x: -x[0])
        extra["oblig_cands"] = list(dict.fromkeys(n for _, n, _ in scored))
        best_sc, best, why = scored[0]
        label = ("ძველი" if src is old else "ახალი") + " ამონაწერი"
        verified = best_sc >= 10
        rivals = [n for sc, n, w in scored if n != best and (sc >= 10 if verified else sc == best_sc)]
        if verified and not rivals:
            extra["oblig_verified"] = True
            fld["oblig_num"].add(best, label + ": " + ", ".join(why))
            if new is not src and new:
                if best in [o["num"] for o in new["obligations"]] or best in new.get("all_text", ""):
                    fld["oblig_num"].add(best, "ახალი ამონაწერი")
                else:
                    warn(f"სარეგისტრაციო ნომერი {best} ახალ ამონაწერში ვერ მოიძებნა — გადაამოწმეთ ამონაწერში.", only=("order",))
        else:
            fld["oblig_num"].add(best, label + " (დაუდასტურებელი)")
            # ახსნას ბრძანების ეკრანი აჩვენებს (ნიშანი, მინიშნება, ზოლი) — სანამ მომხმარებელი ნომერს არ დაადასტურებს
            extra["oblig_note"] = _oblig_note(best, rivals, verified, src, new, cnum, cert, extra["old_form"])

    # --- თავფურცელი
    for d in by.get("cover", []):
        c = parse_cover(d)
        fld["cover_date"].add(dkey(c["date"]), "თავფურცელი")
        fld["qn"].add(c["qn"], "თავფურცელი")
        for a in c["applicants"]:                 # ერთი პირი ორჯერ აღარ ჩაიწერება
            if a[1] not in {p for _, p in extra["applicants"]}:
                extra["applicants"].append(a)


    # --- მინდობილობა
    excl = {p for _, p in extra["owners"]}
    apps = {p for _, p in extra["applicants"]}
    extra["has_poa"] = bool(by.get("poa"))
    for d in by.get("poa", []):
        r = parse_poa(d, exclude=excl, log=log)
        # OCR-ის ერთი პირის რამდენიმე ვარიანტი (ზურაბ/ზურაზ, 6/9) → ერთ კანდიდატად
        merged = []
        for n, p, sc in r["cands"]:
            for i, (n2, p2, sc2) in enumerate(merged):
                if _similar_num(p, p2) and _kw(n.split()[-1])[:5] == _kw(n2.split()[-1])[:5]:
                    merged[i] = (n2, p2, sc2 + sc)
                    break
            else:
                merged.append((n, p, sc))
        # განმცხადებელი (თავფურცელი — ტექსტური ფენა, საიმედო) თუ მინდობილობაშია → ის არის წარმომადგენელი;
        # სახელი და პირადი ნომერი თავფურცლიდან აიღება (OCR-ის შეცდომების გარეშე)
        cands = []
        for n, p, sc in merged:
            hit = next(((an, ap) for an, ap in extra["applicants"]
                        if ap == p or (_similar_num(ap, p) and _kw(an.split()[-1])[:5] == _kw(n.split()[-1])[:5])), None)
            cands.append((hit[0], hit[1], sc + 6) if hit else (n, p, sc))
        extra["poa_cands"] += cands
        if r.get("crop") is not None and extra.get("poa_crop") is None:
            extra["poa_crop"] = r["crop"]
    extra["poa_cands"].sort(key=lambda c: -c[2])
    if extra["has_poa"] and not extra["poa_cands"]:
        warn("მინდობილობიდან მინდობილი პირი ავტომატურად ვერ ამოიკითხა — შეიყვანეთ მისი სახელი და პირადი ნომერი ხელით.",
             only=("order",))

    # --- ჯვარედინი შემოწმება
    ow = {p for _, p in extra["owners"]}
    reps = {p for _, p, _ in extra["poa_cands"]}
    # განმცხადებელი ≠ მესაკუთრე — მხოლოდ ბრძანებას ეხება (იქ განმცხადებელი ჩაიწერება); წერილში განმცხადებლის
    # მონაცემები საერთოდ არ იწერება და მინდობილობა არ სჭირდება
    for name, pn in extra["applicants"]:
        if ow and pn not in ow and pn not in reps:
            msg = f"განმცხადებელი {name} ({pn}) ახალ ამონაწერში მესაკუთრედ არ ჩანს."
            if extra.get("has_poa"):
                msg += " ჩაგდებულ მინდობილობაშიც ის მინდობილ პირად არ ამოიცნო — გადაამოწმეთ, სწორი მინდობილობაა თუ არა."
            else:
                msg += " თუ ის წარმომადგენელია, ჩააგდეთ მინდობილობა."
            warn(msg, only=("order",))
    for d in docs:
        if d.kind == "other":
            warn(f"დოკუმენტის ტიპი ვერ განისაზღვრა: {d.name}. ფაილის ტიპის ნიშანზე დაწკაპუნებით აირჩიეთ სწორი ტიპი.")
    # წ-2: ორი ტექსტური დოკუმენტი ერთმანეთს არ ემთხვევა → გაფრთხილება (მისამართს თავისი ტექსტი აქვს, ზემოთ)
    # განსხვავება ველის ჩიპზე ჩანს (⚠ განსხვავება), ამიტომ ზოლში აღარ იწერება.
    # მხოლოდ სკანიდან (OCR) წაკითხული მნიშვნელობა ჩიპზე ჩვეულებრივ „⚠ 1 წყარო“-ს ჰგავს — ზოლში ცალკე ვაფრთხილებთ
    # რამდენიმე ველი → ერთი ხაზი; წერილში ოქმის ველები არ არის, ამიტომ მათზე წერილს არ ვაფრთხილებთ
    ocr_only = []
    for k, label in {**_CONFLICT_LABELS, "address": "მისამართი"}.items():
        if purpose == "letter" and k.startswith("protocol_"):
            continue
        f = fld.get(k)
        if f and f.cands and all("სკანი" in sv for _, sv in f.cands):
            ocr_only.append(label)
    if ocr_only:
        warn("მხოლოდ სკანიდან (OCR) წაიკითხა და სხვა დოკუმენტით არ დასტურდება: " + ", ".join(ocr_only)
             + " — გადაამოწმეთ დოკუმენტში.")
    return fld, extra


def _oblig_note(best, rivals, verified, src, new, cnum, cert, old_form):
    """რატომ ვერ დადასტურდა სარეგისტრაციო ნომერი: (მოკლე მიზეზი ნიშნისთვის, მიზეზი დასტურის ფანჯრისთვის, სრული ახსნა).
    ადრე ყველა შემთხვევაში „დაადასტურეთ“ ჩანდა, ახსნა კი მოწმობის ჩაგდებას ითხოვდა მაშინაც, როცა ის ჩაგდებული იყო."""
    doc = "ოქმის" if old_form else "ხელშეკრულების/ოქმის"
    if verified:
        nums = ", ".join([best] + rivals)
        why = f"{doc} ან მოწმობის ნომერი ამონაწერის რამდენიმე ჩანაწერში წერია"
        return ("რამდენიმე ჩანაწერია", why, f"სარეგისტრაციო ნომერი დასადასტურებელია: {why} ({nums}) და პროგრამა ვერ ადგენს, "
                "რომელი ეხება ამ ქეისს. შეადარეთ ამონაწერს და აირჩიეთ სწორი ნომერი ველის სიაში.")
    text = next(o["text"] for o in src["obligations"] if o["num"] == best)
    m = re.search(r"(?:ოქმი|მოწმობა|ხელშეკრულება)[^N№]{0,120}[N№]\s*([^\s,;]*\d[^\s,;]*)", text)
    if not cnum and not cert:
        chip = "ოქმის ნომერი უცნობია"
        why = f"ჩაგდებულ დოკუმენტებში ვერც {doc}, ვერც საკუთრების მოწმობის ნომერი ვერ მოიძებნა"
        tail = "ამიტომ ამონაწერის ჩანაწერთან შესადარებელი ნომერი არ არის"
    elif m:
        chip = "სხვა ნომერი წერია"
        why = f"ამონაწერის ამ ჩანაწერში დოკუმენტის ნომერია {m.group(1)}, რაც ქეისის ნომერს ({cnum or cert}) არ ემთხვევა"
        tail = ("შესაძლოა ის საკუთრების მოწმობისაა, რომლის ნომერიც ვერ წავიკითხე" if not cert
                else "ჩანაწერი შეიძლება სხვა ხელშეკრულებას ეხებოდეს")
    else:
        chip = "ოქმის ნომერი არ წერია"
        why = (f"ამონაწერის ამ ჩანაწერში არც {doc}" + (f" (№ე-{cnum})" if cnum else "")
               + " და არც საკუთრების მოწმობის ნომერი არ წერია")
        tail = "ამიტომ პროგრამა ვერ ადასტურებს, რომ ჩანაწერი სწორედ ამ ქეისს ეხება"
    facts = []
    if new and new is not src and best in [o["num"] for o in new["obligations"]]:
        facts.append("იგივე ნომერი ახალ ამონაწერშიც არის")
    conf = list(dict.fromkeys(o["num"] for o in src["obligations"] if "კონფიგურაციით" in squash(o["text"])))
    if conf == [best]:
        facts.append("„კონფიგურაციის“ შეზღუდვის სხვა ჩანაწერი არ არის")
    elif len(conf) > 1:
        facts.append("„კონფიგურაციის“ შეზღუდვის ჩანაწერი რამდენიმეა: " + ", ".join(conf))
    full = f"სარეგისტრაციო ნომერი {best} დასადასტურებელია: {why}, {tail}."
    if facts:
        full += " ცნობისთვის: " + "; ".join(facts) + "."
    return chip, why, full + " შეადარეთ ამონაწერს და, თუ სწორია, აირჩიეთ ნომერი ველის სიაში — გაფრთხილება მოიხსნება."


def _pick_extracts(ex, ccodes, warn):
    """რამდენიმე ამონაწერიდან ძველის და ახლის არჩევა.
    ახალი — ჯაჭვის ბოლო: მისი კოდი სხვა ამონაწერში „წინა ნომრად“ არ გვხვდება (ბოლო თარიღით).
    ძველი — ის, რომლის კოდიც ხელშეკრულებაში/ოქმში/მოწმობაში წერია; თუ ასეთი არ არის — ახლის
    პირდაპირი წინამორბედი; ბოლოს — ყველაზე ადრეული. (ადრე რამდენიმე ძველი ამონაწერიდან
    შემთხვევითი ირჩეოდა — მაგ. გაერთიანებისას სხვა ნაკვეთის ფართობი და კოდი ჩნდებოდა.)"""
    prevs = {c for e in ex for c in e["prev"]}
    by_prep = lambda e: _dt(e.get("prep"))
    tops = [e for e in ex if e["code"] and e["code"] not in prevs] or ex
    new = max(tops, key=by_prep)
    others = [e for e in ex if e is not new] or [new]
    match = [e for e in others if e["code"] in ccodes]
    direct = [e for e in others if e["code"] and e["code"] in new["prev"]]
    if match:
        old = match[0]
    elif direct or others:
        pool = direct or others
        old = min(pool, key=by_prep)
        if len(pool) > 1:
            warn("ჩაგდებულია რამდენიმე „ძველი“ ამონაწერი (" + ", ".join(e["code"] or e["file"] for e in pool)
                 + f"), ხელშეკრულებაში კი მათი კოდი ვერ მოიძებნა — აღებულია {old['code'] or old['file']}. გადაამოწმეთ, "
                 "სწორი ამონაწერია თუ არა.")
    if old["code"] and old["code"] == new["code"]:
        # წერილის ეკრანს ამავე საკითხზე საკუთარი გაფრთხილება აქვს (ყველა კონფიგურაციის საერთო ახალ კოდთან შედარებით)
        warn("ძველ და ახალ ამონაწერს ერთი და იგივე საკადასტრო კოდი აქვს — გადაამოწმეთ, ორივე ამონაწერი ხომ არ არის "
             "ერთი და იგივე ფაილი.", only=("order",))
    return old, new


def _split_codes(ex, old, ccodes):
    """გაერთიანება → დაყოფა: საწყისი ნაკვეთი სხვასთან გაერთიანდა, გაერთიანებული კი რამდენიმე ერთეულად დაიყო
    (შეიძლება რამდენიმე საფეხურადაც). გაერთიანებული/შუალედური კოდის ამონაწერი მომხმარებელს არ სჭირდება.
    ახალი ერთეულები — ამონაწერები, რომელთა კოდიც არც საწყისისაა და არც სხვა ჩაგდებული ამონაწერის „წინა ნომერი“
    (შუალედური შემთხვევით რომ ჩააგდოს, თავად გამოირიცხება). 2-ზე ნაკლები → None (ჩვეულებრივი ქეისი უცვლელია).
    ერთობლიობა „წინა ნომრით“ არ მოწმდება (მრავალსაფეხურიანი დაყოფისას ისინი სხვადასხვაა) — მოწმდება მესაკუთრით.
    აბრუნებს {"old", "codes": [{code, file, prev, owners}], "status": ok|single|conflict, "tip", "dups"}."""
    if not old:
        return None
    prevs = {c for e in ex for c in e["prev"]}
    matched = bool(old["code"]) and old["code"] in ccodes
    tops = [e for e in ex if e["code"] and e["code"] not in prevs]
    if not matched:
        # ხელშეკრულების კოდი ვერ წავიკითხეთ: საწყისი — ის, ვისი „წინა ნომრებიც“ სხვა ახალ ერთეულს არ აქვს
        # (დაყოფილებს საერთო წინამორბედი აქვთ); ცალსახად ვერ დადგინდა → _pick_extracts-ის არჩევანი რჩება
        if len(tops) < 3:
            return None
        lone = [e for e in tops if not any(set(e["prev"]) & set(o["prev"]) for o in tops if o is not e)]
        if len(lone) == 1:
            old = lone[0]
        elif old not in tops:
            return None
    news = [e for e in tops if e is not old and e["code"] != old["code"]]
    if len(news) < 2:
        return None
    news.sort(key=lambda e: (e["code"], _dt(e.get("prep"))))
    codes, dups = [], []
    for e in news:
        if codes and codes[-1]["code"] == e["code"]:
            dups.append(e["code"])
            codes[-1] = {"code": e["code"], "file": e["file"], "prev": e["prev"], "owners": e["owners"]}  # უახლესი
            continue
        codes.append({"code": e["code"], "file": e["file"], "prev": e["prev"], "owners": e["owners"]})
    if len(codes) < 2:
        return None
    # მინიშნება: კოდები წინამორბედების მიხედვით დაჯგუფებული („№A-დან: A1, A2 · №B-დან: B1, B2“)
    groups = {}
    for c in codes:
        groups.setdefault(", ".join(c["prev"]) or "?", []).append(c)
    lines = [f"დაყოფა: {len(codes)} ერთეული"]
    for pv, cs in groups.items():
        lines.append((f"№{pv}-დან:" if pv != "?" else "წინა ნომრის გარეშე:"))
        lines += [f"   {c['code']} — {c['file']}" for c in cs]
    owner_sets = {frozenset(i for _, i in c["owners"]) for c in codes if c["owners"]}
    status = "ok" if matched else "single"
    if not matched:
        lines.append("საწყისი კოდი ხელშეკრულებაში ვერ დადასტურდა.")
    if len(owner_sets) > 1:
        status = "conflict"
        lines.append("ახალი ერთეულების მესაკუთრეები განსხვავდება:")
        lines += [f"   {c['code']}: " + (", ".join(n for n, _ in c["owners"]) or "?") for c in codes]
    if dups:
        status = "conflict"
        lines.append("ერთი და იგივე კოდის რამდენიმე ამონაწერია: " + ", ".join(sorted(set(dups))))
    return {"old": old, "codes": codes, "status": status, "tip": "\n".join(lines), "dups": dups}


def _dt(s):
    t = parse_date(s or "")
    if not t:
        return (0, 0, 0, "")
    return (t[0], t[1], t[2], s)


def _addr_key(a: str) -> str:
    """მისამართის „ბირთვი“ შესადარებლად: „თბილისი ლილოს ტერიტორია“ → „ლილოსტერიტორ“."""
    a = re.sub(r"^\s*(ქალაქი?|ქ\.)?\s*თბილის\S*\s*,?\s*", "", a or "")
    a = re.sub(r"\(.*?\)", "", a)
    k = squash(a)
    return k[:-2] if len(k) > 6 else k


_ADDR_TYPES = {"ქალაქი", "ქალაქ", "ქ", "თბილისი", "თბილისში", "ქუჩა", "ქუჩის", "ქუჩაზე", "გამზირი", "გამზირის", "გამზ",
               "ჩიხი", "ჩიხის", "მიმდებარედ", "მიმდებარე", "N", "No", "ის", "ში", "ზე"}


def _aq_stem(w):
    for suf in ("ისა", "ის", "ზე", "ში", "ს"):
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            return w[:-len(suf)]
    return w


def _aq_norm(a):
    """მისამართი შესადარებლად — მნიშვნელობით და არა ტექსტით: ქალაქი/ქუჩა/გამზირი/№/მიმდებარედ ქრება,
    ნომერი ცალკე, ბრუნვის დაბოლოება იჭრება (წერეთლის ≈ წერეთელი-ს ფუძე)."""
    a = re.sub(r"\(.*?\)", " ", fix_known_place(a or ""))
    a = re.sub(r"[Nn№#]\s*o?\.?\s*(?=\d)", " ", a)
    toks = re.findall(r"\d+|[ა-ჰ]+", a)
    nums = {t for t in toks if t.isdigit()}
    words = [_aq_stem(t) for t in toks if not t.isdigit() and t not in _ADDR_TYPES]
    return nums, words


def _addr_cmp(a, b):
    """„same“ — ერთი და იგივე მისამართი (ჩაწერის ფორმა არ აქვს მნიშვნელობა; თავკიდური „კ.“ = „კოტე“);
    „partial“ — ერთს ნომერი აკლია (ტექნიკურად არ იკითხება), დანარჩენი თავსდება; „diff“ — განსხვავებული."""
    na, wa = _aq_norm(a)
    nb, wb = _aq_norm(b)
    small, big = (wa, wb) if len(wa) <= len(wb) else (wb, wa)

    def hit(w):
        # ბრუნვის დაბოლოებით განსხვავებული ფორმა („ტერიტორია“ ≈ „ტერიტორიის“) — საერთო საწყისით
        return any(w == x or (len(w) == 1 and x.startswith(w)) or (len(x) == 1 and w.startswith(x))
                   or (min(len(w), len(x)) >= 4 and (w.startswith(x) or x.startswith(w))) for x in big)
    # წერილში დეფისი ზოგჯერ იკარგება („თუმანიშვილიწერეთლის“) — ასოების გაერთიანებული სტრიქონიც ვადაროთ
    ja, jb = "".join(wa), "".join(wb)
    joined_ok = min(len(ja), len(jb)) >= 6 and (ja.startswith(jb) or jb.startswith(ja))
    if not small or not (joined_ok or all(hit(w) for w in small)):
        return "diff"
    if na == nb:
        return "same"
    if not na or not nb:
        return "partial"
    return "diff"


def _addr_incomplete(a):
    """„თბილისი … ქუჩა ის მიმდებარედ“ — „-ის“ ცალკე დგას, ნომერი დაკარგულია."""
    return bool(re.search(r"(?:^|\s)-?ის\s+მიმდებარ", a or ""))


def _similar_num(a, b):
    """OCR-ის შეცდომის დაშვებით: იგივე სიგრძე და მაქსიმუმ 1 განსხვავებული ციფრი."""
    a, b = re.sub(r"\D", "", a or ""), re.sub(r"\D", "", b or "")
    return len(a) == len(b) and a and sum(x != y for x, y in zip(a, b)) <= 1


def _near_num(a, b):
    """OCR-ის შეცდომა: რიცხვებს შორის მაქსიმუმ ერთი ციფრის განსხვავება — შეცვლილი, ზედმეტი ან დაკარგული
    (885-719-32447 ↔ 885-19-32447). ადრე _similar_num მხოლოდ ერთი ციფრის ჩანაცვლებას ხედავდა."""
    a, b = re.sub(r"\D", "", a or ""), re.sub(r"\D", "", b or "")
    if not a or not b or abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b)) <= 1
    if len(a) > len(b):
        a, b = b, a
    return any(b[:i] + b[i + 1:] == a for i in range(len(b)))


def _same_area(a, b):
    try:
        return abs(float(str(a).replace(",", ".")) - float(str(b).replace(",", "."))) < 0.005
    except Exception:
        return False


def _loc_name(n: str) -> str:
    """დასახლების სახელი ადგილობითში: ფონიჭალა → ფონიჭალაში, დიღომი → დიღომში. v39: ჯერ ლექსიკონი."""
    try:
        import lexicon
        loc = lexicon.lookup_loc(n)
        if loc:
            return loc
    except Exception:
        pass
    return (n[:-1] if n.endswith("ი") else n) + "ში"


def fix_known_place(a: str) -> str:
    """„ხეხილსანერგე მეურნეობა“ ხელშეკრულებებში ძალიან ხშირია, სკანზე კი OCR ამახინჯებს („ხეხილსანერბე მეფრნეობა“),
    ან ერთად/დეფისით წერია. მსგავსი დაწერილობა სწორ ფორმაზე დაიყვანება, ბრუნვის დაბოლოება უცვლელია."""
    import difflib

    def like(w, ref):
        return difflib.SequenceMatcher(None, w, ref, autojunk=False).ratio() >= 0.8

    def rep(m):
        w1, w2 = re.sub(r"[\s-]", "", m.group(1)), m.group(2)
        if len(w2) < 8 or not like(w1, "ხეხილსანერგე") or not like(w2[:8], "მეურნეობ"):
            return m.group(0)
        return "ხეხილსანერგე მეურნეობ" + w2[8:]
    a = re.sub(r"(ხეხილ[\s-]*სანერგე)[\s-]*(?=მეურნეობ)", "ხეხილსანერგე ", a)
    return re.sub(r"(?<![ა-ჰ])([ა-ჰ]{10,14})\s+([ა-ჰ]{8,13})(?![ა-ჰ])", rep, a)


def _lex_place(a: str) -> str:
    """მისამართის ბოლო სიტყვა ლექსიკონიდან: „…, ლისი“ → „…, ლისში“, „… ლისი მიმდებარედ“ → „… ლისის მიმდებარედ“.
    ადრე ლექსიკონი მხოლოდ ქუჩის სახელზე მოქმედებდა — ქუჩის გარეშე მისამართი („ხეხილსანერგე მეურნეობა“)
    სახელობითში რჩებოდა, თუნდაც სიტყვა ლექსიკონში ყოფილიყო. ადგილობითი თუ არ წერია — „-ში“."""
    import lexicon
    m = re.search(r"\s*მიმდებარედ$", a)
    core, tail = (a[:m.start()], " მიმდებარედ") if m else (a, "")
    head, sep, seg = core.rpartition(",")
    words = seg.split()
    try:
        n, g = lexicon.lookup_phrase(words)
    except Exception:
        return a
    if not n:
        return a
    last, pre = " ".join(words[-n:]), words[:-n]
    if not tail:
        g = _loc_name(last)
        pre = [w[:-1] if w.endswith("ი") else w for w in pre]           # „დიდი დიღომი“ → „დიდ დიღომში“
    return head + sep + (" " if sep else "") + " ".join(pre + [g]) + tail


def _address_simple(a: str) -> str:
    """ძველი (v29-მდე) წესი — გამოიყენება, როცა მისამართის აგებულება ვერ გავარჩიეთ (იხ. address_to_locative).
    „ქალაქი თბილისი, ლილოს ტერიტორია“ → „ქ. თბილისში, ლილოს ტერიტორიის მიმდებარედ“ (მიახლოებით)."""
    a = norm(a).replace(" ,", ",")
    a = re.sub(r"(?<=[ა-ჰ])-\s+(?=[ა-ჰ])", "-", a)          # „თუმანიშვილი- წერეთლის“ → „თუმანიშვილი-წერეთლის“
    a = re.sub(r"^(?:ქალაქი?|ქ\.)?\s*თბილისი\s*,?\s*", "ქ. თბილისში, ", a)
    a = re.sub(r"\s*\(.*?\)\s*$", "", a)
    # „სოფელი ფონიჭალა“ → „სოფელ ფონიჭალაში“ (წინადადებაში: „… სოფელ ფონიჭალაში არსებული“);
    # ადრე რჩებოდა სახელობითში: „ქ. თბილისში, სოფელი ფონიჭალა არსებული“
    a = re.sub(r"(?:სოფელი|სოფ\.)\s+([ა-ჰ-]+)(?=\s*(?:,|$))", lambda m: "სოფელ " + _loc_name(m.group(1)), a)
    a = re.sub(r"(?:დაბა)\s+([ა-ჰ-]+)(?=\s*(?:,|$))", lambda m: "დაბა " + _loc_name(m.group(1)), a)
    if a.endswith("ტერიტორია"):
        a = a[:-1] + "ის მიმდებარედ"
    else:
        # „… ჭირნახულის ქუჩა“ → „… ჭირნახულის ქუჩაზე“ (წინადადებაში: „… ქუჩაზე არსებული“)
        for end, rep in (("ქუჩა", "ქუჩაზე"), ("გამზირი", "გამზირზე"), ("გზატკეცილი", "გზატკეცილზე"),
                         ("სანაპირო", "სანაპიროზე"), ("მოედანი", "მოედანზე"), ("ჩიხი", "ჩიხში"),
                         ("შესახვევი", "შესახვევში"), ("დასახლება", "დასახლებაში"), ("კვარტალი", "კვარტალში")):
            if a.endswith(end):
                a = a[:-len(end)] + rep
                break
        else:
            # „ხეხილსანერგე მეურნეობა, ნაკვეთი №12“ → „ხეხილსანერგე მეურნეობაში, ნაკვეთი №12“
            a = re.sub(r"(?<=[ა-ჰ] )მეურნეობა(?=,)", lambda m: _place_loc("ხეხილსანერგე", "მეურნეობა") or "მეურნეობაში", a)
            a = _lex_place(a)
    return a


# ---------------------------------------------------------------- მისამართის ბრუნვა (v31)
# ქუჩის ტიპები: სახელობითი → (ნათესაობითი, ადგილობითი „…ზე/…ში“); შემოკლებებიც
_STREET_TYPES = {
    "ქუჩა": ("ქუჩის", "ქუჩაზე"), "გამზირი": ("გამზირის", "გამზირზე"), "გზატკეცილი": ("გზატკეცილის", "გზატკეცილზე"),
    "სანაპირო": ("სანაპიროს", "სანაპიროზე"), "მოედანი": ("მოედნის", "მოედანზე"), "ჩიხი": ("ჩიხის", "ჩიხში"),
    "შესახვევი": ("შესახვევის", "შესახვევში"), "აღმართი": ("აღმართის", "აღმართზე"), "დაღმართი": ("დაღმართის", "დაღმართზე"),
    "ხეივანი": ("ხეივნის", "ხეივანში"), "გასასვლელი": ("გასასვლელის", "გასასვლელში"), "გზა": ("გზის", "გზაზე"),
    "ტერიტორია": ("ტერიტორიის", "ტერიტორიაზე"), "მეურნეობა": ("მეურნეობის", "მეურნეობაში"),
}
# აქ სახელი მსაზღვრელია და არ ბრუნდება: „ხეხილსანერგე მეურნეობაში“ (და არა „ხეხილსანერგეს მეურნეობაში“)
_FIXED_NAME_TYPES = {"მეურნეობა"}
_TYPE_ABBR = {"ქ": "ქუჩა", "ქუჩ": "ქუჩა", "გამზ": "გამზირი", "გამ": "გამზირი", "გზატ": "გზატკეცილი", "შეს": "შესახვევი",
              "შესახ": "შესახვევი", "ჩიხ": "ჩიხი", "ხეივ": "ხეივანი", "აღმ": "აღმართი", "სან": "სანაპირო"}
# უბნის/რაიონის სეგმენტები ქუჩის წინ: „ნაძალადევის რაიონი“ → „ნაძალადევის რაიონში“
_AREA_TYPES = {"რაიონი": "რაიონში", "უბანი": "უბანში", "მიკრორაიონი": "მიკრორაიონში", "მასივი": "მასივში",
               "კვარტალი": "კვარტალში", "დასახლება": "დასახლებაში", "მეურნეობა": "მეურნეობაში"}
# სახელები, რომლებიც ნათესაობითში იკუმშება (წერეთელი → წერეთლის); დანარჩენი — georgian.genitive_word-ის წესით
# v37: გამონაკლისები (წერეთელი→წერეთლის, …) გადავიდა ბრუნვების ლექსიკონში (lexicon.py) — მომხმარებელი
# თავად ასწორებს/ამატებს. ლექსიკონი წესზე მაღლა დგას.
_GEN_EXC = {}
# ბოლოს დაბრუნებული ფორმები: ნათესაობითი → საწყისი (მომხმარებელი მისამართში ბრუნვას რომ შეასწორებს,
# პროგრამა ამით ცნობს, რომელი სიტყვაა და სთავაზობს ლექსიკონში დამატებას)
RECENT_GEN = {}
_GEN_END = re.compile(r"(?:ის|ას|ოს|ეს|უს|ის-)$")


def _gen_name(name: str, typ: str = None) -> str:
    """ქუჩის სახელი ნათესაობითში: „თ.ერისთავი“ → „თ. ერისთავის“, „დავით აღმაშენებელი“ → „დავით აღმაშენებლის“.
    უკვე ნათესაობითში მყოფი („ერისთავის“) არ იცვლება. ბრუნდება მხოლოდ ბოლო სიტყვა (როგორც პირის სახელში).
    v39 რიგი: 1) ლექსიკონი (რამდენიმესიტყვიანი ჩანაწერიც: „დავით აღმაშენებელი“); 2) თბილისის ქუჩების
    ცნობარი (quchebi.py: „ვაჟა ფშაველა“ → „ვაჟა-ფშაველას“, „წერეთელი“ → „წერეთლის“); 3) წესი."""
    import quchebi
    parts = name.split()
    last = parts[-1]
    if re.fullmatch(r"(?:I{1,3}|IV|V|VI{0,3}|IX|X)", last):     # „ბოდავის II ქუჩა“ — რიგითი ნომერი არ ბრუნდება
        return name
    try:
        import lexicon
        n, g = lexicon.lookup_phrase([p.rpartition(".")[2] if i == len(parts) - 1 else p
                                      for i, p in enumerate(parts)])
    except Exception:
        n, g = 0, None
    if g:                                                    # ლექსიკონი — წესზე და ცნობარზე მაღლა
        if n == 1 and "." in last:                           # „თ.ერისთავი“ — ინიციალი რჩება
            g = last.rpartition(".")[0] + "." + g
        parts = parts[:-n] + [g]
    else:
        g2 = quchebi.genitive_hyphen(parts[-2], last, typ) if len(parts) >= 2 and "." not in last else None
        if g2:                                               # „ვაჟა ფშაველა“ → „ვაჟა-ფშაველას“
            parts = parts[:-2] + [g2]
        else:
            head, dot, word = last.rpartition(".")
            g = quchebi.genitive(word, typ)
            if g:
                parts[-1] = head + dot + g
            elif _GEN_END.search(last):
                return name
            else:
                parts[-1] = street_gen_rule(last)
    RECENT_GEN[parts[-1].rpartition(".")[2]] = last.rpartition(".")[2]
    return " ".join(parts)


def street_gen_rule(last: str) -> str:
    """ქუჩის სახელის ბოლო სიტყვა ნათესაობითში — მხოლოდ წესით (ლექსიკონის გარეშე; ლექსიკონის ფანჯარაც ამით
    სთავაზობს ფორმას ახალ სიტყვაზე)."""
    from georgian import genitive_rule
    if last in _GEN_EXC:
        return _GEN_EXC[last]
    if last.endswith("ე") and not last.endswith("ძე"):
        return last + "ს"                                    # ერეკლე → ერეკლეს (-ძე → -ძის კი genitive_rule-ით)
    return genitive_rule(last)


def _num_case(num: str, case: str) -> str:
    """№46 → №46-ის / №46-ში / №46-სა; №71ა → №71ა-ს."""
    vowel = num[-1] in "აეიოუ"
    if case == "gen":
        return num + ("-ს" if vowel else "-ის")
    if case == "gen_and":
        return num + ("-სა" if vowel else "-ისა")
    if case == "loc":
        return num + "-ში"
    return num + "-სა"                                       # dat_and: „№5-სა და №7-ში“


_NUM = r"№\s?([0-9][0-9ა-ჰ/\-]*?[0-9ა-ჰ]?)"


def _parse_street(part: str):
    """ერთი ქუჩის მითითება → (სახელი ნათესაობითში, ტიპი, ნომერი ან None, ნათესაობითშია თუ არა ნომერი).
    ფორმები: „ქუჩა თ. ერისთავი, №5“, „თორნიკე ერისთავის ქუჩა, №46“, „გურამიშვილის გამზირის №2-ის“, „X ქ. №5“."""
    p = part.strip(" ,")
    num, num_gen = None, False
    m = re.search(r",?\s*" + _NUM + r"(-ის|-ს)?$", p)
    if not m:
        # v39: ნომერი „№“-ის გარეშე: „გამზირი მოსკოვი 38“, „კოსტავას ქუჩა 7ა“ — ადრე რიცხვი სახელს
        # ეწებებოდა („მოსკოვი 38-ის გამზირზე“). რომაული/რიგითი ნომერი სახელის შიგნით („ბოდავის II ქუჩა“) არ ითვლება
        m = re.search(r"(?<=[ა-ჰ.]),?\s+([0-9][0-9ა-ჰ/\-]*?[0-9ა-ჰ]?)(-ის|-ს)?$", p)
        if m and re.search(r"-ე$|-ე\s", m.group(1)):
            m = None
    if m:
        num, num_gen = "№" + m.group(1).rstrip("-"), bool(m.group(2))
        p = p[:m.start()].strip(" ,")
    types = "|".join(sorted(_STREET_TYPES, key=len, reverse=True))
    gens = "|".join(v[0] for v in _STREET_TYPES.values())
    m = re.fullmatch(r"(%s)\s+(.+)" % types, p)                       # ტიპი წინ: „ქუჩა თ. ერისთავი“
    if m and not re.search(r"(%s|%s)$" % (types, gens), m.group(2)):
        t, name = m.group(1), m.group(2).strip(" ,")
        return (name if t in _FIXED_NAME_TYPES else _gen_name(name, t)), t, num, num_gen
    m = re.fullmatch(r"(.+?)\s+(%s|%s)" % (types, gens), p)           # ტიპი ბოლოს: „ერისთავის ქუჩა/ქუჩის“
    if m:
        t = m.group(2)
        t = next((k for k, v in _STREET_TYPES.items() if v[0] == t), t)
        name = m.group(1).strip(" ,")
        return (name if t in _FIXED_NAME_TYPES else _gen_name(name, t)), t, num, num_gen
    return None


def _place_loc(name, typ):
    """ლექსიკონში ჩაწერილი ადგილობითი ფორმა („მეურნეობა“ → მაგ. „მეურნეობასთან“) ნაგულისხმევზე მაღლა დგას."""
    try:
        import lexicon
        full = lexicon.lookup_loc(f"{name} {typ}")
        if full:
            return full.rsplit(" ", 1)[-1]
        return lexicon.lookup_loc(typ)
    except Exception:
        return None


def address_to_locative(a: str) -> str:
    """ამონაწერის/ოქმის მისამართი → წინადადების ფორმა („… არსებული“ წინ):
      „ქალაქი თბილისი, ქუჩა თ.ერისთავი, N5 და გურამიშვილის გამზირის N2-ის მიმდებარედ“
          → „ქ. თბილისში, თ. ერისთავის ქუჩის №5-ისა და გურამიშვილის გამზირის №2-ის მიმდებარედ“
      „ქალაქი თბილისი, თორნიკე ერისთავის ქუჩა, N 46“ → „ქ. თბილისში, თორნიკე ერისთავის ქუჩის №46-ში“
      „ქალაქი თბილისი, ჭირნახულის ქუჩა“ → „ქ. თბილისში, ჭირნახულის ქუჩაზე“
    ადრე (v30-მდე) იცვლებოდა მხოლოდ ბოლო სიტყვა: „ქუჩა თ.ერისთავი, N5 და …“ და „… ქუჩა, N 46“ სახელობითში
    რჩებოდა. რასაც ვერ ვარჩევთ (კორპუსი, რამდენიმე უბანი და სხვ.), ძველი წესით მუშავდება (_address_simple)."""
    a = fix_known_place(norm(a))
    s = a.replace(" ,", ",")
    s = re.sub(r"(?<=[ა-ჰ])-\s+(?=[ა-ჰ])", "-", s)
    s = re.sub(r"(?:\bN|№|#)\s*(?=\d)", "№", s)                         # N5 / N 46 / #5 → №5
    s = re.sub(r"(?<![ა-ჰ])([ა-ჰ])\.\s*(?=[ა-ჰ]{2})", r"\1. ", s)       # თ.ერისთავი → თ. ერისთავი
    for ab, full in sorted(_TYPE_ABBR.items(), key=lambda x: -len(x[0])):  # „ერისთავის ქ., №5“ → „… ქუჩა, №5“
        s = re.sub(r"(?<=[ა-ჰ] )%s\.(?=\s*(?:,|№|[0-9]|$))" % ab, full, s)
    city = ""
    m = re.match(r"^(?:ქალაქი?|ქ\.)?\s*თბილისი\s*,?\s*", s)
    if m and m.group(0).strip():
        city, s = "ქ. თბილისში, ", s[m.end():]
    s = re.sub(r"\s*\(.*?\)\s*$", "", s)
    near = False
    m = re.search(r"\s*მიმდებარედ$", s)
    if m:
        near, s = True, s[:m.start()]
    segs = [x.strip() for x in s.split(",") if x.strip()]
    # ტიპი შემოკლებით წინ: „ქ. თ. ერისთავი“ → „ქუჩა თ. ერისთავი“
    segs = [re.sub(r"^(%s)\.\s*(?=[ა-ჰ])" % "|".join(sorted(_TYPE_ABBR, key=len, reverse=True)),
                   lambda m: _TYPE_ABBR[m.group(1)] + " ", x) for x in segs]
    # უბნის სეგმენტები წინ („ნაძალადევის რაიონი,“), დანარჩენი — ქუჩ(ებ)ი
    area_re = r"\s(%s)$" % "|".join(_AREA_TYPES)
    pre = []
    # („…მეურნეობა, №5“ — ნომერი მეურნეობისაა, ამიტომ უბნად არ ითვლება)
    villages = []
    while len(segs) > 1 and not segs[1].startswith("№"):
        # „სოფელი დიღომი, …“ → „სოფელ დიღომში, …“ (ადრე ქუჩის სახელს ეწებებოდა და სახელობითში რჩებოდა)
        m = re.fullmatch(r"(?:(სოფელი|სოფ\.)|დაბა)\s*([ა-ჰ-]+)", segs[0])
        if m and not pre:
            villages.append(("სოფელ " if m.group(1) else "დაბა ") + _loc_name(m.group(2)))
            segs.pop(0)
            continue
        if not re.search(area_re, segs[0]):
            break
        w = segs.pop(0)
        t = w.rsplit(" ", 1)[1]
        pre.append((w[:-len(t)], t))
    # „… მიკრორაიონი, კორპუსი 12-ის მიმდებარედ“ → „… მიკრორაიონის №12 კორპუსის მიმდებარედ“
    if near and len(segs) == 1 and not villages:
        m = re.fullmatch(r"(?:კორპუსი|კორპ\.)\s*№?\s*([0-9][0-9ა-ჰ/\-]*?)(?:-ის|-ს)?", segs[0])
        if m:
            chain = "".join(f"{w}{t[:-1]}ის " if t != "დასახლება" else f"{w}დასახლების " for w, t in pre)
            chain = chain.replace("მასივიის", "მასივის").replace("უბანიის", "უბნის").replace("რაიონიის", "რაიონის") \
                         .replace("კვარტალიის", "კვარტალის").replace("მიკრორაიონიის", "მიკრორაიონის")
            return city + chain + f"№{m.group(1)} კორპუსის მიმდებარედ"
    pre = villages + [w + (_place_loc(w.strip(), t) or _AREA_TYPES[t]) for w, t in pre]
    # v39: უბანი ტიპის გარეშე („ვაკე, ჭავჭავაძის გამზირი …“) — ადგილობითი ლექსიკონიდან („ვაკეში, …“)
    try:
        import lexicon
        while len(segs) > 1 and lexicon.lookup_loc(segs[0]):
            pre.append(lexicon.lookup_loc(segs.pop(0)))
    except Exception:
        pass
    street = ", ".join(segs)
    street = re.sub(r",\s*(№)", r", \1", street)
    parts = [x for x in re.split(r"\s+და\s+", street) if x.strip()]
    parsed = [_parse_street(x) for x in parts]
    if not parts or any(x is None for x in parsed):
        return _address_simple(a)
    if any(n is None for _, _, n, _ in parsed) and len(parsed) > 1:
        return _address_simple(a)
    if len(parsed) == 1 and parsed[0][1] == "ტერიტორია" and not parsed[0][2]:
        # „ლილოს ტერიტორია“ → „ლილოს ტერიტორიის მიმდებარედ“ (როგორც ადრე)
        return city + "".join(x + ", " for x in pre) + f"{parsed[0][0]} ტერიტორიის მიმდებარედ"
    out = []
    for i, (name, t, num, _) in enumerate(parsed):
        last = i == len(parsed) - 1
        gen_t, loc_t = _STREET_TYPES[t]
        if near:                                                         # „… №5-ისა და … №2-ის მიმდებარედ“
            if num:
                out.append(f"{name} {gen_t} " + _num_case(num, "gen" if last else "gen_and"))
            else:
                out.append(f"{name} {gen_t}" + ("" if last else "ა"))
        elif num:                                                        # „… ქუჩის №46-ში“
            out.append(f"{name} {gen_t} " + _num_case(num, "loc" if last else "dat_and"))
        else:
            out.append(f"{name} {_place_loc(name, t) or loc_t}")         # „… ქუჩაზე“
    res = " და ".join(out) + (" მიმდებარედ" if near else "")
    return city + "".join(x + ", " for x in pre) + res
