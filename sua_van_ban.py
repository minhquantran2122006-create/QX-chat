"""Sửa tệp Word (.docx) ngay trong app: tự sửa các lỗi đã chọn và nhận chữ người dùng sửa tay, giữ nguyên định dạng, bảng, ảnh.

Thao tác sửa do van_ban.py đưa ra:
    ("doan", đoạn, từ, đến, chữ mới)     thay một khúc chữ trong đoạn
    ("chu", đoạn, chữ sai, chữ đúng)      tìm chữ sai trong đoạn rồi thay
    ("them", đoạn, chữ)                   thêm một đoạn mới ngay sau, cùng kiểu
    ("kieu", đoạn, {size, b, i, align, first, line})    đổi định dạng cả đoạn
    ("dau", đoạn, chữ)                    in đậm mấy chữ đầu đoạn
    ("trang", {top, bottom, left, right, a4}), ("phong",), ("mau",)    lề, khổ giấy, phông, màu của cả văn bản
"""
import copy, difflib, io, re, threading, zipfile
from xml.etree import ElementTree as ET

import van_ban as vb

W = vb.W
XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
MAX_EDIT = 200_000
NS_LOCK = threading.Lock()       # ElementTree dùng chung một bảng tiền tố cho cả chương trình
R_ORDER = "rStyle rFonts b bCs i iCs caps smallCaps strike dstrike outline shadow emboss imprint noProof snapToGrid vanish webHidden color spacing w kern position sz szCs highlight u effect bdr shd fitText vertAlign rtl cs em lang eastAsianLayout specVanish oMath".split()
P_ORDER = "pStyle keepNext keepLines pageBreakBefore framePr widowControl numPr suppressLineNumbers pBdr shd tabs suppressAutoHyphens kinsoku wordWrap overflowPunct topLinePunct autoSpaceDE autoSpaceDN bidi adjustRightInd snapToGrid spacing ind contextualSpacing mirrorIndents suppressOverlap jc textDirection textAlignment textboxTightWrap outlineLvl divId cnfStyle rPr sectPr pPrChange".split()

def prop(parent, name, order):
    """Lấy (hoặc tạo đúng thứ tự Word yêu cầu) một thẻ định dạng."""
    node = parent.find(W + name)
    if node is None:
        node = ET.Element(W + name)
        rank = order.index(name)
        at = next((k for k, c in enumerate(parent) if c.tag.startswith(W) and c.tag[len(W):] in order and order.index(c.tag[len(W):]) > rank), len(parent))
        parent.insert(at, node)
    return node

def first_child(parent, name):
    node = parent.find(W + name)
    if node is None:
        node = ET.Element(W + name)
        parent.insert(0, node)
    return node

# ---------- Chữ trong đoạn ----------
INLINE = tuple(W + t for t in ("hyperlink", "ins", "smartTag", "sdt", "sdtContent", "fldSimple", "customXml"))
TEXTY = {W + "t", W + "tab", W + "br", W + "cr", W + "noBreakHyphen"}

def atoms_of(p):
    """Mỗi chữ của đoạn: [chữ, thẻ w:r chứa nó, thẻ gốc nếu là tab/xuống dòng]. Cùng cách đếm với van_ban.read_docx."""
    out, depth = [], [0, False]
    def inline(node):
        for r in node:
            if r.tag == W + "r":
                for t in r:
                    if t.tag == W + "fldChar":
                        kind = t.get(W + "fldCharType")
                        depth[0] += (kind == "begin") - (kind == "end")
                        depth[1] = kind == "begin" or depth[1] and kind != "separate" and depth[0] > 0
                    elif t.tag == W + "t" and not depth[1]:
                        out.extend([ch, r, None] for ch in t.text or "")
                    elif t.tag == W + "tab":
                        out.append(["\t", r, t])
                    elif t.tag in (W + "br", W + "cr"):
                        out.append(["\n", r, t])
                    elif t.tag == W + "noBreakHyphen":
                        out.append(["-", r, t])
            elif r.tag in INLINE:
                inline(r)
    inline(p)
    return out

def fill_run(run, atoms):
    """Ghi lại phần chữ của một w:r, giữ nguyên định dạng và ảnh trong đó."""
    old = [c for c in run if c.tag in TEXTY]
    at = list(run).index(old[0]) if old else len(run)
    for c in old:
        run.remove(c)
    new, text = [], ""
    def flush():
        nonlocal text
        if text:
            t = ET.Element(W + "t")
            t.text = text
            t.set(XML_SPACE, "preserve")
            new.append(t)
            text = ""
    for ch, _, node in atoms:
        if node is not None or ch in "\t\n":
            flush()
            new.append(node if node is not None else ET.Element(W + ("tab" if ch == "\t" else "br")))
        else:
            text += ch
    flush()
    for k, node in enumerate(new):
        run.insert(at + k, node)

def pieces(old, new):
    """So theo từng từ: các khúc (từ, đến, chữ mới) khác nhau giữa hai câu."""
    a, b = re.findall(r"\w+|\W", old), re.findall(r"\w+|\W", new)
    spot, n = [0], 0
    for t in a:
        n += len(t)
        spot.append(n)
    return [(spot[i1], spot[i2], "".join(b[j1:j2])) for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes() if tag != "equal"]

def set_text(p, new, parents):
    """Đổi chữ của đoạn p thành new. Chữ mới lấy định dạng của chữ bị thay; xuống dòng mới thành đoạn mới. Trả về các đoạn được thêm."""
    atoms = atoms_of(p)
    old = "".join(a[0] for a in atoms)
    if old == new:
        return []
    if not atoms:                          # đoạn trống: tạo một w:r mới
        run = ET.SubElement(p, W + "r")
        mark = p.find(f"{W}pPr/{W}rPr")
        if mark is not None:
            run.append(copy.deepcopy(mark))
        atoms = [["", run, None]]
    out, pos, touched = [], 0, set()
    for a, b, text in pieces(old, new):
        out += atoms[pos:a]
        host = atoms[a] if a < b else atoms[a - 1] if a else atoms[0]
        touched.update(id(x[1]) for x in atoms[a:b])
        touched.add(id(host[1]))
        out += [[ch, host[1], "moi" if ch == "\n" else None] for ch in text]
        pos = b
    out += [x for x in atoms[pos:] if x[0]]
    parts, cur = [], []                     # tách tại các chỗ người dùng xuống dòng
    for x in out:
        if x[2] == "moi":
            parts.append(cur)
            cur = []
        else:
            cur.append(x)
    parts.append(cur)
    moved = {id(x[1]) for part in parts[1:] for x in part}
    runs = {id(x[1]): x[1] for x in atoms}
    for key, run in runs.items():
        if key in touched or key in moved:
            fill_run(run, [x for x in parts[0] if x[1] is run])
    added, after = [], p
    for part in parts[1:]:
        q = ET.Element(W + "p")
        ppr = p.find(W + "pPr")
        if ppr is not None:
            ppr = copy.deepcopy(ppr)
            for tag in ("sectPr", "pPrChange"):
                for node in ppr.findall(W + tag):
                    ppr.remove(node)
            q.append(ppr)
        k = 0
        while k < len(part):
            j = k
            while j < len(part) and part[j][1] is part[k][1]:
                j += 1
            run = ET.SubElement(q, W + "r")
            look = part[k][1].find(W + "rPr")
            if look is not None:
                run.append(copy.deepcopy(look))
            fill_run(run, part[k:j])
            k = j
        box = parents[after]
        box.insert(list(box).index(after) + 1, q)
        parents[q] = box
        added.append(q)
        after = q
    return added

def drop(p, parents):
    """Xóa hẳn đoạn bị xóa hết chữ; giữ lại nếu nó là đoạn duy nhất trong ô bảng, hoặc chứa ảnh, ngắt phần."""
    box = parents.get(p)
    busy = any(n.tag == W + "sectPr" or n.tag.rsplit("}", 1)[-1] in ("drawing", "pict", "object", "AlternateContent", "fldChar") for n in p.iter())
    if box is not None and not busy and sum(c.tag == W + "p" for c in box) > 1 and list(box)[-1] is not p:
        box.remove(p)

# ---------- Định dạng ----------
def set_look(p, fmt):
    ppr = first_child(p, "pPr") if any(k in fmt for k in ("align", "first", "line")) else None
    if "align" in fmt:
        prop(ppr, "jc", P_ORDER).set(W + "val", fmt["align"])
    if "first" in fmt:
        ind = prop(ppr, "ind", P_ORDER)
        for k in ("hanging", "firstLineChars", "hangingChars"):
            ind.attrib.pop(W + k, None)
        ind.set(W + "firstLine", str(fmt["first"]))
    if "line" in fmt:
        gap = prop(ppr, "spacing", P_ORDER)
        gap.set(W + "line", str(int(fmt["line"] * 240)))
        gap.set(W + "lineRule", "auto")
    if any(k in fmt for k in ("size", "b", "i")):
        for run in {id(a[1]): a[1] for a in atoms_of(p)}.values():
            run_look(run, fmt)

def run_look(run, fmt):
    rpr = first_child(run, "rPr")
    for key in ("b", "i"):
        if key in fmt:
            for name in (key, key + "Cs"):
                node = prop(rpr, name, R_ORDER)
                node.attrib.clear()
                if not fmt[key]:
                    node.set(W + "val", "0")
    if "size" in fmt:
        for name in ("sz", "szCs"):
            prop(rpr, name, R_ORDER).set(W + "val", str(int(fmt["size"] * 2)))

def bold_lead(p, words):
    """In đậm mấy chữ đầu đoạn, ví dụ "Điều 1."."""
    atoms, text = atoms_of(p), "".join(a[0] for a in atoms_of(p))
    m = re.match(r"\s*" + flexible(words) + r"\s*[.:]?", text)
    if not m:
        return
    parents = {c: n for n in p.iter() for c in n}
    for run in {id(a[1]): a[1] for a in atoms[:m.end()]}.values():
        mine = [k for k, a in enumerate(atoms) if a[1] is run]
        inside = [atoms[k] for k in mine if k < m.end()]
        rest = [atoms[k] for k in mine if k >= m.end()]
        if rest:                              # tách w:r làm hai: phần đầu đậm, phần sau giữ nguyên
            tail = copy.deepcopy(run)
            for c in [c for c in tail if c.tag != W + "rPr"]:
                tail.remove(c)
            fill_run(tail, rest)
            box = parents[run]
            box.insert(list(box).index(run) + 1, tail)
            fill_run(run, inside)
        run_look(run, {"b": True})

def set_page(tree, want):
    mm = lambda v: str(round(v * 1440 / 25.4))
    for s in tree.iter(W + "sectPr"):
        size, mar = s.find(W + "pgSz"), s.find(W + "pgMar")
        if want.get("a4") and size is not None:
            wide = vb.number(size.get(W + "w")) > vb.number(size.get(W + "h"))
            size.set(W + "w", "16838" if wide else "11906")
            size.set(W + "h", "11906" if wide else "16838")
            size.attrib.pop(W + "code", None)
        for k in ("top", "bottom", "left", "right"):
            if k in want and mar is not None:
                mar.set(W + k, mm(want[k]))

def set_font(tree):
    for run in tree.iter(W + "r"):
        if not any(c.tag == W + "t" for c in run):
            continue
        fonts = prop(first_child(run, "rPr"), "rFonts", R_ORDER)
        if re.search(r"wingdings|symbol|webdings", fonts.get(W + "ascii") or "", re.I):
            continue
        fonts.attrib.clear()
        for k in ("ascii", "hAnsi", "cs", "eastAsia"):
            fonts.set(W + k, "Times New Roman")

def set_black(tree):
    for run in tree.iter(W + "r"):
        if any(c.tag == W + "t" for c in run):
            node = prop(first_child(run, "rPr"), "color", R_ORDER)
            node.attrib.clear()
            node.set(W + "val", "auto")

# ---------- Ghép lại ----------
def flexible(s):
    return r"\s+".join(re.escape(w) for w in s.split())

def new_texts(paras, issues, picked):
    """Chữ mới của từng đoạn sau khi áp dụng các lỗi được chọn: {đoạn: chữ}, và các đoạn thêm mới {đoạn: [chữ]}."""
    spans, extra, by = {}, {}, {x.i: x for x in paras}
    for k in picked:
        for op in issues[k]["ops"]:
            if op[0] == "them":
                extra.setdefault(op[1], []).append(op[2])
            if op[0] not in ("doan", "chu") or op[1] not in by:
                continue
            text = vb.tidy_text(by[op[1]].text)
            if op[0] == "doan":
                a, b, fix = op[2:]
            elif not op[2]:
                a, b, fix = 0, 0, ""            # chỉ cần chuẩn hóa mã chữ
            else:
                m = re.search(flexible(vb.tidy_text(op[2])), text)
                if not m:
                    continue
                a, b, fix = m.start(), m.end(), op[3]
                while a < b and fix and text[a] == fix[0]:            # chỉ thay đúng khúc khác nhau
                    a, fix = a + 1, fix[1:]
                while a < b and fix and text[b - 1] == fix[-1]:
                    b, fix = b - 1, fix[:-1]
            spans.setdefault(op[1], []).append((a, b, fix))
    out = {}
    for i, marks in spans.items():
        text, last = vb.tidy_text(by[i].text), len(by[i].text) + 1
        for a, b, fix in sorted(set(marks), key=lambda m: (-m[1], -m[0])):
            if b <= last and (a, b, fix) != (0, 0, ""):
                text, last = text[:a] + fix + text[b:], a
        out[i] = text
    return out, extra

def picks(ids, issues):
    return sorted({k for k in ids if isinstance(k, int) and not isinstance(k, bool) and 0 <= k < len(issues)}) if isinstance(ids, list) else []

def preview_text(raw, ids):
    """Chữ dán vào: trả về nội dung sau khi tự sửa."""
    paras = vb.from_text(raw)
    whole = [x.text for x in paras]
    issues = vb.analyse(paras)["loi"]
    done, extra = new_texts(paras, issues, picks(ids, issues))
    return "\n".join("\n".join([done.get(i, t), *extra.get(i, [])]) for i, t in enumerate(whole))

def open_docx(raw):
    if raw[:4] != b"PK\x03\x04":
        raise vb.DocError("Chỉ sửa được tệp .docx. Hãy mở tệp này bằng Word rồi lưu lại thành .docx")
    keep = {}
    try:
        paras, page = vb.read_docx(raw, keep)
    except RecursionError as e:
        raise vb.DocError("Tệp Word có cấu trúc lạ, không sửa được") from e
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        if any(n.startswith("_xmlsignatures/") for n in z.namelist()):
            raise vb.DocError("Văn bản đã ký số. Sửa nội dung sẽ làm mất hiệu lực chữ ký, nên app không sửa tệp này")
    return paras, page, keep["tree"]

def preview(raw, ids):
    """Danh sách đoạn để sửa trên màn hình (chữ gốc, chữ sau khi tự sửa) và các lỗi còn lại sau khi tự sửa."""
    paras, page, _ = open_docx(raw)
    whole = {x.i: x.text for x in paras}
    if sum(map(len, whole.values())) > vb.MAX_TEXT:
        raise vb.DocError("Văn bản quá dài để sửa trong app")
    issues = vb.analyse(paras, page)["loi"]
    done, extra = new_texts([x for x in paras if x.flat], issues, picks(ids, issues))
    show = lambda x: "".join(r[0] for r in x.runs)
    look = {}
    for k in picks(ids, issues):
        for op in issues[k]["ops"]:
            if op[0] == "kieu":
                look.setdefault(op[1], {}).update(op[2])
    left = vb.check(*vb.read_docx(apply(raw, ids, {})))["loi"]
    return {"con": left, "doan": [{"i": x.i, "cu": show(x), "moi": "\n".join([done.get(x.i, show(x)), *extra.get(x.i, [])]), "dam": bool(look.get(x.i, {}).get("b", x.main(3))), "nghieng": bool(look.get(x.i, {}).get("i", x.main(4))),
             "can": look.get(x.i, {}).get("align") or x.align or "left", "o": x.cell is not None} for x in paras if show(x).strip()]}

def apply(raw, ids, texts):
    """Tạo tệp .docx mới. ids = các lỗi tự sửa; texts = {đoạn: chữ cuối cùng} (chữ người dùng thấy và đã sửa trên màn hình)."""
    paras, page, tree = open_docx(raw)
    total = 0
    clean = {}
    for k, v in (texts.items() if isinstance(texts, dict) else ()):
        if not (str(k).isdigit() and int(k) < len(paras) and isinstance(v, str)):
            raise vb.DocError("Dữ liệu sửa không hợp lệ")
        clean[int(k)] = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff\ud800-\udfff]", "", v.replace("\r\n", "\n").replace("\r", "\n"))
        total += len(v)
    if total > MAX_EDIT * 2:
        raise vb.DocError("Phần sửa quá dài")
    issues = vb.analyse(paras, page)["loi"]
    chosen = picks(ids, issues)
    auto, extra = new_texts([x for x in paras if x.flat], issues, chosen)
    for i, more in extra.items():
        auto[i] = "\n".join([auto.get(i, "".join(a[0] for a in atoms_of(paras[i].el))), *more])
    parents = {c: n for n in tree.iter() for c in n}
    # định dạng trước, chữ sau: đoạn mới tách ra sẽ mang luôn định dạng đã sửa
    for k in chosen:
        for op in issues[k]["ops"]:
            if op[0] == "kieu":
                set_look(paras[op[1]].el, op[2])
            elif op[0] == "trang":
                set_page(tree, op[1])
    if any(op[0] == "phong" for k in chosen for op in issues[k]["ops"]):
        set_font(tree)
    if any(op[0] == "mau" for k in chosen for op in issues[k]["ops"]):
        set_black(tree)
    for i, text in {**auto, **clean}.items():
        p = paras[i].el
        if text.strip() or not "".join(a[0] for a in atoms_of(p)).strip():
            set_text(p, text, parents)
        else:
            set_text(p, "", parents)
            drop(p, parents)
    for k in chosen:
        for op in issues[k]["ops"]:
            if op[0] == "dau":
                bold_lead(paras[op[1]].el, op[2].rstrip(".:-)/") )
    return save(raw, tree)

def save(raw, tree):
    """Ghi word/document.xml mới, mọi phần khác của tệp giữ nguyên từng byte."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw)) as src, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        xml = src.read("word/document.xml")
        spaces = {}
        for _, (prefix, uri) in ET.iterparse(io.BytesIO(xml), events=("start-ns",)):
            spaces.setdefault(prefix, uri)
        with NS_LOCK:
            for prefix, uri in spaces.items():
                if prefix:
                    try:
                        ET.register_namespace(prefix, uri)
                    except ValueError:
                        pass                     # tiền tố kiểu ns0: ElementTree tự đặt
            body = ET.tostring(tree, encoding="unicode")
        root = re.match(r"<[^>]+>", body)[0]      # Word đòi khai báo đủ các tiền tố nhắc tới trong mc:Ignorable
        missing = "".join(f' xmlns:{p}="{u}"' for p, u in spaces.items() if p and f"xmlns:{p}=" not in root)
        body = root[:-1] + missing + ">" + body[len(root):]
        fresh = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n' + body).encode("utf-8")
        size = 0
        for info in src.infolist():
            data = fresh if info.filename == "word/document.xml" else src.read(info)
            size += len(data)
            if size > 200 * 1024 * 1024:
                raise vb.DocError("Tệp quá lớn để sửa")
            dst.writestr(info, data, compress_type=info.compress_type if info.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED) else zipfile.ZIP_DEFLATED)
    return out.getvalue()
