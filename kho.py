"""Kho dữ liệu ngoài, dùng khi web chạy ở nơi xóa ổ đĩa mỗi lần khởi động lại (như Render miễn phí).

Tương thích S3: Backblaze B2, Cloudflare R2... Bật bằng 4 biến môi trường: KHO_URL, KHO_BUCKET, KHO_KEY_ID, KHO_KEY.
- Tin nhắn, tài khoản, mã mời, key AI: gói thành du-lieu.zip, gửi lên vài giây sau mỗi thay đổi và lúc web tắt; web mở lại thì lấy về.
- Ảnh, video, tệp: gửi lên ngay khi có người tải lên, lấy về khi có người xem.
- Mỗi ngày giữ thêm một bản riêng, 7 ngày gần nhất, phòng khi lỡ xóa nhầm.
Không cần cài thư viện. Kho phải để riêng tư (Private).
"""
import hashlib, hmac, http.client, os, re, secrets, sqlite3, sys, tempfile, threading, time, zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote, urlsplit
from xml.etree import ElementTree

DATA, HOLDER, DAYS = "du-lieu.zip", "nguoi-giu.txt", 7
SMALL = ("invite.txt", "recovery.txt", "owner.txt", "ai_key.txt", "ai_key_gemini.txt", "ai_key_zai.txt")
CACHE_BYTES = 700 * 1024 * 1024      # ảnh, tệp giữ tạm trên máy chủ; quá mức này thì bỏ bớt cái cũ (trong kho vẫn còn)

class KhoError(Exception):
    pass

class Bucket:
    """Gửi, lấy, xóa đối tượng qua giao thức S3 (chữ ký AWS v4)."""
    def __init__(self, url, bucket, key_id, key, region=""):
        u = urlsplit(url if "://" in url else "https://" + url)
        self.secure, self.host, self.bucket, self.key_id, self.key = u.scheme != "http", u.netloc, bucket, key_id, key
        self.root = u.path.rstrip("/")      # Supabase: /storage/v1/s3
        m = re.match(r"s3[.-]([a-z0-9-]+)\.", self.host)
        self.region = region or (m[1] if m else "auto" if "r2.cloudflarestorage" in self.host else "us-east-1")

    def headers(self, method, path, query, digest, now=None):
        now = now or datetime.now(timezone.utc)
        stamp, day = now.strftime("%Y%m%dT%H%M%SZ"), now.strftime("%Y%m%d")
        head = {"host": self.host, "x-amz-content-sha256": digest, "x-amz-date": stamp}
        names, scope = ";".join(sorted(head)), f"{day}/{self.region}/s3/aws4_request"
        ask = "\n".join([method, path, query, *(f"{k}:{head[k]}" for k in sorted(head)), "", names, digest])
        text = "\n".join(["AWS4-HMAC-SHA256", stamp, scope, hashlib.sha256(ask.encode()).hexdigest()])
        k = ("AWS4" + self.key).encode()
        for part in (day, self.region, "s3", "aws4_request"):
            k = hmac.new(k, part.encode(), hashlib.sha256).digest()
        sign = hmac.new(k, text.encode(), hashlib.sha256).hexdigest()
        return {**head, "authorization": f"AWS4-HMAC-SHA256 Credential={self.key_id}/{scope}, SignedHeaders={names}, Signature={sign}"}

    def call(self, method, name="", query=None, body=None, into=None):
        """body, into = đường dẫn tệp. Trả về (mã, đầu trả lời, nội dung). Tự thử lại khi mạng chập chờn."""
        path = self.root + "/" + quote(self.bucket) + ("/" + quote(name, safe="/-_.~") if name else "")
        q = "&".join(f"{quote(k, safe='-_.~')}={quote(str(v), safe='-_.~')}" for k, v in sorted((query or {}).items()))
        digest, size = hashlib.sha256(), 0
        if body:
            with open(body, "rb") as f:
                for chunk in iter(lambda: f.read(1 << 20), b""):
                    digest.update(chunk)
                    size += len(chunk)
        last = None
        for wait in (0, 1, 3, 6):
            time.sleep(wait)
            con = (http.client.HTTPSConnection if self.secure else http.client.HTTPConnection)(self.host, timeout=60)
            try:
                head = self.headers(method, path, q, digest.hexdigest())
                head["content-length"] = str(size)
                with open(body, "rb") if body else open(os.devnull, "rb") as f:
                    con.request(method, path + ("?" + q if q else ""), body=f if body else None, headers=head)
                    r = con.getresponse()
                info = {k.lower(): v for k, v in r.getheaders()}
                if r.status in (408, 429) or r.status >= 500:
                    last = KhoError(f"Kho trả lời {r.status}")
                    continue
                if into and r.status == 200:
                    part, got = Path(f"{into}.{secrets.token_hex(4)}.part"), 0
                    try:
                        with open(part, "wb") as out:
                            for chunk in iter(lambda: r.read(1 << 20), b""):
                                out.write(chunk)
                                got += len(chunk)
                        if "content-length" in info and got != int(info["content-length"]):
                            raise OSError("tải thiếu")
                        os.replace(part, into)
                    finally:
                        if part.exists():
                            part.unlink()
                    return r.status, info, b""
                return r.status, info, r.read(5_000_000)
            except (OSError, http.client.HTTPException) as e:
                last = KhoError(f"Không nối được tới kho: {type(e).__name__}")
            finally:
                con.close()
        raise last

    def put(self, name, path):
        code, info, text = self.call("PUT", name, body=path)
        if code not in (200, 201):
            raise KhoError(f"Kho không nhận tệp ({code} {error_code(text)})")
        return info.get("x-amz-version-id", "")

    def get(self, name, path):
        """Trả về (có hay không, phiên bản). Chỉ coi là "chưa có" khi kho nói rõ đúng như vậy."""
        code, info, text = self.call("GET", name, into=path)
        if code == 200:
            return True, info.get("x-amz-version-id", "")
        if code == 404 and error_code(text) in ("NoSuchKey", "NoSuchFile", ""):
            return False, ""
        raise KhoError(f"Không đọc được kho ({code} {error_code(text)})")

    def drop(self, name, version=None):
        if version is None:           # kho giữ mọi phiên bản: phải xóa đúng phiên bản thì mới giải phóng chỗ
            code, info, _ = self.call("HEAD", name)
            if code != 200:
                return
            version = info.get("x-amz-version-id", "")
        self.call("DELETE", name, {"versionId": version} if version and version != "null" else None)

    def names(self, prefix):
        code, _, text = self.call("GET", query={"list-type": "2", "prefix": prefix, "max-keys": "1000"})
        if code != 200:
            raise KhoError(f"Không xem được kho ({code} {error_code(text)})")
        return sorted(n.text for n in ElementTree.fromstring(text).iter() if n.tag.rsplit("}", 1)[-1] == "Key")

def error_code(text):
    m = re.search(rb"<Code>([^<]{1,60})</Code>", text or b"")
    return m[1].decode() if m else ""

class Kho:
    def __init__(self, bucket, base, quiet=2.0):
        self.b, self.base, self.up, self.quiet = bucket, Path(base), Path(base) / "uploads", quiet
        self.me, self.version, self.day = secrets.token_hex(8), "", ""
        self.lock, self.dirty, self.lost, self.queue = threading.Lock(), threading.Event(), False, []
        self.fetching = {}

    # ----- tin nhắn, tài khoản -----
    def restore(self):
        """Lấy dữ liệu về trước khi app mở. Kho lỗi thì báo lỗi chứ KHÔNG mở với dữ liệu trống (kẻo ghi đè mất dữ liệu cũ)."""
        self.base.mkdir(parents=True, exist_ok=True)
        self.up.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=self.base) as tmp:
            self.hold(tmp)
            have, self.version = self.b.get(DATA, Path(tmp) / DATA)
            if have:
                with zipfile.ZipFile(Path(tmp) / DATA) as z:
                    names = [n for n in z.namelist() if n == "chat.db" or n in SMALL]
                    if "chat.db" not in names:
                        raise KhoError("Bản lưu trong kho bị hỏng")
                    for n in names:
                        z.extract(n, tmp)
                con = sqlite3.connect(Path(tmp) / "chat.db")
                try:
                    good = con.execute("PRAGMA quick_check").fetchone()[0] == "ok"
                finally:
                    con.close()
                if not good:
                    raise KhoError("Bản lưu trong kho bị hỏng")
                for n in names:
                    os.replace(Path(tmp) / n, self.base / n)
                    os.chmod(self.base / n, 0o600)
        threading.Thread(target=self.run, daemon=True).start()
        return have

    def hold(self, tmp):
        """Ghi tên mình là máy chủ đang giữ dữ liệu; máy chủ cũ (lúc cập nhật bản mới có hai cái cùng chạy) thấy vậy thì thôi ghi."""
        note = Path(tmp) / HOLDER
        note.write_text(self.me)
        self.b.put(HOLDER, note)

    def mark(self):
        self.dirty.set()

    def run(self):
        while not self.lost:
            self.dirty.wait()
            time.sleep(self.quiet)              # gom vài thay đổi liền nhau
            try:
                size = self.push()
            except (KhoError, OSError, sqlite3.Error) as e:
                print("Kho dữ liệu:", e, file=sys.stderr, flush=True)
                self.dirty.set()
                size = 5_000_000
            time.sleep(min(120, 6 + size / 100_000))     # dữ liệu càng lớn thì gửi càng thưa

    def push(self):
        with self.lock:
            if self.lost:
                return 0
            self.dirty.clear()
            with tempfile.TemporaryDirectory(dir=self.base) as tmp:
                tmp = Path(tmp)
                have, _ = self.b.get(HOLDER, tmp / HOLDER)
                if have and (tmp / HOLDER).read_text() != self.me:
                    self.lost = True
                    print("Kho dữ liệu: đã có máy chủ mới giữ dữ liệu, máy chủ này thôi ghi", file=sys.stderr, flush=True)
                    return 0
                src, dst = sqlite3.connect(self.base / "chat.db", timeout=20), sqlite3.connect(tmp / "chat.db")
                try:
                    src.backup(dst)
                    dst.execute("DELETE FROM signals")
                    dst.commit()
                except sqlite3.OperationalError as e:
                    if "no such table" not in str(e):
                        raise
                finally:
                    src.close()
                    dst.close()
                pack = tmp / DATA
                with zipfile.ZipFile(pack, "w", zipfile.ZIP_DEFLATED) as z:
                    z.write(tmp / "chat.db", "chat.db")
                    for n in SMALL:
                        if (self.base / n).is_file():
                            z.write(self.base / n, n)
                old, self.version = self.version, self.b.put(DATA, pack)
                if old and old != self.version:
                    self.b.drop(DATA, old)
                today = (datetime.now(timezone.utc) + timedelta(hours=7)).strftime("%Y-%m-%d")
                if today != self.day:
                    kept = self.b.names("ngay/")
                    if f"ngay/{today}.zip" not in kept:
                        self.b.put(f"ngay/{today}.zip", pack)
                        for n in [*kept, f"ngay/{today}.zip"][:-DAYS]:
                            self.b.drop(n)
                    self.day = today
                size = pack.stat().st_size
            while self.queue:
                self.b.drop("tep/" + self.queue[0])
                self.queue.pop(0)
            return size

    def close(self):
        """Web sắp tắt: gửi nốt lần cuối."""
        try:
            self.push()
        except (KhoError, OSError, sqlite3.Error) as e:
            print("Kho dữ liệu, lần gửi cuối:", e, file=sys.stderr, flush=True)

    # ----- ảnh, video, tệp -----
    def keep(self, name):
        """Tệp vừa được tải lên: gửi vào kho rồi mới coi là xong."""
        self.b.put("tep/" + name, self.up / name)

    def fetch(self, name):
        """Lấy một tệp về nếu máy chủ chưa có. Nhiều người cùng xem thì chỉ tải một lần."""
        with self.lock_for(name):
            path = self.up / name
            if not path.is_file():
                try:
                    if self.b.get("tep/" + name, path)[0]:
                        self.trim(name)
                except KhoError as e:
                    print("Kho dữ liệu:", e, file=sys.stderr, flush=True)
            return path.is_file()

    def lock_for(self, name):
        if len(self.fetching) > 500:
            self.fetching.clear()
        return self.fetching.setdefault(name, threading.Lock())

    def trim(self, keep):
        files = sorted((f for f in self.up.iterdir() if f.is_file() and f.suffix != ".part"), key=lambda f: f.stat().st_mtime)
        total = sum(f.stat().st_size for f in files)
        for f in files:
            if total <= CACHE_BYTES:
                break
            if f.name != keep:
                total -= f.stat().st_size
                f.unlink()

    def drop(self, name):
        self.queue.append(name)
        self.mark()

def from_env(base):
    """None nếu chưa khai báo kho; khai báo thiếu thì báo rõ thiếu gì."""
    keys = ("KHO_URL", "KHO_BUCKET", "KHO_KEY_ID", "KHO_KEY")
    values = [os.environ.get(k, "").strip() for k in keys]
    if not any(values):
        return None
    if not all(values):
        raise KhoError("Thiếu biến môi trường " + ", ".join(k for k, v in zip(keys, values) if not v))
    return Kho(Bucket(*values, os.environ.get("KHO_REGION", "").strip()), base)
