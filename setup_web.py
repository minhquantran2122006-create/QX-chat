"""Chạy trong Bash console của PythonAnywhere, SAU KHI đã tạo web app (Manual configuration).

Cách dùng:
    python3 setup_web.py                 # script sẽ hỏi bạn nhập mã mời
    python3 setup_web.py ma-cua-toi      # hoặc truyền mã mời thẳng vào lệnh
Chạy lại bất cứ lúc nào để ĐỔI mã mời (nhớ bấm Reload ở tab Web sau đó).
"""
import getpass, os, re, secrets, sys
from pathlib import Path

CODE_OK = re.compile(r"[A-Za-z0-9._@-]{8,40}")  # app yêu cầu mã mời từ 8 ký tự

def find_app(home):
    """Tìm file app trong ~/mysite hoặc ~ (chấp nhận app.py hoặc app1.py)."""
    for folder in (home / "mysite", home):
        for name in ("app1.py", "app.py"):
            if (folder / name).exists():
                return folder / name
    raise SystemExit("Không thấy app1.py (hoặc app.py). Hãy tải nó lên ở tab Files, vào thư mục mysite.")

def setup(home, user, www, invite=None):
    app = find_app(home)
    wsgi = www / f"{user.lower().replace('.', '_')}_pythonanywhere_com_wsgi.py"
    if not wsgi.exists():
        raise SystemExit("Chưa có web app. Vào tab Web > Add a new web app > Manual configuration trước.")
    invite_file = app.parent / "invite.txt"
    if invite is None:   # không nhập mã: giữ mã trong invite.txt, chưa có thì tạo ngẫu nhiên
        old = invite_file.read_text(encoding="utf-8-sig").strip() if invite_file.exists() else ""
        invite = old if CODE_OK.fullmatch(old) else secrets.token_hex(6)
    if not CODE_OK.fullmatch(invite):
        raise SystemExit("Mã mời phải dài 8-40 ký tự, chỉ gồm chữ, số, dấu chấm, @, gạch ngang hoặc gạch dưới (không dấu, không khoảng trắng).")
    invite_file.write_text(invite + "\n", encoding="utf-8")
    os.chmod(invite_file, 0o600)
    wsgi.write_text(f'import sys\nsys.path.insert(0, "{app.parent}")\nfrom {app.stem} import application\n', encoding="utf-8")
    print("XONG! Vào tab Web và bấm Reload.")
    print(f"Link:   https://{user.lower()}.pythonanywhere.com/nhantin")
    print(f"Mã mời: {invite}")

if __name__ == "__main__":
    if len(sys.argv) > 1:
        chosen = sys.argv[1].strip()
    else:
        chosen = input("Nhập mã mời bạn muốn đặt (Enter = giữ mã hiện tại / tạo ngẫu nhiên): ").strip()
    setup(Path.home(), getpass.getuser(), Path("/var/www"), chosen or None)
