"""Cửa vào khi chạy trên máy chủ (Render...): gunicorn wsgi:application

Lấy dữ liệu từ kho về rồi mới mở app, ở yêu cầu thật đầu tiên. Nhờ vậy lúc cập nhật bản mới, máy chủ mới chỉ lấy dữ liệu
sau khi máy chủ cũ đã ngừng nhận khách. Chạy trên máy cá nhân thì dùng app1.py như cũ, không cần tệp này.
"""
import json, os, sys, threading, time, traceback

os.environ.setdefault("CHAT_DATA", "/tmp/qx-chat")
import kho

_lock, _app, _kho, _retry = threading.Lock(), None, None, 0.0

def load():
    global _app, _kho, _retry
    with _lock:
        if _app or time.time() < _retry:
            return _app
        try:
            os.makedirs(os.environ["CHAT_DATA"], exist_ok=True)
            store = kho.from_env(os.environ["CHAT_DATA"])
            if store:
                print("Kho dữ liệu: " + ("đã lấy dữ liệu về" if store.restore() else "kho còn trống, bắt đầu mới"), flush=True)
            else:
                print("CHƯA NỐI KHO DỮ LIỆU: tài khoản và tin nhắn sẽ mất khi máy chủ khởi động lại", flush=True)
            import app1
            app1.KHO = _kho = store
            if store:
                store.mark()
            _app = app1.application
        except Exception:
            traceback.print_exc()
            sys.modules.pop("app1", None)
            _retry = time.time() + 10
        return _app

def application(env, start_response):
    if env.get("PATH_INFO") == "/healthz":
        start_response("200 OK", [("Content-Type", "text/plain"), ("Content-Length", "2")])
        return [b"ok"]
    app = _app or load()
    if app:
        return app(env, start_response)
    text = "Máy chủ đang lấy dữ liệu, hãy thử lại sau ít giây"
    body = json.dumps({"error": text}).encode() if env.get("PATH_INFO", "").startswith("/api/") else f'<!DOCTYPE html><meta charset="utf-8"><meta http-equiv="refresh" content="10"><title>QX Chat</title><p style="font:18px sans-serif;text-align:center;margin-top:20vh">{text}...</p>'.encode()
    start_response("503 Service Unavailable", [("Content-Type", "application/json" if env.get("PATH_INFO", "").startswith("/api/") else "text/html; charset=utf-8"), ("Content-Length", str(len(body))), ("Retry-After", "10"), ("Cache-Control", "no-store")])
    return [body]

def close():
    if _kho:
        _kho.close()
