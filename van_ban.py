"""Kiểm tra văn bản hành chính: đọc .docx, .doc hoặc chữ dán vào, rồi soát chính tả, viết hoa và thể thức.

Thể thức theo Phụ lục I Nghị định số 30/2020/NĐ-CP ngày 05/3/2020 của Chính phủ về công tác văn thư.
Mọi việc chạy ngay trên máy chủ của app, không gửi nội dung ra ngoài.
"""
import io, re, struct, unicodedata, zipfile
from collections import Counter
from datetime import date
from xml.etree import ElementTree as ET

import chinh_ta as ct

PL1 = "Nghị định 30/2020/NĐ-CP, Phụ lục I, "
MAX_XML, MAX_TEXT, MAX_ISSUES = 12 * 1024 * 1024, 300_000, 300
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

class DocError(Exception):
    pass

class Para:
    """Một đoạn văn. runs = [(chữ, phông, cỡ, đậm, nghiêng, màu)]; cell = ô bảng chứa đoạn (None nếu nằm ngoài bảng)."""
    def __init__(self, text="", runs=(), cell=None, **fmt):
        self.runs, self.cell, self.i, self.el, self.cut = list(runs), cell, 0, None, False
        self.text = text or "".join(r[0] for r in self.runs)
        self.align, self.first, self.line, self.num = (fmt.get(k) for k in ("align", "first", "line", "num"))
        self.flat = re.sub(r"\s+", " ", self.text).strip()

    def main(self, k):
        """Giá trị chiếm nhiều chữ nhất trong đoạn: k = 1 phông, 2 cỡ, 3 đậm, 4 nghiêng."""
        c = Counter()
        for r in self.runs:
            c[r[k]] += len(r[0].strip())
        return c.most_common(1)[0][0] if c else None

# ---------- Đọc .docx ----------
def read_xml(z, name):
    try:
        info = z.getinfo(name)
    except KeyError:
        return None
    if info.file_size > MAX_XML:
        raise DocError("Tệp quá lớn để kiểm tra")
    raw = z.read(info)
    if b"<!DOCTYPE" in raw or b"<!ENTITY" in raw:
        raise DocError("Tệp Word có nội dung lạ, không kiểm tra được")
    return ET.fromstring(raw)

def on(node):
    return node.get(W + "val", "1") not in ("0", "false", "off", "none")

def run_props(rpr, fonts):
    """Đọc phông, cỡ, đậm, nghiêng, màu của một khối định dạng chữ (chỉ những mục có khai báo)."""
    out = {}
    if rpr is None:
        return out
    f = rpr.find(W + "rFonts")
    if f is not None:
        theme = f.get(W + "asciiTheme") or f.get(W + "hAnsiTheme")
        name = fonts.get("major" if theme.startswith("major") else "minor") if theme else f.get(W + "ascii") or f.get(W + "hAnsi")
        if name:
            out["font"] = name
    for tag, key in (("b", "b"), ("i", "i")):
        node = rpr.find(W + tag)
        if node is not None:
            out[key] = on(node)
    node = rpr.find(W + "sz")
    if node is not None and (node.get(W + "val") or "").isdigit():
        out["size"] = int(node.get(W + "val")) / 2
    node = rpr.find(W + "color")
    if node is not None:
        out["color"] = (node.get(W + "val") or "auto").lower()
    node = rpr.find(W + "vanish")
    if node is not None:
        out["hidden"] = on(node)
    return out

def number(value):
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return 0

def para_props(ppr):
    out = {}
    if ppr is None:
        return out
    node = ppr.find(W + "jc")
    if node is not None:
        out["align"] = {"start": "left", "end": "right", "distribute": "both"}.get(node.get(W + "val"), node.get(W + "val"))
    node = ppr.find(W + "ind")
    if node is not None:
        if node.get(W + "firstLine") is not None or node.get(W + "hanging") is not None:
            out["first"] = number(node.get(W + "firstLine")) - number(node.get(W + "hanging"))
    node = ppr.find(W + "spacing")
    if node is not None and node.get(W + "line"):
        rule = node.get(W + "lineRule", "auto")
        out["line"] = number(node.get(W + "line")) / 240 if rule == "auto" else None
    node = ppr.find(W + "numPr")
    if node is not None:
        nid = node.find(W + "numId")
        out["num"] = nid is None or nid.get(W + "val") != "0"
    return out

def read_docx(raw, keep=None):
    """keep = {}: ghi lại cây XML gốc vào keep["tree"] để sửa rồi lưu lại."""
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
        body = read_xml(z, "word/document.xml")
        if body is None:
            raise DocError("Đây không phải tệp Word (.docx) hợp lệ")
        styles_xml, theme = read_xml(z, "word/styles.xml"), read_xml(z, "word/theme/theme1.xml")
        extra = {n: read_xml(z, n) for n in z.namelist()[:3000] if re.fullmatch(r"word/(?:header|footer)\d?\.xml", n)}
        app = read_xml(z, "docProps/app.xml")
    except (zipfile.BadZipFile, ET.ParseError, RuntimeError, NotImplementedError, EOFError, OSError, ValueError) as e:
        raise DocError("Không đọc được tệp Word này (tệp hỏng hoặc có mật khẩu)") from e
    fonts, a = {}, "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    if theme is not None:
        for kind in ("major", "minor"):
            node = theme.find(f".//{a}{kind}Font/{a}latin")
            if node is not None:
                fonts[kind] = node.get("typeface")
    base_r, base_p, styles, default = {"font": "Times New Roman", "size": 10.0, "b": False, "i": False, "color": "auto"}, {}, {}, None
    if styles_xml is not None:
        node = styles_xml.find(f"{W}docDefaults/{W}rPrDefault/{W}rPr")
        base_r.update(run_props(node, fonts))
        base_p.update(para_props(styles_xml.find(f"{W}docDefaults/{W}pPrDefault/{W}pPr")))
        for s in styles_xml.findall(W + "style"):
            parent = s.find(W + "basedOn")
            styles[s.get(W + "styleId")] = (parent.get(W + "val") if parent is not None else None, run_props(s.find(W + "rPr"), fonts), para_props(s.find(W + "pPr")))
            if s.get(W + "type") == "paragraph" and s.get(W + "default") in ("1", "true"):
                default = s.get(W + "styleId")
    memo = {}
    def style(sid):
        if sid not in memo:
            chain, seen = [], set()
            while sid in styles and sid not in seen:
                seen.add(sid)
                chain.append(styles[sid])
                sid = styles[sid][0]
            r, p = {}, {}
            for _, rr, pp in reversed(chain):
                r.update(rr)
                p.update(pp)
            memo[next(iter(seen), sid)] = (r, p)
            return r, p
        return memo[sid]
    paras = []
    def walk(node, cell):
        for child in node:
            tag = child.tag
            if tag == W + "p":
                add_para(child, cell)
            elif tag == W + "tbl":
                for y, row in enumerate(child.iter(W + "tr")):
                    for x, tc in enumerate(row.findall(W + "tc")):
                        walk(tc, (len(paras), id(child), y, x))
            elif tag in (W + "sdt", W + "sdtContent", W + "ins", W + "customXml"):
                walk(child, cell)
    def add_para(p, cell):
        ppr = p.find(W + "pPr")
        sid = default
        if ppr is not None and ppr.find(W + "pStyle") is not None:
            sid = ppr.find(W + "pStyle").get(W + "val")
        sr, sp = style(sid) if sid else ({}, {})
        fmt = {**base_p, **sp, **para_props(ppr)}
        rbase = {**base_r, **sr}
        runs, boxes, depth = [], [], [0, False]
        def inline(node):
            for r in node:
                if r.tag == W + "r":
                    rpr = r.find(W + "rPr")
                    look = dict(rbase)
                    if rpr is not None:
                        if rpr.find(W + "rStyle") is not None:
                            look.update(style(rpr.find(W + "rStyle").get(W + "val"))[0])
                        look.update(run_props(rpr, fonts))
                    text = ""
                    for t in r:
                        if t.tag == W + "fldChar":
                            kind = t.get(W + "fldCharType")
                            depth[0] += (kind == "begin") - (kind == "end")
                            depth[1] = kind == "begin" or depth[1] and kind != "separate" and depth[0] > 0
                        elif t.tag == W + "t" and not depth[1]:
                            text += t.text or ""
                        elif t.tag == W + "tab":
                            text += "\t"
                        elif t.tag in (W + "br", W + "cr"):
                            text += "\n"
                        elif t.tag == W + "noBreakHyphen":
                            text += "-"
                        elif t.tag not in (W + "rPr", W + "instrText", W + "delText"):
                            boxes.extend(find_boxes(t))
                    if text and not look.get("hidden"):
                        runs.append((text, look["font"], look["size"], look["b"], look["i"], look["color"]))
                elif r.tag in (W + "hyperlink", W + "ins", W + "smartTag", W + "sdt", W + "sdtContent", W + "fldSimple", W + "customXml"):
                    inline(r)
        inline(p)
        paras.append(Para(runs=runs, cell=cell, **fmt))
        paras[-1].el = p
        for box in boxes:
            walk(box, ("box", id(box), 0, 0))
    def find_boxes(node):
        if node.tag.endswith("}Fallback"):
            return []
        if node.tag == W + "txbxContent":
            return [node]
        return [b for c in node for b in find_boxes(c)]
    root = body.find(W + "body")
    walk(root if root is not None else body, None)
    for i, x in enumerate(paras):
        x.i = i
    if keep is not None:
        keep["tree"] = body
    pages = [s for s in body.iter(W + "sectPr")]
    has_page = lambda x: x is not None and any("PAGE" in (n.text or n.get(W + "instr") or "").upper().replace("NUMPAGES", "") for n in x.iter() if n.tag in (W + "instrText", W + "fldSimple"))
    count = app.find("{http://schemas.openxmlformats.org/officeDocument/2006/extended-properties}Pages") if app is not None else None
    page = {"sections": [], "top": any(has_page(x) for n, x in extra.items() if "header" in n), "bottom": any(has_page(x) for n, x in extra.items() if "footer" in n),
            "first_hidden": any(s.find(W + "titlePg") is not None and on(s.find(W + "titlePg")) for s in pages), "count": number(count.text) if count is not None else 0}
    for s in pages:
        size, mar = s.find(W + "pgSz"), s.find(W + "pgMar")
        if size is not None and mar is not None:
            page["sections"].append({**{k: number(size.get(W + k)) for k in ("w", "h")}, **{k: number(mar.get(W + k)) for k in ("top", "bottom", "left", "right")}})
    return paras, page

# ---------- Đọc .doc (Word 97-2003): chỉ lấy chữ ----------
def read_doc(raw):
    try:
        return doc_text(raw)
    except (struct.error, IndexError, ValueError, OverflowError) as e:
        raise DocError("Không đọc được tệp .doc này. Hãy mở bằng Word rồi lưu lại thành .docx") from e

def doc_text(raw):
    if raw[:8] != b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        raise DocError("Đây không phải tệp .doc của Word")
    u16, u32 = (lambda b, o: struct.unpack_from("<H", b, o)[0]), (lambda b, o: struct.unpack_from("<I", b, o)[0])
    size, mini = 1 << u16(raw, 0x1E), 1 << u16(raw, 0x20)
    if size not in (512, 4096) or mini != 64:
        raise ValueError
    sector = lambda n: raw[(n + 1) * size:(n + 2) * size]
    fat_ids = list(struct.unpack_from("<109I", raw, 0x4C))
    nxt, guard = u32(raw, 0x44), 0
    while nxt < 0xFFFFFFFA and guard < 5000:
        block = struct.unpack(f"<{size // 4}I", sector(nxt))
        fat_ids += block[:-1]
        nxt, guard = block[-1], guard + 1
    fat = []
    for n in fat_ids:
        if n < 0xFFFFFFFA:
            fat += struct.unpack(f"<{size // 4}I", sector(n))
    def chain(n, table):
        out, limit = [], len(table) + 1
        while n < 0xFFFFFFFA and limit:
            out.append(n)
            n, limit = table[n], limit - 1
        return out
    stream = lambda n: b"".join(sector(k) for k in chain(n, fat))
    folder = stream(u32(raw, 0x30))
    entries = {}
    for k in range(0, len(folder) - 127, 128):
        e = folder[k:k + 128]
        name = e[:max(u16(e, 64) - 2, 0)].decode("utf-16-le", "replace")
        entries.setdefault(name, (e[66], u32(e, 116), u32(e, 120)))
    root = next(v for v in entries.values() if v[0] == 5)
    small = stream(root[1])
    minifat = [x for n in chain(u32(raw, 0x3C), fat) for x in struct.unpack(f"<{size // 4}I", sector(n))]
    def open_stream(name):
        if name not in entries:
            raise DocError("Đây không phải tệp .doc của Word")
        _, start, length = entries[name]
        if length < u32(raw, 0x38):
            return b"".join(small[n * mini:(n + 1) * mini] for n in chain(start, minifat))[:length]
        return stream(start)[:length]
    word = open_stream("WordDocument")
    flags = u16(word, 0x0A)
    if flags & 0x0100:
        raise DocError("Tệp Word có mật khẩu, không kiểm tra được")
    table = open_stream("1Table" if flags & 0x0200 else "0Table")
    pos, end = u32(word, 0x01A2), u32(word, 0x01A2) + u32(word, 0x01A6)
    while pos < end and table[pos] == 1:
        pos += 3 + u16(table, pos + 1)
    if table[pos] != 2:
        raise ValueError
    n = (u32(table, pos + 1) - 4) // 12
    cps = struct.unpack_from(f"<{n + 1}I", table, pos + 5)
    left, text = u32(word, 0x4C), []
    if left > 4 * MAX_TEXT:
        raise DocError("Văn bản quá dài để kiểm tra một lần, hãy tách nhỏ")
    for k in range(n):
        length = min(cps[k + 1] - cps[k], left)
        fc = u32(table, pos + 5 + (n + 1) * 4 + k * 8 + 2)
        at = fc & 0x3FFFFFFF
        text.append(word[at // 2:at // 2 + length].decode("cp1252", "replace") if fc & 0x40000000 else word[at:at + length * 2].decode("utf-16-le", "replace"))
        left -= length
        if left <= 0:
            break
    out, codes = [], []
    for ch in "".join(text):        # bỏ mã trường (số trang, liên kết), giữ kết quả hiển thị
        if ch == "\x13":
            codes.append(True)
        elif ch == "\x14" and codes:
            codes[-1] = False
        elif ch == "\x15" and codes:
            codes.pop()
        elif not any(codes):
            out.append({"\x07": "\r", "\x0c": "\r", "\x0b": "\n", "\x1e": "-"}.get(ch, ch if ch >= " " or ch in "\r\t" else ""))
    return [Para(t) for t in "".join(out).replace("\x1f", "").split("\r")]

# ---------- Thể thức ----------
KINDS = {"NGHỊ QUYẾT": "NQ", "QUYẾT ĐỊNH": "QĐ", "CHỈ THỊ": "CT", "QUY CHẾ": "QC", "QUY ĐỊNH": "QyĐ", "THÔNG CÁO": "TC", "THÔNG BÁO": "TB", "HƯỚNG DẪN": "HD", "CHƯƠNG TRÌNH": "CTr",
         "KẾ HOẠCH": "KH", "PHƯƠNG ÁN": "PA", "ĐỀ ÁN": "ĐA", "DỰ ÁN": "DA", "BÁO CÁO": "BC", "BIÊN BẢN": "BB", "TỜ TRÌNH": "TTr", "HỢP ĐỒNG": "HĐ", "CÔNG ĐIỆN": "CĐ", "BẢN GHI NHỚ": "BGN",
         "BẢN THỎA THUẬN": "BTT", "GIẤY ỦY QUYỀN": "GUQ", "GIẤY MỜI": "GM", "GIẤY GIỚI THIỆU": "GGT", "GIẤY NGHỈ PHÉP": "GNP", "PHIẾU GỬI": "PG", "PHIẾU CHUYỂN": "PC", "PHIẾU BÁO": "PB"}
KIND_OF = {v.upper(): k for k, v in KINDS.items()}
QH, TN = "CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM", "Độc lập - Tự do - Hạnh phúc"
same = lambda s: ct.bare(s).upper()

class Check:
    def __init__(self, paras, page):
        self.p, self.page, self.out, self.notes = [x for x in paras if x.flat], page, [], []
        self.styled = page is not None
        self.kind = self.org = ""
        self.head = [x for x in self.p[:30] if len(x.flat) <= 400]

    def bad(self, level, why, basis, wrong="", right="", at=None, ops=()):
        """at = đoạn chứa lỗi: thay wrong bằng right ở đoạn đó là sửa được. ops = các thao tác sửa khác (xem sua_van_ban.py)."""
        ops = list(ops) + ([("chu", at.i, wrong, right)] if at is not None and wrong and right else [])
        self.out.append({"ops": ops, "nhom": "the-thuc", "muc": level, "sai": wrong[:160], "dung": right, "ly_do": why, "can_cu": PL1 + basis if basis else "", "truoc": "", "sau": ""})

    def look(self, para, name, basis, sizes, bold=None, italic=None, center=False):
        """Đối chiếu cỡ chữ, đậm, nghiêng, căn giữa của một thành phần."""
        if not self.styled or not para.runs:
            return
        size, wrong, fmt = para.main(2), [], {}
        if not sizes[0] <= size <= sizes[1]:
            fmt["size"] = min(max(size, sizes[0]), sizes[1])
            wrong.append(f"cỡ chữ {size:g}, quy định " + (f"{sizes[0]}" if sizes[0] == sizes[1] else f"{sizes[0]} đến {sizes[1]}"))
        if bold is not None and para.main(3) != bold:
            fmt["b"] = bold
            wrong.append("phải in đậm" if bold else "không in đậm")
        if italic is not None and para.main(4) != italic:
            fmt["i"] = italic
            wrong.append("phải in nghiêng" if italic else "phải là chữ đứng")
        if center and para.align != "center":
            fmt["align"] = "center"
            wrong.append("phải căn giữa")
        if wrong:
            self.bad("loi", f"{name}: " + "; ".join(wrong), basis, para.flat, ops=[("kieu", para.i, fmt)])

    def find(self, rx, where=None, flags=re.I):
        return next((x for x in (self.head if where is None else where) if re.search(rx, x.flat, flags)), None)

    def run(self):
        self.header()
        self.body()
        self.ending()
        if self.styled:
            self.layout()

    def score(self):
        head, all_ = self.head, self.p
        marks = [any("CONG HOA XA HOI CHU NGHIA" in same(x.flat) for x in head)] * 2 + [any(re.search(r"DOC LAP\W+TU DO\W+HANH PHUC", same(x.flat)) for x in head),
                 bool(self.find(r"^\s*Số\s*:?\s*[\d…._\s]*/")), any(re.match(r"nơi nhận", x.flat, re.I) for x in all_), bool(self.find(r"^kính gửi")), bool(self.find(r"^căn cứ ")),
                 bool(self.find(r"^v/v\b")), any(x.flat.upper().strip(" :") in KINDS for x in head), bool(self.find(r"ngày\s*[\d…. ]*\s*tháng\s*[\d…. ]*\s*năm"))]
        return sum(marks)

    def header(self):
        head = self.head
        right = [x for x in head if re.search(r"^ĐOÀN (?:TNCS|THANH NIÊN)|^ĐẢNG CỘNG SẢN VIỆT NAM$", x.flat)]
        qh = next((x for x in head if "CONG HOA XA HOI CHU NGHIA VIET NAM" in same(x.flat)), None)
        if right and not qh:
            self.org = "Đảng" if "ĐẢNG" in right[0].flat else "Đoàn"
            return
        personal = self.find(r"^ĐƠN\b", flags=0)
        if not qh:
            self.bad("loi", "Thiếu Quốc hiệu, hoặc Quốc hiệu gõ sai", "mục II.1", right=QH)
        else:
            shown = re.search(r"C\S*\s+H\S*\s+X\S*\s+H\S*\s+CH\S*\s+NGH\S*\s+VI\S*\s+N\w*", qh.flat, re.I)
            shown = shown[0] if shown else qh.flat
            if shown == QH.replace("HÒA", "HOÀ"):
                self.bad("xem", "Quốc hiệu trong Nghị định viết là “HÒA”", "mục II.1", shown, QH, at=qh)
            elif shown != QH:
                self.bad("loi", "Quốc hiệu phải viết đúng từng chữ và in hoa", "mục II.1", shown, QH, at=qh)
            self.look(qh, "Quốc hiệu", "mục II.1", (12, 13), bold=True)
        tn = next((x for x in head if re.search(r"DOC\s+LAP\W+TU\s+DO\W+HANH\s+PHUC", same(x.flat))), None)
        if tn:
            shown = re.search(r"[ĐDđd]\S*\s+\S+\s*\W+\s*T\S*\s+\S+\s*\W+\s*H\S*\s+\w+", tn.flat, re.I)
            shown = shown[0] if shown else tn.flat
            if shown != TN:
                soft = shown.replace("–", "-").replace("—", "-") == TN
                self.bad("xem" if soft else "loi", "Tiêu ngữ dùng gạch nối ngắn (-), có cách chữ hai bên" if soft or shown.lower().replace(" ", "") == TN.lower().replace(" ", "") and shown[0] == "Đ"
                         else "Tiêu ngữ phải viết đúng từng chữ, viết hoa chữ đầu mỗi cụm", "mục II.1", shown, TN, at=tn)
            self.look(tn, "Tiêu ngữ", "mục II.1", (13, 14), bold=True)
            if self.styled and qh and qh is not tn and qh.runs and tn.runs and tn.main(2) == qh.main(2):
                self.bad("xem", f"Quốc hiệu và Tiêu ngữ đang cùng cỡ {tn.main(2):g}: Tiêu ngữ thường lớn hơn 1 cỡ (12 và 13, hoặc 13 và 14)", "mục V", ops=[("kieu", tn.i, {"size": 14})] if tn.main(2) == 13 else [])
        elif qh:
            self.bad("loi", "Thiếu Tiêu ngữ, hoặc Tiêu ngữ gõ sai", "mục II.1", right=TN)
        # Tên loại
        for x in head:
            name = x.flat.strip(" .")
            if name.upper().replace("THOẢ", "THỎA").replace("UỶ", "ỦY") in KINDS and not x.flat.endswith(":") and x is not head[0]:
                self.kind = name.upper().replace("THOẢ", "THỎA").replace("UỶ", "ỦY")
                if not name.isupper():
                    self.bad("loi", "Tên loại văn bản phải in hoa", "mục II.5", name, name.upper(), at=x)
                self.look(x, "Tên loại văn bản", "mục II.5", (13, 14), bold=True, italic=False, center=True)
                after = self.p[self.p.index(x) + 1:][:1]
                if after and after[0].cell == x.cell and len(after[0].flat) < 250 and not re.match(r"căn cứ|kính gửi|\(|\d|I\.|điều|phần", after[0].flat, re.I) and not after[0].flat.isupper():
                    self.look(after[0], "Trích yếu nội dung", "mục II.5", (13, 14), bold=True, italic=False, center=True)
                break
        vv = self.find(r"^v\s*/\s*v\b")
        if vv:
            self.kind = self.kind or "CÔNG VĂN"
            start = re.match(r"v\s*/\s*v", vv.flat, re.I)[0]
            if start != "V/v":
                self.bad("loi", "Trích yếu công văn bắt đầu bằng “V/v”", "mục II.5", start, "V/v", at=vv)
            self.look(vv, "Trích yếu công văn", "mục II.5", (12, 13), italic=False)
        self.number(personal)
        self.when(personal, qh or tn)

    def number(self, personal):
        x = self.find(r"^\s*Số\s*:?\s*[\d…._\s]*/")
        if not x:
            if not personal and self.kind not in ("BIÊN BẢN", "HỢP ĐỒNG"):
                self.bad("loi", "Không thấy số, ký hiệu văn bản (dạng “Số: 05/QĐ-UBND”)", "mục II.3")
            return
        line = re.split(r"\t|\n| {3,}(?=\S*\s*[A-ZÀÁẢÃẠĂẰẮẲẴẶÂẦẤẨẪẬÈÉẺẼẸÊỀẾỂỄỆÌÍỈĨỊÒÓỎÕỌÔỒỐỔỖỘƠỜỚỞỠỢÙÚỦŨỤƯỪỨỬỮỰỲÝỶỸỴĐ]?\S*,)", x.text.strip())[0]
        line = re.split(r"\s{2,}(?=[A-ZÀÁẢÃẠĂẰẮẲẴẶÂẦẤẨẪẬÈÉẺẼẸÊỀẾỂỄỆÌÍỈĨỊÒÓỎÕỌÔỒỐỔỖỘƠỜỚỞỠỢÙÚỦŨỤƯỪỨỬỮỰỲÝỶỸỴĐ][a-zà-ỹ])", re.sub(r"^\s+", "", line))[0].strip()
        m = re.match(r"Số\s*(:?)\s*([\d…._\s]*?)\s*(/)(\s*)(.*)$", line, re.I)
        if not m:
            return
        num, sign, why = m[2].strip(), m[5].strip(" ."), []
        if not line.startswith("Số"):
            why.append("từ “Số” viết chữ thường, hoa chữ đầu")
        if not m[1]:
            why.append("sau từ “Số” có dấu hai chấm (:)")
        if num.isdigit() and int(num) < 10 and not num.startswith("0"):
            why.append("số nhỏ hơn 10 thêm số 0 phía trước")
            num = "0" + num
        if m[4] and sign or re.search(r"\s-|-\s|–|\s/|/\s", sign):
            why.append("ký hiệu viết liền, dùng gạch nối ngắn (-)")
        sign = re.sub(r"\s*([-–/])\s*", lambda k: k[1].replace("–", "-"), sign)
        if sign and sign.islower():
            why.append("ký hiệu phải in hoa")
            sign = sign.upper()
        if why:
            self.bad("loi", "Số, ký hiệu: " + "; ".join(why), "mục II.3", line, f"Số: {num}/{sign}" if num else f"Số:     /{sign}", at=x)
        first = re.split(r"[-/–]", re.sub(r"^\d{4}/", "", sign))[0].strip().upper()
        if first == "CV":
            self.bad("loi", "Công văn không ghi “CV” trong ký hiệu, chỉ ghi chữ viết tắt cơ quan ban hành và đơn vị soạn thảo", "mục II.3", line)
        elif first in KIND_OF and self.kind and self.kind != "CÔNG VĂN" and KIND_OF[first] != self.kind and self.kind in KINDS:
            self.bad("loi", f"Ký hiệu “{first}” là của {KIND_OF[first].lower()}, nhưng tên loại văn bản là {self.kind.lower()} ({KINDS[self.kind]})", "mục II.3", line)
        self.look(x, "Số, ký hiệu", "mục II.3", (13, 13), bold=False, italic=False)

    def when(self, personal, official):
        x = next((p for p in self.head if re.search(r"ngày\s*[\d…._/ ]*(?:tháng|\d)", p.flat, re.I) and re.search(r"năm\s*[\d…._ ]*\.?$|/\s*(?:19|20)\d\d\.?$", p.flat, re.I) and len(p.flat) < 140
                  and not re.match(r"căn cứ|theo|\(", p.flat, re.I)), None)
        if not x:
            if official and not personal:
                self.bad("loi", "Không thấy địa danh và thời gian ban hành (dạng “Hà Nội, ngày 05 tháng 3 năm 2026”)", "mục II.4")
            return
        text = re.split(r"\s{2,}", x.text.strip())[-1].strip() if re.search(r"\S\s{3,}\S", x.text) else x.flat
        m = re.search(r"ngày\s*(\d*)\D*?tháng\s*(\d*)\D*?năm\s*(\d*)", text, re.I)
        if not m:
            self.bad("loi", "Ghi đủ chữ “ngày … tháng … năm …”, không dùng dấu gạch chéo", "mục II.4", text)
            return
        d, mo, _ = m.groups()
        fixed, why = text, []
        if re.match(r"\s*ngày", text, re.I):
            if not personal and self.kind != "BIÊN BẢN":
                self.bad("loi", "Thiếu địa danh trước ngày tháng", "mục II.4", text)
        elif not re.search(r"\S,\s*ngày", text):
            why.append("sau địa danh có dấu phẩy")
            fixed = re.sub(r"\s+(ngày)", r", \1", fixed, count=1, flags=re.I)
        if len(d) == 1 or mo in ("1", "2"):
            why.append("ngày nhỏ hơn 10 và tháng 1, 2 thêm số 0 phía trước")
            fixed = re.sub(r"((?:ngày)\s*)(\d)\b", r"\g<1>0\2", fixed, count=1, flags=re.I)
            fixed = re.sub(r"(tháng\s*)([12])\b", r"\g<1>0\2", fixed, count=1, flags=re.I)
        if why:
            self.bad("loi", "Địa danh và thời gian: " + "; ".join(why), "mục II.4", text, fixed, at=x)
        if re.fullmatch(r"0[3-9]", mo):
            self.bad("xem", "Chỉ thêm số 0 trước tháng 1 và tháng 2, các tháng khác không thêm", "mục II.4", text, re.sub(r"(tháng\s*)0", r"\1", text, count=1, flags=re.I), at=x)
        self.look(x, "Địa danh và thời gian", "mục II.4", (13, 14), bold=False, italic=True)

    def body(self):
        groups, cur = [], []
        for x in self.p:
            if re.match(r"(?:căn cứ|theo đề nghị|xét đề nghị|xét tờ trình|thực hiện (?:nghị|quyết|chỉ|kế|công))\b", x.flat, re.I) and (cur and not cur[-1].flat.endswith(".") or re.match(r"căn cứ", x.flat, re.I)):
                cur.append(x)
            else:
                groups, cur = groups + [cur] * bool(cur), []
        groups += [cur] * bool(cur)
        for g in groups:
            if len(g) < 2 and self.kind not in ("QUYẾT ĐỊNH", "NGHỊ QUYẾT") or g[0] not in self.p[:45]:
                continue
            wrong = [x for x in g[:-1] if not x.flat.endswith(";")]
            if wrong:
                self.bad("loi", f"Mỗi căn cứ xuống dòng, cuối dòng dùng dấu chấm phẩy (;): {len(wrong)} dòng chưa đúng", "mục II.6", tail(wrong[0].flat), tail(wrong[0].flat.rstrip(" .,") + ";"), ops=[("chu", x.i, x.flat, x.flat.rstrip(" .,") + ";") for x in wrong])
            if g[-1].flat[-1] not in ".," or g[-1].flat.endswith(",") and self.kind in ("QUYẾT ĐỊNH", "NGHỊ QUYẾT"):
                self.bad("loi", "Căn cứ cuối cùng kết thúc bằng dấu chấm (.)", "mục II.6", tail(g[-1].flat), tail(g[-1].flat.rstrip(" ;,") + "."), ops=[("chu", g[-1].i, g[-1].flat, g[-1].flat.rstrip(" ;,") + ".")])
            if self.styled and any(x.main(4) is False for x in g):
                self.bad("loi", "Căn cứ ban hành phải in nghiêng", "mục II.6", next(x for x in g if x.main(4) is False).flat, ops=[("kieu", x.i, {"i": True}) for x in g if x.main(4) is False])
            break
        to = self.find(r"^kính\s*gửi")
        if to:
            if not re.match(r"Kính gửi:", to.flat):
                self.bad("loi", "Viết “Kính gửi” và có dấu hai chấm ngay sau", "mục II.9", to.flat, re.sub(r"^kính\s*gửi\s*:?", "Kính gửi:", to.flat, count=1, flags=re.I), at=to)
            self.look(to, "Kính gửi", "mục II.9", (13, 14), italic=False)
        for x in self.p:
            m = re.match(r"(Điều\s+\d+[a-zđ]?)\s*([:\-–/)])", x.flat)
            if m:
                self.bad("loi", "Sau số thứ tự của điều là dấu chấm (.)", "mục II.6", m[0], m[1] + ".", at=x)
            m = re.match(r"([a-zđ])\s*[./]\s+\S", x.flat)
            if m:
                self.bad("loi", "Điểm ghi bằng chữ cái, sau có dấu đóng ngoặc đơn", "mục II.6", x.flat[:40], m[1] + ")", ops=[("chu", x.i, re.match(r"[^\s./]\s*[./]", x.flat)[0], m[1] + ")")])
            m = re.match(r"(\d{1,2})\s*[/)]\s+\S", x.flat)
            if m:
                self.bad("xem", "Khoản ghi bằng chữ số Ả Rập, sau có dấu chấm (.)", "mục II.6", x.flat[:40], m[1] + ".", ops=[("chu", x.i, re.match(r"\d+\s*[/)]", x.flat)[0], m[1] + ".")])
            m = re.fullmatch(r"(Phần|Chương|PHẦN|CHƯƠNG)\s+(\d+)\W?", x.flat)
            if m:
                self.bad("loi", "Số thứ tự của phần, chương dùng chữ số La Mã", "mục II.6", x.flat, m[1].capitalize() + " " + roman(int(m[2])), at=x)
            if self.styled and re.match(r"Điều\s+\d+[a-zđ]?\s*[.:]", x.flat) and x.runs and not next((r for r in x.runs if r[0].strip()), (0, 0, 0, True))[3]:
                self.bad("loi", "“Điều” và số thứ tự phải in đậm", "mục II.6", x.flat[:60], ops=[("dau", x.i, re.match(r"Điều\s+\S+", x.flat)[0])])
            for m in re.finditer(r"ngày\s+(\d{1,2})\s+tháng\s+(\d{1,2})\s+năm\s+(\d{4})|(?<![\d/])(\d{1,2})/(\d{1,2})/(\d{4})(?!\d)", x.flat):
                d, mo, y = (int(v) for v in (m.groups()[:3] if m[1] else m.groups()[3:]))
                try:
                    date(y, mo, d)
                except ValueError:
                    self.bad("loi", "Ngày tháng này không có thật", "", m[0])
            for rx, new in (OLD_RULES):
                if re.search(rx, x.flat):
                    self.bad("xem", "Văn bản được dẫn đã hết hiệu lực, thay bằng " + new, "", re.search(rx, x.flat)[0])

    def ending(self):
        at = next((i for i, x in enumerate(self.p) if re.match(r"nơi\s+nhận\b", x.flat, re.I)), None)
        signs = [x for x in self.p[-40:] if re.match(r"(?:T/?M|K/?T|T/?L|T/?U/?Q|Q)\b\s*\.?\s*[A-ZÀÁẢÃẠĂẰẮẲẴẶÂẦẤẨẪẬÈÉẺẼẸÊỀẾỂỄỆÌÍỈĨỊÒÓỎÕỌÔỒỐỔỖỘƠỜỚỞỠỢÙÚỦŨỤƯỪỨỬỮỰỲÝỶỸỴĐ]{2}", x.flat) and x.flat.upper() == x.flat]
        for x in signs:
            m = re.match(r"(T/?M|K/?T|T/?L|T/?U/?Q|Q)\b\s*(\.?)", x.flat)
            if "/" in m[1] or not m[2]:
                self.bad("loi", "Chữ viết tắt quyền hạn ký có dấu chấm: TM., KT., TL., TUQ., Q.", "mục II.7", x.flat, m[1].replace("/", "") + ". " + x.flat[m.end():].strip(), at=x)
            self.look(x, "Quyền hạn, chức vụ người ký", "mục II.7", (13, 14), bold=True, italic=False)
        for x in self.p[-15:]:
            if len(x.flat) < 50 and re.match(r"(?:GS|PGS|TS|ThS|Ths|BS|KS|CN|LS)\s*\.", x.flat):
                self.bad("xem", "Trước họ tên người ký không ghi học hàm, học vị (trừ đơn vị vũ trang, tổ chức giáo dục, y tế, khoa học theo quy định riêng)", "mục II.7", x.flat)
        need = self.kind not in ("BIÊN BẢN", "HỢP ĐỒNG", "BẢN GHI NHỚ", "BẢN THỎA THUẬN") and not self.find(r"^ĐƠN\b", flags=0)
        if at is None:
            if need:
                self.bad("loi", "Thiếu mục “Nơi nhận”", "mục II.9", right="Nơi nhận:")
            return
        x = self.p[at]
        if not re.match(r"Nơi nhận:", x.flat):
            self.bad("loi", "Viết “Nơi nhận” và có dấu hai chấm ngay sau", "mục II.9", x.flat[:40], "Nơi nhận:", ops=[("chu", x.i, re.match(r"nơi\s+nhận\s*:?", x.flat, re.I)[0], "Nơi nhận:")])
        self.look(x, "“Nơi nhận”", "mục II.9", (12, 12), bold=True, italic=True)
        items = []
        for y in self.p[at + 1:at + 25]:
            if y.cell != x.cell or not (re.match(r"[-–+•]", y.flat) or y.num):
                break
            items.append(y)
        if items:
            wrong = [y for y in items[:-1] if not y.flat.endswith(";")]
            if wrong:
                self.bad("loi", "Cuối mỗi dòng nơi nhận có dấu chấm phẩy (;)", "mục II.9", wrong[0].flat, wrong[0].flat.rstrip(" .,") + ";", ops=[("chu", y.i, y.flat, y.flat.rstrip(" .,") + ";") for y in wrong])
            last = items[-1]
            if not re.search(r"\bLưu\b", last.flat):
                self.bad("loi", "Dòng cuối của nơi nhận là “Lưu: VT, …”", "mục II.9", last.flat, "- Lưu: VT.", ops=[("them", last.i, "- Lưu: VT."), ("chu", last.i, last.flat, last.flat.rstrip(" .,;") + ";")])
            else:
                if not last.flat.endswith("."):
                    self.bad("loi", "Dòng “Lưu” kết thúc bằng dấu chấm (.)", "mục II.9", last.flat, last.flat.rstrip(" ;,") + ".", at=last)
                if not re.search(r"Lưu:", last.flat):
                    self.bad("loi", "Sau chữ “Lưu” có dấu hai chấm (:)", "mục II.9", last.flat, re.sub(r"Lưu\s*:?\s*", "Lưu: ", last.flat, count=1), at=last)
            sizes = [y for y in items if self.styled and y.runs and y.main(2) != 11]
            if sizes:
                self.bad("loi", f"Danh sách nơi nhận dùng cỡ chữ 11, đang là {sizes[0].main(2):g}", "mục II.9", sizes[0].flat, ops=[("kieu", y.i, {"size": 11}) for y in sizes])

    def layout(self):
        mm = lambda twips: twips * 25.4 / 1440
        for s in self.page["sections"][:1]:
            w, h = sorted((mm(s["w"]), mm(s["h"])))
            if abs(w - 210) > 2 or abs(h - 297) > 2:
                self.bad("loi", f"Khổ giấy phải là A4 (210 x 297 mm), đang là {w:.0f} x {h:.0f} mm", "mục I.1", ops=[("trang", {"a4": 1})])
            for key, name, lo, hi in (("top", "trên", 20, 25), ("bottom", "dưới", 20, 25), ("left", "trái", 30, 35), ("right", "phải", 15, 20)):
                if not lo - .3 <= mm(s[key]) <= hi + .3:
                    self.bad("loi", f"Lề {name} đang là {mm(s[key]):.0f} mm, quy định {lo} đến {hi} mm", "mục I.3", ops=[("trang", {key: lo if mm(s[key]) < lo else hi})])
        fonts, colors, sample = Counter(), Counter(), {}
        for x in self.p:
            for r in x.runs:
                n = len(r[0].strip())
                if n and re.search(r"\w", r[0]):
                    fonts[r[1]] += n
                    sample.setdefault(("f", r[1]), x.flat)
                    if r[5] not in ("auto", "000000", "windowtext"):
                        colors[r[5]] += n
                        sample.setdefault(("c", r[5]), r[0].strip())
        other = [f for f, _ in fonts.most_common() if f.lower() != "times new roman" and not re.search(r"wingdings|symbol|webdings", f, re.I)]
        if other:
            self.bad("loi", "Phông chữ phải là Times New Roman, đang có: " + ", ".join(other[:4]), "mục I.4", sample["f", other[0]], ops=[] if any(OLD_FONT.match(f) for f in fonts) else [("phong",)])
        if colors:
            self.bad("loi", "Chữ phải màu đen: có chữ màu khác", "mục I.4", sample["c", colors.most_common(1)[0][0]], ops=[("mau",)])
        end = next((i for i, x in enumerate(self.p) if re.match(r"nơi\s+nhận\b", x.flat, re.I)), len(self.p))
        text = [x for x in self.p[:end] if x.cell is None and x.runs and len(x.flat) >= 80 and x.align != "center"]
        if text:
            sizes = Counter()
            for x in text:
                for r in x.runs:
                    sizes[r[2]] += len(r[0].strip())
            main, total = sizes.most_common(1)[0][0], sum(sizes.values())
            if not 13 <= main <= 14:
                self.bad("loi", f"Lời văn dùng cỡ chữ 13 đến 14, đang là {main:g}", "mục II.6", text[0].flat, ops=[("kieu", x.i, {"size": 14 if main > 14 else 13}) for x in text])
            elif total - sizes[main] > total * .03:
                odd = next(x for x in text if x.main(2) != main) if any(x.main(2) != main for x in text) else text[0]
                self.bad("loi", f"Cỡ chữ lời văn không thống nhất: phần lớn là {main:g}, có chỗ " + ", ".join(f"{k:g}" for k in sorted(sizes) if k != main), "mục V", odd.flat, ops=[("kieu", x.i, {"size": main}) for x in text])
            def some(test, why, fmt, level="loi"):
                hit = [x for x in text if test(x)]
                if hit:
                    self.bad(level, why + f" ({len(hit)}/{len(text)} đoạn chưa đúng)", "mục II.6", hit[0].flat, ops=[("kieu", x.i, fmt) for x in hit])
            some(lambda x: x.align != "both", "Lời văn phải canh đều cả hai lề", {"align": "both"})
            some(lambda x: not x.num and not any(abs((x.first or 0) - k) < 35 for k in (567, 720)) and not re.match(r"\s*\t| {4}", x.text), "Đầu đoạn lùi vào 1 cm hoặc 1,27 cm", {"first": 720})
            some(lambda x: x.line and (x.line > 1.51 or x.line < .99), "Khoảng cách dòng từ dòng đơn đến 1,5 dòng", {"line": 1.5})
        if self.page["bottom"] and not self.page["top"]:
            self.bad("loi", "Số trang phải đặt giữa lề trên, đang ở cuối trang", "mục I.7")
        elif not self.page["top"] and self.page["count"] > 1:
            self.bad("loi", f"Văn bản {self.page['count']} trang nhưng chưa đánh số trang (giữa lề trên)", "mục I.7")
        elif self.page["top"] and not self.page["first_hidden"]:
            self.bad("xem", "Không hiển thị số trang ở trang thứ nhất", "mục I.7")

OLD_FONT = re.compile(r"\.Vn|VNI[- ]|VNtimes", re.I)
OLD_RULES = [(r"Thông tư (?:số )?01/2011/TT-BNV", "Nghị định 30/2020/NĐ-CP"), (r"Nghị định (?:số )?110/2004/NĐ-CP", "Nghị định 30/2020/NĐ-CP"), (r"Nghị định (?:số )?09/2010/NĐ-CP", "Nghị định 30/2020/NĐ-CP")]

def tail(s, n=70):
    return s if len(s) <= n else "…" + s[-n:].split(" ", 1)[-1]

def roman(n):
    out = ""
    for v, r in ((10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")):
        out, n = out + r * (n // v), n % v
    return out

# ---------- Tổng hợp ----------
def tidy_text(s):
    return unicodedata.normalize("NFC", s).replace("Ð", "Đ").replace("ð", "đ").replace("\u200b", "").replace("\ufeff", "").replace("\xad", "")

def load(raw, name):
    """Trả về (các đoạn, thông tin trang hoặc None nếu chỉ có chữ)."""
    try:
        return load_any(raw, name)
    except RecursionError as e:
        raise DocError("Tệp Word có cấu trúc lạ, không kiểm tra được") from e

def load_any(raw, name):
    if raw[:4] == b"PK\x03\x04":
        return read_docx(raw)
    if raw[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        return read_doc(raw), None
    if name.lower().endswith(".txt"):
        return from_text(raw.decode("utf-8-sig", "replace")), None
    raise DocError("Chỉ kiểm tra được tệp Word (.docx, .doc) và .txt")

def from_text(text):
    paras = [Para(t) for t in re.split(r"\r?\n", text)]
    for i, x in enumerate(paras):
        x.i = i
    return paras

def plain(paras):
    return "\n".join(x.text for x in paras)

def is_secret(paras):
    return any(re.fullmatch(r"(?:TUYỆT |TỐI )?MẬT", x.flat) for x in paras[:40])

def check(paras, page=None):
    """Kết quả gửi cho giao diện: mỗi lỗi có tu_sua = app tự sửa được."""
    out = analyse(paras, page)
    return {**out, "loi": [{**{k: v for k, v in i.items() if k != "ops"}, "tu_sua": bool(i["ops"])} for i in out["loi"]]}

def analyse(paras, page=None):
    paras = [x for x in paras if x.flat]
    if sum(len(x.text) for x in paras) > MAX_TEXT:
        raise DocError("Văn bản quá dài để kiểm tra một lần, hãy tách nhỏ")
    for x in paras:                     # chuỗi dài không có khoảng trắng (đường link, mã) hoặc cả dãy khoảng trắng: rút gọn cho nhanh
        short = re.sub(r"[ \u00a0]{40,}", " " * 40, re.sub(r"\S{120,}", "…", x.text))
        x.cut, x.text = short != x.text, short
        x.flat = re.sub(r"\s+", " ", x.text).strip()
    raw = plain(paras)
    c = Check(paras, page)
    admin = c.score() >= 2
    notes, out = [], []
    old_fonts = sorted({r[1] for x in paras for r in x.runs if OLD_FONT.match(r[1])})
    if admin:
        c.run()
        if c.org:
            notes.append(f"Đây có vẻ là văn bản của {c.org}, có hướng dẫn thể thức riêng, nên app chỉ soát chính tả và viết hoa, không soát thể thức.")
        else:
            out += c.out
    if old_fonts:
        notes.append("Văn bản dùng phông mã cũ (" + ", ".join(old_fonts[:3]) + "), không phải Unicode, nên chưa soát được chính tả. Hãy chuyển sang Times New Roman, mã Unicode.")
    else:
        if raw != unicodedata.normalize("NFC", raw):
            out.append({"ops": [("chu", x.i, "", "") for x in paras if x.text != unicodedata.normalize("NFC", x.text)], "nhom": "the-thuc", "muc": "xem", "sai": "", "dung": "", "ly_do": "Chữ đang gõ bằng Unicode tổ hợp: nên chuyển sang Unicode dựng sẵn để tìm kiếm và hiển thị đúng", "can_cu": PL1 + "mục I.4", "truoc": "", "sau": ""})
        for x in paras:
            if len(out) > 1500:
                break
            text = tidy_text(x.text)
            layout = x.cell is not None or len(x.flat) < 60 or "\t" in x.text
            found = ct.check_spelling(text) + ct.check_typing(text, layout) + ct.check_capitals(text)
            lead = re.match(r"\s*(?:([-+•*–])\s*|(?:\d+(?:\.\d+)*[.)]|[a-zđ]\))\s*)?([a-zàáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ][^\W\d_]*)", text)
            if admin and lead and not x.num and not re.match(r"v/v|https?|www|[a-zđ]\b", lead[2] + text[lead.end():lead.end() + 2], re.I) and len(x.flat) > 12:
                found.append(ct.issue("viet-hoa", "xem", text, *lead.span(2), lead[2][0].upper() + lead[2][1:], "viết hoa chữ cái đầu khi xuống dòng", ct.PL2 + "mục I"))
            for f in found:
                f["ops"] = [("doan", x.i, f["vt"], f["vt"] + len(f["sai"]), f["dung"])] if f["dung"] and not x.cut else []
            out += sorted(found, key=lambda i: i["vt"])
    merged = {}
    for i in out:                      # gộp các chỗ sai giống hệt nhau
        i.pop("vt", None)
        key = (i["nhom"], i["sai"].lower(), i["dung"].lower(), i["ly_do"])
        if key in merged:
            merged[key]["so"] += 1
            merged[key]["ops"] = merged[key]["ops"] + i["ops"]
        else:
            merged[key] = {**i, "so": 1}
    result = list(merged.values())
    if len(result) > MAX_ISSUES:
        notes.append(f"Có {len(result)} lỗi, chỉ hiện {MAX_ISSUES} lỗi đầu.")
    if admin and page is None and not c.org:
        notes.append("Chỉ soát được phần chữ. Muốn soát cả lề, phông và cỡ chữ thì dùng tệp .docx.")
    return {"hanh_chinh": admin, "loai": c.kind.capitalize() if admin and c.kind else "", "mat": is_secret(paras), "loi": result[:MAX_ISSUES], "ghi_chu": notes, "so_chu": len(re.findall(r"\w+", raw))}
