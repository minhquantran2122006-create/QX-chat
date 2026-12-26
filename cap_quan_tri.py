"""Đặt lại mật khẩu quản trị khi quên (hoặc tạo tài khoản quản trị nếu chưa có).

    python cap_quan_tri.py          # mật khẩu HIỆN khi gõ để bạn kiểm tra, chỉ gõ một lần
    python cap_quan_tri.py --an     # không hiện khi gõ (khi có người ngồi cạnh)

Có hiệu lực ngay, không cần khởi động lại web.
"""
import getpass, sys

import app1 as app

name = app.owner_name() or sys.exit("Hãy ghi tên quản trị vào tệp owner.txt trước.")
print("Tài khoản quản trị:", name)
print("Mật khẩu từ 8 ký tự, có chữ và số, không dấu. Nhớ tắt Unikey.")
while True:
    ask = getpass.getpass if "--an" in sys.argv[1:] else input
    try:
        pw = ask("Mật khẩu mới: ").strip()     # web cũng bỏ khoảng trắng đầu/cuối
    except (EOFError, KeyboardInterrupt):
        sys.exit("\nChưa đổi gì.")
    problem = app.strong_pw(pw, name)
    if not problem:
        break
    print("  ->", problem + ". Gõ lại nhé.")
app.set_owner_password(pw)
print("Xong! Vào trang web, đăng nhập bằng tên:", name)
