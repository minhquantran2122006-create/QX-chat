"""Kiểm tra chính tả và viết hoa cho văn bản hành chính tiếng Việt (chỉ dùng thư viện chuẩn, không gửi chữ đi đâu).

- Chính tả: âm tiết không tồn tại trong tiếng Việt, cụm từ hay viết sai, lỗi gõ phím, khoảng trắng và dấu câu.
- Viết hoa: theo Phụ lục II Nghị định số 30/2020/NĐ-CP về công tác văn thư.
Mỗi lỗi là một dict: nhom, muc ("loi" = sai, "xem" = nên xem lại), sai, dung, ly_do, can_cu, truoc, sau.
"""
import re, unicodedata

PL2 = "Nghị định 30/2020/NĐ-CP, Phụ lục II, "

# ---------- Âm tiết ----------
TONES = {"\u0300": "f", "\u0301": "s", "\u0309": "r", "\u0303": "x", "\u0323": "j"}
VOWELS = set("aăâeêioôơuưy")
INITIALS = "ngh ng nh gh gi kh ph qu th tr ch b c d đ g h k l m n p r s t v x".split()
RHYMES = set("""a ac ach ai am an ang anh ao ap at au ay ăc ăm ăn ăng ăp ăt âc âm ân âng âp ât âu ây e ec em en eng eo ep et ê êch êm ên ênh êp êt êu
i ia ich iêc iêm iên iêng iêp iêt iêu im in inh ip it iu o oa oac oach oai oam oan oang oanh oao oap oat oay oăc oăm oăn oăng oăt oc oe oen oeo oet oi om on ong ooc oong op ot
ô ôc ôi ôm ôn ông ôp ôt ơ ơi ơm ơn ơp ơt u ua uân uâng uât uây uc uê uêch uênh ui um un ung uôc uôi uôm uôn uông uôt up ut uơ uy uya uych uyên uyêt uyn uynh uyp uyt uyu
ư ưa ưc ưi ưm ưn ưng ươc ươi ươm ươn ương ươp ươt ươu ưt ưu y yêm yên yêng yêt yêu""".split())
AFTER_QU = set("""a ac ach ai am an ang anh ao ap at au ay ăc ăm ăn ăng ăp ăt âc ân âng âp ât âu ây e ec em en eo et ê êch ên ênh êt êu i ich in inh it iu
y ych yên yêt ynh yt yp ơ ơi ơt ôc""".split())
AFTER_GI = {r for r in RHYMES if r[0] not in "iy"} | {"", "n", "m", "êc", "êm", "êng", "êt", "êp"}

def split_tone(word):
    """'người' -> ('ngươi', 'f', vị trí chữ mang dấu). Nhiều hơn một dấu thanh thì tone = '?'."""
    base, tone, at = [], "", -1
    for ch in unicodedata.normalize("NFD", word):
        if ch in TONES:
            tone, at = ("?" if tone else TONES[ch]), len(unicodedata.normalize("NFC", "".join(base))) - 1
        else:
            base.append(ch)
    return unicodedata.normalize("NFC", "".join(base)), tone, at

def parts(base):
    """Tách (phụ âm đầu, vần); None nếu không ghép được thành âm tiết tiếng Việt."""
    for ini in INITIALS:
        if base.startswith(ini):
            rhyme = base[len(ini):]
            if ini == "gi":
                if rhyme in AFTER_GI:
                    return ini, rhyme
                continue                    # "gi" + "ết", hoặc "g" + "i..."
            if ini == "qu":
                return (ini, rhyme) if rhyme in AFTER_QU else None
            if rhyme not in RHYMES:
                return None
            front = rhyme[0] in "ieêy"
            if ini in ("ngh", "gh", "k") and not front or ini in ("ng", "g", "c") and front:
                return None
            if rhyme[0] == "y" and len(rhyme) > 1:      # yên, yêu chỉ đứng một mình
                return None
            return ini, rhyme
    return ("", base) if base in RHYMES and not re.match(r"iê|ưu$|ươu", base) or base in ("ưu", "ươu") else None

def tone_spots(ini, rhyme):
    """Các vị trí được đặt dấu thanh trong vần (chấp nhận cả hòa lẫn hoà)."""
    if ini == "gi" and rhyme in ("", "n", "m"):
        return {-1}
    vowels = [i for i, ch in enumerate(rhyme) if ch in VOWELS]
    marked = [i for i in vowels if rhyme[i] in "ăâêôơ"]
    if marked:
        return {marked[-1]}
    if len(vowels) == 1:
        return {vowels[0]}
    if len(vowels) == 3:
        return {1}
    if vowels[-1] < len(rhyme) - 1:         # có phụ âm cuối: hoàn, quỳnh
        return {vowels[-1]}
    return {0, 1} if rhyme in ("oa", "oe", "uy") else {0}

def place_tone(base, tone, ini, rhyme):
    if not tone:
        return base
    mark = next(k for k, v in TONES.items() if v == tone)
    at = len(ini) + min(tone_spots(ini, rhyme))
    return unicodedata.normalize("NFC", base[:at + 1] + mark + base[at + 1:])

def syllable_problem(word):
    """None nếu là âm tiết hợp lệ; ngược lại trả về (lý do, cách viết đúng hoặc '')."""
    base, tone, at = split_tone(word)
    if tone == "?":
        return "gõ thừa dấu thanh", ""
    found = parts(base)
    if not found:
        return "không có âm tiết này trong tiếng Việt", ""
    ini, rhyme = found
    if re.search(r"(?:c|ch|p|t)$", rhyme) and tone not in ("s", "j"):
        return "âm tiết này phải có dấu sắc hoặc dấu nặng", ""
    if tone and at - len(ini) not in tone_spots(ini, rhyme):
        return "đặt sai vị trí dấu thanh", place_tone(base, tone, ini, rhyme)
    return None

STRIP = str.maketrans("đĐ", "dD")
def bare(s):
    """Bỏ hết dấu: 'Điều' -> 'Dieu'."""
    return "".join(c for c in unicodedata.normalize("NFD", s) if not unicodedata.combining(c)).translate(STRIP)

BARE_RHYMES = {bare(r) for r in RHYMES}
def looks_undressed(word):
    """Chữ gõ thiếu dấu như 'quyet', 'duoc', 'nguoi' (không tính từ nước ngoài)."""
    for ini in INITIALS:
        ini = bare(ini)
        if word.startswith(ini) and word[len(ini):] in BARE_RHYMES:
            return len(word) > 3 and parts(word) is None or re.search(r"(?:c|ch|p|t)$", word) and len(word) > 3
    return False

FOREIGN = set("""chat chip clip net set shop tech test top hot tip mic bit kit lap pop rap photo micro kilo macro video radio logo euro menu
nilon canh cat tat hut out put cut but not host post most cost boot root loop""".split())

# ---------- Cụm từ hay viết sai: "sai=đúng" ----------
MISTAKES = dict(x.strip().split("=") for x in """
xử dụng=sử dụng, sữ dụng=sử dụng, xữ dụng=sử dụng, bổ xung=bổ sung, bỗ sung=bổ sung, sáng lạng=xán lạn, sáng lạn=xán lạn, sán lạn=xán lạn, xán lạng=xán lạn, thăm quan=tham quan,
chỉnh chu=chỉn chu, chuẩn đoán=chẩn đoán, suất sắc=xuất sắc, xuất xắc=xuất sắc, suất xắc=xuất sắc, xắp xếp=sắp xếp, sắp sếp=sắp xếp, xắp sếp=sắp xếp,
xúc tích=súc tích, đề suất=đề xuất, sản suất=sản xuất, xản xuất=sản xuất, năng xuất=năng suất, công xuất=công suất, áp xuất=áp suất, lãi xuất=lãi suất, tần xuất=tần suất, hiệu xuất=hiệu suất,
xác xuất=xác suất, tỷ xuất=tỷ suất, tỉ xuất=tỉ suất, thuế xuất=thuế suất, suất hiện=xuất hiện, suất phát=xuất phát, suất khẩu=xuất khẩu, suất bản=xuất bản, suất trình=xuất trình, đột suất=đột xuất, 
kiểm xoát=kiểm soát, rà xoát=rà soát, giám xát=giám sát, khảo xát=khảo sát, quan xát=quan sát, sát nhập=sáp nhập, xát nhập=sáp nhập, xáp nhập=sáp nhập, dám sát=giám sát, dám đốc=giám đốc,
hổ trợ=hỗ trợ, bồi dưởng=bồi dưỡng, nuôi dưởng=nuôi dưỡng, nghỉ dưởng=nghỉ dưỡng, giử gìn=giữ gìn, gìn giử=gìn giữ, giữ dìn=giữ gìn, lưu giử=lưu giữ, lưu trử=lưu trữ, dự trử=dự trữ, dử liệu=dữ liệu,
sữa đổi=sửa đổi, sữa chữa=sửa chữa, sửa chửa=sửa chữa, sữa chửa=sửa chữa, chỉnh sữa=chỉnh sửa, chửa cháy=chữa cháy, chửa bệnh=chữa bệnh, chia sẽ=chia sẻ, chia xẻ=chia sẻ, chia xẽ=chia sẻ,
sẳn sàng=sẵn sàng, xẵn sàng=sẵn sàng, sẵn sàn=sẵn sàng, sẳn có=sẵn có, mâu thuẩn=mâu thuẫn, hướng dẩn=hướng dẫn, dẩn đến=dẫn đến, tiêu chuẫn=tiêu chuẩn, chuẫn bị=chuẩn bị, chuẫn mực=chuẩn mực,
cũng cố=củng cố, củng như=cũng như, củng được=cũng được, củng có=cũng có, lảnh đạo=lãnh đạo, nãnh đạo=lãnh đạo, lảnh thổ=lãnh thổ, kỹ luật=kỷ luật, kỹ niệm=kỷ niệm, kỹ cương=kỷ cương, kỹ yếu=kỷ yếu, thế kỹ=thế kỷ,
kỷ thuật=kỹ thuật, kỷ năng=kỹ năng, kỷ sư=kỹ sư, thẫm quyền=thẩm quyền, thẫm định=thẩm định, thẫm tra=thẩm tra, tổ trức=tổ chức, trức năng=chức năng, trức vụ=chức vụ, nghĩ hưu=nghỉ hưu, nghĩ phép=nghỉ phép,
nghĩ lễ=nghỉ lễ, nghĩ việc=nghỉ việc, ngày nghĩ=ngày nghỉ, nghĩ ngơi=nghỉ ngơi, suy nghỉ=suy nghĩ, đề nghỉ=đề nghị, kiến nghỉ=kiến nghị, ý nghỉa=ý nghĩa, hổn hợp=hỗn hợp, hổn loạn=hỗn loạn,
xẩy ra=xảy ra, sảy ra=xảy ra, xãy ra=xảy ra, sẩy ra=xảy ra, bảo đãm=bảo đảm, đãm bảo=đảm bảo, đãm nhiệm=đảm nhiệm, bão đảm=bảo đảm, bão vệ=bảo vệ, bão quản=bảo quản, bão mật=bảo mật, bảo lụt=bão lụt, cơn bảo=cơn bão,
giãi quyết=giải quyết, dải quyết=giải quyết, dải pháp=giải pháp, giãi pháp=giải pháp, dải ngân=giải ngân, dải thích=giải thích, tuyên chuyền=tuyên truyền, tuyên truyễn=tuyên truyền, chuyền thống=truyền thống, chuyền thông=truyền thông,
trương trình=chương trình, chương chình=chương trình, trính sách=chính sách, chính xách=chính sách, chung thực=trung thực, tập chung=tập trung, trung cư=chung cư, chung tâm=trung tâm, chung ương=trung ương,
trú trọng=chú trọng, trú ý=chú ý, chủ chương=chủ trương, trủ trương=chủ trương, trủ trì=chủ trì, trủ động=chủ động, chân trọng=trân trọng, trân thành=chân thành, châm trước=châm chước, chì trệ=trì trệ,
trao dồi=trau dồi, chau dồi=trau dồi, chao đổi=trao đổi, trao chuốt=trau chuốt, triễn khai=triển khai, chiển khai=triển khai, phát triễn=phát triển, phát chiển=phát triển, khuyến kích=khuyến khích, nổ lực=nỗ lực, lỗ lực=nỗ lực, lổ lực=nỗ lực,
nỗi bật=nổi bật, nỗi tiếng=nổi tiếng, vướn mắc=vướng mắc, vướng mắt=vướng mắc, khó khăng=khó khăn, thắc mắt=thắc mắc, bức súc=bức xúc, cọ sát=cọ xát, súc tiến=xúc tiến, súc phạm=xúc phạm, xâu sắc=sâu sắc, sâu xắc=sâu sắc,
sát xao=sát sao, xát xao=sát sao, sơ xuất=sơ suất, xơ xuất=sơ suất, xơ suất=sơ suất, xơ kết=sơ kết, xơ tuyển=sơ tuyển, xơ bộ=sơ bộ, xơ tán=sơ tán, xuy giảm=suy giảm, xo sánh=so sánh, so xánh=so sánh, xinh viên=sinh viên, xinh hoạt=sinh hoạt,
giành cho=dành cho, dành thắng lợi=giành thắng lợi, dành chiến thắng=giành chiến thắng, dành độc lập=giành độc lập, tranh dành=tranh giành, giàng buộc=ràng buộc, dàng buộc=ràng buộc, rõ dàng=rõ ràng, rõ giàng=rõ ràng,
dễ giàng=dễ dàng, dễ ràng=dễ dàng, giao động=dao động, dao dịch=giao dịch, tham da=tham gia, chuyên da=chuyên gia, dai đoạn=giai đoạn, duy chì=duy trì, di rời=di dời, chậm chễ=chậm trễ, trậm trễ=chậm trễ, chễ hạn=trễ hạn,
vô hình chung=vô hình trung, vô hình dung=vô hình trung, đọc giả=độc giả, tựu chung=tựu trung, tháo vác=tháo vát, bàng hoàn=bàng hoàng, lãng mạng=lãng mạn, kiễm tra=kiểm tra, kiễm điểm=kiểm điểm, kiễm soát=kiểm soát, biễu quyết=biểu quyết,
biễu diễn=biểu diễn, biểu diển=biểu diễn, biễu dương=biểu dương, diển biến=diễn biến, diển ra=diễn ra, diễn đàng=diễn đàn, thỏa mản=thỏa mãn, thoả mản=thoả mãn, mạnh mẻ=mạnh mẽ, mới mẽ=mới mẻ, vui vẽ=vui vẻ, sạch sẻ=sạch sẽ, chặc chẽ=chặt chẽ, chặt chẻ=chặt chẽ,
suông sẻ=suôn sẻ, suôn sẽ=suôn sẻ, suông sẽ=suôn sẻ, lẩn nhau=lẫn nhau, nhầm lẩn=nhầm lẫn, vĩnh viển=vĩnh viễn, viễn vông=viển vông, cữ tri=cử tri, đề cữ=đề cử, ứng cữ=ứng cử, bầu cữ=bầu cử, tuyễn dụng=tuyển dụng, tuyễn sinh=tuyển sinh,
nghiêm trỉnh=nghiêm chỉnh, hoàn trỉnh=hoàn chỉnh, điều trỉnh=điều chỉnh, hoàn chĩnh=hoàn chỉnh, điều chĩnh=điều chỉnh, bắc buộc=bắt buộc, bắc đầu=bắt đầu, xuyên xuốt=xuyên suốt, suyên suốt=xuyên suốt, đặt biệt=đặc biệt, đặt thù=đặc thù, đặt trưng=đặc trưng,
đặc vấn đề=đặt vấn đề, mặt dù=mặc dù, mặc bằng=mặt bằng, mặc trận=mặt trận, mặc khác=mặt khác, phát luật=pháp luật, khiếu lại=khiếu nại, chanh chấp=tranh chấp, tranh trấp=tranh chấp, lăng lực=năng lực, nàm việc=làm việc, lâng cao=nâng cao, lội dung=nội dung,
lông nghiệp=nông nghiệp, lông thôn=nông thôn, nao động=lao động, quản chị=quản trị, chang bị=trang bị, chang thiết bị=trang thiết bị, vận tãi=vận tải, tài xản=tài sản, sã hội=xã hội, sây dựng=xây dựng, sét duyệt=xét duyệt, xem sét=xem xét, nhận sét=nhận xét,
sử lý=xử lý, sử lí=xử lí, xữ lý=xử lý, sử phạt=xử phạt, xữ phạt=xử phạt, sác nhận=xác nhận, sác định=xác định, chính sác=chính xác, sác minh=xác minh, sếp loại=xếp loại, sếp hạng=xếp hạng, xứ mệnh=sứ mệnh, xức khỏe=sức khỏe, xức khoẻ=sức khoẻ, sứt khỏe=sức khỏe,
cơ xở=cơ sở, cơ sỡ=cơ sở, sỡ hữu=sở hữu, xở hữu=sở hữu, hồ xơ=hồ sơ, xố liệu=số liệu, xố lượng=số lượng, xáng kiến=sáng kiến, xáng tạo=sáng tạo, đời xống=đời sống, cuộc xống=cuộc sống, tiếp thụ ý kiến=tiếp thu ý kiến, thủ thục=thủ tục, thủ tụt=thủ tục,
nghiêm túch=nghiêm túc, khắc phụt=khắc phục, liên lạt=liên lạc, bắt buột=bắt buộc, hình thứt=hình thức, kiến thứt=kiến thức, nhận thứt=nhận thức, kết quã=kết quả, hiệu quã=hiệu quả, hậu quã=hậu quả, giãm sát=giám sát, giãm nghèo=giảm nghèo, cắt giãm=cắt giảm,
xoá đói giãm nghèo=xoá đói giảm nghèo, phẫm chất=phẩm chất, thực phẫm=thực phẩm, sản phẫm=sản phẩm, văn phòng phẫm=văn phòng phẩm, tập thễ=tập thể, cụ thễ=cụ thể, có thễ=có thể, đoàn thễ=đoàn thể, thễ hiện=thể hiện, tổng thễ=tổng thể,
điễn hình=điển hình, cỗ phần=cổ phần, cỗ phiếu=cổ phiếu, cỗ động=cổ động, cổ vủ=cổ vũ, vủ trang=vũ trang, bải bỏ=bãi bỏ, miển phí=miễn phí, miển giảm=miễn giảm, miển nhiệm=miễn nhiệm, bổ nhiện=bổ nhiệm, trách nhiện=trách nhiệm, nhiện vụ=nhiệm vụ, trách nhiệp=trách nhiệm,
thống nhức=thống nhất, thống nhấc=thống nhất, đồng trí=đồng chí, thường chực=thường trực, trực thuột=trực thuộc, chực thuộc=trực thuộc, trịu trách nhiệm=chịu trách nhiệm, chịu trách nhiệp=chịu trách nhiệm, qui chế dân chũ=quy chế dân chủ, dân chũ=dân chủ, chũ trì=chủ trì, chũ tịch=chủ tịch
""".replace("\n", " ").split(",") if "=" in x)
MISTAKES = {k: v for k, v in MISTAKES.items() if k != v}
OTHER_WORDS = {("cố", "gắng"), ("cố", "ý"), ("cố", "tình"), ("cho", "được"), ("cố", "làm"), ("cố", "hết"), ("cố", "giữ")}
SOFT = {"đường xá": "đường sá", "đặt điểm": "đặc điểm", "chung thành": "trung thành", "dành được": "giành được", "xác nhập": "sáp nhập"}       # tùy ngữ cảnh: chỉ nhắc xem lại
LONE = {"nghành": "ngành", "mổi": "mỗi", "nhửng": "những", "đễ": "để", "cũa": "của", "củã": "của", "lổi": "lỗi", "trể": "trễ", "phãi": "phải", "nhửng": "những", "tĩnh": None}
LONE = {k: v for k, v in LONE.items() if v}

# ---------- Từ thường gặp trong văn bản hành chính (để bắt chữ gõ sai dấu: "thực hiên", "quy đinh") ----------
COMMON = """an ninh, an sinh, an toàn, áp dụng, ăn ở, ban hành, ban đầu, báo cáo, bảo đảm, bảo hiểm, bảo mật, bảo quản, bảo trì, bảo vệ, bãi bỏ, bàn giao, bằng cấp, bắt buộc, bắt đầu, bầu cử, bên cạnh, bệnh viện, biên bản, biên chế, biện pháp, biến động, biểu dương, biểu mẫu, biểu quyết, bình đẳng, bổ nhiệm, bổ sung, bồi dưỡng, bồi thường, bộ phận, bộ trưởng, cá nhân, cải cách, cải thiện, cải tạo, cán bộ, căn cứ, cần thiết, cấp phát, cấp trên, cập nhật, chăm sóc, chấm dứt, chấp hành, chấp thuận, chất lượng, chế độ, chi phí, chi tiết, chỉ đạo, chỉ thị, chỉ tiêu, chi nhánh, chiến lược, chính phủ, chính quyền, chính sách, chính trị, chính xác, chịu trách, cho phép, chuẩn bị, chuyên môn, chuyên ngành, chuyển đổi, chuyển giao, chủ động, chủ nhiệm, chủ quản, chủ tịch, chủ trì, chủ trương, chủ yếu, chức danh, chức năng, chức vụ, chứng nhận, chứng từ, chương trình, cơ bản, cơ cấu, cơ chế, cơ quan, cơ sở, cộng đồng, công an, công bố, công chức, công chứng, công dân, công điện, công khai, công nghệ, công nghiệp, công tác, công trình, công văn, công việc, cung cấp, cụ thể, cuộc họp, cư trú, cử tri, cưỡng chế, dân chủ, dân cư, dân tộc, danh hiệu, danh mục, danh sách, dịch vụ, doanh nghiệp, du lịch, dự án, dự kiến, dự thảo, dự toán, đại biểu, đại diện, đại hội, đáp ứng, đào tạo, đạo đức, đảng viên, đánh giá, đăng ký, đầu tư, đấu thầu, đất đai, đặc biệt, đẩy mạnh, đề án, đề cử, đề nghị, đề xuất, địa bàn, địa chỉ, địa phương, điều chỉnh, điều động, điều hành, điều kiện, điều tra, định hướng, định kỳ, định mức, đoàn kết, đoàn thể, đoàn viên, đóng góp, đô thị, đồng chí, đồng thời, động viên, đơn vị, đúng quy, đúng hạn, đường bộ, gắn liền, gia đình, gia hạn, giá trị, giai đoạn, giải pháp, giải quyết, giải trình, giảm nghèo, giám đốc, giám sát, giao dịch, giao nhiệm, giao thông, giáo dục, giáo viên, giấy phép, giới thiệu, gồm có, hành chính, hành vi, hạ tầng, hạn chế, hiệu lực, hiệu quả, hiệu trưởng, hình sự, hình thức, hoàn thành, hoàn thiện, hoạt động, hồ sơ, hỗ trợ, hộ khẩu, hội đồng, hội nghị, hội nhập, hợp đồng, hợp lệ, hợp pháp, hợp tác, huân chương, huấn luyện, huy động, hướng dẫn, hưởng ứng, kế hoạch, kế toán, kết hợp, kết luận, kết quả, khai mạc, khai thác, khẩn trương, khảo sát, khắc phục, khen thưởng, khiếu nại, khoa học, khó khăn, không gian, khu vực, khuyến khích, kiểm điểm, kiểm soát, kiểm tra, kiến nghị, kiến thức, kiện toàn, kinh doanh, kinh nghiệm, kinh phí, kinh tế, kính gửi, kính mời, kịp thời, kỷ luật, kỷ niệm, kỹ năng, kỹ thuật, ký kết, lao động, lãnh đạo, lập kế, lấy ý, liên hệ, liên quan, linh hoạt, lĩnh vực, lịch sử, luân chuyển, lực lượng, lưu trữ, lưu thông, mặt trận, miễn nhiệm, minh bạch, môi trường, một số, mục đích, mục tiêu, nâng cao, năng lực, ngân sách, nghị định, nghị quyết, nghĩa vụ, nghiêm túc, nghiên cứu, nghiệp vụ, nghiệm thu, ngoài ra, nguồn lực, nguồn vốn, nguyên nhân, nguyên tắc, người dân, nhà nước, nhà trường, nhân dân, nhân sự, nhân viên, nhận thức, nhận xét, nhiệm kỳ, nhiệm vụ, nhiệt tình, những người, nông nghiệp, nông thôn, nội bộ, nội dung, nội quy, nội vụ, ổn định, pháp chế, pháp lý, pháp luật, phát động, phát huy, phát sinh, phát triển, phát hiện, phát hành, phạm vi, phân cấp, phân công, phân loại, phân tích, phấn đấu, phê bình, phê duyệt, phiên họp, phong trào, phòng chống, phổ biến, phối hợp, phụ cấp, phụ lục, phụ trách, phục vụ, phúc lợi, phương án, phương hướng, phương pháp, phương thức, phương tiện, quan hệ, quan tâm, quan trọng, quá trình, quản lý, quản trị, quân sự, quốc gia, quốc hội, quốc phòng, quốc tế, quy chế, quy định, quy hoạch, quy mô, quy trình, quyền hạn, quyền lợi, quyết định, quyết liệt, quyết tâm, quyết toán, rà soát, rút kinh, sản phẩm, sản xuất, sáng kiến, sáng tạo, sắp xếp, sinh hoạt, sinh viên, số lượng, sơ kết, sự kiện, sự nghiệp, sử dụng, sửa đổi, sức khỏe, tài chính, tài khoản, tài liệu, tài nguyên, tài sản, tạm thời, tạo điều, tăng cường, tập huấn, tập thể, tập trung, tham dự, tham gia, tham mưu, thanh niên, thanh toán, thanh tra, thành lập, thành phần, thành phố, thành tích, thành viên, thành tựu, thẩm định, thẩm quyền, thẩm tra, theo dõi, thể hiện, thi đua, thi hành, thiết bị, thiết thực, thị trường, thị xã, thỏa thuận, thông báo, thông qua, thông tin, thông tư, thống kê, thống nhất, thời gian, thời hạn, thu hồi, thu nhập, thủ trưởng, thủ tục, thủ tướng, thuận lợi, thuế suất, thực hiện, thực tế, thực trạng, thương mại, thường trực, thường xuyên, tiếp cận, tiếp nhận, tiếp thu, tiếp tục, tiến độ, tiến hành, tiết kiệm, tiêu chí, tiêu chuẩn, tiểu học, tình hình, tính chất, toàn diện, toàn quốc, toàn thể, tổ chức, tổng hợp, tổng kết, tổng số, tối đa, tối thiểu, tôn giáo, tồn tại, trách nhiệm, trang bị, trao đổi, trân trọng, triển khai, trình bày, trình độ, trình tự, trong đó, truyền thống, truyền thông, trung học, trung tâm, trung thực, trung ương, trưởng phòng, trực thuộc, trực tiếp, trực tuyến, trường hợp, trường học, tuyên dương, tuyên truyền, tuyển dụng, tuyển sinh, tuân thủ, tuyệt đối, từng bước, tự nguyện, tư pháp, tư tưởng, tương ứng, ủy ban, ủy quyền, văn bản, văn hóa, văn minh, văn phòng, văn thư, vận động, vận hành, vật chất, vật tư, việc làm, viên chức, vi phạm, vụ việc, vướng mắc, xác định, xác minh, xác nhận, xã hội, xây dựng, xem xét, xét duyệt, xếp loại, xử lý, xử phạt, xuất hiện, xuất sắc, ý kiến, ý nghĩa, y tế, yêu cầu, đầy đủ, rộng khắp, tất cả, tuy nhiên, bao gồm, tiếp theo, hiện tại, liên tiếp, tương tự, cuối tháng, đầu tiên, vui lòng, chân thực,
an dân, biên giới, biên soạn, biết ơn, biểu hiện, buôn bán, buôn lậu, bài học, bài viết, bình chọn, bình thường, bùng phát, bản sao, bảng lương, bảo hộ, bảo tồn, bất kỳ, bế mạc, bền vững, bệnh nhân, bối cảnh, ca ngợi, cam kết, can
thiệp, cao điểm, chi bộ, chi trả, chi đoàn, chi đội, chia sẻ, chinh phục, chiến sĩ, chiến thắng, chiến tranh, chiến đấu, chuyên gia, chuyên nghiệp, chuyên trách, chào cờ, chân thành, chính chủ, chính thức, chú trọng, chúc mừng, chấm
điểm, chất vấn, chậm trễ, chỉ dẫn, chỉ huy, chỉ số, chỉnh sửa, chịu ảnh, chống phá, chủ thể, chủ đề, chức trách, chứng khoán, con em, cung ứng, cuối cùng, cuối năm, cuộc sống, câu hỏi, công bằng, công lập, công quyền, công suất, công
thương, công ty, công ước, cơ hội, cư dân, cạnh tranh, cảnh báo, cảnh cáo, cảnh giác, cảnh sát, cấp bách, cấp ủy, cố gắng, cổ phần, cộng hòa, cứu hộ, cứu nạn, cử nhân, di tích, diễn biến, diễn ra, du khách, dân phố, dân quân, dân sinh,
dân số, dân sự, dân vận, dã ngoại, dư luận, dạy học, dấu hiệu, dẫn dắt, dẫn đầu, dứt điểm, dự báo, dự phòng, dự tiệc, ghi chép, ghi nhận, gia công, giao lưu, giao nhận, giáo trình, giáo vụ, giáo án, giả mạo, giảm nhẹ, giảm sút, giản dị,
giản đơn, giảng dạy, giảng viên, giấy tờ, giới hạn, giới tính, giữ gìn, gây rối, góp phần, gương mẫu, gần dân, hiến kế, hiến pháp, hiểu biết, hiện hành, hiện nay, hiện trạng, hiện tượng, hiện vật, hiện đại, hiệp hội, hiệp định, hiệu
suất, hoan nghênh, hoàn chỉnh, hoàn trả, huyện đoàn, hàng không, hành khách, hành nghề, hành trình, hành động, hình thành, hình ảnh, hòa bình, hương ước, hạn ngạch, hạng mục, hạnh kiểm, hạnh phúc, hậu quả, hệ thống, học bổng, học kỳ,
học lực, học phí, học sinh, học tập, học vụ, hội phí, hội viên, hội đàm, hợp lý, hợp nhất, hữu hiệu, khai báo, khai giảng, khen ngợi, khiêm tốn, khiển trách, khoa phòng, khoản mục, khoảng cách, khu dân, khu phố, khu vườn, khuyết điểm,
khái niệm, khám chữa, khán giả, khánh thành, khánh tiết, khí hậu, không quân, khơi dậy, khả năng, khả thi, khảo thí, khẩn cấp, khẳng định, khối lượng, khởi công, khởi nghiệp, khởi tố, khủng hoảng, kiên quyết, kiên trì, kiên định, kiến
trúc, kiểm sát, kiểm định, kính trọng, kế thừa, kết cấu, kết nạp, kết nối, kịch bản, kỳ họp, kỷ cương, kỷ vật, kỷ yếu, lan tỏa, liên chi, liên doanh, liên kết, liên ngành, liên thông, liên tục, luyện tập, luật sư, làm chủ, làm rõ, làm
việc, lành mạnh, lâm nghiệp, lãng phí, lý do, lý luận, lý lịch, lý thuyết, lý tưởng, lũ lụt, lưu hành, lưu ý, lạm dụng, lạm phát, lẫn nhau, lập pháp, lập trường, lễ phục, lễ tân, lệ phí, lối sống, lộ trình, lớn mạnh, lợi dụng, lợi
nhuận, lợi ích, lựa chọn, minh chứng, miễn giảm, miễn phí, mua sắm, máy móc, máy tính, mô hình, mạnh mẽ, mẫu mực, nghi thức, nghiêm cấm, nghiêm trọng, nghệ sĩ, nghệ thuật, nghỉ hưu, nghỉ phép, ngoại giao, ngoại ngữ, nguy cơ, nguy hiểm,
nguyên liệu, nguyên vẹn, nguyện vọng, ngành nghề, ngân hàng, ngăn ngừa, ngắn gọn, nhanh chóng, nhiệt huyết, nhu cầu, nhà giáo, nhà thầu, nhân quyền, nhân rộng, nhân văn, nhạy cảm, nhất trí, nhận diện, nhập khẩu, nhắc nhở, niêm yết, niềm
tin, nêu cao, nêu gương, năm học, năng suất, năng động, nạn nhân, nếp sống, nổi bật, nỗ lực, nội khối, nội thành, nộp phạt, phiếu bầu, phong cách, phong phú, phá hoại, phác thảo, phán quyết, phát biểu, phát thanh, phân biệt, phân phối,
phân tán, phòng ban, phòng bệnh, phòng ngừa, phóng viên, phúc khảo, phương châm, phạm tội, phần lớn, phần mềm, phẩm chất, phổ thông, phụ huynh, phụ nữ, phục hồi, quan sát, quan điểm, quy chuẩn, quy cách, quy ước, quyền lực, quân nhân,
quân đội, quản giáo, quảng bá, quảng cáo, quốc ca, quốc dân, quốc khánh, quốc lộ, quốc tịch, quỹ đạo, quỹ đất, riêng biệt, rèn luyện, rủi ro, sai phạm, sai sót, sinh thái, sinh động, so sánh, soạn thảo, suy nghĩ, suy thoái, sáp nhập,
sâu rộng, sâu sắc, súc tích, sản lượng, sẵn sàng, số hóa, số liệu, sở tại, sức mạnh, sức ép, sự thật, tang lễ, tham luận, tham nhũng, tham quan, thanh lý, thanh thiếu, thiết kế, thiết lập, thiếu nhi, thiếu niên, thiếu sót, thiệt hại,
thu hút, thu thập, thuyết minh, thuyết phục, thuế quan, thành công, thành thạo, thành đoàn, thành ủy, thách thức, thâm nhập, thân thiện, thôn bản, thông suốt, thông số, thông điệp, thư ký, thư mời, thư viện, thưởng phạt, thảo luận, thất
nghiệp, thất thoát, thầy thuốc, thắng lợi, thắt chặt, thế giới, thế mạnh, thể chế, thể dục, thể thao, thọ mai, thỏa đáng, thời kỳ, thời sự, thời điểm, thử nghiệm, thực chất, thực hành, thực nghiệm, thực phẩm, thực thi, thực tiễn, thực
tập, tin cậy, tin học, tinh giản, tinh gọn, tiêu biểu, tiêu cực, tiêu dùng, tiêu hủy, tiến bộ, tiến sĩ, tiến tới, tiềm năng, tiểu đội, toàn bộ, toàn cầu, toàn dân, toàn đoàn, tra cứu, trang nghiêm, trang trí, tranh chấp, tranh thủ, trao
tặng, triệt để, triệu tập, trách móc, trái phiếu, trái phép, trên cơ, trình chiếu, trình tấu, trí tuệ, trưng bày, trưởng thôn, trạm y, trận địa, trật tự, trẻ em, trọng thể, trọng tâm, trọng điểm, trở thành, tuyên bố, tuyên ngôn, tuyên
thệ, tuyển chọn, tuyệt mật, tuần tra, tài trợ, tác phong, tác phẩm, tác động, tái cơ, tái phạm, tái tạo, tái định, tìm hiểu, tình cảm, tình nguyện, tích cực, tích lũy, tín chỉ, tín nhiệm, tôn trọng, tôn vinh, tăng trưởng, tư cách, tương
lai, tương trợ, tại chỗ, tạm trú, tạm ứng, tầm nhìn, tập đoàn, tập đọc, tệ nạn, tỉnh đoàn, tỉnh ủy, tọa đàm, tốt nghiệp, tốt đẹp, tổ dân, tổng quát, tổng thể, tội phạm, tủ sách, từ chối, tự chủ, tự hào, uy tín, vai trò, vi khuẩn, vinh
danh, vinh dự, viếng thăm, viện kiểm, viện trợ, văn kiện, văn nghệ, vũ khí, vũ trang, vượt khó, vấn đề, vận chuyển, vận dụng, vật liệu, vắng mặt, vệ sinh, vị trí, vốn vay, vụ mùa, vững chắc, vững mạnh, xanh sạch, xung kích, xung đột,
xuyên suốt, xuất bản, xuất cảnh, xuất khẩu, xuất nhập, xuất phát, xuất trình, xuống cấp, xác lập, xác suất, xâm hại, xâm nhập, xâm phạm, xã viên, xã đoàn, xét nghiệm, xét tuyển, xét xử, xóa bỏ, xóa đói, xúc phạm, xúc tiến, xứng đáng, y
đức, yên tâm, yếu kém, yếu tố, áp lực, âm mưu, ý chí, ý thức, ý tưởng, ăn mặc, đe dọa, điều lệ, điều phối, điều trị, điểm danh, điểm số, điển hình, điện lực, đoàn khối, đoàn phí, đoàn xã, đáng kể, đánh bạc, đăng kiểm, đăng tải, đơn
giản, đường dây, đường lối, đường sắt, đại học, đại lý, đảm nhiệm, đảng ủy, đấu tranh, đầu mối, đẩy nhanh, đặc thù, đặc điểm, đề bạt, đề cao, đề cương, đề tài, địa giới, địa lý, địa điểm, định danh, định giá, đối ngoại, đối thoại, đối
tác, đồng nghiệp, độc giả, độc hại, độc lập, đội ngũ, đội viên, động lực, đột xuất, ưu tiên, ưu điểm, ưu đãi, ảnh hưởng, ủng hộ, ứng cử, ứng phó, ứng xử"""
# Từ đúng khác có cùng mặt chữ với các từ ở trên, không được báo nhầm
ALSO_FINE = """thừa nhận, phản ứng, quan niệm, rộng rãi, cư xử, ứng cử, công cộng, quản lí, xử lí, pháp lí, sức khoẻ, thoả thuận, uỷ ban, uỷ quyền, văn hoá, ngăn sách, hội đồng, đồng chính, bài tập, chính chủ, tôn trọng, gộp chung, toàn thế,
biến đổi, biển động, bài tập, bàn bạc, bí mật, bí thư, bạn bè, bản thân, bản đồ, bảng điểm, bảo tàng, bất cập, bất thường, bộ máy, bộ đội, chi tiêu, chung cư, chuyên đề, chuyển biến, chuyển ngành, chuyển đi, chính đáng, chú ý, chấn
chỉnh, chủ nghĩa, chủ quan, chủ quán, chủ sở, chủ trị, chứng minh, chứng nhân, con người, cán sự, công chúng, công diễn, công nhân, công nhận, công sở, công tắc, công vận, công ăn, công điền, công đoàn, công đoạn, căn bản, căn hộ, cơ
số, cơ thể, cảm ơn, cấu trúc, cần cù, cố ý, cộng sản, cộng tác, củng cố, cứng cáp, danh giá, di sản, diễn đàn, diễu hành, diện tích, dân cử, dân trí, dẫn chứng, dữ kiện, dữ liệu, dự trữ, giao ban, giao hữu, giá cả, giá thành, giả định,
hiến máu, huyện ủy, hàng hóa, hàng năm, hòa giải, hải quan, hải quân, hậu cần, học viên, hội thi, hội thảo, hội trường, hữu quan, khô khan, kiên nghị, kiểm kê, kiểm toán, kế cận, kỳ thi, liên hoan, liên quân, liên đội, lưu trú, lễ hội,
lịch sự, lợi thế, miễn nhiễm, mạng lưới, mặt hàng, mức độ, nghi lễ, nghiêm chỉnh, nghề nghiệp, nghị trường, nguyên tác, ngăn chặn, nhà máy, nhân lực, nhân sư, nhận định, nòng cốt, phân bổ, phạm nhân, phản biện, phản công, phản hồi, phản
ánh, quy tụ, quân sư, quân trị, quần chúng, rõ ràng, song phương, sở hữu, sự cố, thanh xuân, thiên tai, thu chi, thành niên, thành thị, thân nhân, thước đo, thượng tôn, thắng cảnh, thế hệ, thị trưởng, thứ trưởng, thử hỏi, thử thách,
tinh chất, tinh thần, tiên phong, tiên tiến, tiếp thụ, tiền lương, tiền thưởng, tiền đề, tiền đồ, tiểu ban, toàn thế, toàn tỉnh, trang trọng, trình diễn, trí thức, trưng cầu, trước mắt, trường tồn, trưởng ban, trưởng đoàn, trị an, trị
giá, trọng tài, trồng cây, trụ sở, tuyến đường, tuổi trẻ, tán thành, tín dụng, tính toán, tư duy, tư liệu, tư nhân, tư thế, tư vấn, tương đương, tại chính, tập quán, tặng thưởng, tổ hợp, tổng phụ, tổng quan, từ nguyên, từ thiện, tự do,
tự giác, tự quản, tự ý, uy quyền, vinh quang, văn phong, vượt qua, vận tải, xuất xứ, đa dạng, điện tử, đoàn ca, đoàn kiểm, đoàn trường, đàm phán, đình chỉ, đăng cai, đơn thư, đơn từ, đại điển, đảm bảo, đảng bộ, đấu giá, đẩy lùi, địa
chí, đối chiếu, đối tượng, đồ thị, đồng bào, đồng bộ, đồng thuận, đồng tình, đổi mới, ưu tú, ấn định, ứng dụng"""

def pairs(text):
    return {tuple(x.split()) for x in text.replace("\n", " ").split(", ") if len(x.split()) == 2}

GOOD = pairs(COMMON) | pairs(ALSO_FINE)
BY_BARE = {}
for _a, _b in pairs(COMMON):
    BY_BARE.setdefault((bare(_a), bare(_b)), set()).add((_a, _b))
# Tiếng rất hay gặp: đứng cạnh nhau là chuyện thường, không phải gõ sai
SMALL = set("""và của các là có cơ cá cả đã đa để đề đến đền được theo tại tài từ tự tư cho chỗ trong với về vệ này nay một những như nhưng không khống người ngươi khi sẽ do bị bởi vì vi nếu thì mà mã mà hay hoặc nên nền lại lai
đó đo đây đầy ấy kia nào nao sau trước trên dưới giữa trong ngoài ra vào qua quá cũng cùng cung còn con hơn nhất rất rát lên xuống đi về cần cẩn can phải vẫn vẩn đang đáng đảng mọi mỗi mới môi moi hai ba bốn năm sáu bảy tám chín mười
số sổ lần bản bàn bán ban người ông bà anh chị em họ tôi ta chúng chung thứ thu thu từng tung cách cạnh ở o tới tôi tối làm lam nằm nam đường việc tháng thẳng ngày giờ giò nước trường thành thanh thánh tổng công cổng cộng""".split())

def context(text, a, b, n=34):
    left, right = text[max(0, a - n):a], text[b:b + n]
    if a > n:
        left = "…" + left.split(" ", 1)[-1]
    if b + n < len(text):
        right = right.rsplit(" ", 1)[0] + "…"
    return left, right

def issue(group, level, text, a, b, fix, why, basis=""):
    left, right = context(text, a, b)
    return {"nhom": group, "muc": level, "sai": text[a:b], "dung": fix, "ly_do": why, "can_cu": basis, "truoc": left, "sau": right, "vt": a}

def like_case(model, word):
    if model.isupper() and len(model) > 1:
        return word.upper()
    if model[:1].isupper():
        return word[:1].upper() + word[1:]
    return word

WORD = re.compile(r"[^\W\d_]+")
VIET = re.compile(r"[a-zA-ZÀ-ỹđĐ]+")
TONED = re.compile(r"[ăâêôơáàảãạắằẳẵặấầẩẫậéèẻẽẹếềểễệíìỉĩịóòỏõọốồổỗộớờởỡợúùủũụứừửữựýỳỷỹỵ]", re.I)
SEP = r"[ \u00a0\t]+"
MISTAKE_RE = re.compile(r"(?<![^\W_])(" + "|".join(sorted((re.escape(k).replace(r"\ ", SEP) for k in (*MISTAKES, *SOFT, *LONE)), key=len, reverse=True)) + r")(?![^\W_])", re.I)
REPEATS = set("của là và các những được cho với để theo tại về có không đã sẽ này do bị trong khi phải một thì mà như trên dưới việc đến".split())

def check_spelling(text):
    """Lỗi chính tả trong một đoạn văn (đã chuẩn hóa NFC)."""
    out, taken = [], []
    def add(level, a, b, fix, why):
        if len(out) > 500 or any(a < y and b > x for x, y in taken):
            return
        taken.append((a, b))
        out.append(issue("chinh-ta", level, text, a, b, fix, why))
    for m in MISTAKE_RE.finditer(text):
        key = re.sub(r"\s+", " ", m[0].lower())
        fix = MISTAKES.get(key) or SOFT.get(key) or LONE.get(key)
        soft = key in SOFT
        first, last = key.split()[0], key.split()[-1]
        prev, after = re.search(r"([^\W\d_]+)\s+$", text[max(0, m.start() - 40):m.start()]), re.match(r"\s+([^\W\d_]+)", text[m.end():m.end() + 40])
        if first != last and (prev and (prev[1].lower(), first) in GOOD or after and ((last, after[1].lower()) in GOOD or (last, after[1].lower()) in OTHER_WORDS)):
            continue
        add("xem" if soft else "loi", *m.span(), like_case(m[0], fix), "tùy ngữ cảnh, hãy xem lại" if soft else "cụm từ hay viết sai")
    words = [m for m in WORD.finditer(text)]
    low = [m[0].lower() for m in words]
    joined = [i + 1 < len(words) and re.fullmatch(SEP, text[words[i].end():words[i + 1].start()]) is not None for i in range(len(words))]
    known = lambda i: 0 <= i < len(words) - 1 and joined[i] and (low[i], low[i + 1]) in GOOD
    for i, m in enumerate(words):
        w = m[0]
        # Sai dấu trong từ thường gặp: "thực hiên" -> "thực hiện"
        if joined[i] and (low[i], low[i + 1]) not in GOOD:
            for a, b in BY_BARE.get((bare(low[i]), bare(low[i + 1])), ()):
                wrong = [j for j, right in ((i, a), (i + 1, b)) if split_tone(low[j]) != split_tone(right) and tidy(low[j]) != tidy(right)]
                if len(wrong) == 1 and (low[wrong[0]] not in SMALL) and not known(i - 1) and not known(i + 1):
                    j, right = wrong[0], a if wrong[0] == i else b
                    n = words[i + 1]
                    if not (w[:1].isupper() and n[0][:1].isupper() and not w.isupper() and i and joined[i - 1]):       # có thể là tên riêng
                        add("loi", m.start(), n.end(), text[m.start():words[j].start()] + like_case(words[j][0], right) + text[words[j].end():n.end()], "gõ sai dấu")
                        break
        if not VIET.fullmatch(w) or len(w) < 2:
            continue
        near = text[max(0, m.start() - 1):m.start()] + text[m.end():m.end() + 1]
        if re.search(r"[\d@/_.\-]", near.replace(". ", "")) and not re.fullmatch(r".?[.\-]?", near[1:] if len(near) > 1 else near):
            continue
        start = at_start(text, m.start())
        if w.isupper():
            if not TONED.search(w) or len(w) < 3:
                continue
        elif not (w.islower() or w[1:].islower() and start):
            continue                          # tên riêng, chữ viết tắt
        problem = syllable_problem(low[i])
        if not problem:
            continue
        if len(re.findall(r"[aeiouy]+", bare(low[i]))) > 1:      # nhiều âm tiết: từ mượn, tên phiên âm hoặc hai từ viết dính
            halves = [(low[i][:k], low[i][k:]) for k in range(1, len(w)) if (low[i][:k], low[i][k:]) in GOOD]
            if halves:
                add("loi", *m.span(), like_case(w, " ".join(halves[0])), "hai từ viết dính nhau")
            continue
        if TONED.search(w) or "đ" in low[i]:
            fix = problem[1] or guess(low, i, joined)
            add("loi", *m.span(), like_case(w, fix) if fix else "", problem[0])
        elif low[i] not in FOREIGN and looks_undressed(low[i]) and (i and joined[i - 1] and TONED.search(low[i - 1]) or joined[i] and TONED.search(low[i + 1])):
            fix = guess(low, i, joined)
            add("loi" if fix else "xem", *m.span(), like_case(w, fix) if fix else "", "có vẻ gõ thiếu dấu")
    for i in range(len(words) - 1):          # "của của", "được được"; không tính "hành vi vi phạm", "trở thành thành viên"
        if joined[i] and low[i] == low[i + 1] and low[i] in REPEATS and not known(i - 1) and not known(i + 1) and not words[i][0][0].isupper():
            add("loi", words[i].start(), words[i + 1].end(), words[i][0], "lặp từ")
    for i in range(len(words) - 3):
        if all(joined[i:i + 3]) and low[i:i + 2] == low[i + 2:i + 4] and low[i] != low[i + 1] and (low[i], low[i + 1]) in GOOD:
            add("loi", words[i].start(), words[i + 3].end(), text[words[i].start():words[i + 1].end()], "lặp từ")
    return out

def tidy(word):
    """Coi hoà và hòa, uỷ và ủy, lí và lý là như nhau."""
    base, tone, _ = split_tone(word)
    return re.sub(r"(?<=[hklmst])i$", "y", base), tone

LETTER_SWAPS = [("ngh", "ng"), ("ng", "ngh"), ("gh", "g"), ("g", "gh"), ("k", "c"), ("c", "k")]
def guess(low, i, joined):
    """Đoán chữ đúng cho một âm tiết sai, chỉ khi có căn cứ là từ thường gặp đứng cạnh."""
    w = low[i]
    b = bare(w)
    options = {b} | {b[:k] + b[k + 1:] for k in range(len(b))}                    # gõ thừa một chữ
    options |= {b[:k] + b[k + 1] + b[k] + b[k + 2:] for k in range(len(b) - 1)}     # đảo hai chữ
    found = set()
    for first, second in pairs_near(low, i, joined):
        for x, y in GOOD:
            if first is None and y == second and close(bare(x), b, options):
                found.add(x)
            if second is None and x == first and close(bare(y), b, options):
                found.add(y)
    for a, c in LETTER_SWAPS:
        if w.startswith(a) and not found:
            other = c + w[len(a):]
            if other != w and syllable_problem(other) is None:
                found.add(other)
    exact = [x for x in found if bare(x) == b]
    found = set(exact) or found
    return found.pop() if len(found) == 1 else ""

def close(target, b, options):
    return target in options or len(target) == len(b) + 1 and any(target[:k] + target[k + 1:] == b for k in range(len(target)))

def pairs_near(low, i, joined):
    if joined[i]:
        yield None, low[i + 1]
    if i and joined[i - 1]:
        yield low[i - 1], None

# ---------- Khoảng trắng và dấu câu ----------
def check_typing(text, layout=False):
    """layout = đoạn dùng khoảng trắng để căn chỉnh (đầu văn bản, chữ ký): bỏ qua khoảng trắng thừa."""
    out = []
    add = lambda level, m, fix, why: out.append(issue("chinh-ta", level, text, *m.span(), fix, why))
    for m in re.finditer(r"[^\W\d_]+( +)([,;:!?)\]”]|\.(?![.\d]))", text):
        add("loi", m, m[0].replace(m[1], "", 1) + (" " if m[2] in ",;" and text[m.end():m.end() + 1].isalpha() else ""), "thừa khoảng trắng trước dấu câu")
    for m in re.finditer(r"[^\W\d_]+[,;](?=[^\W\d_])", text):
        add("loi", m, m[0] + " ", "thiếu khoảng trắng sau dấu câu")
    for m in re.finditer(r"([^\W\d_]{2,})\.(?=[A-ZÀÁẢÃẠĂẰẮẲẴẶÂẦẤẨẪẬÈÉẺẼẸÊỀẾỂỄỆÌÍỈĨỊÒÓỎÕỌÔỒỐỔỖỘƠỜỚỞỠỢÙÚỦŨỤƯỪỨỬỮỰỲÝỶỸỴĐ][a-zàáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ])", text):
        if m[1].islower():
            add("loi", m, m[0] + " ", "thiếu khoảng trắng sau dấu câu")
    for m in re.finditer(r"[(\[“] +\S+|\S+ +[)\]”]", text):
        if not re.search(r"^\S+ +[)\]”]$", m[0]) or m[0][0] in "([“":
            add("xem", m, re.sub(r"^([(\[“]) +| +(?=[)\]”]$)", r"\1", m[0]), "không cách chữ sau dấu mở ngoặc")
    for m in re.finditer(r"[^\W_]*(?:,,+|;;+|::+|,\.|(?<!\.)\.\.(?!\.)|;\.|\.;)(?!/)", text):
        if not re.search(r"\.\.\.|…", text[max(0, m.start() - 3):m.end() + 3]):
            add("loi", m, "", "thừa dấu câu")
    if not layout:
        for m in re.finditer(r"[^\W_]+[,;:.]?( {2,})[^\W_]+", text):
            add("xem", m, re.sub(" {2,}", " ", m[0]), "thừa khoảng trắng")
    for m in re.finditer(r"(?<![\d.,])\d{1,3}(?:,\d{3})+(?![\d,])(?=\s*(?:đồng|đ\b|VNĐ|VND|người|triệu|m2|m²|ha\b))", text):
        add("xem", m, m[0].replace(",", "."), "số tiếng Việt dùng dấu chấm để ngăn hàng nghìn")
    for m in re.finditer(r"(?<![\d.,])\d+\.\d{1,2}(?=\s?%)", text):
        add("xem", m, m[0].replace(".", ","), "số thập phân tiếng Việt dùng dấu phẩy")
    return out

# ---------- Viết hoa (Phụ lục II) ----------
ORG = PL2 + "mục IV.1"
CANON = [(x, basis, why) for basis, why, names in (
    (ORG, "tên cơ quan, tổ chức", """Chính phủ|Quốc hội|Ủy ban nhân dân|Uỷ ban nhân dân|Hội đồng nhân dân|Tòa án nhân dân|Toà án nhân dân|Viện kiểm sát nhân dân|Mặt trận Tổ quốc|Ủy ban Mặt trận Tổ quốc|Đảng Cộng sản Việt Nam|Ban Chấp hành Trung ương
Đoàn Thanh niên Cộng sản Hồ Chí Minh|Văn phòng Chính phủ|Văn phòng Chủ tịch nước|Văn phòng Quốc hội|Bộ Nội vụ|Bộ Tài chính|Bộ Công an|Bộ Quốc phòng|Bộ Tư pháp|Bộ Ngoại giao|Bộ Y tế|Bộ Công Thương|Bộ Xây dựng|Bộ Giáo dục và Đào tạo|Bộ Khoa học và Công nghệ
Bộ Nông nghiệp và Môi trường|Bộ Văn hóa, Thể thao và Du lịch|Bộ Dân tộc và Tôn giáo|Sở Nội vụ|Sở Tài chính|Sở Tư pháp|Sở Y tế|Sở Xây dựng|Sở Công Thương|Sở Giáo dục và Đào tạo|Sở Khoa học và Công nghệ|Sở Nông nghiệp và Môi trường|Công an nhân dân|Quân đội nhân dân|Liên hợp quốc"""),
    (PL2 + "mục V.3", "chức vụ, danh hiệu", "Thủ tướng Chính phủ|Phó Thủ tướng Chính phủ|Chủ tịch nước|Chủ tịch Quốc hội|Chủ tịch Hồ Chí Minh|Tổng Bí thư"),
    (PL2 + "mục III.1", "tên địa lý", "Việt Nam|Hà Nội|Hồ Chí Minh|Đà Nẵng|Hải Phòng|Cần Thơ|Đông Nam Bộ|Tây Nam Bộ|Bắc Bộ|Trung Bộ|Nam Bộ|Tây Nguyên"),
    (PL2 + "mục III.1c", "cả chữ “Thủ đô”, “Thành phố” (trường hợp đặc biệt)", "Thủ đô Hà Nội|Thành phố Hồ Chí Minh"),
    (PL2 + "mục V.2", "danh hiệu, huân chương", "Huân chương Lao động|Huân chương Độc lập|Huân chương Sao vàng|Anh hùng Lao động|Nghệ sĩ Nhân dân|Nghệ sĩ Ưu tú|Nhà giáo Nhân dân|Nhà giáo Ưu tú|Thầy thuốc Nhân dân|Thầy thuốc Ưu tú"),
    (PL2 + "mục V.5", "ngày lễ, ngày kỷ niệm", "Quốc khánh|Quốc tế Lao động"),
    (PL2 + "mục V.8", "tên ngày tết", "Nguyên đán|Đoan ngọ"),
    (PL2 + "mục V.9", "sự kiện lịch sử", "Cách mạng tháng Tám"),
) for x in names.replace("\n", "|").split("|")]
CANON.sort(key=lambda x: -len(x[0]))
CANON_BY = {x.lower(): (x, basis, why) for x, basis, why in CANON}
CANON_RE = re.compile(r"(?<![^\W_])(" + "|".join(re.escape(x).replace(r"\ ", r"\s+") for x, _, _ in CANON) + r")(?![^\W_])", re.I)
SENTENCE_START = re.compile(r"(?:^|[.!?:…]\s+|^\s*(?:[-+•*]|\d+(?:\.\d+)*[.)]|[a-zđ]\))\s*|[“\"(]\s*|\n\s*)$")
def at_start(text, a):
    """Vị trí a có phải đầu câu, đầu dòng không (chỉ nhìn vài chữ ngay trước để chạy nhanh)."""
    return bool(SENTENCE_START.search(text[:a]) if a <= 14 else MID_START.search(text[a - 14:a]))

MID_START = re.compile(r"(?:[.!?:…]\s+|[“\"(]\s*|\n\s*)$")
ABBREV = re.compile(r"(?:\b(?:TP|Tp|tp|ThS|Ths|TS|PGS|GS|BS|KS|CN|ông|bà|Mr|Mrs|Dr|TM|KT|TL|TUQ|Q|st|vv|v\.v|tr|Tr|đ|c|No|Nxb|NXB|Co|Ltd|Inc)|\b[A-ZĐ]|\d)\.$")

def check_capitals(text, heading=False):
    out, taken = [], []
    def add(level, a, b, fix, why, basis):
        if text[a:b] != fix and len(out) <= 500 and not any(a < y and b > x for x, y in taken):
            taken.append((a, b))
            out.append(issue("viet-hoa", level, text, a, b, fix, why, basis))
    for m in CANON_RE.finditer(text):
        found = re.sub(r"\s+", " ", m[0])
        right, basis, why = CANON_BY[found.lower()]
        before = text[max(0, m.start() - 30):m.start()].rstrip()
        if found.isupper() or found == right:
            if found == right:
                taken.append(m.span())
            continue
        if found[0].islower() and re.match(r"Bộ|Sở", right) and re.search(r"(?:cán|đồng|toàn|nội|tiến|cục|cơ|trụ|xứ|các|những|hai|ba)$", before, re.I):
            continue                          # cán bộ y tế, cơ sở y tế
        if right == "Chính phủ" and re.search(r"\b(?:phi|liên|trái phiếu)$", before, re.I):
            continue
        if right in ("Đà Nẵng", "Cần Thơ", "Hải Phòng", "Hồ Chí Minh", "Việt Nam", "Hà Nội") and found.lower() == found and bare(found.lower()) != bare(right.lower()):
            continue
        if right == "Thành phố Hồ Chí Minh" and found.startswith("Thành phố") and found.endswith("Hồ Chí Minh"):
            continue
        add("xem" if found in ("chính phủ", "quốc hội") else "loi", *m.span(), right, "viết hoa " + why, basis)
    rule = lambda rx, level, fix, why, basis, flags=0: [add(level, *m.span(), fix(m), why, basis) for m in re.finditer(rx, text, flags)
                                                        if not m[0].isupper()]
    lead = lambda s: s[:1].upper() + s[1:]
    # Viện dẫn: Phần, Chương, Mục, Tiểu mục, Điều viết hoa; khoản, điểm viết thường (mục V.7)
    v7 = PL2 + "mục V.7"
    rule(r"(?<![^\W_])(?:điều(?= \d+[a-zđ]?\b)|chương(?= [IVXL]+\b)|phần(?= [IVXL]+\b))", "loi", lambda m: lead(m[0]), "viện dẫn phần, chương, mục, điều phải viết hoa", v7)
    rule(r"(?<=[a-zàáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ,;] )(?:Khoản(?= \d)|Điểm(?= [a-zđ]\b))", "loi", lambda m: m[0].lower(), "khoản, điểm không viết hoa khi viện dẫn", v7)
    rule(r"(?<=\d )(?:Khoản(?= \d)|Điểm(?= [a-zđ]\b))", "loi", lambda m: m[0].lower(), "khoản, điểm không viết hoa khi viện dẫn", v7)
    # Đơn vị hành chính (mục III.1)
    for m in re.finditer(r"(?<=[a-zàáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ,] )(Tỉnh|Huyện|Xã|Thị xã|Thị trấn|Thành phố|Thành Phố)(?= [A-ZÀÁẢÃẠĂẰẮẲẴẶÂẦẤẨẪẬÈÉẺẼẸÊỀẾỂỄỆÌÍỈĨỊÒÓỎÕỌÔỒỐỔỖỘƠỜỚỞỠỢÙÚỦŨỤƯỪỨỬỮỰỲÝỶỸỴĐ][a-zàáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ]+)", text):
        rest = text[m.end() + 1:m.end() + 20]
        if not re.match(r"Hồ Chí Minh|Đoàn|Đội|Hội|Ủy|Uỷ", rest):
            add("loi", *m.span(), m[0].lower(), "danh từ chung chỉ đơn vị hành chính không viết hoa khi đi với tên riêng", PL2 + "mục III.1a")
    rule(r"(?<![^\W_])(?:quận|phường)(?= \d{1,2}\b)", "loi", lambda m: lead(m[0]), "đơn vị hành chính đi với chữ số phải viết hoa", PL2 + "mục III.1b")
    rule(r"(?<![^\W_])thủ đô(?= Hà Nội)", "loi", lambda m: "Thủ đô", "trường hợp viết hoa đặc biệt", PL2 + "mục III.1c")
    rule(r"(?<![^\W_])thành phố(?= Hồ Chí Minh)", "loi", lambda m: "Thành phố", "trường hợp viết hoa đặc biệt", PL2 + "mục III.1c")
    # Nhân dân, Nhà nước (mục V.1): chỉ nhắc khi là danh từ chỉ chủ thể
    v1 = PL2 + "mục V.1"
    rule(r"(?<=Đảng và )nhà nước|(?<=Đảng, )nhà nước|(?<=của )nhà nước(?! (?:pháp quyền|quân chủ|phong kiến|tư sản|của|do|xã hội)\b)|(?<![^\W_])nhà nước(?= và nhân dân| và Nhân dân| ta\b)|(?<=do )nhà nước(?= (?:quản lý|ban hành|quy định|cấp|giao))", "xem",
         lambda m: "Nhà nước", "danh từ đặc biệt phải viết hoa", v1)
    rule(r"(?<=phục vụ )nhân dân|(?<=của )nhân dân(?! (?:lao động|các nước|thế giới))|(?<=và )nhân dân(?! (?:tệ|thành|tỉnh|huyện|xã|phường))|(?<=toàn thể )nhân dân|(?<=tầng lớp )nhân dân|(?<=đời sống )nhân dân|(?<=ý kiến )nhân dân|(?<=vận động )nhân dân", "xem",
         lambda m: "Nhân dân", "danh từ đặc biệt phải viết hoa", v1)
    rule(r"(?<=Đảng và )nhân dân|(?<![^\W_])đảng(?= (?:và|ta|,) ?(?:nhà nước|Nhà nước|ta)?\b)", "xem", lambda m: lead(m[0]), "danh từ đặc biệt phải viết hoa", PL2 + "mục V.4")
    # Thứ, tháng (mục V.8c)
    v8 = PL2 + "mục V.8c"
    rule(r"(?<=[Tt]hứ )(?:hai|ba|tư|năm|sáu|bảy)(?=,? (?:ngày|hằng tuần|hàng tuần|tuần)|\s*\()", "loi", lambda m: lead(m[0]), "viết hoa tên thứ trong tuần khi không dùng chữ số", v8)
    # Đầu câu (mục I)
    for m in re.finditer(r"(?:[.!?])\s+([a-zàáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ][^\W\d_]*)", text):
        head = text[max(0, m.start() - 12):m.start() + 1]
        if ABBREV.search(head) or re.search(r"\.\.\.$|…$|v\.v\.$", head) or heading:
            continue
        add("loi", *m.span(1), lead(m[1]), "viết hoa chữ cái đầu câu", PL2 + "mục I")
    return out
