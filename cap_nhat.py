"""Cập nhật app từ tệp qx-chat.zip mới, giữ nguyên tài khoản, tin nhắn, ảnh, mã mời.

    python cap_nhat.py           # tìm bản mới và cập nhật
    python cap_nhat.py --chay    # tìm bản mới, rồi mở web (CHAY_WEB.bat dùng lệnh này)

Tìm qx-chat*.zip ở: thư mục này, Downloads, Documents, OneDrive. Luôn hỏi trước khi cập nhật,
và cất bản cũ vào backups/ma-nguon-... để quay lại khi cần.
"""
import os, re, shutil, subprocess, sys, zipfile
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
# Chỉ những tệp mã này được thay. Dữ liệu (chat.db, invite.txt, recovery.txt, ai_key.txt, uploads) không bao giờ bị đụng tới
CODE = re.compile(r"(?:[A-Za-z0-9_]+\.(?:py|bat)|README\.md|requirements\.txt|render\.yaml|gunicorn\.conf\.py|\.python-version|\.gitignore|(?:web|tests)/[A-Za-z0-9_.\-]+)")
MAX_SIZE = 20 * 1024 * 1024

def version_of(text):
    m = re.search(r'^APP_VERSION = "([\d.]+)"', text, re.M)
    return tuple(int(n) for n in m[1].split(".") if n) if m else ()

def show(v):
    return ".".join(map(str, v)) or "không rõ"

def read_zip(path):
    """Trả về (phiên bản, {tên: nội dung}); báo ValueError nếu không phải bản QX Chat nguyên vẹn."""
    with zipfile.ZipFile(path) as z:
        infos = [i for i in z.infolist() if not i.is_dir()]
        if sum(i.file_size for i in infos) > MAX_SIZE:
            raise ValueError("tệp quá lớn")
        bad = [i.filename for i in infos if not CODE.fullmatch(i.filename)]
        if bad:
            raise ValueError("có tệp lạ: " + bad[0])
        files = {i.filename: z.read(i) for i in infos}
    for need in ("app1.py", "web/index.html", "web/app.js", "web/app.css"):
        if need not in files:
            raise ValueError("thiếu " + need)
    for name, data in files.items():
        if name.endswith(".py"):
            compile(data, name, "exec")      # chỉ kiểm tra cú pháp, không chạy
    return version_of(files["app1.py"].decode("utf-8")), files

def find_newer(folders, current):
    best = None
    for folder in folders:
        for path in (folder.glob("qx-chat*.zip") if folder.is_dir() else ()):
            try:
                version, files = read_zip(path)
            except (ValueError, SyntaxError, OSError, zipfile.BadZipFile) as e:
                print(f"Bỏ qua {path}: {e}")
                continue
            if version > (best[0] if best else current):
                best = (version, path, files)
    return best

def install(files, target):
    """Thay mã nguồn; lỗi giữa chừng thì trả lại nguyên bản cũ."""
    keep = target / "backups" / f"ma-nguon-{datetime.now():%Y%m%d-%H%M%S}"
    done = []
    try:
        for name, data in files.items():
            dst = target / name
            if dst.exists() and dst.read_bytes() == data:
                continue
            old = dst.exists()
            if old:
                (keep / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(dst, keep / name)
            dst.parent.mkdir(parents=True, exist_ok=True)
            tmp = dst.with_name(dst.name + ".moi")
            tmp.write_bytes(data)
            done.append((name, old))
            os.replace(tmp, dst)
    except OSError:
        for name, old in done:
            if old:
                shutil.copy2(keep / name, target / name)
            else:
                (target / name).unlink(missing_ok=True)
        raise
    return keep, len(done)

def main():
    home = Path.home()
    current = version_of((HERE / "app1.py").read_text(encoding="utf-8"))
    print("Phiên bản đang dùng:", show(current))
    found = find_newer(dict.fromkeys((HERE, home / "Downloads", home / "Documents", home / "OneDrive" / "Documents")), current)
    if not found:
        print("Chưa có bản nào mới hơn.")
        return
    version, path, files = found
    when = datetime.fromtimestamp(path.stat().st_mtime)
    print(f"\nCó bản mới {show(version)}:\n  {path}\n  lưu lúc {when:%H:%M %d/%m/%Y}")
    print("Chỉ cập nhật nếu chính bạn đã tải tệp này từ nguồn tin cậy.")
    try:
        answer = input("Cập nhật ngay? (c = có, Enter = bỏ qua): ").strip().lower()
    except EOFError:
        answer = ""
    if answer not in ("c", "co", "có", "y", "yes"):
        print("Đã bỏ qua.")
        return
    if (HERE / "chat.db").exists():
        subprocess.run([sys.executable, str(HERE / "sao_luu.py"), "--khong-tep"], check=True)
    keep, count = install(files, HERE)
    print(f"Đã cập nhật {count} tệp. Bản cũ nằm trong {keep}")

if __name__ == "__main__":
    try:
        main()
    except (OSError, subprocess.CalledProcessError) as e:
        print("Không cập nhật được, vẫn dùng bản cũ:", e)
    if "--chay" in sys.argv[1:]:
        try:
            sys.exit(subprocess.call([sys.executable, str(HERE / "app1.py"), "--mo"]))
        except KeyboardInterrupt:
            pass
