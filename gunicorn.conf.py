"""Cấu hình máy chủ khi chạy trên Render. Một tiến trình (app dùng SQLite), nhiều luồng."""
import os

bind = "0.0.0.0:" + os.environ.get("PORT", "10000")
workers, threads, worker_class = 1, 24, "gthread"
timeout, graceful_timeout, keepalive = 120, 8, 5
accesslog, errorlog = None, "-"

def worker_exit(server, worker):
    import wsgi
    wsgi.close()          # gửi dữ liệu vào kho lần cuối trước khi tắt
