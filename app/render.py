# -*- coding: utf-8 -*-
"""შაბლონის შევსება."""
import os
import re
from docxtpl import DocxTemplate
from georgian import parse_date, date_long, genitive_name, join_ka, id_label, fix_symbols


def persons_phrase(persons, rep=None):
    """persons: [(სახელი, პ.ნ.)], rep: (სახელი, პ.ნ.) ან None.
    უწარმომადგენლოდ: „ზოირაბ ხასმამედ ოღლის (პ.ნ.: …)“
    წარმომადგენლით: „… და ტელმან ახმედოვის (პ.ნ.: …) წარმომადგენლის, ნინო აფშინაშვილის (პ.ნ.: …),“"""
    persons = [(n, p) for n, p in persons if n]
    # v52: „და“-ს წინ მდგარი სახელი — „-ისა“: „ლევან ერისთავისა (პ.ნ.: …) და გია გაგუნაშვილის (პ.ნ.: …)“
    items = [f"{genitive_and(n) if i == len(persons) - 2 else genitive_name(n)}" + (f" ({id_label(p)}: {p})" if p else "")
             for i, (n, p) in enumerate(persons)]
    s = join_ka(items)
    if rep and rep[0]:
        r = genitive_name(rep[0])
        if rep[1]:
            r += f" ({id_label(rep[1])}: {rep[1]})"
        s += f" წარმომადგენლის, {r},"
    return s


def genitive_and(name):
    """ნათესაობითი „და“-ს წინ: ერისთავის → ერისთავისა, პოტაპოვას → პოტაპოვასა, შპს „X“-ის → შპს „X“-ისა."""
    g = genitive_name(name)
    return g + "ა" if g.endswith("ს") else g


def num(x):
    """ნომრის წინ ხელით ჩაწერილი „№“, „N“, „#“ ვშლით — „№“ შაბლონშივე წერია (დაშვებულია მხოლოდ „№“)."""
    # „No.“/„Nº“ უნდა შემოწმდეს „N“-მდე, თორემ „No. 5“ → „o. 5“ ხდებოდა
    return re.sub(r"^\s*(?:№|N[oº°]\.?|N|#)\s*", "", (x or "").strip()).strip()


def area(x):
    return re.sub(r"\s*(კვ\.?\s*მ\.?|კვ/მ|მ2)\s*$", "", (x or "").strip())


def build_context(v):
    """v — ფორმის მნიშვნელობები (უბრალო ტექსტი).
    დაშვებული სიმბოლოები/შემოკლებები: №, პ.ნ.:, ს.ნ.:, ს.კ.:, კვ.მ."""
    strip_e = lambda x: re.sub(r"^\s*[ეE]\s*-\s*", "", num(x)).strip()
    old = bool(v.get("old_form"))
    # ძველი ფორმა: ხელშეკრულება თავად ოქმია. შაბლონი მას აღარ ახსენებს; თუ მომხმარებელს ძველი შაბლონი აქვს
    # (ამ პირობის გარეშე), ოქმის მონაცემები იწერება — „№ე-“ ნომრის გარეშე არ დარჩეს
    c = "protocol" if old else "contract"
    return {
        "ძველი_ფორმა": old,
        "ხელშეკრულების_თარიღი": date_long(parse_date(v[c + "_date"])),
        "ხელშეკრულების_ნომერი": strip_e(v[c + "_num"]),
        "ოქმის_თარიღი": date_long(parse_date(v["protocol_date"])),
        "ოქმის_ნომერი": strip_e(v["protocol_num"]),
        "მისამართი": (v["address"] or "").strip(),
        "ფართობი": area(v["area"]),
        "ძველი_კოდი": num(v["old_code"]),
        "ახალი_კოდი": num(v["new_code"]),
        "განმცხადებლები": persons_phrase(v["persons"], v.get("rep")),
        "განცხადების_თარიღი": date_long(parse_date(v["cover_date"])),
        "განცხადების_ნომერი": num(v["qn"]),
        "წერილის_თარიღი": date_long(parse_date(v["letter_date"])),
        "წერილის_ნომერი": num(v["letter_num"]),
        "ვალდებულების_ნომერი": num(v["oblig_num"]),
        "საფასურის_პუნქტი": (v.get("fee") or "").strip(),
        "მისასვლელი": bool(v["cond"]),
        "მისასვლელის_კოდი": num(v["cond_code"]),
    }


FEES = [("ა", "უფასო"), ("ბ", "100 ₾"), ("გ", "200 ₾"), ("დ", "400 ₾"), ("ე", "800 ₾")]


class TemplateError(Exception):
    pass


def render(template_path, out_path, values):
    ctx = build_context(values)
    for k, val in ctx.items():          # N → №, ს/კ → ს.კ. … (პირების სახელების გარდა)
        if isinstance(val, str) and k != "განმცხადებლები":
            ctx[k] = fix_symbols(val)
    try:
        tpl = DocxTemplate(template_path)
        tpl.render(ctx, autoescape=True)
    except Exception as e:  # jinja2 სინტაქსის შეცდომა — როცა {{ }} დაზიანდა რედაქტირებისას
        raise TemplateError(str(e)) from e
    tpl.save(out_path)
    _safe_bold(out_path)
    return out_path


def template_variables(template_path):
    try:
        return DocxTemplate(template_path).get_undeclared_template_variables()
    except Exception:
        return None


# ---------------------------------------------------------------- წერილი ურბანულ სააგენტოში
def join_codes(codes):
    """[„X“, „Y“, „Z“] → „X, №Y და №Z“ (შაბლონში წინ „№“ წერია)."""
    codes = [c.lstrip("№") for c in codes]
    if len(codes) < 2:
        return codes[0] if codes else ""
    return ", ".join(codes[:-1]).replace(", ", ", №") + " და №" + codes[-1]


def build_letter_context(v):
    """v: {"slots": [{contract_date, contract_num, address, area, old_code}], new_code, cover_date, qn,
           deadline (dd.mm.yyyy), year (მიმდინარე წელი), new_codes (არასავალდებულო — დაყოფილი ერთეულების სია)}"""
    from georgian import date_dative, deadline_phrase
    strip_e = lambda x: re.sub(r"^\s*[ეE]\s*-\s*", "", num(x)).strip()
    ks = []
    for s in v["slots"]:
        ks.append({"თარიღი": fix_symbols(date_dative(parse_date(s["contract_date"]))),
                   "ნომერი": fix_symbols(strip_e(s["contract_num"])),
                   "მისამართი": fix_symbols((s["address"] or "").strip()),
                   "ფართობი": fix_symbols(area(s["area"])),
                   "კოდი": fix_symbols(num(s["old_code"]))})
    first = ks[0] if ks else {}
    codes = [fix_symbols(num(c)) for c in (v.get("new_codes") or []) if num(c)]
    ctx = {
        "კონფიგურაციები": ks,
        "ხელშეკრულების_თარიღი": first.get("თარიღი", ""),
        "ხელშეკრულების_ნომერი": first.get("ნომერი", ""),
        "მისამართი": first.get("მისამართი", ""),
        "ფართობი": first.get("ფართობი", ""),
        "ძველი_კოდი": first.get("კოდი", ""),
        "ახალი_კოდი": fix_symbols(num(v["new_code"])),
        # დაყოფა (გაერთიანებული ნაკვეთი რამდენიმე ერთეულად დაიყო): „X, №Y და №Z“ — პირველი „№“ შაბლონშია
        "დაყოფა": len(codes) > 1,
        "ახალი_კოდები": join_codes(codes),
        "განცხადების_თარიღი": fix_symbols(date_dative(parse_date(v.get("cover_date")))),
        "განცხადების_ნომერი": fix_symbols(num(v.get("qn"))),
        "ვადა": deadline_phrase(parse_date(v["deadline"]), v["year"]),
    }
    return ctx


def render_letter(template_path, out_path, values):
    ctx = build_letter_context(values)
    try:
        tpl = DocxTemplate(template_path)
        tpl.render(ctx, autoescape=True)
    except Exception as e:
        raise TemplateError(str(e)) from e
    tpl.save(out_path)
    _safe_bold(out_path)
    return out_path


# ---------------------------------------------------------------- წერილი განმცხადებელს (ბრძანების გაგზავნა)
def build_send_context(v):
    """v: {"apps": [(თარიღი dd.mm.yyyy, QN…)] — პირველი ძირითადია, დანარჩენი „და …“-თი ემატება,
           order_date (dd.mm.yyyy), order_num (ბ61.01263234)}"""
    apps = [(d, q) for d, q in v.get("apps", []) if (d or q)]
    first = apps[0] if apps else ("", "")
    item = lambda d, q: {"თარიღი": fix_symbols(date_long(parse_date(d))), "ნომერი": fix_symbols(num(q))}
    return {
        "განცხადების_თარიღი": item(*first)["თარიღი"],
        "განცხადების_ნომერი": item(*first)["ნომერი"],
        "სხვა_განცხადებები": [item(d, q) for d, q in apps[1:]],
        "ბრძანების_თარიღი": fix_symbols(date_long(parse_date(v.get("order_date")))),
        "ბრძანების_ნომერი": fix_symbols(num(v.get("order_num"))),
    }


def render_send(template_path, out_path, values):
    ctx = build_send_context(values)
    try:
        tpl = DocxTemplate(template_path)
        tpl.render(ctx, autoescape=True)
    except Exception as e:
        raise TemplateError(str(e)) from e
    tpl.save(out_path)
    _safe_bold(out_path)
    return out_path


def send_text(template_path, values):
    """წერილის ტექსტი docflow-ის კომენტარისთვის — იმავე (მომხმარებლის) შაბლონიდან, რომლითაც
    Word-ის წერილი იქმნება, რომ ორივე ერთნაირი იყოს. ცარიელი აბზაცები გამოტოვებულია."""
    import tempfile
    from docx import Document
    fd, tmp = tempfile.mkstemp(suffix=".docx"); os.close(fd)
    try:
        render_send(template_path, tmp, values)
        paras = [p.text.strip() for p in Document(tmp).paragraphs]
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass
    return "\n".join(p for p in paras if p)


# ---------------------------------------------------------------- ბრძანება: მხარის ჩანაცვლება (სარგებლობა)
def person_case(name, pid, case="gen"):
    """„იანა პოტაპოვას (პ.ნ.: 01008004946)“ — case: gen (ნათესაობითი), nom (სახელობითი), dat (მიცემითი)."""
    from georgian import dative_name
    name = re.sub(r"\s+", " ", (name or "").strip())
    pid = re.sub(r"\D", "", pid or "")
    if not name:
        return ""
    if case == "gen":
        s = genitive_name(name)
    elif case == "dat":
        s = dative_name(name)
    else:
        from georgian import is_org, org_quote
        s = org_quote(name) if is_org(name) else name
    return f"{s} ({id_label(pid)}: {pid})" if pid else s


def swap_address(a):
    """„ქ. თბილისში, …“ → „ქალაქ თბილისში, …“ (ბრძანებაში ქალაქი სრულად იწერება — როგორც ნიმუშში)."""
    a = (a or "").strip()
    return re.sub(r"^ქ\.\s*თბილისში\s*,", "ქალაქ თბილისში,", a)


def build_swap_context(v):
    """v: {contract_date, contract_num, address, code, role („მოიჯარედ“), cur_name, cur_id, new_name, new_id,
           apps: [(თარიღი, ნომერი)] — პირველი ძირითადია}"""
    apps = [(d, q) for d, q in v.get("apps", []) if (d or q)]
    first = apps[0] if apps else ("", "")
    item = lambda d, q: {"თარიღი": fix_symbols(date_long(parse_date(d))), "ნომერი": fix_symbols(num(q))}
    return {
        "მისამართი": fix_symbols(swap_address(v.get("address"))),
        "საკადასტრო_კოდი": fix_symbols(num(v.get("code"))),
        "ხელშეკრულების_თარიღი": fix_symbols(date_long(parse_date(v.get("contract_date")))),
        "ხელშეკრულების_ნომერი": fix_symbols(num(v.get("contract_num"))),
        "მხარის_სტატუსი": (v.get("role") or "").strip(),
        # პირები fix_symbols-ზე არ გადის (სახელში „N“/ბრჭყალები არ შეიცვალოს) — პ.ნ./ს.ნ. აქვე სწორად იწერება
        "ამჟამინდელი_მოსარგებლე": person_case(v.get("cur_name"), v.get("cur_id"), "gen"),
        "მომავალი_მოსარგებლე": person_case(v.get("new_name"), v.get("new_id"), "gen"),
        # „ასევე, X-ისა (პ.ნ.: …) და Y-ის (პ.ნ.: …) … განცხადების“ — „და“-ს წინ „-ისა“
        "მხარეები": persons_phrase([(v.get("cur_name"), v.get("cur_id")), (v.get("new_name"), v.get("new_id"))]),
        "მომავალი_მოსარგებლე_სახ": person_case(v.get("new_name"), v.get("new_id"), "nom"),
        "მომავალი_მოსარგებლე_მიც": person_case(v.get("new_name"), v.get("new_id"), "dat"),
        "განცხადების_თარიღი": item(*first)["თარიღი"],
        "განცხადების_ნომერი": item(*first)["ნომერი"],
        "სხვა_განცხადებები": [item(d, q) for d, q in apps[1:]],
    }


def render_swap(template_path, out_path, values):
    ctx = build_swap_context(values)
    try:
        tpl = DocxTemplate(template_path)
        tpl.render(ctx, autoescape=True)
    except Exception as e:
        raise TemplateError(str(e)) from e
    tpl.save(out_path)
    _safe_bold(out_path)
    return out_path


def _safe_bold(path):
    """მუქი შრიფტი დამატებითი შეხებაა: თუ რამე ვერ გამოვიდა, დოკუმენტი მაინც შენახულია —
    შეცდომის ფანჯარა არ უნდა ამოვარდეს (ადრე ამოვარდებოდა, თუმცა ფაილი უკვე შექმნილი იყო)."""
    try:
        bold_defined_terms(path)
    except PermissionError:
        raise
    except Exception:
        pass


# ---------------------------------------------------------------- „(შემდგომში: …)“ — ტერმინი მუქად
_TERM = re.compile(r"\((?:შემდგომში|შემდგომ)\s*:\s*([^()]+?)\s*\)")


def _bold_range(p, s, e):
    import copy
    from docx.text.run import Run
    pos = 0
    for r in list(p.runs):
        t = r.text
        a, b = pos, pos + len(t)
        pos = b
        if b <= s or a >= e or not t:
            continue
        i1, i2 = max(s, a) - a, min(e, b) - a
        pre, mid, post = t[:i1], t[i1:i2], t[i2:]
        orig = copy.deepcopy(r._r)
        if pre:
            el = copy.deepcopy(orig); r._r.addprevious(el); Run(el, p).text = pre
        if post:
            el = copy.deepcopy(orig); r._r.addnext(el); Run(el, p).text = post
        r.text = mid
        r.bold = True


def bold_defined_terms(path):
    """„(შემდგომში: სააგენტო)“ → სიტყვა „სააგენტო“ მუქი შრიფტით (ფრჩხილები და „შემდგომში:“ — ჩვეულებრივი)."""
    import docx
    d = docx.Document(path)
    paras = list(d.paragraphs)
    for t in d.tables:
        for row in t.rows:
            for c in row.cells:
                paras += c.paragraphs
    changed = False
    for p in paras:
        text = "".join(r.text for r in p.runs)
        spans = [(m.start(1), m.end(1)) for m in _TERM.finditer(text)]
        for s, e in reversed(spans):
            _bold_range(p, s, e); changed = True
    if changed:
        d.save(path)
