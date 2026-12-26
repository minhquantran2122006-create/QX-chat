"""Sao lưu toàn bộ dữ liệu (tin nhắn, ảnh, tệp, mã mời, mã khôi phục) vào thư mục backups/.

    python3 sao_luu.py            # tạo bản sao lưu mới, giữ lại 5 bản gần nhất
    python3 sao_luu.py --khong-tep   # chỉ sao lưu tin nhắn và tài khoản, bỏ qua ảnh/tệp (nhẹ hơn nhiều)

Chạy được cả khi web đang hoạt động. Tệp .zip chứa toàn bộ tin nhắn: đừng gửi cho người khác.
Khôi phục: dừng web, giải nén tệp .zip đè lên thư mục này, rồi chạy lại web.
"""
import os, sqlite3, sys, tempfile, zipfile
from datetime import datetime
from pathlib import Path

BASE = Path(os.environ.get("CHAT_DATA") or Path(__file__).resolve().parent)
KEEP = 5

def main(with_files=True):
    if not (BASE / "chat.db").exists():
        sys.exit("Không thấy chat.db cạnh tệp này.")
    folder = BASE / "backups"
    folder.mkdir(mode=0o700, exist_ok=True)
    out = folder / f"qx-{datetime.now():%Y%m%d-%H%M%S}.zip"
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        copy = Path(tmp) / "chat.db"
        src, dst = sqlite3.connect(BASE / "chat.db", timeout=10), sqlite3.connect(copy)
        try:
            src.backup(dst)      # bản sao nhất quán kể cả khi có người đang nhắn
        finally:
            src.close()
            dst.close()
        part = Path(tmp) / "part.zip"
        with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(copy, "chat.db")
            for name in ("invite.txt", "recovery.txt", "owner.txt"):
                if (BASE / name).exists():
                    z.write(BASE / name, name)
            if with_files and (BASE / "uploads").is_dir():
                for f in sorted((BASE / "uploads").iterdir()):
                    if f.is_file() and f.suffix != ".part":
                        try:
                            z.write(f, "uploads/" + f.name, zipfile.ZIP_STORED)
                        except FileNotFoundError:
                            pass     # vừa bị thu hồi trong lúc sao lưu
        os.chmod(part, 0o600)
        os.replace(part, out)
    for old in sorted(folder.glob("qx-*.zip"))[:-KEEP]:
        old.unlink()
    print(f"Đã sao lưu: {out} ({out.stat().st_size / 1048576:.1f} MB)")

if __name__ == "__main__":
    main("--khong-tep" not in sys.argv[1:])
