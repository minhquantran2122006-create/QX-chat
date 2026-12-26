"""Kiểm thử tự động. Chạy từ thư mục dự án:  python3 -m unittest discover tests
Dùng dữ liệu tạm, không đụng tới chat.db thật."""
import contextlib, io, json, os, re, sqlite3, sys, tempfile, threading, time, unittest, urllib.error, urllib.request, zipfile
from pathlib import Path
from urllib.parse import quote
from wsgiref.simple_server import WSGIRequestHandler, make_server

TMP = tempfile.TemporaryDirectory()
os.environ["CHAT_DATA"] = TMP.name
os.environ.pop("CHAT_INVITE", None)
os.environ["CHAT_OWNER"] = "NGUYỄN VĂN MẪU X"
(Path(TMP.name) / "invite.txt").write_text("ma-moi-thu")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import app1 as app, cap_nhat, chinh_ta, kho, sao_luu, sua_van_ban, tienlen, van_ban

BOSS = app.OWNER
app.PW_ITERS = 1000          # băm nhanh cho kiểm thử
app.hash_pw.__defaults__ = (1000,)
app.MIN_FREE_DISK = 0
app.FLOOD_COUNT = 10_000
real_check, app.check_key = app.check_key, lambda kind: None      # không gọi AI thật khi lưu key

class Quiet(WSGIRequestHandler):
    def log_message(self, *a): pass

server = make_server("127.0.0.1", 0, app.application, server_class=app.Server, handler_class=Quiet)
threading.Thread(target=server.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{server.server_port}"
PNG = b"\x89PNG\r\n\x1a\n" + b"x" * 50
tokens, phones = {}, iter(range(912000000, 913000000))

def call(who, path, body=None, raw=None, headers=None):
    data = raw if raw is not None else json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(URL + path, data, {"X-Token": tokens.get(who, ""), **(headers or {})})
    try:
        with urllib.request.urlopen(req) as r:
            code, out, ctype = r.status, r.read(), r.headers["Content-Type"]
    except urllib.error.HTTPError as e:
        code, out, ctype = e.code, e.read(), e.headers["Content-Type"]
    return code, json.loads(out) if ctype.startswith("application/json") else out

def register(name, **extra):
    code, r = call(None, "/api/register", {"name": name, "password": "matkhau123", "invite": "ma-moi-thu", "fullname": "Nguyễn A",
                                          "phone": f"0{next(phones)}", "hometown": "Hà Nội", "unit": "Lớp A", **extra})
    if code == 200:
        tokens[name] = r["token"]
    return code, r

def friends(a, b):
    call(a, "/api/friend/request", {"name": b})
    call(b, "/api/friend/accept", {"name": a})

def sync(who, peer="", **kw):
    return call(who, f"/api/sync?with={quote(peer)}" + "".join(f"&{k}={v}" for k, v in kw.items()))[1]

def texts(who, peer=""):
    return [m["text"] for m in sync(who, peer)["messages"]]

def say(who, to, text, **kw):
    code, r = call(who, "/api/messages", {"to": to, "text": text, **kw})
    return code

class Chat(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.LOCAL = True
        code, r = call(None, "/api/setup", {"password": "quantri123"})
        assert code == 200, r
        tokens[BOSS] = r["token"]
        for n in ("an", "binh", "chi", "dung"):
            assert register(n)[0] == 200
        for b in ("binh", "chi", "dung"):
            friends("an", b)

    def group(self, *members, name="Nhóm thử"):
        code, r = call("an", "/api/group/create", {"name": name, "members": list(members)})
        self.assertEqual(code, 200, r)
        return r["peer"]

    def test_pages(self):
        self.assertIn(b"/web/app.js?v=", call(None, "/nhantin")[1])
        for p in app.STATIC:
            self.assertEqual(call(None, p)[0], 200, p)
        self.assertEqual(call(None, "/web/../app1.py")[0], 401)
        self.assertEqual(call(None, "/chat.db")[0], 401)
        self.assertIn(b"/web/app.js", call(None, "/")[1])       # tự chuyển về /nhantin

    def test_check_document(self):
        doc = make_docx([("Số: 5/QĐ-UBND", "center", 13, 0, 0), ("Căn cứ quy đinh hiện hành;", "both", 14, 0, 1), ("Nơi nhận:", "left", 12, 1, 1)])
        self.assertEqual(call(None, "/api/check-doc?name=a.docx", raw=doc)[0], 401)
        code, r = call("an", "/api/check-doc?name=a.docx", raw=doc)
        self.assertEqual(code, 200, r)
        self.assertTrue(any(i["dung"] == "quy định" for i in r["loi"]))
        self.assertEqual(call("an", "/api/check-doc?name=a.pdf", raw=b"%PDF-1.4")[0], 400)
        self.assertEqual(call("an", "/api/check-doc?text=1", raw="Đề nghị bổ xung".encode())[1]["loi"][0]["dung"], "bổ sung")
        self.assertEqual(call("an", "/api/check-doc?text=1&ai=1", raw=b"abc")[0], 400)        # chưa bật AI
        self.assertEqual(call("an", "/api/upload-file?to=binh&name=a.docx", raw=doc)[0], 200)
        sent = app.query("SELECT file FROM messages WHERE fname='a.docx' ORDER BY id DESC LIMIT 1")[0][0]
        self.assertEqual(call("binh", "/api/check-doc?file=" + sent, raw=b"")[0], 200)
        self.assertEqual(call("chi", "/api/check-doc?file=" + sent, raw=b"")[0], 404)          # người ngoài không soát được tệp của người khác
        frame = lambda want, data=b"": len(json.dumps(want)).to_bytes(4, "big") + json.dumps(want).encode() + data
        self.assertEqual(call(None, "/api/fix-doc?file=" + sent, raw=frame({}))[0], 401)
        self.assertEqual(call("chi", "/api/fix-doc?file=" + sent, raw=frame({}))[0], 404)
        self.assertEqual(call("binh", "/api/fix-doc?file=" + sent, raw=b"hong")[0], 400)
        every = list(range(50))
        self.assertIn("quy định", str(call("binh", "/api/fix-doc?out=preview&file=" + sent, raw=frame({"ids": every}))[1]["doan"]))
        code, new = call("an", "/api/fix-doc?out=file&name=a.docx", raw=frame({"ids": every, "texts": {}}, doc))
        self.assertEqual(code, 200)
        self.assertIn("Căn cứ quy định", van_ban.plain(van_ban.load(new, "a.docx")[0]))
        self.assertEqual(call("an", "/api/fix-doc?text=1", raw=frame({"ids": every}, "Đề nghị bổ xung".encode()))[1], {"text": "Đề nghị bổ sung"})
        app.query("DELETE FROM messages WHERE file=?", (sent,))      # để không lẫn vào số tin chưa đọc của bài thử khác

    def test_register_rules(self):
        self.assertEqual(register("em", invite="sai-ma-moi")[0], 401)
        self.assertEqual(register("em", password="ngan")[0], 400)
        self.assertEqual(register("AN")[0], 400)                 # trùng tên, khác chữ hoa
        self.assertEqual(register("#1")[0], 400)

    def test_owner_setup_and_login(self):
        self.assertEqual(call(None, "/api/status")[1], {"setup": False})
        self.assertEqual(call(None, "/api/setup", {"password": "chiemquyen1"})[0], 400)      # đã có thì không tạo lại được
        for typed in (BOSS, "nguyen van mau x", "NguyenVanMauX"):
            code, r = call(None, "/api/login", {"name": typed, "password": "quantri123"})
            self.assertEqual((code, r.get("name"), r.get("complete")), (200, BOSS, True), typed)
        self.assertEqual(register("NguyenVanMau_X")[0], 400)     # không ai giả tên quản trị được
        self.assertIn("Unikey", app.strong_pw("mậtkhẩu123", BOSS))
        self.assertTrue(call(BOSS, "/api/me")[1]["owner"])
        self.assertEqual(sync("an")["valid"], True)

    def test_setup_needs_code_online(self):
        app.LOCAL, old = False, app.OWNER
        app.OWNER = "Chu Web Khac"
        try:
            self.assertTrue(call(None, "/api/status")[1]["code"])
            self.assertEqual(call(None, "/api/setup", {"password": "quantri123"})[0], 401)
            self.assertEqual(call(None, "/api/setup", {"password": "quantri123", "code": app.recovery_code()})[0], 200)
        finally:
            app.OWNER = old
            app.delete_user("Chu Web Khac")
            app.LOCAL = True

    def test_invite_admin(self):
        self.assertEqual(call("an", "/api/admin/invite")[0], 403)
        self.assertEqual(call("an", "/api/admin/invite", {"code": "ma-khac-123"})[0], 403)
        self.assertEqual(call(BOSS, "/api/admin/invite")[1]["code"], "ma-moi-thu")
        self.assertEqual(call(BOSS, "/api/admin/invite", {"code": "ngan"})[0], 400)
        try:
            self.assertEqual(call(BOSS, "/api/admin/invite", {"code": "ma-khac-123"})[0], 200)
            self.assertEqual(register("moi1")[0], 401)                       # mã cũ hết hiệu lực ngay
            self.assertEqual(register("moi1", invite="ma-khac-123")[0], 200)
            self.assertGreaterEqual(len(call(BOSS, "/api/admin/invite", {"code": ""})[1]["code"]), 8)
        finally:
            app.save_invite("ma-moi-thu")

    def test_private_chat(self):
        self.assertEqual(say("an", "binh", "chào bình"), 200)
        self.assertIn("chào bình", texts("binh", "an"))
        self.assertFalse(sync("chi", "binh")["valid"])
        self.assertEqual(say("chi", "binh", "x"), 403)           # chưa kết bạn

    def test_group_flow(self):
        g = self.group("binh")
        gid = int(g[1:])
        say("an", g, "tin cũ")
        self.assertEqual(texts("binh", g), ["tin cũ"])
        self.assertEqual(sync("binh")["unread"][-1]["peer"][:1], "#")
        self.assertFalse(sync("chi", g)["valid"])                # người ngoài
        self.assertEqual(say("chi", g, "x"), 403)
        self.assertEqual(call("chi", f"/api/messages?with={quote(g)}")[0], 403)
        self.assertEqual(call("chi", f"/api/group?id={gid}")[0], 404)
        self.assertEqual(call("chi", f"/api/search?with={quote(g)}&q=tin")[0], 403)
        self.assertEqual(call("binh", "/api/group/add", {"id": gid, "member": "chi"})[0], 403)   # không phải trưởng nhóm
        self.assertEqual(call("an", "/api/group/add", {"id": gid, "member": "chi"})[0], 200)
        self.assertEqual(texts("chi", g), [])                    # người mới không đọc được tin cũ
        say("binh", g, "tin mới")
        self.assertEqual(texts("chi", g), ["tin mới"])
        self.assertEqual(call("an", "/api/group/kick", {"id": gid, "member": "chi"})[0], 200)
        self.assertFalse(sync("chi", g)["valid"])
        self.assertEqual(call("an", "/api/group/leave", {"id": gid})[0], 200)
        self.assertEqual(call("binh", f"/api/group?id={gid}")[1]["owner"], "binh")   # chuyển trưởng nhóm
        self.assertEqual(call("binh", "/api/group/delete", {"id": gid})[0], 200)
        self.assertEqual(app.query("SELECT COUNT(*) FROM messages WHERE receiver=?", (g,))[0][0], 0)

    def test_group_only_friends(self):
        self.assertEqual(call("binh", "/api/group/create", {"name": "Nhóm lạ", "members": ["chi"]})[0], 403)
        self.assertEqual(call("an", "/api/group/create", {"name": "Nhóm trống", "members": []})[0], 400)

    def test_media_access(self):
        g = self.group("binh")
        self.assertEqual(call("an", f"/api/upload?to={quote(g)}", raw=PNG)[0], 200)
        self.assertEqual(call("an", f"/api/upload-file?to={quote(g)}&name=a.txt", raw=b"noi dung")[0], 200)
        self.assertEqual(call("an", f"/api/upload-video?to={quote(g)}", raw=b"\0\0\0\x18ftypisom" + b"v" * 500)[0], 200)
        img, file, vid = sync("binh", g)["messages"]
        for who, ok in (("an", 200), ("binh", 200), ("chi", 404)):
            self.assertEqual(call(who, "/img/" + img["image"])[0], ok)
            self.assertEqual(call(who, "/file/" + file["file"])[0], ok)
            self.assertEqual(call(who, "/api/video?name=" + vid["video"])[0], ok)
        link = call("binh", "/api/video?name=" + vid["video"])[1]["url"]
        self.assertEqual(call(None, link, headers={"Range": "bytes=0-9"})[0], 206)
        self.assertEqual(call(None, link.replace("u=binh", "u=chi"))[0], 404)
        self.assertEqual(call("chi", f"/api/upload?to={quote(g)}", raw=PNG)[0], 403)
        call("an", "/api/recall", {"id": img["id"]})
        self.assertEqual(call("binh", "/img/" + img["image"])[0], 404)
        self.assertFalse((app.UPLOAD_DIR / img["image"]).exists())

    def test_rejected_upload_gets_message(self):
        code, r = call("an", "/api/upload", raw=b"\xff\xd8\xff" + b"0" * (8 * 1024 * 1024))
        self.assertEqual(code, 413)
        self.assertIn("6 MB", r["error"])

    def test_reply_react_search_seen(self):
        g = self.group("binh")
        say("an", g, "Họp lúc Đúng 9 giờ")
        first = sync("binh", g)["messages"][0]
        say("binh", g, "ok", reply=first["id"])
        self.assertEqual(sync("an", g)["messages"][1]["reply"]["text"], "Họp lúc Đúng 9 giờ")
        say("an", "", "ở phòng chung", reply=first["id"])        # không trích dẫn chéo cuộc trò chuyện
        self.assertIsNone(sync("chi")["messages"][-1]["reply"])
        self.assertEqual(call("binh", "/api/react", {"id": first["id"], "emoji": "👍"})[0], 200)
        self.assertEqual(sync("an", g)["messages"][0]["reacts"], {"👍": ["binh"]})
        call("binh", "/api/react", {"id": first["id"], "emoji": "👍"})
        self.assertEqual(sync("an", g)["messages"][0]["reacts"], {})
        self.assertEqual(call("chi", "/api/react", {"id": first["id"], "emoji": "👍"})[0], 404)
        self.assertEqual(call("binh", "/api/react", {"id": first["id"], "emoji": "<b>"})[0], 400)
        hits = call("binh", f"/api/search?with={quote(g)}&q=hop%20luc%20dung")[1]
        self.assertEqual([h["depth"] for h in hits], [2])
        call("binh", "/api/read", {"peer": g, "id": first["id"]})
        self.assertEqual(sync("an", g)["seen"]["binh"], first["id"])

    def test_sync_sig_and_paging(self):
        g = self.group("binh")
        for i in range(60):
            say("an", g, f"t{i}")
        r = sync("binh", g)
        self.assertEqual((len(r["messages"]), r["more"], r["messages"][-1]["text"]), (50, True, "t59"))
        self.assertNotIn("messages", sync("binh", g, sig=r["sig"]))
        r = sync("binh", g, limit=100)
        self.assertEqual((len(r["messages"]), r["more"]), (60, False))

    def test_bad_numbers(self):
        for path in ("/api/read", "/api/recall", "/api/react", "/api/post/like"):
            self.assertIn(call("an", path, {"id": "9" * 40, "emoji": "👍"})[0], (400, 404), path)
        self.assertEqual(call("an", "/api/room/poll?room=x&since=" + "9" * 40)[0], 404)

    def test_room_limit_and_access(self):
        g = self.group("binh")
        rid = call("an", "/api/room/create", {"to": g, "title": "Họp"})[1]["room"]
        self.assertEqual(call("chi", "/api/room/join", {"room": rid})[0], 404)
        self.assertIn("ice", call("binh", "/api/room/join", {"room": rid})[1])
        rid = call("an", "/api/room/create", {"to": "", "title": "Họp chung"})[1]["room"]
        for i in range(app.MAX_ROOM):
            app.query("INSERT INTO peers VALUES(?,?,?)", (rid, f"x{i}", app.time.time()))
        app.query("INSERT INTO peers VALUES(?,?,0)", (rid, "binh"))        # từng vào rồi rời: không được vượt giới hạn
        self.assertEqual(call("binh", "/api/room/join", {"room": rid})[0], 403)

    def test_password_reset_and_delete(self):
        register("tam")
        friends("an", "tam")
        g = self.group("tam", "binh")
        say("tam", g, "sẽ bị xóa")
        call(None, "/api/forgot", {"name": "tam"})
        self.assertEqual(call("an", "/api/admin/reset", {"name": "tam"})[0], 403)
        code = call(BOSS, "/api/admin/reset", {"name": "tam"})[1]["code"]
        self.assertEqual(call(None, "/api/reset", {"name": "tam", "code": code, "password": "moimoi123"})[0], 200)
        self.assertEqual(call("tam", "/api/me")[0], 401)
        self.assertEqual(call(None, "/api/login", {"name": "tam", "password": "moimoi123"})[0], 200)
        self.assertEqual(call(BOSS, "/api/admin/delete", {"name": "tam"})[0], 200)
        self.assertEqual(texts("an", g), [])
        self.assertNotIn("tam", call("an", f"/api/group?id={g[1:]}")[1]["members"])

    def test_admin_sets_password(self):
        register("quen")
        old = tokens["quen"]
        reset = lambda who, **k: call(who, "/api/admin/password", {"name": "quen", **k})
        login = lambda pw: call(None, "/api/login", {"name": "quen", "password": pw})
        self.assertEqual(reset("an")[0], 403)
        self.assertEqual(call(BOSS, "/api/admin/password", {"name": BOSS})[0], 400)
        self.assertEqual(call(BOSS, "/api/admin/password", {"name": "khong-co"})[0], 400)
        self.assertEqual(reset(BOSS, password="ngan")[0], 400)
        for _ in range(app.MAX_FAILS):
            login("saibet123")
        self.assertEqual(login("matkhau123")[0], 429)                      # đang bị khóa vì nhập sai
        temp = reset(BOSS)[1]["password"]
        self.assertIsNone(app.strong_pw(temp, "quen"))
        self.assertEqual(call("quen", "/api/me")[0], 401)                  # thiết bị cũ bị đăng xuất
        self.assertEqual(login("matkhau123")[0], 401)
        r = login(temp)[1]
        self.assertTrue(r["mustChange"])
        tokens["quen"] = r["token"]
        for path in ("/api/sync?with=", "/api/profile", "/api/posts"):
            code, out = call("quen", path)
            self.assertEqual((code, out["mustChange"]), (403, True), path)
        self.assertEqual(call("quen", "/api/messages", {"to": "", "text": "x"})[0], 403)
        self.assertEqual(call("quen", "/api/password", {"new": temp})[0], 400)       # phải khác mật khẩu tạm
        self.assertEqual(call("quen", "/api/password", {"new": "rieng12345"})[0], 200)
        self.assertEqual(call("quen", "/api/sync?with=")[0], 200)
        self.assertEqual(call("quen", "/api/password", {"new": "khac123456"})[0], 400)   # lần sau phải có mật khẩu cũ
        # quản trị tự chọn mật khẩu, không bắt đổi: vẫn báo cho người dùng đúng một lần
        self.assertEqual(reset(BOSS, password="chonsan123", force=False)[1]["password"], "chonsan123")
        self.assertEqual([(r["mustChange"], r["resetByAdmin"]) for r in (login("chonsan123")[1], login("chonsan123")[1])], [(False, True), (False, False)])
        self.assertNotEqual(old, "")
        call(BOSS, "/api/admin/delete", {"name": "quen"})

    def test_feed(self):
        self.assertEqual(call("an", "/api/post", raw="Bài đầu".encode() + b"\0" + PNG)[0], 200)
        p = call("chi", "/api/posts")[1][0]
        self.assertEqual(call("chi", "/api/post/comment", {"id": p["id"], "text": "hay"})[0], 200)
        self.assertEqual(call("chi", "/api/post/delete", {"id": p["id"]})[0], 403)
        self.assertEqual(call("an", "/api/post/delete", {"id": p["id"]})[0], 200)

    def test_suggest(self):
        got, answers = [], []
        def fake(env, start):
            got.append(json.loads(env["wsgi.input"].read(int(env["CONTENT_LENGTH"]))))
            code, text = answers.pop(0)
            start(code, [("Content-Type", "application/json")])
            return [json.dumps({"content": [{"type": "text", "text": text}]}).encode()]
        api = make_server("127.0.0.1", 0, fake, handler_class=Quiet)
        threading.Thread(target=api.serve_forever, daemon=True).start()
        app.AI_URL = f"http://127.0.0.1:{api.server_port}"
        ask = lambda who, to: call(who, "/api/suggest", {"to": to})
        g = self.group("binh")
        self.assertEqual(len(ask("binh", g)[1]["replies"]), 3)                # chưa có tin nào
        say("an", g, "Mấy giờ họp vậy?")
        r = ask("binh", g)[1]
        self.assertEqual((r["ai"], r["replies"]), (False, app.QUICK[4][1]))      # có sẵn, không cần key
        self.assertNotEqual(ask("an", g)[1]["replies"], r["replies"])         # tin cuối là của mình
        self.assertEqual(ask("chi", g)[0], 403)                               # người ngoài nhóm
        self.assertEqual(ask("chi", "binh")[0], 403)
        self.assertEqual(got, [])                                             # chưa bật thì không gửi gì ra ngoài
        key = "sk-ant-" + "a" * 30
        self.assertEqual(call("an", "/api/admin/ai", {"key": key})[0], 403)
        self.assertEqual(call(BOSS, "/api/admin/ai", {"key": "linh-tinh"})[0], 400)
        self.assertEqual(call(BOSS, "/api/admin/ai", {"key": key})[1]["on"], True)
        self.assertNotIn(key, json.dumps(call(BOSS, "/api/admin/ai")[1]))
        answers.append(("200 OK", 'Đây: ["9 giờ nhé", "Để mình hỏi", "Chưa rõ"]'))
        self.assertEqual(ask("binh", g)[1], {"ai": True, "replies": ["9 giờ nhé", "Để mình hỏi", "Chưa rõ"], "note": ""})
        sent = got[-1]["messages"][0]["content"]
        self.assertIn("Người 1: Mấy giờ họp vậy?", sent)
        for bad in (("401 Unauthorized", ""), ("200 OK", "không phải json")):     # AI lỗi: vẫn có gợi ý
            answers.append(bad)
            r = ask("binh", g)[1]
            self.assertEqual((r["ai"], len(r["replies"]), bool(r["note"])), (False, 3, True))
        app.AI_PER_USER, old = 0, app.AI_PER_USER
        self.assertFalse(ask("binh", g)[1]["ai"])
        app.AI_PER_USER = old
        self.assertEqual(call(BOSS, "/api/admin/ai", {"key": ""})[1]["on"], False)

    def test_bots(self):
        got, answers = [], []
        def fake(env, start):
            got.append((env["PATH_INFO"], env.get("HTTP_X_API_KEY") or env.get("HTTP_X_GOOG_API_KEY") or env.get("HTTP_AUTHORIZATION"), json.loads(env["wsgi.input"].read(int(env["CONTENT_LENGTH"])))))
            code, body = answers.pop(0)
            start(code, [("Content-Type", "application/json")])
            return [json.dumps(body).encode()]
        api = make_server("127.0.0.1", 0, fake, handler_class=Quiet)
        threading.Thread(target=api.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{api.server_port}"
        app.AI_URL, app.GEMINI_URL, app.ZAI_URL = base + "/claude", base + "/gemini/{}", base + "/zai"
        claude = lambda t: ("200 OK", {"content": [{"type": "text", "text": t}]})
        gemini = lambda t: ("200 OK", {"candidates": [{"content": {"parts": [{"text": t}]}}]})
        names = lambda who: {c["peer"] for c in sync(who)["chats"]}
        send = lambda who, to, text: call(who, "/api/messages", {"to": to, "text": text})
        CK, GK = "sk-ant-" + "a" * 30, "AIza" + "b" * 35
        self.assertFalse({app.ASK, app.CARE} & names("an"))
        self.assertEqual(send("an", app.CARE, "alo")[0], 403)
        for n in ("Tam_Su", "hoi.ai"):
            self.assertEqual(register(n)[0], 400)
        # chỉ có Gemini: có Hỏi AI, không có Tâm sự
        self.assertEqual(call(BOSS, "/api/admin/ai", {"key": GK})[1]["gemini"], True)
        self.assertIn(app.ASK, names("an"))
        self.assertNotIn(app.CARE, names("an"))
        mid = send("an", app.ASK, "1+1?")[1]["ai"]
        answers.append(gemini("2"))
        self.assertEqual(call("binh", "/api/ai", {"id": mid})[0], 404)
        self.assertEqual(call("an", "/api/ai", {"id": mid})[0], 200)
        self.assertEqual(call("an", "/api/ai", {"id": mid})[0], 400)         # không trả lời hai lần
        self.assertEqual(texts("an", app.ASK), ["1+1?", "2"])
        self.assertEqual(texts("binh", app.ASK), [])
        self.assertEqual((got[-1][1], got[-1][2]["contents"]), (GK, [{"role": "user", "parts": [{"text": "1+1?"}]}]))
        # Gemini hết lượt ở cả ba mô hình thì tự sang Z.AI
        QK, busy = "c" * 32 + "." + "K" * 16, ("429 Too Many Requests", {})
        zai = lambda x: ("200 OK", {"choices": [{"message": {"content": x, "reasoning_content": "nghĩ thầm"}}]})
        app.check_key = real_check
        answers.append(("401 Unauthorized", {}))
        self.assertEqual(call(BOSS, "/api/admin/ai", {"key": QK})[0], 400)          # key sai: không lưu
        self.assertFalse(app.ZAI_FILE.exists())
        answers.append(zai("chào"))
        r = call(BOSS, "/api/admin/ai", {"key": QK})[1]
        self.assertEqual((r["kind"], r["zai"], r["warning"]), ("zai", True, ""))
        answers.append(("401 Unauthorized", {}))
        self.assertEqual(call(BOSS, "/api/admin/ai", {"key": "d" * 32 + "." + "K" * 16})[0], 400)
        self.assertEqual(app.zai_key(), QK)                                        # key mới sai thì giữ key cũ
        app.check_key = lambda kind: None
        mid = send("an", app.ASK, "thủ đô?")[1]["ai"]
        answers += [busy, busy, busy, busy, zai("Hà Nội")]
        self.assertEqual(call("an", "/api/ai", {"id": mid})[0], 200)
        self.assertEqual(texts("an", app.ASK)[-1], "Hà Nội")
        self.assertEqual([x[0] for x in got[-5:]], ["/gemini/" + m for m in app.GEMINI_MODELS] + ["/zai"] * 2)
        self.assertEqual((got[-1][1], got[-1][2]["messages"][0]["role"]), ("Bearer " + QK, "system"))
        self.assertEqual([x[2]["model"] for x in got[-2:]], list(app.ZAI_MODELS))
        self.assertFalse(app.ZAI_LOCK.locked())
        self.assertEqual(next(c for c in sync("an")["chats"] if c["peer"] == app.ASK)["via"], ["gemini", "zai"])
        call(BOSS, "/api/admin/ai", {"kind": "zai", "key": ""})
        self.assertFalse(app.ZAI_FILE.exists())
        call("an", "/api/ai/clear", {"to": app.ASK})
        send("an", app.ASK, "1+1?")
        # thêm Claude: Tâm sự dùng Claude, không bao giờ gửi cho Gemini
        call(BOSS, "/api/admin/ai", {"key": CK})
        mid = send("an", app.CARE, "Hôm nay mình buồn, cứ từ từ kể nhé")[1]["ai"]
        self.assertEqual(len(texts("an", app.CARE)), 1)                      # "từ từ" không phải dấu hiệu nguy hiểm
        answers.append(claude("Mình nghe đây"))
        self.assertEqual(call("an", "/api/ai", {"id": mid})[0], 200)
        self.assertEqual(got[-1][:2], ("/claude", CK))
        self.assertEqual(got[-1][2]["system"], app.CARE_PROMPT)
        care = next(c for c in sync("an")["chats"] if c["peer"] == app.CARE)
        self.assertNotIn("nghe", json.dumps([care, sync("an")["unread"]], ensure_ascii=False))     # không lộ nội dung ở danh sách/thông báo
        self.assertEqual(call("an", f"/api/upload?to={quote(app.CARE)}", raw=PNG)[0], 403)
        # dấu hiệu nguy hiểm: có số hỗ trợ ngay cả khi AI hỏng, không lặp liên tục
        mid = send("an", app.CARE, "mình không muốn sống nữa")[1]["ai"]
        self.assertEqual(texts("an", app.CARE)[-1], app.CRISIS_CARD)
        answers.append(("500 Internal Server Error", {}))
        self.assertEqual(call("an", "/api/ai", {"id": mid})[0], 502)
        app.AI_PER_USER, old = 0, app.AI_PER_USER
        answers.append(claude("Mình lo cho bạn"))
        self.assertEqual(call("an", "/api/ai", {"id": mid})[0], 200)         # hết lượt vẫn trả lời khi nguy hiểm
        self.assertEqual(got[-1][2]["messages"][-1]["role"], "user")
        self.assertIn("không muốn sống", got[-1][2]["messages"][-1]["content"])
        self.assertEqual(call("an", "/api/ai", {"id": send("an", app.CARE, "ừ")[1]["ai"]})[0], 429)
        app.AI_PER_USER = old
        send("an", app.CARE, "muốn chết quá")
        self.assertEqual(texts("an", app.CARE).count(app.CRISIS_CARD), 1)
        for bad in ("tự tử", "tu tu", "Tự sát", "em muon chet", "ko muốn sống", "I want to die", "chán sống rồi"):
            self.assertTrue(app.CRISIS.search(bad), bad)
        for ok in ("từ từ thôi", "tủ tư liệu", "sống vui", "muốn chơi", "tự học", "tu hành"):
            self.assertFalse(app.CRISIS.search(ok), ok)
        self.assertEqual(call("an", "/api/ai/clear", {"to": app.CARE})[0], 200)
        self.assertEqual(texts("an", app.CARE), [])
        self.assertEqual(texts("an", app.ASK), ["1+1?"])
        self.assertEqual(call("an", "/api/ai/clear", {"to": "binh"})[0], 400)
        for kind in ("claude", "gemini"):
            call(BOSS, "/api/admin/ai", {"kind": kind, "key": ""})
        self.assertFalse({app.ASK, app.CARE} & names("an"))

    def test_avatar(self):
        name = call("an", "/api/avatar", raw=PNG)[1]["avatar"]
        self.assertEqual(sync("chi")["avatars"]["an"], name)
        self.assertEqual(call("chi", "/img/" + name)[0], 200)
        new = call("an", "/api/avatar", raw=PNG)[1]["avatar"]
        self.assertFalse((app.UPLOAD_DIR / name).exists())                 # ảnh cũ được dọn
        self.assertEqual(call("an", "/api/avatar", raw=b"khong phai anh")[0], 400)
        g = self.group("binh")
        self.assertEqual(call("binh", f"/api/avatar?group={g[1:]}", raw=PNG)[0], 403)
        photo = call("an", f"/api/avatar?group={g[1:]}", raw=PNG)[1]["avatar"]
        self.assertEqual(next(c for c in sync("binh")["chats"] if c["peer"] == g)["avatar"], photo)
        call("an", "/api/group/delete", {"id": int(g[1:])})
        self.assertFalse((app.UPLOAD_DIR / photo).exists())
        self.assertTrue((app.UPLOAD_DIR / new).exists())

    def test_voice_and_forward(self):
        g = self.group("binh")
        self.assertEqual(call("an", f"/api/upload-voice?to={quote(g)}&dur=7", raw=b"\x1a\x45\xdf\xa3" + b"a" * 99)[0], 200)
        self.assertEqual(call("an", f"/api/upload-voice?to={quote(g)}&dur=7", raw=b"<html>")[0], 400)
        m = sync("binh", g)["messages"][-1]
        self.assertEqual(m["audio"]["dur"], 7)
        self.assertEqual([call(w, "/audio/" + m["audio"]["name"])[0] for w in ("binh", "chi")], [200, 404])
        fwd = lambda who, i, *to: call(who, "/api/forward", {"id": i, "to": list(to)})[0]
        self.assertEqual(fwd("chi", m["id"], "an"), 404)                   # không thấy tin thì không chuyển được
        self.assertEqual(fwd("binh", m["id"], "chi"), 403)                 # chưa kết bạn
        self.assertEqual(fwd("binh", m["id"]), 400)
        self.assertEqual(fwd("binh", m["id"], "an", "binh"), 200)          # tới bạn bè và Cloud của mình
        copy = sync("binh", "binh")["messages"][-1]["audio"]["name"]
        call("an", "/api/recall", {"id": m["id"]})
        self.assertFalse((app.UPLOAD_DIR / m["audio"]["name"]).exists())
        self.assertEqual(call("binh", "/audio/" + copy)[0], 200)           # bản đã chuyển vẫn còn
        self.assertEqual(call("an", "/audio/" + copy)[0], 404)             # Cloud của người khác

    def test_cloud_is_private(self):
        self.assertEqual(say("an", "an", "ghi chú riêng"), 200)
        self.assertEqual(texts("an", "an")[-1], "ghi chú riêng")
        self.assertFalse(sync("binh", "an")["messages"][-1:] and "ghi chú riêng" in texts("binh", "an"))
        self.assertNotIn("an", [x["peer"] for x in sync("an")["unread"]])
        self.assertEqual(call("chi", f"/api/messages?with=an")[1][-1:] and [x for x in texts("chi", "an") if "riêng" in x], [])

    def test_pin_mute_hide(self):
        g = self.group("binh")
        for i in range(4):
            say("an", g, f"m{i} https://vd.vn/{i}.")
        ids = [m["id"] for m in sync("an", g)["messages"]]
        pin = lambda who, i, on=True, peer=g: call(who, "/api/pin", {"peer": peer, "id": i, "on": on})[0]
        self.assertEqual([pin("binh", i) for i in ids], [200, 200, 200, 400])
        self.assertEqual(pin("chi", ids[3]), 403)
        self.assertEqual(pin("an", ids[3], peer="binh"), 404)              # tin không thuộc cuộc trò chuyện đó
        self.assertEqual([x["id"] for x in sync("an", g)["pins"]], ids[2::-1])
        call("an", "/api/recall", {"id": ids[0]})
        pin("an", ids[1], False)
        self.assertEqual([x["id"] for x in sync("binh", g)["pins"]], [ids[2]])
        self.assertEqual(call("binh", "/api/hide", {"id": ids[3]})[0], 200)
        self.assertNotIn(ids[3], [m["id"] for m in sync("binh", g)["messages"]])
        self.assertIn(ids[3], [m["id"] for m in sync("an", g)["messages"]])
        self.assertEqual(call("chi", "/api/hide", {"id": ids[3]})[0], 404)
        self.assertEqual([x["url"] for x in call("binh", f"/api/media?with={quote(g)}")[1]["links"]], ["https://vd.vn/2", "https://vd.vn/1"])
        self.assertEqual(call("chi", f"/api/media?with={quote(g)}")[0], 403)
        say("an", "", "mới nhất ở phòng chung")
        call("binh", "/api/pref", {"peer": "chi", "key": "pinned", "on": True})
        call("binh", "/api/pref", {"peer": g, "key": "pinned", "on": True})
        call("binh", "/api/pref", {"peer": g, "key": "muted", "on": True})
        top = sync("binh")["chats"][0]
        self.assertEqual((top["peer"], top["pinned"], top["muted"]), (g, True, True))
        self.assertFalse(sync("an")["chats"][0]["pinned"])                 # tùy chọn riêng từng người

    def test_poll(self):
        g = self.group("binh")
        make = lambda to, opts, **k: call("an", "/api/poll/create", {"to": to, "question": "Ăn gì?", "options": opts, **k})[0]
        self.assertEqual(make("binh", ["a", "b"]), 400)                    # không dùng trong chat riêng
        self.assertEqual(make(g, ["a", " a "]), 400)
        self.assertEqual(make(g, ["Phở", "Bún"]), 200)
        poll = lambda: sync("binh", g)["messages"][-1]["poll"]
        pid = poll()["id"]
        vote = lambda who, i: call(who, "/api/poll/vote", {"id": pid, "idx": i})[0]
        self.assertEqual([vote("an", 0), vote("binh", 0), vote("binh", 1), vote("chi", 0), vote("an", 9)], [200, 200, 200, 404, 400])
        self.assertEqual([o["voters"] for o in poll()["options"]], [["an"], ["binh"]])
        vote("an", 0)                                                      # bấm lại để bỏ chọn
        self.assertEqual([o["voters"] for o in poll()["options"]], [[], ["binh"]])
        self.assertEqual(call("binh", "/api/poll/close", {"id": pid})[0], 403)
        self.assertEqual(call("an", "/api/poll/close", {"id": pid})[0], 200)
        self.assertEqual(vote("an", 0), 400)
        make(g, ["x", "y", "z"], multi=True)
        pid = poll()["id"]
        vote("an", 0), vote("an", 2)
        self.assertEqual([len(o["voters"]) for o in poll()["options"]], [1, 0, 1])
        self.assertEqual(call("an", "/api/forward", {"id": sync("an", g)["messages"][-1]["id"], "to": ["binh"]})[0], 400)
        call("an", "/api/group/delete", {"id": int(g[1:])})
        self.assertEqual(app.query("SELECT COUNT(*) FROM polls WHERE id=?", (pid,))[0][0], 0)

    def test_card_rules(self):
        c = lambda *names: [("3 4 5 6 7 8 9 10 J Q K A 2".split().index(n[:-1])) * 4 + "bcrh".index(n[-1]) for n in names]      # b bích, c chuồn, r rô, h cơ
        kind = lambda *n: (tienlen.combo(c(*n)) or [None])[0]
        self.assertEqual([kind("3b"), kind("3b", "3h"), kind("3b", "4h"), kind("3b", "4h", "5c"), kind("Kb", "Ab", "2b"), kind("7b", "7c", "7r", "7h")],
                         ["don", "doi", None, "sanh", None, "tu"])
        self.assertEqual(kind("3b", "3c", "4b", "4c", "5b", "5c"), "thong")
        self.assertIsNone(kind("3b", "3c", "4b", "4c"))
        win = lambda a, b: tienlen.beats(tienlen.combo(c(*a)), tienlen.combo(c(*b)))
        thong3, tu = ["3b", "3c", "4b", "4c", "5b", "5c"], ["9b", "9c", "9r", "9h"]
        for a, b, ok in ((["3h"], ["3b"], 1), (["2b"], ["Ah"], 1), (["4b", "4c"], ["3h"], 0), (["4b", "5b", "6h"], ["4c", "5c", "6r"], 1), (thong3, ["2h"], 1),
                         (thong3, ["2b", "2h"], 0), (tu, ["2b", "2h"], 1), (tu, thong3, 1), (thong3, tu, 0), (thong3 + ["6b", "6c"], tu, 1), (tu, ["Ah"], 0),
                         (["3b", "4b", "5b", "6b"], ["3c", "4c", "5c"], 0)):
            self.assertEqual(win(a, b), bool(ok), (a, b))

    def test_card_bots_always_finish(self):
        import random
        for seed in range(300):
            s = tienlen.deal([tienlen.BOT + str(i) for i in range(2 + seed % 3)], rng=random.Random(seed), leader=None if seed % 2 else 0)
            total = sum(map(len, s["hands"]))
            for step in range(400):
                if s["over"]:
                    break
                tienlen.auto(s)
            self.assertTrue(s["over"], seed)
            self.assertEqual(sorted(s["order"]), list(range(len(s["players"]))))
            self.assertEqual(sum(s["scores"].values()), sum(range(len(s["players"]))))
            self.assertEqual(total, 13 * len(s["players"]))

    def test_game_rooms(self):
        g = self.group("binh")
        self.assertEqual(call("an", "/api/game/create", {"to": g, "kind": "gi-do"})[0], 400)
        self.assertEqual(call("chi", "/api/game/create", {"to": g, "kind": "bia"})[0], 403)
        rid = call("an", "/api/game/create", {"to": g, "kind": "bai"})[1]["room"]
        m = sync("binh", g)["messages"][-1]
        self.assertEqual(m["room"], {"id": rid, "title": "🎮 Tiến lên miền Nam", "game": "bai"})
        act = lambda who, a, **k: call(who, "/api/game/cards", {"room": rid, "act": a, **k})
        self.assertEqual(act("an", "start")[0], 404)                       # chưa vào phòng
        self.assertEqual(call("chi", "/api/room/join", {"room": rid})[0], 404)
        r = call("an", "/api/room/join", {"room": rid})[1]
        self.assertEqual((r["game"], r["creator"]), ("bai", "an"))
        call("binh", "/api/room/join", {"room": rid})
        self.assertEqual(act("an", "start", bots=1)[0], 200)
        see = lambda who: call(who, "/api/game/cards?room=" + rid)[1]["game"]
        a, b = see("an"), see("binh")
        self.assertEqual([len(a["hand"]), len(b["hand"]), len(a["players"])], [13, 13, 3])
        self.assertFalse(set(a["hand"]) & set(b["hand"]))
        self.assertNotIn("hands", json.dumps(a))                           # không lộ bài người khác
        self.assertEqual(act("binh", "start")[0], 400)                     # ván chưa xong
        state = json.loads(app.query("SELECT state FROM card_games WHERE room=?", (rid,))[0][0])
        state.update(turn=0, must=None, table=[])
        app.query("UPDATE card_games SET state=? WHERE room=?", (json.dumps(state), rid))
        self.assertEqual(act("binh", "play", cards=[state["hands"][1][0]])[0], 400)      # chưa tới lượt
        self.assertEqual(act("an", "play", cards=[state["hands"][1][0]])[0], 400)        # bài của người khác
        self.assertEqual(act("an", "pass")[0], 400)
        self.assertEqual(act("an", "play", cards=[state["hands"][0][0]])[0], 200)
        self.assertEqual(see("binh")["turn"], "binh")
        state = json.loads(app.query("SELECT state FROM card_games WHERE room=?", (rid,))[0][0])
        state["time"] -= 60                                                # binh hết giờ: tự bỏ lượt
        app.query("UPDATE card_games SET state=? WHERE room=?", (json.dumps(state), rid))
        self.assertNotEqual(see("an")["turn"], "binh")
        rid = call("an", "/api/game/create", {"to": g, "kind": "bia"})[1]["room"]
        for who, n in (("an", 200), ("binh", 200)):
            self.assertEqual(call(who, "/api/room/join", {"room": rid})[0], n)
        app.query("INSERT INTO peers VALUES(?,?,?)", (rid, "x", app.time.time()))
        app.query("DELETE FROM peers WHERE room=? AND name='binh'", (rid,))
        self.assertEqual(call("binh", "/api/room/join", {"room": rid})[0], 403)          # bia chỉ 2 người

    def test_update(self):
        root = Path(__file__).resolve().parent.parent
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            target, inbox = d / "app", d / "tai ve"
            (target / "web").mkdir(parents=True)
            inbox.mkdir()
            (target / "app1.py").write_text('APP_VERSION = "2026.1.9"\n')
            (target / "chat.db").write_text("du lieu")
            def make(name, version, **extra):
                with zipfile.ZipFile(inbox / name, "w") as z:
                    z.writestr("app1.py", f'APP_VERSION = "{version}"\n')
                    for f in ("index.html", "app.js", "app.css"):
                        z.writestr("web/" + f, "moi")
                    for k, v in extra.items():
                        z.writestr(k, v)
            now = (2026, 1, 9)
            make("qx-chat.zip", "2026.1.8")
            self.assertIsNone(cap_nhat.find_newer([inbox], now))
            make("qx-chat (1).zip", "2026.1.10")                      # 10 mới hơn 9
            make("qx-chat (2).zip", "2027.1.1", **{"chat.db": "x"})   # đòi ghi đè dữ liệu
            make("qx-chat (3).zip", "2027.1.1", **{"../x.py": ""})
            make("qx-chat (4).zip", "2027.1.1", **{"loi.py": "def ("})
            version, path, files = cap_nhat.find_newer([inbox], now)
            self.assertEqual(path.name, "qx-chat (1).zip")
            keep, _ = cap_nhat.install(files, target)
            self.assertIn("2026.1.10", (target / "app1.py").read_text())
            self.assertIn("2026.1.9", (keep / "app1.py").read_text())
            self.assertEqual((target / "chat.db").read_text(), "du lieu")
        # mọi tệp của dự án đều được cap_nhat.py chấp nhận
        for f in root.rglob("*"):
            rel = f.relative_to(root).as_posix()
            if f.is_file() and "__pycache__" not in rel and f.suffix in (".py", ".bat", ".js", ".css", ".html", ".png", ".md") and not rel.startswith("backups/"):
                self.assertTrue(cap_nhat.CODE.fullmatch(rel), rel)

    def test_backup(self):
        sao_luu.main()
        z = zipfile.ZipFile(sorted((Path(TMP.name) / "backups").glob("*.zip"))[-1])
        self.assertIn("chat.db", z.namelist())

def make_docx(paras, margins=(1134, 1134, 1701, 1134), font="Times New Roman", extra=None):
    """Tệp .docx nhỏ nhất để thử: paras = [(chữ, căn, cỡ, đậm, nghiêng)]."""
    ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    esc = lambda t: t.replace("&", "&amp;").replace("<", "&lt;")
    body = "".join(f'<w:p><w:pPr><w:spacing w:line="276"/><w:ind w:firstLine="{720 if al == "both" else 0}"/><w:jc w:val="{al}"/></w:pPr><w:r><w:rPr><w:rFonts w:ascii="{font}" w:hAnsi="{font}"/>'
                   f'{"<w:b/>" if b else ""}{"<w:i/>" if i else ""}<w:sz w:val="{int(size * 2)}"/></w:rPr><w:t xml:space="preserve">{esc(t)}</w:t></w:r></w:p>' for t, al, size, b, i in paras)
    top, bottom, left, right = margins
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", f'<?xml version="1.0"?><w:document {ns}><w:body>{body}<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="{top}" w:bottom="{bottom}" w:left="{left}" w:right="{right}"/></w:sectPr></w:body></w:document>')
        for name, data in (extra or {}).items():
            z.writestr(name, data)
    return out.getvalue()

GOOD_DOC = [("UBND TỈNH NAM ĐỊNH", "center", 13, 0, 0), ("SỞ NỘI VỤ", "center", 13, 1, 0), ("Số: 05/QĐ-SNV", "center", 13, 0, 0), ("CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM", "center", 13, 1, 0),
            ("Độc lập - Tự do - Hạnh phúc", "center", 14, 1, 0), ("Nam Định, ngày 05 tháng 3 năm 2026", "center", 14, 0, 1), ("QUYẾT ĐỊNH", "center", 14, 1, 0), ("Về việc thành lập Tổ công tác", "center", 14, 1, 0),
            ("Căn cứ Nghị định số 30/2020/NĐ-CP ngày 05 tháng 3 năm 2020 của Chính phủ về công tác văn thư;", "both", 14, 0, 1), ("Theo đề nghị của Chánh Văn phòng Sở.", "both", 14, 0, 1),
            ("Quyết định này có hiệu lực kể từ ngày ký. Các phòng, ban và cá nhân có liên quan chịu trách nhiệm thi hành theo quy định tại khoản 2 Điều 5 của Quy chế làm việc./.", "both", 14, 0, 0),
            ("Nơi nhận:", "left", 12, 1, 1), ("- Như trên;", "left", 11, 0, 0), ("- Lưu: VT, VP.", "left", 11, 0, 0), ("GIÁM ĐỐC", "center", 14, 1, 0), ("Nguyễn Văn An", "center", 14, 1, 0)]

class VanBan(unittest.TestCase):
    """Soát lỗi văn bản hành chính."""
    words = lambda self, text: {i["sai"].strip(): i["dung"].strip() for i in chinh_ta.check_spelling(text)}

    def test_spelling(self):
        for wrong, right in (("Thực hiên nhiệm vụ", "Thực hiện"), ("theo quy đinh mới", "quy định"), ("bổ xung hồ sơ", "bổ sung"), ("nghành giáo dục", "ngành"), ("nghiã vụ quân sự", "nghĩa"), ("QUYÊT ĐỊNH", "QUYẾT ĐỊNH"), ("các ban nghành", "ngành"), ("thựchiện tốt", "thực hiện")):
            self.assertIn(right, self.words(wrong).values(), wrong)
        for fine in ("hành vi vi phạm pháp luật và biện pháp pháp lý", "thuế xuất khẩu và gia công xuất khẩu", "cũng cố gắng hết sức", "nguyên nhân chủ quan, cơ quan dân cử", "các cán bộ y tế tại cơ sở y tế", "Huyện Đắk Glong, tỉnh Đắk Lắk; Mác - Lênin",
                     "gửi email, website, internet", "hòa giải, hoà giải, thủy lợi, thuỷ lợi, quý, quí", "chủ quán, lịch sự, thứ trưởng, thị trưởng", "trở thành thành viên", "khúc khuỷu, ngoằn ngoèo, khuya, xoong, giếng, gìn giữ, quốc, quyển"):
            self.assertEqual(self.words(fine), {}, fine)

    def test_capitals(self):
        fix = lambda t: [i["dung"] for i in chinh_ta.check_capitals(t)]
        self.assertEqual(fix("theo Khoản 2 điều 5 Nghị định"), ["khoản", "Điều"] if fix("theo Khoản 2 điều 5 Nghị định")[0] == "khoản" else ["Điều", "khoản"])
        self.assertEqual(fix("của Uỷ Ban Nhân Dân tỉnh"), ["Uỷ ban nhân dân"])
        self.assertEqual(fix("tại thành phố Hồ Chí Minh"), ["Thành phố Hồ Chí Minh"])
        self.assertEqual(fix("họp vào thứ hai, ngày 28"), ["Hai"])
        for fine in ("Căn cứ điểm a khoản 2 Điều 103 Mục 5 Chương XII Phần I của Bộ luật Hình sự.", "Hội đồng nhân dân tỉnh Sơn La, thành phố Thái Nguyên, Thủ đô Hà Nội, Quận 1.", "Các cơ sở y tế và cán bộ tài chính của xã.", "TP. Hà Nội; ThS. Lê An; v.v. và các việc khác", "tổ chức phi chính phủ"):
            self.assertEqual(fix(fine), [], fine)

    def test_good_document(self):
        r = van_ban.check(*van_ban.load(make_docx(GOOD_DOC), "a.docx"))
        self.assertEqual((r["hanh_chinh"], r["loai"], r["loi"]), (True, "Quyết định", []))

    def test_layout(self):
        bad = list(GOOD_DOC)
        bad[2], bad[5], bad[9] = ("Số 5/TB – SNV", "center", 13, 0, 0), ("Nam Định ngày 5 tháng 2 năm 2026", "center", 14, 0, 0), ("Theo đề nghị của Chánh Văn phòng Sở;", "both", 14, 0, 0)
        bad[12] = ("- Như trên", "left", 11, 0, 0)
        r = van_ban.check(*van_ban.load(make_docx(bad, (850, 1134, 1134, 1134), "Arial"), "a.docx"))
        said, fixes = " | ".join(i["ly_do"] for i in r["loi"]), [i["dung"] for i in r["loi"]]
        for part in ("Lề trên đang là 15 mm", "Lề trái đang là 20 mm", "Times New Roman, đang có: Arial", "thông báo", "phải in nghiêng", "kết thúc bằng dấu chấm (.)", "Cuối mỗi dòng nơi nhận"):
            self.assertIn(part, said)
        self.assertIn("Số: 05/TB-SNV", fixes)
        self.assertIn("Nam Định, ngày 05 tháng 02 năm 2026", fixes)

    def test_other_kinds(self):
        text = van_ban.check(van_ban.from_text("Chào cả nhà, tối nay mình ăn lẩu nhé."))
        self.assertEqual((text["hanh_chinh"], text["loi"]), (False, []))
        youth = van_ban.check(van_ban.from_text("ĐOÀN TNCS HỒ CHÍ MINH\nSố: 5/KH-ĐTN\nKẾ HOẠCH\nNơi nhận:\n- Lưu VP"))
        self.assertTrue(any("Đoàn" in n for n in youth["ghi_chu"]) and not any(i["nhom"] == "the-thuc" for i in youth["loi"]))
        self.assertTrue(van_ban.check(van_ban.from_text("TỐI MẬT\nSố: 01/BC-UBND"))["mat"])

    def test_auto_fix(self):
        bad = list(GOOD_DOC)
        bad[2], bad[5], bad[9] = ("Số 5/QĐ – SNV", "center", 13, 0, 0), ("Nam Định ngày 5 tháng 2 năm 2026", "center", 14, 0, 0), ("Theo đề nghị của Chánh Văn phòng Sở;", "both", 14, 0, 0)
        bad[10] = ("Các phòng, ban xử dụng kinh phí theo quy đinh tại Khoản 2 điều 5 của Quy chế ,chịu trách nhiệm thi hành  kể từ ngày ký./.", "left", 12, 0, 0)
        bad[13] = ("- Phòng Hành chính", "left", 12, 0, 0)
        raw = make_docx(bad, (850, 1134, 1134, 1134), "Arial")
        found = van_ban.check(*van_ban.load(raw, "a.docx"))["loi"]
        fixed = sua_van_ban.apply(raw, [k for k, i in enumerate(found) if i["tu_sua"]], {})
        paras, page = van_ban.load(fixed, "a.docx")
        self.assertEqual([i["ly_do"] for i in van_ban.check(paras, page)["loi"]], [])
        text = van_ban.plain(paras)
        for part in ("Số: 05/QĐ-SNV", "Nam Định, ngày 05 tháng 02 năm 2026", "sử dụng kinh phí theo quy định tại khoản 2 Điều 5 của Quy chế, chịu", "- Phòng Hành chính;\n- Lưu: VT."):
            self.assertIn(part, text)
        self.assertEqual(sua_van_ban.apply(raw, [], {}).count(b"word/document.xml"), 2)

    def test_edit_by_hand(self):
        ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" xmlns:w14="http://schemas.microsoft.com/office/word/2010/wordml" mc:Ignorable="w14"'
        xml = f'<w:document {ns}><w:body><w:p><w:pPr><w:jc w:val="center"/></w:pPr><w:r><w:rPr><w:b/></w:rPr><w:t>Kính gửi: </w:t></w:r><w:r><w:rPr><w:i/></w:rPr><w:t>phòng A</w:t><w:tab/><w:t>số 1</w:t></w:r></w:p><w:p><w:r><w:t>Giữ nguyên</w:t></w:r></w:p><w:p><w:r><w:t>Bỏ đoạn này</w:t></w:r></w:p><w:p/></w:body></w:document>'
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as z:
            z.writestr("word/document.xml", xml)
            z.writestr("word/media/a.bin", b"anh" * 100)
        raw = out.getvalue()
        new = sua_van_ban.apply(raw, [], {"0": "Kính gửi: phòng Tài chính\tsố 1\nDòng mới", "2": ""})
        paras, _ = van_ban.read_docx(new)
        self.assertEqual([p.text for p in paras], ["Kính gửi: phòng Tài chính\tsố 1", "Dòng mới", "Giữ nguyên", ""])
        self.assertEqual([(r[0], r[3], r[4]) for r in paras[0].runs], [("Kính gửi: ", True, False), ("phòng Tài chính\tsố 1", False, True)])      # chữ mới theo kiểu của chữ bị thay
        self.assertEqual(paras[1].align, "center")
        z = zipfile.ZipFile(io.BytesIO(new))
        self.assertIn(b"xmlns:w14=", z.read("word/document.xml"))           # thiếu khai báo này là Word báo tệp hỏng
        self.assertEqual(z.read("word/media/a.bin"), b"anh" * 100)
        for texts in ({"99": "x"}, {"a": "x"}, {"0": 5}):
            with self.assertRaises(van_ban.DocError):
                sua_van_ban.apply(raw, [], texts)
        self.assertEqual([p.text for p in van_ban.read_docx(sua_van_ban.apply(raw, [-1, 999, "x", True, None], {}))[0]], [p.text for p in van_ban.read_docx(raw)[0]])
        van_ban.read_docx(sua_van_ban.apply(raw, [], {"1": "a\x00b\x0b\ud800 <&> ]]>"}))      # ký tự cấm trong XML
        with self.assertRaises(van_ban.DocError):                          # văn bản đã ký số: không sửa
            sua_van_ban.apply(make_docx(GOOD_DOC, extra={"_xmlsignatures/sig1.xml": "<a/>"}), [], {})

    def test_hostile_files(self):
        bomb = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><x>&a;</x>'
        for raw, name in ((b"", "a.docx"), (b"PK\x03\x04hong", "a.docx"), (b"%PDF-1.4", "a.pdf"), (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 600, "a.doc"), (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\xff" * 5000, "a.doc"),
                          (make_docx([("a", "left", 12, 0, 0)], extra={"word/styles.xml": bomb}), "a.docx")):
            with self.assertRaises(van_ban.DocError, msg=name):
                van_ban.check(*van_ban.load(raw, name))
        with self.assertRaises(van_ban.DocError):
            van_ban.check(van_ban.from_text("a " * 200_000))
        for text in ("x" * 290_000, " " * 290_000 + "a", "a (" * 90_000, "ngày " * 58_000, "quyêt định. " * 24_000, "Độc lập - " * 29_000, "Số " * 95_000, "a b, " * 55_000):
            start = time.time()
            van_ban.check(van_ban.from_text("Kính gửi: A\nNơi nhận:\n" + text))
            self.assertLess(time.time() - start, 12, text[:20])

    def test_ai_part_only_keeps_real_quotes(self):
        app.ai_sources, old = (lambda: [("Thử", lambda t, system="": 'Kết quả: [{"sai": "ăn cơn", "dung": "ăn cơm", "ly_do": "sai"}, {"sai": "không có thật", "dung": "x"}, 5]')]), app.ai_sources
        try:
            self.assertEqual([(i["sai"], i["dung"]) for i in app.ai_doc("Tối nay ăn cơn ở nhà")], [("ăn cơn", "ăn cơm")])
        finally:
            app.ai_sources = old

class KhoDuLieu(unittest.TestCase):
    """Kho dữ liệu ngoài: máy chủ mất ổ đĩa vẫn lấy lại đủ, và không bao giờ ghi đè dữ liệu cũ bằng dữ liệu trống."""
    def setUp(self):
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        self.box, self.down = box, down = {}, []
        class S3(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            def answer(self, code, body=b""):
                self.send_response(code); self.send_header("Content-Length", str(len(body))); self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(body)
            def run(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                path, _, q = self.path.partition("?")
                if not path.startswith("/storage/v1/s3/b"):
                    return self.answer(400)
                path = path[len("/storage/v1/s3"):]
                name = path.split("/", 2)[2] if path.count("/") > 1 else ""
                if down or not re.match(r"AWS4-HMAC-SHA256 Credential=id/\d{8}/ap-southeast-1/s3/", self.headers["Authorization"]):
                    return self.answer(403, b"<Error><Code>AccessDenied</Code></Error>")
                if not name:
                    return self.answer(200, ("<L>" + "".join(f"<Key>{k}</Key>" for k in box if k.startswith("ngay/")) + "</L>").encode())
                if self.command == "PUT":
                    box[name] = body
                elif name not in box:
                    return self.answer(404, b"<Error><Code>NoSuchKey</Code></Error>")
                elif self.command == "DELETE":
                    del box[name]
                    return self.answer(204)
                self.answer(200, box[name] if self.command != "PUT" else b"")
            do_GET = do_PUT = do_DELETE = do_HEAD = run
            def log_message(self, *a): pass
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), S3)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.dirs = []

    def tearDown(self):
        self.srv.shutdown(); self.srv.server_close()
        for d in self.dirs:
            d.cleanup()

    def server(self):
        self.dirs.append(tempfile.TemporaryDirectory())
        return kho.Kho(kho.Bucket(f"http://127.0.0.1:{self.srv.server_port}/storage/v1/s3/", "b", "id", "key", "ap-southeast-1"), self.dirs[-1].name)

    def write(self, k, text):
        with contextlib.closing(sqlite3.connect(k.base / "chat.db")) as con, con:
            con.execute("CREATE TABLE IF NOT EXISTS t(x)")
            con.execute("INSERT INTO t VALUES(?)", (text,))

    def rows(self, k):
        with contextlib.closing(sqlite3.connect(k.base / "chat.db")) as con:
            return [r[0] for r in con.execute("SELECT x FROM t")]

    def test_survives_losing_the_disk(self):
        a = self.server()
        self.assertFalse(a.restore())
        self.write(a, "mot")
        (a.base / "invite.txt").write_text("ma-moi-abc")
        (a.up / "x.jpg").write_bytes(b"anh"); a.keep("x.jpg")
        a.close()
        b = self.server()
        self.assertTrue(b.restore())
        self.assertEqual((self.rows(b), (b.base / "invite.txt").read_text()), (["mot"], "ma-moi-abc"))
        self.assertTrue(b.fetch("x.jpg") and (b.up / "x.jpg").read_bytes() == b"anh")
        self.assertFalse(b.fetch("khong-co.jpg"))
        self.write(b, "hai"); b.close()
        self.write(a, "lac"); a.close()                      # máy chủ cũ tắt sau: không được ghi đè
        c = self.server(); c.restore()
        self.assertEqual(self.rows(c), ["mot", "hai"])
        c.drop("x.jpg"); c.close()
        self.assertNotIn("tep/x.jpg", self.box)
        self.assertEqual(sum(k.startswith("ngay/") for k in self.box), 1)

    def test_never_starts_empty_when_store_fails(self):
        a = self.server(); a.restore(); self.write(a, "quy"); a.close()
        kept = self.box[kho.DATA]
        self.down.append(1)
        with self.assertRaises(kho.KhoError):
            self.server().restore()
        self.down.clear()
        self.box[kho.DATA] = b"hong"
        with self.assertRaises(Exception):
            self.server().restore()
        self.box[kho.DATA] = kept
        with self.assertRaises(kho.KhoError):
            os.environ.update(KHO_URL="https://a.b")
            try:
                kho.from_env("x")
            finally:
                del os.environ["KHO_URL"]

class OwnerName(unittest.TestCase):
    """Tên quản trị không nằm trong mã: lấy từ CHAT_OWNER, owner.txt, hoặc tài khoản đầu tiên của web đang có."""
    def test_sources(self):
        with tempfile.TemporaryDirectory() as d:
            old, env = (app.BASE, app.DB), os.environ.pop("CHAT_OWNER")
            app.BASE, app.DB = Path(d), Path(d) / "chat.db"
            try:
                self.assertEqual(app.load_owner(), "Quản trị viên")
                self.assertFalse(app.DB.exists())
                for first, want in (("thuong", "Quản trị viên"), ("LÊ THỊ CŨ", "LÊ THỊ CŨ")):
                    app.DB.unlink(missing_ok=True)
                    with contextlib.closing(sqlite3.connect(app.DB)) as con, con:
                        con.execute("CREATE TABLE users(name TEXT PRIMARY KEY)")
                        con.executemany("INSERT INTO users VALUES(?)", [(first,), ("a b",)])
                    self.assertEqual(app.load_owner(), want)
                (Path(d) / "owner.txt").write_text("\ufeffPhạm Văn Tệp\n", encoding="utf-8")
                self.assertEqual(app.load_owner(), "Phạm Văn Tệp")
                os.environ["CHAT_OWNER"] = "Tên Từ Biến"
                self.assertEqual(app.load_owner(), "Tên Từ Biến")
            finally:
                (app.BASE, app.DB), os.environ["CHAT_OWNER"] = old, env

class CloseOld(unittest.TestCase):
    """Mở bản mới khi bản chat cũ còn chiếm cổng: chỉ tắt đúng bản chat cũ, và chỉ khi được đồng ý."""
    def attempt(self, page, image, answer=""):
        import subprocess
        from http.server import BaseHTTPRequestHandler, HTTPServer
        class Old(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200); self.end_headers(); self.wfile.write(page)
            def log_message(self, *a): pass
        srv = HTTPServer(("127.0.0.1", 0), Old)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        port, calls = srv.server_port, []
        def run(cmd, **k):
            calls.append(cmd[0])
            out = {"netstat": f"\r\n  Proto  Local Address  Foreign Address  State  PID\r\n  TCP    127.0.0.1:{port}    0.0.0.0:0    LISTENING    4321\r\n"
                              f"  TCP    127.0.0.1:{port}    127.0.0.1:50000    ESTABLISHED    4321\r\n  TCP    127.0.0.1:1{port}    0.0.0.0:0    LISTENING    99\r\n",
                   "tasklist": f'"{image}","4321","Console","1","20,000 K"\r\n'}.get(cmd[0], "")
            return subprocess.CompletedProcess(cmd, 0, out, "")
        old, subprocess.run = subprocess.run, run
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                return app.close_old(port, lambda q: answer), "taskkill" in calls
        finally:
            subprocess.run = old; srv.shutdown(); srv.server_close()

    def test_close_old(self):
        page = b"<!DOCTYPE html><title>QX</title>"
        self.assertEqual(self.attempt(page, "python.exe"), (True, True))
        self.assertEqual(self.attempt(page, "python.exe", "k"), (False, False))
        self.assertEqual(self.attempt(b"<title>Trang khac</title>", "python.exe"), (False, False))
        self.assertEqual(self.attempt(page, "nginx.exe"), (False, False))

if __name__ == "__main__":
    unittest.main()
