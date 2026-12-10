"""Web nhắn tin giao diện công nghệ (gửi ảnh/tệp + thông báo + kết bạn). Chạy thử trên máy: python app.py  |  Trên hosting: dùng biến `application`."""
import base64, hashlib, hmac, ipaddress, json, math, os, re, secrets, shutil, sqlite3, sys, time
from datetime import datetime
from pathlib import Path
from socketserver import ThreadingMixIn
from urllib.parse import parse_qs, quote, urlparse
from wsgiref.simple_server import make_server, WSGIServer

OWNER = "QuanX"                    # tên đăng nhập của chủ web; để trống = tài khoản đăng ký đầu tiên
BASE = Path(__file__).resolve().parent
DB = BASE / "chat.db"
UPLOAD_DIR = BASE / "uploads"    # thư mục lưu ảnh (tự tạo)
INVITE_FILE = BASE / "invite.txt"   # mã mời: mở tệp này để xem; sửa nội dung rồi khởi động lại web để đổi mã
MAX_USER_STORAGE = 2 * 1024 * 1024 * 1024    # mỗi người lưu tối đa 2 GB ảnh/video/tệp
MAX_TOTAL_STORAGE = 20 * 1024 * 1024 * 1024  # cả web tối đa 20 GB
MAX_NAME_FAILS = 50              # tổng số lần sai của một tên đăng nhập (từ mọi IP) trong 5 phút
SESSION_SECONDS = 7 * 24 * 3600  # đăng nhập có hiệu lực 7 ngày
MAX_FAILS, LOCK_SECONDS = 5, 300 # sai 5 lần (theo tên hoặc theo IP đăng ký) thì khóa 5 phút
MAX_IP_FAILS = 30                # tổng số lần sai từ một địa chỉ IP trong 5 phút (chặn dò mật khẩu nhiều tài khoản)
PW_ITERS = 600_000               # số vòng PBKDF2 (khuyến nghị OWASP); tài khoản cũ (200k) tự nâng cấp khi đăng nhập
MAX_SESSIONS = 5                 # mỗi tài khoản tối đa 5 thiết bị đăng nhập cùng lúc
RESET_SECONDS, RESET_TRIES = 30 * 60, 5   # mã cấp lại mật khẩu: hiệu lực 30 phút, nhập sai 5 lần thì mã bị hủy
RESET_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"   # bỏ các ký tự dễ nhầm (0/O, 1/I)
FLOOD_COUNT, FLOOD_SECONDS = 20, 10   # tối đa 20 tin/tệp trong 10 giây mỗi người
NAME_OK = re.compile(r"[\w.\-]{2,20}")  # tên đăng nhập mới: chữ, số, _ . - (không khoảng trắng/ký tự lạ)
PHONE_OK = re.compile(r"0\d{9,10}")     # SĐT Việt Nam sau khi chuẩn hóa (0xxxxxxxxx)
MAX_ROOM, ROOM_TTL, PRESENT = 6, 24 * 3600, 15   # phòng họp: tối đa 6 người, sống 24 giờ, coi là "đã rời" nếu im 15 giây
MAX_SIGNALS = 300                # tối đa 300 gói tín hiệu WebRTC / 10 giây / người
DUMMY = (b"\0" * 16, b"\0" * 32)       # dùng để tốn thời gian như thật khi tên đăng nhập không tồn tại
MAX_IMAGE = 6 * 1024 * 1024      # ảnh tối đa 6 MB (trình duyệt đã tự nén trước khi gửi)
IMAGE_TYPES = {"jpg": "image/jpeg", "png": "image/png", "gif": "image/gif", "webp": "image/webp"}
IMG_NAME = re.compile(r"[0-9a-f]{32}\.(jpg|png|gif|webp)")
MAX_FILE = 50 * 1024 * 1024      # tệp đính kèm tối đa 50 MB (đổi ở đây và MAX_FILE_MB trong giao diện)
MAX_VIDEO = 100 * 1024 * 1024    # video tối đa 100 MB (đổi ở đây và MAX_VIDEO_MB trong giao diện)
VIDEO_TYPES = {"mp4": "video/mp4", "webm": "video/webm", "mov": "video/quicktime"}
VIDEO_NAME = re.compile(r"[0-9a-f]{32}\.(mp4|webm|mov)")
VIDEO_URL_SECONDS = 6 * 3600     # link phát video có hiệu lực 6 giờ
MIN_FREE_DISK = 500 * 1024 * 1024   # luôn chừa lại 500 MB trống trên ổ đĩa
FILE_NAME = re.compile(r"[0-9a-f]{32}")

# Giao diện web
PAGE = r"""<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="theme-color" content="#0c141d">
<title>QX</title>
<style>
/* ===== Giao diện: Trung tâm điều hành bảo mật ===== */
:root{color-scheme:dark;
  --bg:#0c141d;--panel:#121c27;--panel2:#172331;--line:#243547;--line2:#2f4559;
  --cy:#2ad1b0;--vi:#4a8fe7;--tx:#d7e3ec;--mut:#7d93a6;--bad:#ff6b6b;--ok:#3ddc84;--warn:#f4b740;--ink:#04261f;
  --sans:"Segoe UI",system-ui,-apple-system,Roboto,Arial,sans-serif;
  --mono:ui-monospace,"Cascadia Mono","JetBrains Mono",Consolas,Menlo,monospace}
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:var(--sans);font-size:14px;height:100vh;height:100dvh;overflow-y:auto;color:var(--tx);background-color:var(--bg);
  background-image:radial-gradient(ellipse at 50% -10%,#2ad1b01a,transparent 55%),linear-gradient(#4a8fe70b 1px,transparent 1px),linear-gradient(90deg,#4a8fe70b 1px,transparent 1px);
  background-size:auto,32px 32px,32px 32px;background-attachment:fixed}
::-webkit-scrollbar{width:8px;height:8px}
::-webkit-scrollbar-track{background:transparent}
::-webkit-scrollbar-thumb{background:var(--line2);border-radius:4px}
::selection{background:#2ad1b055}
input,button,textarea{font:inherit;padding:10px 14px;border-radius:6px;border:1px solid var(--line)}
input,textarea{background:#0a1119;color:var(--tx);outline:none;transition:border-color .15s,box-shadow .15s}
input:focus,textarea:focus{border-color:var(--cy);box-shadow:0 0 0 3px #2ad1b026}
input::placeholder,textarea::placeholder{color:#5f7487}
input:disabled{opacity:.7;background:var(--panel2)}
button{background:var(--cy);color:var(--ink);font-weight:700;border:1px solid var(--cy);cursor:pointer;letter-spacing:.2px;transition:filter .15s,box-shadow .15s,background .15s}
button:hover{filter:brightness(1.1);box-shadow:0 0 0 3px #2ad1b022}
button:disabled{opacity:.5;cursor:not-allowed;filter:none;box-shadow:none}
:focus-visible{outline:2px solid var(--vi);outline-offset:2px}
input:focus-visible,textarea:focus-visible{outline:none}
[hidden]{display:none!important}

/* --- Màn hình đăng nhập: cổng truy cập an toàn --- */
#auth{position:relative;max-width:360px;margin:6vh auto;padding:30px 26px 22px;display:flex;flex-direction:column;gap:10px;
  background:linear-gradient(180deg,#152232,var(--panel));border:1px solid var(--line2);border-radius:12px;
  box-shadow:0 24px 60px #00000080,inset 0 1px 0 #ffffff0a;overflow:hidden}
#auth::before{content:"";position:absolute;left:0;right:0;top:0;height:3px;background:linear-gradient(90deg,transparent,var(--cy),var(--vi),transparent);
  animation:scan 3.2s ease-in-out infinite}
#auth h1{display:flex;align-items:center;justify-content:center;gap:10px;font-family:var(--mono);font-size:30px;letter-spacing:6px;color:var(--tx)}
#auth h1::before{content:"";width:34px;height:40px;flex:none;
  background:linear-gradient(160deg,var(--cy),var(--vi));
  clip-path:polygon(50% 0,100% 16%,100% 52%,50% 100%,0 52%,0 16%);
  box-shadow:0 0 18px #2ad1b066}
.cur{color:var(--cy);animation:blink 1s steps(2) infinite}
@keyframes blink{50%{opacity:0}}
@keyframes scan{0%,100%{transform:translateX(-60%)}50%{transform:translateX(60%)}}
.sub{color:var(--mut);font-size:12px;text-align:center}
#auth>.sub{margin-top:-4px;margin-bottom:6px;font-family:var(--mono);letter-spacing:.5px}
#auth>.sub::before{content:"";display:inline-block;width:7px;height:7px;border-radius:50%;background:var(--ok);margin-right:7px;vertical-align:1px;box-shadow:0 0 8px var(--ok)}
.sub a{color:var(--cy)}
#regFields{display:flex;flex-direction:column;gap:10px}
#error{color:var(--bad);text-align:center;font-size:13px;min-height:18px}
.chk{display:flex;align-items:center;gap:8px;font-size:13px;cursor:pointer;color:var(--mut)}
.chk input{width:auto;padding:0;margin:0;accent-color:var(--cy)}

/* --- Bố cục chính --- */
#app{display:flex;height:100%}
aside{width:30%;min-width:190px;max-width:290px;background:#0f1822;border-right:1px solid var(--line);display:flex;flex-direction:column;padding:10px;gap:8px}
#me{display:flex;align-items:center;gap:8px;flex:none;margin:-10px -10px 4px;padding:14px 12px;background:var(--panel);border-bottom:1px solid var(--line);
  font-family:var(--mono);color:var(--cy);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#me::before{content:"";flex:none;width:8px;height:8px;border-radius:50%;background:var(--ok);box-shadow:0 0 8px var(--ok)}
.ghost,label.ghost,a.ghost{background:transparent;color:var(--tx);border:1px solid var(--line);font-size:12.5px;padding:7px 10px;font-weight:600;border-radius:6px;cursor:pointer;text-decoration:none;display:inline-block;text-align:left}
.ghost:hover{background:#2ad1b012;border-color:#2ad1b066;color:var(--cy);box-shadow:none;filter:none}
.sm,.ghost.sm{padding:4px 9px;font-size:11.5px;border-radius:5px}
#logout{background:transparent;color:var(--bad);border-color:#ff6b6b55}
#logout:hover{background:#ff6b6b18;box-shadow:none}
.tabs{display:flex;gap:6px}
.tab{flex:1;background:var(--panel);color:var(--mut);border:1px solid var(--line);font-size:12px;padding:7px 6px;display:flex;align-items:center;justify-content:center;gap:6px;font-weight:600}
.tab:hover{box-shadow:none;color:var(--tx);filter:none}
.tab.active{color:var(--cy);border-color:var(--cy);background:#2ad1b014}
#feedBtn.active{background:#2ad1b014;border-color:var(--cy);color:var(--cy)}
#users,#friends{flex:1;overflow-y:auto;min-height:0}
#users button{display:flex;align-items:center;justify-content:space-between;gap:6px;width:100%;text-align:left;background:none;color:var(--tx);border-radius:6px;font-weight:500;border:1px solid transparent;border-left:3px solid transparent;box-shadow:none;margin-bottom:2px;padding:9px 10px}
#users button:hover{background:#ffffff08;filter:none}
#users button.active{background:#2ad1b012;border-color:#2ad1b033;border-left-color:var(--cy);color:var(--cy);font-weight:700}
.nm{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.badge{flex:none;background:var(--warn);color:#2a1d00;border-radius:10px;font-size:11px;padding:1px 7px;font-weight:700;font-family:var(--mono)}
#addForm{display:flex;gap:6px;margin-bottom:6px}
#addForm input{flex:1;min-width:0;padding:8px 10px}
#addForm button{padding:8px 12px}
#frMsg{font-size:12px;min-height:16px;margin-bottom:4px;color:var(--bad)}
#frMsg.ok{color:var(--ok)}
#friends h3{font-size:11.5px;color:var(--mut);font-family:var(--mono);font-weight:600;margin:12px 0 4px;padding-bottom:4px;border-bottom:1px dashed var(--line)}
.fr{display:flex;flex-wrap:wrap;align-items:center;gap:6px;padding:6px 0;border-bottom:1px solid #1b2a39}
.fr .nm{flex:1}
.hint{color:var(--mut);font-size:12px;padding:8px 4px}

/* --- Khung trò chuyện --- */
main{flex:1;display:flex;flex-direction:column;min-width:0}
main.drop{outline:2px dashed var(--cy);outline-offset:-6px;background:#2ad1b00a}
h2{display:flex;align-items:center;gap:8px;padding:13px 16px;border-bottom:1px solid var(--line);font-family:var(--mono);font-size:15px;font-weight:600;color:var(--tx);background:var(--panel)}
h2::before{content:"";flex:none;width:12px;height:14px;background:var(--cy);clip-path:polygon(50% 0,100% 16%,100% 52%,50% 100%,0 52%,0 16%)}
h2.peer{cursor:pointer}
h2.peer::after{content:"ⓘ";color:var(--mut);font-size:13px}
h2.peer:hover{color:var(--cy)}
#box{flex:1;overflow-y:auto;padding:14px;display:flex;flex-direction:column;gap:8px}
.msg{align-self:flex-start;max-width:75%;background:var(--panel2);border:1px solid var(--line);border-left:3px solid var(--cy);padding:8px 12px;border-radius:4px 10px 10px 10px;white-space:pre-wrap;overflow-wrap:anywhere}
.msg.me{align-self:flex-end;background:#13304b;border:1px solid #2a5480;border-right:3px solid var(--vi);color:#e8f1fa;border-radius:10px 4px 10px 10px}
.msg small{display:block;font-family:var(--mono);font-size:10.5px;color:var(--mut);margin-bottom:2px}
.msg.me small{color:#8fb0d1}
.msg img{display:block;max-width:100%;max-height:320px;margin-top:4px;border-radius:6px;background:#0a1119;min-width:120px;min-height:80px;cursor:zoom-in;border:1px solid var(--line)}
.msg img.ld{min-width:0;min-height:0}
.msg.gone{background:none;border:1px dashed var(--line);color:var(--mut);font-style:italic}
.rc{display:block;margin-top:2px;font-size:11px;color:#8fb0d1;opacity:.8;cursor:pointer;text-align:right}
.rc:hover{opacity:1;text-decoration:underline}
.fl{display:flex;align-items:center;gap:8px;margin-top:4px;padding:8px 10px;border-radius:6px;background:#0a1119;border:1px solid var(--line);cursor:pointer;max-width:100%}
.fl:hover{border-color:var(--cy)}
.msg.me .fl{background:#0d2238;border-color:#2a5480}
.fl .ic{font-size:22px;flex:none}
.fl .fn{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-weight:600;font-size:14px}
.fl small{opacity:.8}
.mt{margin-top:4px;padding:10px 12px;border-radius:8px;background:#0a1119;border:1px solid var(--line);min-width:200px}
.msg.me .mt{background:#0d2238;border-color:#2a5480}
.mt b{display:block;font-size:14px}
.mt small{display:block;margin-top:2px}
.mt a.join,.mt button.join{display:inline-block;margin-top:8px;padding:6px 12px;border-radius:6px;background:var(--cy);color:var(--ink);font-weight:700;text-decoration:none;border:0}
.mt a.join:hover{filter:brightness(1.1)}
.vid{display:block;max-width:100%;width:420px;max-height:420px;margin-top:4px;border-radius:8px;background:#000}
#preview{display:flex;gap:10px;padding:8px 10px 0;overflow-x:auto}
.pv{position:relative;flex:none}
.pv img{display:block;height:64px;border-radius:6px;border:1px solid var(--line)}
.pv .chip{display:flex;align-items:center;gap:6px;height:64px;max-width:180px;padding:0 10px;border-radius:6px;background:var(--panel2);border:1px solid var(--line);font-size:13px}
.pv .chip span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.pv b{position:absolute;top:-6px;right:-6px;width:20px;height:20px;border-radius:50%;background:var(--bad);color:#fff;font-size:12px;line-height:20px;text-align:center;cursor:pointer}
#form{display:flex;gap:8px;padding:10px;align-items:center;border-top:1px solid var(--line);background:var(--panel)}
#form .icon{cursor:pointer;font-size:20px;line-height:1;padding:5px;border-radius:6px;opacity:.85}
#form .icon:hover{background:#ffffff0d;opacity:1}
#meetBtn,#roomBtn,#geoBtn{user-select:none}
#text{flex:1;min-width:0}

/* --- Thông báo, ảnh phóng to --- */
#toasts{position:fixed;top:10px;right:10px;z-index:20;display:flex;flex-direction:column;gap:8px;max-width:300px}
.toast{background:var(--panel2);border:1px solid var(--line2);border-left:4px solid var(--cy);color:var(--tx);padding:10px 14px;border-radius:8px;cursor:pointer;box-shadow:0 10px 30px #00000080;overflow-wrap:anywhere}
.toast b{display:block;font-size:13px;color:var(--cy);font-family:var(--mono)}
#lightbox{position:fixed;inset:0;z-index:30;background:#05090ee6;display:flex;align-items:center;justify-content:center;cursor:zoom-out}
#lightbox img{max-width:95vw;max-height:95vh}

/* --- Bản đồ --- */
.map{position:relative;overflow:hidden;background:#1b2734;touch-action:none;cursor:grab;user-select:none}
.map.drag{cursor:grabbing}
.map .mlayer img,.msg .map .mlayer img{position:absolute;width:256px;height:256px;max-width:none;max-height:none;min-width:0;min-height:0;margin:0;border:0;border-radius:0;cursor:inherit;pointer-events:none}
.mpin{position:absolute;transform:translate(-50%,-92%);font-size:30px;line-height:1;pointer-events:none;filter:drop-shadow(0 2px 3px #000a)}
.mattr{position:absolute;right:0;bottom:0;background:#fffc;color:#333;font:10px sans-serif;padding:1px 5px}
.mattr a{color:#0645ad}
.minimap{width:260px;max-width:100%;height:150px;margin-top:6px;border-radius:6px;border:1px solid var(--line);cursor:pointer}
#mapBox{width:100%;max-width:900px;margin:auto;height:calc(100% - 8px);display:flex;flex-direction:column;gap:8px;background:var(--panel);border:1px solid var(--line2);border-radius:10px;padding:12px}
#mapTop{display:flex;justify-content:space-between;align-items:center;gap:8px;color:var(--cy)}
#mapHost{flex:1;min-height:240px;display:flex}
#mapHost .map{flex:1;border-radius:8px;border:1px solid var(--line)}
#mapBar{display:flex;gap:6px;flex-wrap:wrap}
#mapInfo{color:var(--mut)}

/* --- Phòng họp video --- */
#call{position:fixed;inset:0;z-index:60;background:#070c12;color:var(--tx);display:flex;flex-direction:column}
#callTop{display:flex;justify-content:space-between;gap:10px;padding:12px 16px;border-bottom:1px solid var(--line);color:var(--cy);font-family:var(--mono)}
#callTop span{color:var(--mut)}
#grid{flex:1;min-height:0;display:grid;gap:8px;padding:8px;grid-template-columns:repeat(auto-fit,minmax(min(100%,300px),1fr));align-content:center;overflow:auto}
.tile{position:relative;background:#000;border:1px solid var(--line);border-radius:8px;overflow:hidden;aspect-ratio:16/9}
.tile video{width:100%;height:100%;object-fit:contain;background:#000;display:block}
.tile span{position:absolute;left:8px;bottom:6px;background:#000b;padding:2px 8px;border-radius:4px;font-size:12px;font-family:var(--mono)}
#callBar{display:flex;gap:8px;justify-content:center;flex-wrap:wrap;padding:10px;border-top:1px solid var(--line);background:var(--panel)}
#callBar button.off{border-color:var(--bad);color:var(--bad)}
#cLeave{background:var(--bad);border-color:var(--bad);color:#fff}

/* --- Hộp thoại --- */
.modal{position:fixed;inset:0;z-index:40;background:#05090ed0;display:flex;align-items:flex-start;justify-content:center;padding:12px;overflow-y:auto}
.modal form{width:100%;max-width:380px;margin:auto;display:flex;flex-direction:column;gap:8px;background:var(--panel);border:1px solid var(--line2);border-top:3px solid var(--cy);border-radius:10px;padding:20px;box-shadow:0 24px 60px #00000080}
.modal h3{color:var(--tx);font-family:var(--mono);font-size:16px}
.modal h4{color:var(--mut);font-size:12px;font-family:var(--mono);margin-top:6px}
.fld{font-size:11.5px;color:var(--mut);margin-bottom:-4px}
.pw{display:flex;flex-direction:column;gap:8px;border-top:1px dashed var(--line2);padding-top:10px;margin-top:6px}
#pMsg,#mMsg,#aMsg{font-size:12px;min-height:16px;color:var(--bad)}
#pMsg.ok{color:var(--ok)}

/* --- Bảng tin --- */
#feed{flex:1;display:flex;flex-direction:column;min-width:0}
#feedScroll{flex:1;overflow-y:auto;padding:14px}
#feedCol{max-width:620px;margin:0 auto;display:flex;flex-direction:column;gap:12px}
.card{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:14px;display:flex;flex-direction:column;gap:8px}
#postForm{border-color:var(--line2)}
#postText{min-height:70px;resize:vertical}
.row{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.row .grow{flex:1;min-width:0}
.who{color:var(--cy);font-weight:700;cursor:pointer;font-family:var(--mono);font-size:13px}
.who:hover{text-decoration:underline}
.when{color:var(--mut);font-size:11px;font-family:var(--mono)}
.body{white-space:pre-wrap;overflow-wrap:anywhere;line-height:1.55}
.card img{max-width:100%;max-height:420px;object-fit:contain;border-radius:8px;cursor:zoom-in}
.card .vid{width:100%}
.liked{background:#ff6b6b18;border-color:var(--bad);color:var(--bad)}
.cmt{background:var(--panel2);border:1px solid var(--line);border-radius:8px;padding:6px 10px;white-space:pre-wrap;overflow-wrap:anywhere}
.del{color:var(--mut);font-size:11px;cursor:pointer}
.del:hover{color:var(--bad)}
#postMsg{color:var(--bad);font-size:12px}

#auth .ghost,.modal form .ghost{text-align:center}
#forgotBtn{border:0;background:none;color:var(--mut);font-size:12px;font-weight:500;padding:2px;margin-top:-4px}
#forgotBtn:hover{color:var(--cy);text-decoration:underline;background:none}
#error.ok,#fMsg.ok,#aMsg.ok{color:var(--ok)}
#fMsg{font-size:12px;min-height:16px;color:var(--bad)}
.code{display:inline-block;font-family:var(--mono);font-size:18px;letter-spacing:3px;color:var(--cy);background:#0a1119;border:1px dashed var(--cy);border-radius:6px;padding:2px 10px;margin:4px 0;user-select:all}
.req{color:var(--warn);font-size:11px;font-family:var(--mono)}
@media(prefers-reduced-motion:reduce){#auth::before,.cur{animation:none}}
@media(max-width:640px){
  #app{overflow:hidden}
  aside{width:36%;min-width:0;padding:6px;overflow-y:auto}
  #me{margin:-6px -6px 2px}
  .tabs{flex-direction:column}
  h2{font-size:14px;padding:10px}
  .msg{max-width:88%}
  #form{flex-wrap:wrap;gap:4px;padding:6px}
  #text{order:-1;flex-basis:100%}
  #form button{margin-left:auto;padding:8px 12px}
  #form .icon{font-size:19px;padding:3px}
}
</style>
</head>
<body>
<form id="auth">
  <h1>QX<span class="cur">_</span></h1>
  <p class="sub">Kênh liên lạc nội bộ bảo mật</p>
  <input id="name" placeholder="Tên đăng nhập" maxlength="20" autocomplete="username" required>
  <input id="password" type="password" placeholder="Mật khẩu" maxlength="100" autocomplete="current-password" required>
  <div id="regFields" hidden>
    <input id="password2" type="password" placeholder="Nhập lại mật khẩu (từ 8 ký tự, có chữ và số)" maxlength="100" autocomplete="new-password">
    <input id="fullname" placeholder="Họ và tên" maxlength="50" autocomplete="name">
    <input id="phone" type="tel" placeholder="Số điện thoại (0912345678)" maxlength="16" autocomplete="tel">
    <input id="hometown" placeholder="Quê quán (xã/phường, tỉnh/thành)" maxlength="60">
    <input id="unit" placeholder="Đơn vị (lớp, phòng ban, công ty...)" maxlength="60">
    <input id="invite" placeholder="Mã mời" autocomplete="off">
    <label class="chk"><input id="remInvite" type="checkbox"> Nhớ mã mời trên thiết bị này</label>
    <p class="sub">SĐT và quê quán chỉ hiện với bạn bè của bạn.</p>
  </div>
  <button id="authBtn">Đăng nhập</button>
  <button id="modeBtn" type="button" class="ghost">Chưa có tài khoản? Đăng ký</button>
  <button id="forgotBtn" type="button">Quên mật khẩu?</button>
  <p id="error"></p>
</form>
<div id="app" hidden>
  <aside>
    <b id="me"></b>
    <button id="myProfile" class="ghost">👤 Hồ sơ của tôi</button>
    <button id="bell" class="ghost" hidden>🔔 Bật thông báo trình duyệt</button>
    <button id="snd" class="ghost"></button>
    <button id="feedBtn" type="button" class="ghost">📰 Bảng tin</button>
    <div class="tabs">
      <button id="tabChat" class="tab active">💬 Chat</button>
      <button id="tabFr" class="tab">👥 Bạn bè <span id="frBadge" class="badge" hidden></span></button>
    </div>
    <div id="users"></div>
    <div id="friends" hidden>
      <form id="addForm">
        <input id="addName" placeholder="Nhập tên để kết bạn" maxlength="20" autocomplete="off">
        <button>＋</button>
      </form>
      <p id="frMsg"></p>
      <div id="frList"></div>
    </div>
    <button id="adminBtn" type="button" class="ghost" hidden>👑 Quản lý người dùng</button>
    <button id="logout">Đăng xuất</button>
  </aside>
  <main id="main">
    <h2 id="title"></h2>
    <div id="box"></div>
    <div id="preview" hidden></div>
    <form id="form">
      <label class="icon" title="Gửi ảnh / video">🖼️<input id="file" type="file" accept="image/*,video/mp4,video/webm,video/quicktime" multiple hidden></label>
      <label class="icon" title="Gửi tệp (tối đa 50 MB)">📎<input id="doc" type="file" multiple hidden></label>
      <span class="icon" id="geoBtn" title="Chia sẻ vị trí của bạn">📍</span>
      <span class="icon" id="roomBtn" title="Mở phòng họp video nội bộ">📹</span>
      <span class="icon" id="meetBtn" title="Gửi link họp Zoom">🎥</span>
      <input id="text" placeholder="Nhập tin nhắn..." maxlength="1000" autocomplete="off">
      <button>Gửi</button>
    </form>
  </main>
  <section id="feed" hidden>
    <h2>Bảng tin</h2>
    <div id="feedScroll"><div id="feedCol">
      <form id="postForm" class="card">
        <textarea id="postText" placeholder="Bạn đang nghĩ gì?" maxlength="2000"></textarea>
        <div class="row">
          <label class="ghost sm">🖼️ Ảnh / video<input id="postFile" type="file" accept="image/*,video/mp4,video/webm,video/quicktime" hidden></label>
          <span id="postName" class="when grow"></span>
          <button id="postSend">Đăng bài</button>
        </div>
        <p id="postMsg"></p>
      </form>
      <div id="posts" style="display:flex;flex-direction:column;gap:12px"></div>
    </div></div>
  </section>
</div>
<div id="profile" class="modal" hidden>
  <form id="pform">
    <h3 id="pTitle"></h3>
    <label class="fld" for="pFull">Họ và tên</label><input id="pFull" maxlength="50">
    <label class="fld" for="pPhone">Số điện thoại</label><input id="pPhone" type="tel" maxlength="16">
    <label class="fld" for="pHome">Quê quán</label><input id="pHome" maxlength="60">
    <label class="fld" for="pUnit">Đơn vị</label><input id="pUnit" maxlength="60">
    <p id="pMsg"></p>
    <button id="pSave">Lưu hồ sơ</button>
    <div id="pPw" class="pw">
      <h4>Đổi mật khẩu</h4>
      <input id="pOld" type="password" placeholder="Mật khẩu hiện tại" maxlength="100" autocomplete="current-password">
      <input id="pNew" type="password" placeholder="Mật khẩu mới (từ 8 ký tự, có chữ và số)" maxlength="100" autocomplete="new-password">
      <button id="pChange" type="button" class="ghost">Đổi mật khẩu (đăng xuất thiết bị khác)</button>
    </div>
    <button id="pClose" type="button" class="ghost">Đóng</button>
  </form>
</div>
<div id="admin" class="modal" hidden>
  <form>
    <h3>👑 Quản lý người dùng</h3>
    <p id="aMsg"></p>
    <div id="aList"></div>
    <button id="aClose" type="button" class="ghost">Đóng</button>
  </form>
</div>
<div id="forgot" class="modal" hidden>
  <form id="fform">
    <h3>Cấp lại mật khẩu</h3>
    <p class="sub">Quản trị viên sẽ cấp cho bạn một mã dùng một lần, hiệu lực 30 phút.</p>
    <label class="fld" for="fName">Tên đăng nhập</label><input id="fName" maxlength="20" autocomplete="username" required>
    <button id="fReq" type="button" class="ghost">Gửi yêu cầu cấp mã tới quản trị viên</button>
    <div class="pw">
      <h4>Đã có mã cấp lại</h4>
      <input id="fCode" placeholder="Mã cấp lại (ví dụ ABCD-EFGH)" maxlength="12" autocomplete="one-time-code" required>
      <input id="fNew" type="password" placeholder="Mật khẩu mới (từ 8 ký tự, có chữ và số)" maxlength="100" autocomplete="new-password" required>
      <input id="fNew2" type="password" placeholder="Nhập lại mật khẩu mới" maxlength="100" autocomplete="new-password" required>
      <button>Đặt lại mật khẩu</button>
    </div>
    <p id="fMsg"></p>
    <button id="fClose" type="button" class="ghost">Đóng</button>
  </form>
</div>
<div id="meet" class="modal" hidden>
  <form id="mform">
    <h3>🎥 Tạo cuộc họp Zoom</h3>
    <p class="sub">Tạo cuộc họp trong Zoom, sao chép link mời rồi dán vào đây. <a href="https://zoom.us/meeting/schedule" target="_blank" rel="noopener noreferrer">Mở Zoom để tạo →</a></p>
    <label class="fld" for="mTitle">Tên cuộc họp</label><input id="mTitle" maxlength="80" required>
    <label class="fld" for="mWhen">Thời gian (bỏ trống nếu họp ngay)</label><input id="mWhen" type="datetime-local">
    <label class="fld" for="mLink">Link mời Zoom</label><input id="mLink" type="url" placeholder="https://zoom.us/j/123456789" maxlength="300" required autocomplete="off">
    <label class="fld" for="mPass">Mật khẩu cuộc họp (nếu có)</label><input id="mPass" maxlength="30" autocomplete="off">
    <p id="mMsg"></p>
    <button>Gửi cuộc họp</button>
    <button id="mClose" type="button" class="ghost">Hủy</button>
  </form>
</div>
<div id="mapModal" class="modal" hidden>
  <div id="mapBox">
    <div id="mapTop"><b id="mapTitle"></b><button id="mapClose" type="button" class="ghost sm">✕ Đóng</button></div>
    <div id="mapHost"></div>
    <div id="mapBar">
      <button id="mapZin" type="button" class="ghost sm">＋</button>
      <button id="mapZout" type="button" class="ghost sm">－</button>
      <button id="mapHome" type="button" class="ghost sm">📍 Về ghim</button>
      <a id="mapGoogle" class="ghost sm" target="_blank" rel="noopener noreferrer">Google Maps ↗</a>
      <a id="mapOsm" class="ghost sm" target="_blank" rel="noopener noreferrer">OpenStreetMap ↗</a>
      <button id="mapCopy" type="button" class="ghost sm">Sao chép tọa độ</button>
    </div>
    <small id="mapInfo"></small>
  </div>
</div>
<div id="call" hidden>
  <div id="callTop"><b id="callTitle"></b><span id="callCount"></span></div>
  <div id="grid"></div>
  <div id="callBar">
    <button id="cMic" class="ghost">🎤 Mic: bật</button>
    <button id="cCam" class="ghost">📷 Camera: bật</button>
    <button id="cScr" class="ghost">🖥️ Chia sẻ màn hình</button>
    <button id="cLeave">Rời phòng</button>
  </div>
</div>
<div id="toasts"></div>
<div id="lightbox" hidden><img alt=""></div>
<script>
const $ = id => document.getElementById(id);
// sessionStorage: mỗi tab đăng nhập một tài khoản riêng
let token = sessionStorage.getItem("token"), me = sessionStorage.getItem("name");
let other = "", last = "", timer, pinned = true, sending = false, firstPoll = true, unreadMap = {};
let tab = "chat", friendsData = {friends: [], incoming: [], outgoing: []}, allUsers = [];
let knownIn = new Set(), knownOut = new Set(), firstFriends = true;
const notified = {}, pending = [], blobs = new Map();
const MAX_PENDING = 5, MAX_SIDE = 1600, MAX_FILE_MB = 50, MAX_VIDEO_MB = 100;
const VIDEO_MIME = ["video/mp4", "video/webm", "video/quicktime"];
const pref = {
  get(k){ try { return localStorage.getItem(k); } catch(e) { return null; } },
  set(k, v){ try { localStorage.setItem(k, v); } catch(e) {} },
  del(k){ try { localStorage.removeItem(k); } catch(e) {} }
};
let soundOn = pref.get("sound") !== "off";
// Nhớ mã mời: lưu trên thiết bị (localStorage) nếu người dùng tick; tự điền lại ở lần sau
const savedInvite = pref.get("invite");
if(savedInvite){ $("invite").value = savedInvite; $("remInvite").checked = true; }

async function api(path, body){
  const res = await fetch(path, {method: body ? "POST" : "GET", headers: {"X-Token": token || ""}, body: body && JSON.stringify(body)});
  const data = await res.json();
  if(!res.ok){ if(res.status === 401 && token) logout(); throw new Error(data.error); }
  return data;
}
function el(tag, text, cls){ const e = document.createElement(tag); e.textContent = text; if(cls) e.className = cls; return e; }
async function logout(){
  const t = token; token = null; sessionStorage.clear();
  if(t) await fetch("/api/logout", {method:"POST", headers:{"X-Token":t}}).catch(() => {});
  location.reload();
}
const visible = () => document.visibilityState === "visible" && document.hasFocus();
const scrollDown = () => { $("box").scrollTop = $("box").scrollHeight; };
$("box").onscroll = () => { const b = $("box"); pinned = b.scrollHeight - b.scrollTop - b.clientHeight < 150; };

// ---------- Ảnh ----------
// Ảnh cần đăng nhập mới xem được, nên tải bằng fetch kèm token rồi tạo blob URL
function imageUrl(name){
  if(!blobs.has(name)){
    blobs.set(name, fetch("/img/" + name, {headers: {"X-Token": token || ""}})
      .then(r => { if(!r.ok) throw new Error("img"); return r.blob(); })
      .then(b => URL.createObjectURL(b))
      .catch(e => { blobs.delete(name); throw e; }));
  }
  return blobs.get(name);
}
function zoom(src){ $("lightbox").firstElementChild.src = src; $("lightbox").hidden = false; }
$("lightbox").onclick = () => { $("lightbox").hidden = true; };
document.addEventListener("keydown", e => { if(e.key === "Escape") $("lightbox").hidden = true; });

// Thu nhỏ ảnh (tối đa 1600px, JPEG) trước khi gửi để nhanh và nhẹ; GIF giữ nguyên
async function prepare(file){
  if(file.type === "image/gif"){
    if(file.size > 5 * 1024 * 1024) throw new Error("Ảnh GIF quá lớn (tối đa 5 MB)");
    return file;
  }
  let bmp;
  try { bmp = await createImageBitmap(file); }
  catch(e) { throw new Error("Không đọc được ảnh " + (file.name || "")); }
  const k = Math.min(1, MAX_SIDE / Math.max(bmp.width, bmp.height));
  const c = document.createElement("canvas");
  c.width = Math.round(bmp.width * k); c.height = Math.round(bmp.height * k);
  const g = c.getContext("2d");
  g.fillStyle = "#fff"; g.fillRect(0, 0, c.width, c.height);
  g.drawImage(bmp, 0, 0, c.width, c.height);
  if(bmp.close) bmp.close();
  const blob = await new Promise(r => c.toBlob(r, "image/jpeg", 0.82));
  if(!blob) throw new Error("Không xử lý được ảnh");
  return blob;
}
const fmtSize = n => n < 1024 ? n + " B" : n < 1048576 ? (n / 1024).toFixed(0) + " KB" : (n / 1048576).toFixed(1) + " MB";
async function addFiles(files){
  for(const f of files){
    if(pending.length >= MAX_PENDING){ alert("Tối đa " + MAX_PENDING + " tệp mỗi lần gửi"); break; }
    try {
      if(f.type.startsWith("image/")){      // ảnh: thu nhỏ rồi gửi như ảnh
        const blob = await prepare(f);
        pending.push({kind: "image", blob, url: URL.createObjectURL(blob)});
      } else if(VIDEO_MIME.includes(f.type)){
        if(f.size > MAX_VIDEO_MB * 1024 * 1024) throw new Error("Video \"" + f.name + "\" quá lớn (tối đa " + MAX_VIDEO_MB + " MB)");
        pending.push({kind: "video", blob: f, name: f.name || "video", size: f.size});
      } else {                              // tệp khác: gửi nguyên bản
        if(f.size > MAX_FILE_MB * 1024 * 1024) throw new Error("Tệp \"" + f.name + "\" quá lớn (tối đa " + MAX_FILE_MB + " MB)");
        if(f.size === 0) throw new Error("Tệp \"" + f.name + "\" rỗng");
        pending.push({kind: "file", blob: f, name: f.name || "tep", size: f.size});
      }
      renderPending();
    } catch(err) { alert(err.message); }
  }
}
function dropPending(p){ if(p.url) URL.revokeObjectURL(p.url); pending.splice(pending.indexOf(p), 1); }
function renderPending(){
  $("preview").hidden = !pending.length;
  $("preview").replaceChildren(...pending.map(p => {
    const w = document.createElement("div"); w.className = "pv";
    let thumb;
    if(p.kind === "image"){ thumb = document.createElement("img"); thumb.src = p.url; }
    else { thumb = document.createElement("div"); thumb.className = "chip"; thumb.append(el("i", p.kind === "video" ? "🎬" : "📎"), el("span", p.name + " (" + fmtSize(p.size) + ")")); }
    const x = el("b", "✕");
    x.onclick = () => { if(!sending){ dropPending(p); renderPending(); } };
    w.append(thumb, x);
    return w;
  }));
}
async function upload(p, to){
  const url = p.kind === "video" ? "/api/upload-video?to=" + encodeURIComponent(to)
    : p.kind === "image"
    ? "/api/upload?to=" + encodeURIComponent(to)
    : "/api/upload-file?to=" + encodeURIComponent(to) + "&name=" + encodeURIComponent(p.name);
  const res = await fetch(url, {method: "POST", headers: {"X-Token": token || ""}, body: p.blob});
  const data = await res.json().catch(() => ({}));
  if(!res.ok){
    if(res.status === 401) logout();
    throw new Error(data.error || "Không gửi được (mã " + res.status + ")");
  }
}
$("file").onchange = e => { const f = [...e.target.files]; e.target.value = ""; addFiles(f); };
$("doc").onchange = e => { const f = [...e.target.files]; e.target.value = ""; addFiles(f); };
$("text").addEventListener("paste", e => {
  const f = [...(e.clipboardData ? e.clipboardData.files : [])];
  if(f.length){ e.preventDefault(); addFiles(f); }
});
const main = $("main");
main.addEventListener("dragover", e => { e.preventDefault(); main.classList.add("drop"); });
main.addEventListener("dragleave", e => { if(e.target === main) main.classList.remove("drop"); });
main.addEventListener("drop", e => { e.preventDefault(); main.classList.remove("drop"); addFiles([...e.dataTransfer.files]); });

// ---------- Video ----------
// Giữ lại khung video đã tạo để khi danh sách tự cập nhật, video đang xem không bị phát lại từ đầu
const videos = new Map();
function videoEl(name, where){
  const key = where + name;
  if(!videos.has(key)){
    const v = document.createElement("video");
    v.controls = true; v.preload = "metadata"; v.playsInline = true; v.className = "vid";
    let retried = false;
    const load = () => api("/api/video?name=" + encodeURIComponent(name)).then(r => { v.src = r.url; }).catch(() => {});
    v.onerror = () => { if(!retried){ retried = true; load(); } };   // link hết hạn thì xin link mới
    v.onloadeddata = () => { retried = false; };
    load();
    videos.set(key, v);
  }
  return videos.get(key);
}
const pauseVideos = () => videos.forEach(v => v.pause());

// ---------- Thông báo ----------
let actx;
function audio(){
  try { actx = actx || new (window.AudioContext || window.webkitAudioContext)(); if(actx.state === "suspended") actx.resume(); }
  catch(e) { actx = null; }
  return actx;
}
document.addEventListener("click", audio, {once: true});   // trình duyệt chỉ cho phát âm sau khi người dùng bấm
function beep(){
  if(!soundOn) return;
  const a = audio(); if(!a) return;
  try {
    const o = a.createOscillator(), g = a.createGain(), t = a.currentTime;
    o.frequency.value = 880;
    g.gain.setValueAtTime(0.001, t);
    g.gain.exponentialRampToValueAtTime(0.2, t + 0.02);
    g.gain.exponentialRampToValueAtTime(0.001, t + 0.35);
    o.connect(g); g.connect(a.destination); o.start(t); o.stop(t + 0.4);
  } catch(e) {}
}
function toast(title, body, peer, fn){
  const t = document.createElement("div"); t.className = "toast";
  t.append(el("b", title), el("span", body));
  t.onclick = () => { t.remove(); if(fn) fn(); else openChat(peer); };
  $("toasts").append(t);
  setTimeout(() => t.remove(), 6000);
}
function systemNotify(title, body, peer){
  if(!("Notification" in window) || Notification.permission !== "granted") return;
  try {
    const n = new Notification(title, {body, tag: "chat-" + peer});
    n.onclick = () => { window.focus(); openChat(peer); n.close(); };
  } catch(e) {}   // một số trình duyệt di động không cho tạo thông báo trực tiếp
}
function syncButtons(){
  $("bell").hidden = !("Notification" in window) || Notification.permission !== "default";
  $("snd").textContent = soundOn ? "🔊 Âm thanh: bật" : "🔇 Âm thanh: tắt";
}
$("bell").onclick = async () => { try { await Notification.requestPermission(); } catch(e) {} syncButtons(); };
$("snd").onclick = () => { soundOn = !soundOn; pref.set("sound", soundOn ? "on" : "off"); syncButtons(); beep(); };
function markRead(peer, id){ api("/api/read", {peer, id}).catch(() => {}); }

function handleUnread(list){
  const seen = visible();
  const counts = {};
  let total = 0, fresh = false;
  for(const u of list){
    const viewing = u.peer === other && seen && !feedOpen;
    if(viewing) markRead(u.peer, u.id);
    else {
      counts[u.peer] = u.count; total += u.count;
      if(!firstPoll && u.id > (notified[u.peer] || 0)){
        const title = u.peer ? u.sender : "Phòng chung · " + u.sender;
        if(seen) toast(title, u.preview, u.peer); else systemNotify(title, u.preview, u.peer);
        fresh = true;
      }
    }
    notified[u.peer] = Math.max(notified[u.peer] || 0, u.id);
  }
  if(firstPoll && total) toast("Tin nhắn chưa đọc", "Bạn có " + total + " tin nhắn mới", other);
  if(fresh) beep();
  firstPoll = false;
  unreadMap = counts;
  document.title = (total ? "(" + (total > 99 ? "99+" : total) + ") " : "") + "QX";
}

// ---------- Hiển thị chat ----------
async function download(m){
  try {
    const r = await fetch("/file/" + m.file, {headers: {"X-Token": token || ""}});
    if(!r.ok) throw new Error("dl");
    const u = URL.createObjectURL(await r.blob());
    const a = document.createElement("a"); a.href = u; a.download = m.fname || "tep";
    document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(u), 10000);
  } catch(e) { alert("Không tải được tệp (có thể đã bị thu hồi)"); }
}
async function recall(id){
  if(!confirm("Thu hồi tin nhắn này? Mọi người sẽ không còn xem được nội dung.")) return;
  try { await api("/api/recall", {id}); last = ""; start(); }
  catch(err) { alert(err.message); }
}
function bubble(m){
  const d = document.createElement("div");
  d.className = "msg" + (m.sender === me ? " me" : "");
  d.append(el("small", m.sender + " · " + m.time.slice(5, 16)));
  if(m.recalled){
    d.classList.add("gone");
    d.append(el("div", m.sender === me ? "Bạn đã thu hồi một tin nhắn" : "Tin nhắn đã được thu hồi"));
    return d;
  }
  if(m.video) d.append(videoEl(m.video, "chat:"));
  if(m.file){
    const f = document.createElement("div"); f.className = "fl"; f.title = "Bấm để tải về";
    const info = document.createElement("div"); info.style.minWidth = "0";
    info.append(el("div", m.fname, "fn"), el("small", fmtSize(m.fsize)));
    f.append(el("span", "📄", "ic"), info);
    f.onclick = () => download(m);
    d.append(f);
  }
  if(m.meeting && /^https:\/\//.test(m.meeting.link)){
    const mt = document.createElement("div"); mt.className = "mt";
    mt.append(el("b", "🎥 " + m.meeting.title));
    mt.append(el("small", m.meeting.when ? "🕒 " + m.meeting.when.replace(/^(\d{4})-(\d\d)-(\d\d) /, "$3/$2/$1 lúc ") : "🕒 Họp ngay"));
    if(m.meeting.pass) mt.append(el("small", "🔑 Mật khẩu: " + m.meeting.pass));
    const a = el("a", "Tham gia Zoom", "join");
    a.href = m.meeting.link; a.target = "_blank"; a.rel = "noopener noreferrer";
    mt.append(a);
    d.append(mt);
  }
  if(m.geo){
    const g = document.createElement("div"); g.className = "mt";
    const mini = document.createElement("div"); mini.className = "minimap";
    mapView(mini, m.geo.lat, m.geo.lng, 15, false);
    mini.onclick = () => openMap(m);
    g.append(el("b", "📍 Vị trí được chia sẻ"), mini, el("small", m.geo.lat.toFixed(5) + ", " + m.geo.lng.toFixed(5) + (m.geo.acc ? " · ±" + m.geo.acc + " m" : "")));
    d.append(g);
  }
  if(m.room){
    const mt = document.createElement("div"); mt.className = "mt";
    mt.append(el("b", "📹 " + m.room.title), el("small", "Phòng họp video nội bộ · tối đa 6 người"));
    const j = el("button", "Vào phòng", "join"); j.type = "button";
    j.onclick = () => joinRoom(m.room.id);
    mt.append(j);
    d.append(mt);
  }
  if(m.image){
    const img = document.createElement("img"); img.alt = "Ảnh";
    img.onload = () => { img.classList.add("ld"); if(pinned) scrollDown(); };
    img.onclick = () => zoom(img.src);
    imageUrl(m.image).then(u => { img.src = u; }).catch(() => img.replaceWith(el("em", "Không tải được ảnh")));
    d.append(img);
  }
  if(m.text) d.append(el("div", m.text));
  if(m.sender === me){
    const rc = el("span", "↩ Thu hồi", "rc");
    rc.onclick = () => recall(m.id);
    d.append(rc);
  }
  return d;
}
function openChat(peer){
  showFeed(false); pauseVideos();
  other = peer; last = ""; $("box").replaceChildren();
  start();
}
// ---------- Kết bạn ----------
function showTab(t){
  tab = t;
  $("users").hidden = t !== "chat"; $("friends").hidden = t !== "friends";
  $("tabChat").classList.toggle("active", t === "chat");
  $("tabFr").classList.toggle("active", t === "friends");
  if(t === "friends") renderFriends();
}
function frRow(name, ...btns){
  const r = document.createElement("div"); r.className = "fr";
  r.append(el("span", name, "nm"));
  for(const [label, fn, cls] of btns){ const b = el("button", label, cls || "sm"); b.type = "button"; b.onclick = fn; r.append(b); }
  return r;
}
function frMsg(text, ok){ $("frMsg").textContent = text; $("frMsg").className = ok ? "ok" : ""; }
async function friendAct(act, name){
  try {
    await api("/api/friend/" + act, {name});
    frMsg(act === "request" ? "Đã gửi lời mời tới " + name : act === "accept" ? "Đã kết bạn với " + name : "", true);
    await refresh();
  } catch(err) { frMsg(err.message, false); }
}
function renderFriends(){
  const f = friendsData, rows = [];
  const sec = (title, items) => { if(items.length){ rows.push(el("h3", title)); rows.push(...items); } };
  const info = n => ["Hồ sơ", () => showProfile(n), "sm ghost"];
  sec("Lời mời đến (" + f.incoming.length + ")", f.incoming.map(n => frRow(n,
    ["Chấp nhận", () => friendAct("accept", n)], ["Từ chối", () => friendAct("decline", n), "sm ghost"], info(n))));
  sec("Đã gửi lời mời", f.outgoing.map(n => frRow(n, ["Hủy", () => friendAct("decline", n), "sm ghost"], info(n))));
  sec("Bạn bè (" + f.friends.length + ")", f.friends.map(n => frRow(n,
    ["Nhắn", () => { showTab("chat"); openChat(n); }], info(n),
    ["Xóa", () => { if(confirm("Xóa " + n + " khỏi danh sách bạn bè?")) friendAct("remove", n); }, "sm ghost"])));
  const rel = new Set([...f.friends, ...f.incoming, ...f.outgoing]);
  sec("Gợi ý", allUsers.filter(n => !rel.has(n)).map(n => frRow(n, ["Kết bạn", () => friendAct("request", n)], info(n))));
  if(!rows.length) rows.push(el("p", "Chưa có ai khác. Hãy mời bạn bè đăng ký!", "hint"));
  $("frList").replaceChildren(...rows);
  $("frBadge").hidden = !f.incoming.length;
  $("frBadge").textContent = f.incoming.length;
}
function handleFriends(fr){
  const goFriends = () => showTab("friends");
  if(!firstFriends){
    const newReq = fr.incoming.filter(n => !knownIn.has(n));
    const accepted = fr.friends.filter(n => knownOut.has(n));
    newReq.forEach(n => toast("Lời mời kết bạn", n + " muốn kết bạn với bạn", "", goFriends));
    accepted.forEach(n => toast("Bạn mới", n + " đã chấp nhận lời mời kết bạn", n));
    if(newReq.length || accepted.length) beep();
  } else if(fr.incoming.length){
    toast("Lời mời kết bạn", "Bạn có " + fr.incoming.length + " lời mời đang chờ", "", goFriends);
  }
  firstFriends = false; knownIn = new Set(fr.incoming); knownOut = new Set(fr.outgoing);
  friendsData = fr;
  renderFriends();
}

async function refresh(){
  const room = other;
  const [users, fr, msgs, unread] = await Promise.all([
    api("/api/users"), api("/api/friends"), api("/api/messages?with=" + encodeURIComponent(room)), api("/api/unread")]);
  if(room !== other) return;
  allUsers = users;
  handleFriends(fr);
  if(other && !fr.friends.includes(other)){ openChat(""); return; }   // không còn là bạn → về phòng chung
  handleUnread(unread);
  const list = ["", ...fr.friends].map(u => {
    const b = document.createElement("button");
    b.append(el("span", u || "👥 Phòng chung", "nm"));
    if(unreadMap[u]) b.append(el("span", unreadMap[u] > 99 ? "99+" : String(unreadMap[u]), "badge"));
    if(u === other && !feedOpen) b.className = "active";
    b.onclick = () => openChat(u);
    return b;
  });
  if(!fr.friends.length) list.push(el("p", "Chưa có bạn bè. Mở tab Bạn bè để kết bạn và nhắn riêng.", "hint"));
  $("users").replaceChildren(...list);
  $("title").textContent = other || "Phòng chung";
  $("title").className = other ? "peer" : "";
  if(feedOpen) await loadFeed();
  const sig = JSON.stringify(msgs);
  if(sig === last) return;
  last = sig;
  $("box").replaceChildren(...msgs.map(bubble));
  pinned = true; scrollDown();
}
async function start(){
  clearTimeout(timer);
  $("auth").hidden = true; $("app").hidden = false;
  $("me").textContent = "@" + me;
  try { await refresh(); } catch(e) { console.error(e); }
  clearTimeout(timer);
  timer = setTimeout(start, 3000);   // tự cập nhật tin mới
}
let registering = false;
function setMode(reg){
  registering = reg;
  $("regFields").hidden = !reg;
  for(const id of ["password2", "fullname", "phone", "hometown", "unit", "invite"]) $(id).required = reg;
  $("password").autocomplete = reg ? "new-password" : "current-password";
  $("authBtn").textContent = reg ? "Tạo tài khoản" : "Đăng nhập";
  $("modeBtn").textContent = reg ? "Đã có tài khoản? Đăng nhập" : "Chưa có tài khoản? Đăng ký";
  $("error").textContent = ""; $("error").className = "";
}
$("modeBtn").onclick = () => setMode(!registering);
$("auth").onsubmit = async e => {
  e.preventDefault();
  if(registering && $("password").value !== $("password2").value){ $("error").textContent = "Hai lần nhập mật khẩu chưa giống nhau"; return; }
  try {
    const r = await api("/api/" + (registering ? "register" : "login"), {
      name: $("name").value, password: $("password").value, invite: $("invite").value,
      fullname: $("fullname").value, phone: $("phone").value, hometown: $("hometown").value, unit: $("unit").value});
    token = r.token; me = r.name;
    sessionStorage.setItem("token", token); sessionStorage.setItem("name", me);
    // chỉ lưu mã khi đăng ký thành công (lúc đó server đã xác nhận mã đúng); bỏ tick thì xóa mã đã lưu
    const inv = $("invite").value.trim();
    if(!$("remInvite").checked) pref.del("invite");
    else if(registering && inv) pref.set("invite", inv);
    $("password").value = $("password2").value = "";
    syncButtons(); start(); checkOwner();
    if(!r.complete) showProfile("", true);   // tài khoản cũ chưa có hồ sơ → yêu cầu bổ sung
  } catch(err) { $("error").textContent = err.message; $("error").className = ""; }
};
// ---------- Quên mật khẩu ----------
function fMsg(text, ok){ $("fMsg").textContent = text; $("fMsg").className = ok ? "ok" : ""; }
$("forgotBtn").onclick = () => {
  $("fName").value = $("name").value.trim(); $("fCode").value = $("fNew").value = $("fNew2").value = "";
  fMsg("", false); $("forgot").hidden = false; $("fName").focus();
};
$("fClose").onclick = () => { $("forgot").hidden = true; };
$("fReq").onclick = async () => {
  const name = $("fName").value.trim();
  if(!name){ fMsg("Nhập tên đăng nhập trước", false); return; }
  try { const r = await api("/api/forgot", {name}); fMsg(r.message, true); }
  catch(err) { fMsg(err.message, false); }
};
$("fform").onsubmit = async e => {
  e.preventDefault();
  if($("fNew").value !== $("fNew2").value){ fMsg("Hai lần nhập mật khẩu mới chưa giống nhau", false); return; }
  const name = $("fName").value.trim();
  try {
    await api("/api/reset", {name, code: $("fCode").value, password: $("fNew").value});
    $("forgot").hidden = true; setMode(false);
    $("name").value = name; $("password").value = ""; $("password").focus();
    $("error").textContent = "Đã đặt lại mật khẩu. Hãy đăng nhập bằng mật khẩu mới."; $("error").className = "ok";
  } catch(err) { fMsg(err.message, false); }
};
// ---------- Hồ sơ ----------
const PF = ["pFull", "pPhone", "pHome", "pUnit"];
function pMsg(text, ok){ $("pMsg").textContent = text; $("pMsg").className = ok ? "ok" : ""; }
async function showProfile(name, force){
  try {
    const p = await api("/api/profile" + (name ? "?name=" + encodeURIComponent(name) : ""));
    const hid = "(chỉ hiện với bạn bè)";
    $("pTitle").textContent = p.self ? "Hồ sơ của tôi" : "Hồ sơ · @" + p.name;
    $("pFull").value = p.fullname; $("pUnit").value = p.unit;
    $("pPhone").value = p.full ? p.phone : hid; $("pHome").value = p.full ? p.hometown : hid;
    PF.forEach(id => { $(id).disabled = !p.self; });
    $("pSave").hidden = $("pPw").hidden = !p.self;
    $("pClose").hidden = !!force;
    $("pOld").value = $("pNew").value = "";
    pMsg(force ? "Vui lòng bổ sung thông tin hồ sơ để tiếp tục" : "", false);
    $("profile").hidden = false;
  } catch(err) { alert(err.message); }
}
$("pform").onsubmit = async e => {
  e.preventDefault();
  try {
    await api("/api/profile", {fullname: $("pFull").value, phone: $("pPhone").value, hometown: $("pHome").value, unit: $("pUnit").value});
    $("profile").hidden = true;
  } catch(err) { pMsg(err.message, false); }
};
$("pChange").onclick = async () => {
  try {
    await api("/api/password", {old: $("pOld").value, new: $("pNew").value});
    $("pOld").value = $("pNew").value = "";
    pMsg("Đã đổi mật khẩu. Các thiết bị khác đã bị đăng xuất.", true);
  } catch(err) { pMsg(err.message, false); }
};
$("pClose").onclick = () => { $("profile").hidden = true; };
// ---------- Bản đồ (ô nền OpenStreetMap, tự vẽ, không dùng thư viện ngoài) ----------
const TILE = 256, TILE_URL = "https://tile.openstreetmap.org/";
function mapView(box, lat, lng, zoom, interactive){
  box.classList.add("map"); box.replaceChildren();
  const layer = document.createElement("div"); layer.className = "mlayer";
  const pin = el("div", "📍", "mpin");
  const attr = el("div", "", "mattr");
  if(interactive){ const a = el("a", "© OpenStreetMap"); a.href = "https://www.openstreetmap.org/copyright"; a.target = "_blank"; a.rel = "noopener noreferrer"; attr.append(a); }
  else attr.textContent = "© OpenStreetMap";
  box.append(layer, pin, attr);
  const MINZ = 2, MAXZ = 19, tiles = new Map();
  let z = zoom;
  const proj = (la, lo, zz) => {
    const s = TILE * 2 ** zz, sin = Math.sin(Math.max(-85, Math.min(85, la)) * Math.PI / 180);
    return [(lo + 180) / 360 * s, (0.5 - Math.log((1 + sin) / (1 - sin)) / (4 * Math.PI)) * s];
  };
  let [cx, cy] = proj(lat, lng, z);
  function render(){
    const w = box.clientWidth, h = box.clientHeight;
    if(!w || !h) return;
    const n = 2 ** z, x0 = cx - w / 2, y0 = cy - h / 2, keep = new Set();
    for(let ty = Math.floor(y0 / TILE); ty <= Math.floor((y0 + h) / TILE); ty++){
      if(ty < 0 || ty >= n) continue;
      for(let tx = Math.floor(x0 / TILE); tx <= Math.floor((x0 + w) / TILE); tx++){
        const key = z + "/" + tx + "/" + ty;
        let img = tiles.get(key);
        if(!img){
          img = new Image(); img.alt = ""; img.draggable = false; img.decoding = "async";
          img.src = TILE_URL + z + "/" + (((tx % n) + n) % n) + "/" + ty + ".png";
          tiles.set(key, img); layer.append(img);
        }
        img.style.left = (tx * TILE - x0) + "px"; img.style.top = (ty * TILE - y0) + "px";
        keep.add(key);
      }
    }
    for(const [k, img] of tiles) if(!keep.has(k)){ img.remove(); tiles.delete(k); }
    const [px, py] = proj(lat, lng, z);
    pin.style.left = (px - x0) + "px"; pin.style.top = (py - y0) + "px";
  }
  new ResizeObserver(render).observe(box);
  const ctl = {
    zoom(dz){
      const z2 = Math.max(MINZ, Math.min(MAXZ, z + dz));
      if(z2 === z) return;
      const k = 2 ** (z2 - z); cx *= k; cy *= k; z = z2; render();
    },
    home(){ z = zoom; [cx, cy] = proj(lat, lng, z); render(); }
  };
  if(interactive){
    let drag = null;
    box.addEventListener("pointerdown", e => { drag = [e.clientX, e.clientY]; box.setPointerCapture(e.pointerId); box.classList.add("drag"); });
    box.addEventListener("pointermove", e => {
      if(!drag) return;
      cx -= e.clientX - drag[0]; cy -= e.clientY - drag[1]; drag = [e.clientX, e.clientY];
      cy = Math.max(0, Math.min(TILE * 2 ** z, cy)); render();
    });
    const end = () => { drag = null; box.classList.remove("drag"); };
    box.addEventListener("pointerup", end); box.addEventListener("pointercancel", end);
    box.addEventListener("wheel", e => { e.preventDefault(); ctl.zoom(e.deltaY < 0 ? 1 : -1); }, {passive: false});
    box.addEventListener("dblclick", () => ctl.zoom(1));
  }
  return ctl;
}
let bigMap = null, bigGeo = null;
function openMap(m){
  const g = m.geo; bigGeo = g;
  const box = document.createElement("div");
  $("mapHost").replaceChildren(box);
  $("mapModal").hidden = false;
  $("mapTitle").textContent = "📍 Vị trí của " + m.sender + " · " + m.time.slice(5, 16);
  const ll = g.lat.toFixed(5) + "," + g.lng.toFixed(5);
  $("mapGoogle").href = "https://www.google.com/maps?q=" + ll;
  $("mapOsm").href = "https://www.openstreetmap.org/?mlat=" + g.lat + "&mlon=" + g.lng + "#map=17/" + g.lat + "/" + g.lng;
  $("mapInfo").textContent = ll.replace(",", ", ") + (g.acc ? " · độ chính xác ±" + g.acc + " m" : "") + " · kéo để di chuyển, cuộn chuột hoặc bấm ＋/－ để phóng to/thu nhỏ";
  bigMap = mapView(box, g.lat, g.lng, 16, true);
}
$("mapZin").onclick = () => bigMap && bigMap.zoom(1);
$("mapZout").onclick = () => bigMap && bigMap.zoom(-1);
$("mapHome").onclick = () => bigMap && bigMap.home();
$("mapClose").onclick = () => { $("mapModal").hidden = true; $("mapHost").replaceChildren(); bigMap = null; };
$("mapCopy").onclick = async () => {
  if(!bigGeo) return;
  try { await navigator.clipboard.writeText(bigGeo.lat.toFixed(5) + ", " + bigGeo.lng.toFixed(5)); $("mapCopy").textContent = "Đã sao chép ✓"; setTimeout(() => { $("mapCopy").textContent = "Sao chép tọa độ"; }, 1500); } catch(e) {}
};
document.addEventListener("keydown", e => { if(e.key === "Escape" && !$("mapModal").hidden) $("mapClose").onclick(); });
$("geoBtn").onclick = () => {
  if(!navigator.geolocation){ alert("Trình duyệt không hỗ trợ định vị"); return; }
  if(!confirm("Chia sẻ vị trí hiện tại của bạn tới " + (other ? "@" + other : "Phòng chung (mọi người)") + "?")) return;
  $("geoBtn").style.opacity = ".4";
  navigator.geolocation.getCurrentPosition(async pos => {
    try {
      const note = $("text").value.trim();
      await api("/api/location", {to: other, lat: pos.coords.latitude, lng: pos.coords.longitude, acc: Math.round(pos.coords.accuracy || 0), text: note});
      $("text").value = ""; start();
    } catch(err) { alert(err.message); }
    $("geoBtn").style.opacity = "";
  }, err => {
    $("geoBtn").style.opacity = "";
    alert(err.code === 1 ? "Bạn chưa cho phép web truy cập vị trí. Hãy bật quyền Vị trí cho trang này trong trình duyệt." :
          err.code === 2 ? "Không xác định được vị trí. Hãy bật GPS/định vị rồi thử lại." : "Lấy vị trí quá lâu, hãy thử lại.");
  }, {enableHighAccuracy: true, timeout: 15000, maximumAge: 0});
};
// ---------- Phòng họp video nội bộ (WebRTC, kết nối trực tiếp giữa các máy; server chỉ chuyển gói bắt tay) ----------
const ICE = {iceServers: [{urls: "stun:stun.l.google.com:19302"}, {urls: "stun:stun1.l.google.com:19302"}]};
let call = null;
function tile(name, stream, local){
  let t = document.getElementById("t-" + name);
  if(!t){
    t = document.createElement("div"); t.className = "tile"; t.id = "t-" + name;
    const v = document.createElement("video"); v.autoplay = true; v.playsInline = true; v.muted = !!local;
    t.append(v, el("span", local ? name + " (bạn)" : name));
    $("grid").append(t);
  }
  const v = t.firstElementChild;
  if(stream && v.srcObject !== stream) v.srcObject = stream;
  $("callCount").textContent = $("grid").children.length + "/6 người";
  return t;
}
function untile(name){ const t = document.getElementById("t-" + name); if(t) t.remove(); $("callCount").textContent = $("grid").children.length + "/6 người"; }
function blankTrack(){            // khi không có camera vẫn gửi một khung hình trống để người khác thấy tên mình
  const c = document.createElement("canvas"); c.width = 640; c.height = 360;
  const draw = () => { const g = c.getContext("2d"); g.fillStyle = "#0f1a2f"; g.fillRect(0, 0, 640, 360); g.fillStyle = "#6c83a8"; g.font = "28px sans-serif"; g.textAlign = "center"; g.fillText(me, 320, 190); };
  draw();
  return {track: c.captureStream(5).getVideoTracks()[0], timer: setInterval(draw, 1000)};
}
async function getMedia(){
  let cam = null, mic = null;
  try {
    const s = await navigator.mediaDevices.getUserMedia({video: {width: {ideal: 1280}, height: {ideal: 720}}, audio: {echoCancellation: true, noiseSuppression: true}});
    cam = s.getVideoTracks()[0]; mic = s.getAudioTracks()[0];
  } catch(e) {
    try { mic = (await navigator.mediaDevices.getUserMedia({audio: true})).getAudioTracks()[0]; } catch(e2) {}
  }
  return {cam, mic};
}
function sendSig(to, kind, data){
  if(call) api("/api/room/signal", {room: call.id, to, kind, data}).catch(err => console.error(err));
}
function makePc(name){
  dropPeer(name, true);
  const pc = new RTCPeerConnection(ICE);
  call.pcs[name] = pc; call.queue[name] = [];
  pc.onicecandidate = e => { if(e.candidate) sendSig(name, "ice", e.candidate.toJSON()); };
  pc.ontrack = e => tile(name, e.streams[0]);
  pc.onconnectionstatechange = () => { if(pc.connectionState === "failed") toast("Phòng họp", "Không kết nối được với " + name + " (mạng của một bên có thể chặn kết nối trực tiếp)", "", () => {}); };
  return pc;
}
function dropPeer(name, keepTile){
  const pc = call && call.pcs[name];
  if(pc){ pc.onicecandidate = pc.ontrack = pc.onconnectionstatechange = null; pc.close(); delete call.pcs[name]; }
  if(!keepTile) untile(name);
}
function addLocal(pc){
  pc.addTrack(call.screen || call.vtrack, call.local);
  if(call.mic) pc.addTrack(call.mic, call.local);
}
async function flush(name){
  const pc = call && call.pcs[name], q = call && call.queue[name];
  if(!pc || !q) return;
  for(const c of q.splice(0)) await pc.addIceCandidate(c).catch(() => {});
}
async function offerTo(name){
  const pc = makePc(name); tile(name);
  addLocal(pc);
  if(!call.mic) pc.addTransceiver("audio", {direction: "recvonly"});
  await pc.setLocalDescription(await pc.createOffer());
  sendSig(name, "offer", pc.localDescription.toJSON());
}
async function onSignal(s){
  if(!call) return;
  const name = s.from;
  try {
    if(s.kind === "offer"){
      const pc = makePc(name); tile(name);
      await pc.setRemoteDescription(s.data);
      addLocal(pc);
      await pc.setLocalDescription(await pc.createAnswer());
      sendSig(name, "answer", pc.localDescription.toJSON());
      await flush(name);
    } else if(s.kind === "answer"){
      const pc = call.pcs[name];
      if(pc && pc.signalingState === "have-local-offer"){ await pc.setRemoteDescription(s.data); await flush(name); }
    } else if(s.kind === "ice"){
      const pc = call.pcs[name];
      if(!pc) return;
      if(pc.remoteDescription) await pc.addIceCandidate(s.data).catch(() => {}); else call.queue[name].push(s.data);
    }
  } catch(e) { console.error(e); }
}
async function pollRoom(){
  const c = call;
  if(!c || c.stopped) return;
  try {
    const r = await api("/api/room/poll?room=" + c.id + "&since=" + c.since);
    if(call !== c) return;
    if(r.ended){ alert("Phòng họp đã kết thúc"); leaveRoom(); return; }
    if(r.gone){ leaveRoom(); return; }
    for(const s of r.signals){ c.since = Math.max(c.since, s.id); await onSignal(s); }
    const here = new Set(r.members);
    for(const n of Object.keys(c.pcs)) if(!here.has(n)) dropPeer(n);
  } catch(e) { console.error(e); }
  if(call === c) c.timer = setTimeout(pollRoom, 1000);
}
async function joinRoom(id){
  if(call) return;
  if(!navigator.mediaDevices || !window.RTCPeerConnection){ alert("Trình duyệt này không hỗ trợ họp video (cần HTTPS và trình duyệt mới)"); return; }
  const media = await getMedia();
  let r;
  try { r = await api("/api/room/join", {room: id}); }
  catch(err) { [media.cam, media.mic].forEach(t => t && t.stop()); alert(err.message); return; }
  const blank = media.cam ? null : blankTrack();
  const vtrack = media.cam || blank.track;
  call = {id, since: r.since, pcs: {}, queue: {}, cam: media.cam, mic: media.mic, vtrack, blank: blank && blank.timer, screen: null,
          local: new MediaStream([vtrack, ...(media.mic ? [media.mic] : [])]), stopped: false, timer: 0};
  $("callTitle").textContent = "📹 " + r.title;
  $("grid").replaceChildren();
  $("call").hidden = false;
  tile(me, call.local, true);
  syncCallButtons();
  pollRoom();
  for(const n of r.members) await offerTo(n);
}
function syncCallButtons(){
  const on = t => t && t.enabled;
  $("cMic").textContent = !call.mic ? "🎤 Không có mic" : on(call.mic) ? "🎤 Mic: bật" : "🔇 Mic: tắt";
  $("cMic").className = "ghost" + (call.mic && !on(call.mic) ? " off" : ""); $("cMic").disabled = !call.mic;
  $("cCam").textContent = !call.cam ? "📷 Không có camera" : on(call.cam) ? "📷 Camera: bật" : "🚫 Camera: tắt";
  $("cCam").className = "ghost" + (call.cam && !on(call.cam) ? " off" : ""); $("cCam").disabled = !call.cam;
  $("cScr").textContent = call.screen ? "⏹ Dừng chia sẻ" : "🖥️ Chia sẻ màn hình";
  $("cScr").disabled = !navigator.mediaDevices.getDisplayMedia;
}
function setVideo(track){
  for(const pc of Object.values(call.pcs)) for(const snd of pc.getSenders()) if(snd.track && snd.track.kind === "video") snd.replaceTrack(track);
  tile(me).firstElementChild.srcObject = new MediaStream([track, ...(call.mic ? [call.mic] : [])]);
}
function stopScreen(){
  if(!call || !call.screen) return;
  call.screen.onended = null; call.screen.stop(); call.screen = null;
  setVideo(call.vtrack); syncCallButtons();
}
function leaveRoom(){
  if(!call) return;
  const c = call; call = null; c.stopped = true; clearTimeout(c.timer); clearInterval(c.blank);
  Object.values(c.pcs).forEach(pc => pc.close());
  [c.cam, c.mic, c.screen].forEach(t => t && t.stop());
  fetch("/api/room/leave", {method: "POST", headers: {"X-Token": token || ""}, body: JSON.stringify({room: c.id}), keepalive: true}).catch(() => {});
  $("grid").replaceChildren(); $("call").hidden = true;
}
$("cMic").onclick = () => { if(call && call.mic){ call.mic.enabled = !call.mic.enabled; syncCallButtons(); } };
$("cCam").onclick = () => { if(call && call.cam){ call.cam.enabled = !call.cam.enabled; syncCallButtons(); } };
$("cScr").onclick = async () => {
  if(!call) return;
  if(call.screen){ stopScreen(); return; }
  try {
    const t = (await navigator.mediaDevices.getDisplayMedia({video: true})).getVideoTracks()[0];
    call.screen = t; t.onended = stopScreen; setVideo(t); syncCallButtons();
  } catch(e) {}
};
$("cLeave").onclick = leaveRoom;
window.addEventListener("pagehide", leaveRoom);
$("roomBtn").onclick = async () => {
  if(call){ alert("Bạn đang ở trong một phòng họp"); return; }
  const title = (prompt("Tên phòng họp:", "Họp nhóm") || "").trim();
  if(!title) return;
  try { const r = await api("/api/room/create", {to: other, title}); start(); joinRoom(r.room); }
  catch(err) { alert(err.message); }
};
// ---------- Họp Zoom ----------
$("meetBtn").onclick = () => { $("mMsg").textContent = ""; $("meet").hidden = false; $("mTitle").focus(); };
$("mClose").onclick = () => { $("meet").hidden = true; };
$("mform").onsubmit = async e => {
  e.preventDefault();
  try {
    await api("/api/meeting", {to: other, title: $("mTitle").value, when: $("mWhen").value, link: $("mLink").value.trim(), passcode: $("mPass").value});
    $("mform").reset(); $("meet").hidden = true; start();
  } catch(err) { $("mMsg").textContent = err.message; }
};
$("myProfile").onclick = () => showProfile("");
$("title").onclick = () => { if(other) showProfile(other); };
$("form").onsubmit = async e => {
  e.preventDefault();
  if(sending) return;
  const text = $("text").value.trim();
  if(!text && !pending.length) return;
  sending = true;
  const to = other;
  try {
    for(const p of pending.slice()){ await upload(p, to); dropPending(p); renderPending(); }
    if(text){ await api("/api/messages", {to, text}); $("text").value = ""; }
    start();
  } catch(err) { alert(err.message); }
  finally { sending = false; }
};
$("tabChat").onclick = () => showTab("chat");
$("tabFr").onclick = () => showTab("friends");
$("addForm").onsubmit = e => {
  e.preventDefault();
  const n = $("addName").value.trim();
  if(n){ $("addName").value = ""; friendAct("request", n); }
};
$("logout").onclick = logout;
// ---------- Bảng tin ----------
let feedOpen = false, feedSig = "", postImage = null;
const drafts = {};
function showFeed(on){
  feedOpen = on;
  $("main").hidden = on; $("feed").hidden = !on;
  $("feedBtn").classList.toggle("active", on);
}
$("feedBtn").onclick = () => { pauseVideos(); showFeed(true); feedSig = ""; start(); };
async function postAct(act, body){
  try { await api("/api/post/" + act, body); await loadFeed(); return true; }
  catch(err) { alert(err.message); return false; }
}
function delLink(question, act, id){
  const x = el("span", "Xóa", "del");
  x.onclick = () => { if(confirm(question)) postAct(act, {id}); };
  return x;
}
function head(author, time){
  const h = document.createElement("div"); h.className = "row";
  const who = el("span", author, "who"); who.onclick = () => showProfile(author);
  h.append(who, el("span", time.slice(8, 10) + "/" + time.slice(5, 7) + " " + time.slice(11, 16), "when grow"));
  return h;
}
function postCard(p){
  const card = document.createElement("article"); card.className = "card";
  const h = head(p.author, p.time);
  if(p.canDelete) h.append(delLink("Xóa bài viết này?", "delete", p.id));
  card.append(h);
  if(p.text) card.append(el("div", p.text, "body"));
  if(p.image){
    const img = document.createElement("img"); img.alt = "ảnh bài viết";
    imageUrl(p.image).then(u => { img.src = u; img.onclick = () => zoom(u); }).catch(() => { img.alt = "Không tải được ảnh"; });
    card.append(img);
  }
  if(p.video) card.append(videoEl(p.video, "feed:"));
  const like = el("button", (p.liked ? "❤️ Đã thích" : "🤍 Thích") + " · " + p.likes, "ghost sm" + (p.liked ? " liked" : ""));
  like.type = "button"; like.title = p.likers.join(", "); like.onclick = () => postAct("like", {id: p.id});
  const bar = document.createElement("div"); bar.className = "row";
  bar.append(like, el("span", "💬 " + p.comments.length + " bình luận", "when"));
  card.append(bar);
  for(const c of p.comments){
    const box = document.createElement("div"); box.className = "cmt";
    const ch = head(c.author, c.time);
    if(c.canDelete) ch.append(delLink("Xóa bình luận này?", "uncomment", c.id));
    box.append(ch, el("div", c.text));
    card.append(box);
  }
  const f = document.createElement("form"); f.className = "row";
  const input = document.createElement("input");
  input.className = "grow"; input.placeholder = "Viết bình luận..."; input.maxLength = 500; input.dataset.post = p.id;
  input.value = drafts[p.id] || "";
  input.oninput = () => { drafts[p.id] = input.value; };
  f.append(input, el("button", "Gửi", "sm"));
  f.onsubmit = async e => {
    e.preventDefault();
    const text = input.value.trim();
    if(!text) return;
    delete drafts[p.id]; input.value = "";
    if(!await postAct("comment", {id: p.id, text})){ drafts[p.id] = text; feedSig = ""; loadFeed(); }
  };
  card.append(f);
  return card;
}
async function loadFeed(){
  const posts = await api("/api/posts");
  const sig = JSON.stringify(posts);
  if(sig === feedSig) return;
  feedSig = sig;
  const act = document.activeElement, focused = act && act.dataset ? act.dataset.post : null;   // đang gõ bình luận thì giữ con trỏ
  const top = $("feedScroll").scrollTop;
  $("posts").replaceChildren(...(posts.length ? posts.map(postCard) : [el("p", "Chưa có bài viết nào. Hãy đăng bài đầu tiên!", "hint")]));
  $("feedScroll").scrollTop = top;
  if(focused){ const i = $("posts").querySelector('input[data-post="' + focused + '"]'); if(i) i.focus({preventScroll: true}); }
}
$("postFile").onchange = async e => {
  const file = e.target.files[0]; e.target.value = "";
  if(!file) return;
  try {
    if(VIDEO_MIME.includes(file.type)){
      if(file.size > MAX_VIDEO_MB * 1024 * 1024) throw new Error("Video quá lớn (tối đa " + MAX_VIDEO_MB + " MB)");
      postImage = file;
    } else postImage = await prepare(file);
    $("postMsg").textContent = ""; $("postName").textContent = "Đã chọn: " + file.name + " (bấm để bỏ)"; }
  catch(err) { $("postMsg").textContent = err.message; }
};
function clearPostImage(){ postImage = null; $("postName").textContent = ""; }
$("postName").onclick = clearPostImage;
$("postForm").onsubmit = async e => {
  e.preventDefault();
  const text = $("postText").value.trim();
  if(!text && !postImage) return;
  $("postSend").disabled = true; $("postSend").textContent = "Đang đăng..."; $("postMsg").textContent = "";
  try {
    const res = await fetch("/api/post", {method: "POST", headers: {"X-Token": token || ""},
      body: new Blob(postImage ? [text, "\0", postImage] : [text])});
    const data = await res.json();
    if(!res.ok){ if(res.status === 401) logout(); throw new Error(data.error); }
    $("postText").value = ""; clearPostImage(); await loadFeed();
  } catch(err) { $("postMsg").textContent = err.message; }
  $("postSend").disabled = false; $("postSend").textContent = "Đăng bài";
};
// ---------- Quản lý người dùng (chủ web) ----------
function checkOwner(){
  api("/api/me").then(r => {
    $("adminBtn").hidden = !r.owner;
    $("adminBtn").textContent = "👑 Quản lý người dùng" + (r.resets ? " (" + r.resets + " yêu cầu)" : "");
  }).catch(() => {});
}
setInterval(() => { if(token) checkOwner(); }, 30000);   // chủ web thấy yêu cầu cấp lại mật khẩu mới
async function issueCode(name){
  if(!confirm("Cấp mã đặt lại mật khẩu cho " + name + "? Mã cũ (nếu có) sẽ hết hiệu lực.")) return;
  try {
    const r = await api("/api/admin/reset", {name});
    await loadAdmin(); checkOwner();
    $("aMsg").className = "ok";
    $("aMsg").replaceChildren(el("span", "Mã cấp lại cho @" + name + ":"), document.createElement("br"), el("b", r.code, "code"),
      el("small", "Hết hạn sau " + r.minutes + " phút, chỉ dùng được một lần. Hãy báo trực tiếp cho đúng người (gọi điện hoặc gặp mặt), không gửi qua phòng chung.", "sub"));
  } catch(err) { $("aMsg").className = ""; $("aMsg").textContent = err.message; }
}
async function loadAdmin(){
  try {
    const users = await api("/api/admin/users");
    const rows = users.map(u => { const r = frRow(u.name + (u.fullname ? " (" + u.fullname + ")" : "") + (u.blocked ? " · đã chặn" : ""),
      [u.blocked ? "Bỏ chặn" : "Chặn", () => {
        if(u.blocked || confirm("Chặn " + u.name + "? Người này sẽ bị đăng xuất và không đăng nhập được.")) adminAct("block", {name: u.name, blocked: !u.blocked});
      }],
      ["🔑 Cấp mã", () => issueCode(u.name), "sm ghost"],
      ["Xóa", () => {
        if(confirm("Xóa hẳn " + u.name + " cùng toàn bộ tin nhắn, ảnh, tệp? Không khôi phục được.")) adminAct("delete", {name: u.name});
      }, "sm ghost"]);
      if(u.reset) r.firstElementChild.after(el("span", "⚠ xin cấp lại mật khẩu", "req"));
      return r; });
    $("aList").replaceChildren(...(rows.length ? rows : [el("p", "Chưa có người dùng nào khác.", "hint")]));
  } catch(err) { $("aMsg").textContent = err.message; }
}
async function adminAct(act, body){
  $("aMsg").textContent = ""; $("aMsg").className = "";
  try { await api("/api/admin/" + act, body); last = ""; await loadAdmin(); start(); }
  catch(err) { $("aMsg").textContent = err.message; }
}
$("adminBtn").onclick = () => { $("aMsg").textContent = ""; $("aMsg").className = ""; $("admin").hidden = false; loadAdmin(); };
$("aClose").onclick = () => { $("admin").hidden = true; };
document.addEventListener("visibilitychange", () => { if(token && visible()) start(); });
window.addEventListener("focus", () => { if(token) start(); });
syncButtons();
if(token){
  start(); checkOwner();
  api("/api/profile").then(p => { if(!p.complete) showProfile("", true); }).catch(() => {});
}
</script>
</body>
</html>
"""

def query(sql, args=()):
    con = sqlite3.connect(DB, timeout=10)
    try:
        with con:
            return con.execute(sql, args).fetchall()
    finally:
        con.close()

def load_invite():
    """Không ghi mã mời trong code: lấy từ biến môi trường CHAT_INVITE hoặc invite.txt (chưa có thì sinh ngẫu nhiên)."""
    code = os.environ.get("CHAT_INVITE", "").strip()
    if code:
        return code
    try:
        with open(INVITE_FILE, "x", encoding="utf-8") as f:
            f.write(secrets.token_urlsafe(12))
    except FileExistsError:
        pass
    code = INVITE_FILE.read_text(encoding="utf-8-sig").strip()
    if len(code) < 8:
        raise RuntimeError("Mã mời trong invite.txt phải từ 8 ký tự")
    return code

def private_files():
    """Chỉ tài khoản chạy web được đọc dữ liệu (không ảnh hưởng trên Windows)."""
    for path, mode in ((DB, 0o600), (INVITE_FILE, 0o600), (UPLOAD_DIR, 0o700)):
        try:
            os.chmod(path, mode)
        except OSError:
            pass

def init_db():
    UPLOAD_DIR.mkdir(exist_ok=True)
    query("CREATE TABLE IF NOT EXISTS users(name TEXT PRIMARY KEY, salt BLOB, hash BLOB)")
    have_u = [r[1] for r in query("PRAGMA table_info(users)")]
    for col, decl in (("fullname", "TEXT DEFAULT ''"), ("phone", "TEXT DEFAULT ''"), ("hometown", "TEXT DEFAULT ''"),
                      ("unit", "TEXT DEFAULT ''"), ("iters", "INTEGER DEFAULT 200000"),
                      ("blocked", "INTEGER DEFAULT 0")):   # nâng cấp DB cũ, giữ nguyên tài khoản
        if col not in have_u:
            query(f"ALTER TABLE users ADD COLUMN {col} {decl}")
    query("CREATE UNIQUE INDEX IF NOT EXISTS users_phone ON users(phone) WHERE phone<>''")
    query("""CREATE TABLE IF NOT EXISTS messages(
        id INTEGER PRIMARY KEY AUTOINCREMENT, sender TEXT, receiver TEXT, text TEXT,
        time TEXT DEFAULT (datetime('now','+7 hours')), image TEXT DEFAULT '')""")   # giờ Việt Nam
    have = [r[1] for r in query("PRAGMA table_info(messages)")]
    for col, decl in (("image", "TEXT DEFAULT ''"), ("file", "TEXT DEFAULT ''"), ("fname", "TEXT DEFAULT ''"),
                      ("fsize", "INTEGER DEFAULT 0"), ("recalled", "INTEGER DEFAULT 0"),
                      ("mtitle", "TEXT DEFAULT ''"), ("mtime", "TEXT DEFAULT ''"),
                      ("mlink", "TEXT DEFAULT ''"), ("mpass", "TEXT DEFAULT ''"), ("mroom", "TEXT DEFAULT ''"),
                      ("glat", "REAL"), ("glng", "REAL"), ("gacc", "INTEGER")):   # g* = vị trí chia sẻ trên bản đồ   # nâng cấp DB cũ (mt* = cuộc họp Zoom)
        if col not in have:
            query(f"ALTER TABLE messages ADD COLUMN {col} {decl}")
    is_new = not query("SELECT 1 FROM sqlite_master WHERE type='table' AND name='friendships'")
    # friendships: status='pending' (requester gửi tới addressee) hoặc 'accepted' (đã là bạn bè)
    query("CREATE TABLE IF NOT EXISTS friendships(requester TEXT, addressee TEXT, status TEXT, PRIMARY KEY(requester, addressee))")
    if is_new:   # DB cũ: những cặp đã từng nhắn riêng với nhau được coi là bạn bè
        query("INSERT OR IGNORE INTO friendships SELECT DISTINCT MIN(sender,receiver), MAX(sender,receiver), 'accepted' "
              "FROM messages WHERE receiver<>''")
    # phòng họp nội bộ: rooms (receiver='' = phòng chung), peers (ai đang ở trong phòng), signals (gói bắt tay WebRTC chờ giao)
    query("CREATE TABLE IF NOT EXISTS rooms(id TEXT PRIMARY KEY, creator TEXT, receiver TEXT, title TEXT, created REAL, ended INTEGER DEFAULT 0)")
    query("CREATE TABLE IF NOT EXISTS peers(room TEXT, name TEXT, last REAL, PRIMARY KEY(room, name))")
    query("CREATE TABLE IF NOT EXISTS signals(id INTEGER PRIMARY KEY AUTOINCREMENT, room TEXT, sender TEXT, receiver TEXT, kind TEXT, data TEXT, time REAL)")
    query("CREATE INDEX IF NOT EXISTS signals_to ON signals(room, receiver, id)")
    query("CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, name TEXT, expires REAL)")
    # cấp lại mật khẩu: reset_requests = yêu cầu chờ chủ web xử lý; resets = mã đã cấp (chỉ lưu bản băm)
    query("CREATE TABLE IF NOT EXISTS reset_requests(name TEXT PRIMARY KEY, time REAL)")
    query("CREATE TABLE IF NOT EXISTS resets(name TEXT PRIMARY KEY, hash TEXT, expires REAL, tries INTEGER DEFAULT 0)")
    query("CREATE TABLE IF NOT EXISTS fails(key TEXT, time REAL)")
    # bảng tin: bài đăng, bình luận, lượt thích
    query("""CREATE TABLE IF NOT EXISTS posts(id INTEGER PRIMARY KEY AUTOINCREMENT, author TEXT, text TEXT,
        image TEXT DEFAULT '', fsize INTEGER DEFAULT 0, time TEXT DEFAULT (datetime('now','+7 hours')))""")
    query("""CREATE TABLE IF NOT EXISTS comments(id INTEGER PRIMARY KEY AUTOINCREMENT, post INTEGER, author TEXT, text TEXT,
        time TEXT DEFAULT (datetime('now','+7 hours')))""")
    query("CREATE TABLE IF NOT EXISTS likes(post INTEGER, name TEXT, PRIMARY KEY(post, name))")
    for table in ("messages", "posts"):
        if "video" not in [r[1] for r in query(f"PRAGMA table_info({table})")]:
            query(f"ALTER TABLE {table} ADD COLUMN video TEXT DEFAULT ''")
    query("CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value BLOB)")
    query("INSERT OR IGNORE INTO meta VALUES('video_key',?)", (secrets.token_bytes(32),))
    # reads: mỗi người đã đọc tới tin số mấy trong từng cuộc trò chuyện (peer='' là phòng chung)
    query("CREATE TABLE IF NOT EXISTS reads(name TEXT, peer TEXT, last_id INTEGER, PRIMARY KEY(name, peer))")
    if not query("SELECT 1 FROM reads LIMIT 1") and query("SELECT 1 FROM messages LIMIT 1"):
        top = query("SELECT MAX(id) FROM messages")[0][0]   # DB cũ: coi tin hiện có là đã đọc
        query("INSERT INTO reads SELECT name,'',? FROM users", (top,))
        query("INSERT INTO reads SELECT a.name,b.name,? FROM users a, users b WHERE a.name<>b.name", (top,))

def hash_pw(password, salt, iters=PW_ITERS):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, iters)

def tok_hash(token):
    """Chỉ lưu bản băm của phiên đăng nhập: lộ file DB cũng không dùng được để chiếm tài khoản."""
    return hashlib.sha256(token.encode()).hexdigest()

def locked(key, limit=MAX_FAILS):
    query("DELETE FROM fails WHERE time<?", (time.time() - LOCK_SECONDS,))
    return query("SELECT COUNT(*) FROM fails WHERE key=?", (key,))[0][0] >= limit

def fail(message, *keys):
    now = time.time()
    for key in keys:
        query("INSERT INTO fails VALUES(?,?)", (key, now))
    return 401, {"error": message}

def client_ip(env):
    ip = env.get("REMOTE_ADDR") or "?"
    try:   # chỉ tin X-Real-IP khi kết nối đến từ proxy nội bộ; khách gọi thẳng không giả được IP
        if ipaddress.ip_address(ip).is_private:
            ip = env.get("HTTP_X_REAL_IP") or ip
    except ValueError:
        pass
    return ip.split(",")[0].strip()[:45]

def flooding(me):
    return query("SELECT COUNT(*) FROM messages WHERE sender=? AND time>datetime('now','+7 hours',?)",
                 (me, f"-{FLOOD_SECONDS} seconds"))[0][0] >= FLOOD_COUNT

def strong_pw(pw, name):
    """Mật khẩu mới: 8-100 ký tự, có cả chữ và số, không trùng tên đăng nhập."""
    if not 8 <= len(pw) <= 100 or not re.search(r"[A-Za-z]", pw) or not re.search(r"\d", pw) or pw.lower() == name.lower():
        return "Mật khẩu từ 8 ký tự, gồm cả chữ và số, không trùng tên đăng nhập"

def clean_text(s):
    return re.sub(r"\s+", " ", re.sub(r"[\x00-\x1f\x7f<>]", " ", s)).strip()

def read_profile(data, me=None):
    """Kiểm tra họ tên, SĐT, quê quán, đơn vị. Trả về (dữ liệu sạch, thông báo lỗi)."""
    fullname, hometown, unit = (clean_text(str(data.get(k, ""))) for k in ("fullname", "hometown", "unit"))
    phone = re.sub(r"[\s.\-()]", "", str(data.get("phone", "")))
    if phone.startswith("+84"):
        phone = "0" + phone[3:]
    elif phone.startswith("84") and len(phone) >= 11:
        phone = "0" + phone[2:]
    if not 2 <= len(fullname) <= 50:
        return None, "Họ tên từ 2-50 ký tự"
    if not PHONE_OK.fullmatch(phone):
        return None, "Số điện thoại không hợp lệ (ví dụ 0912345678)"
    if not 2 <= len(hometown) <= 60:
        return None, "Quê quán từ 2-60 ký tự"
    if not 2 <= len(unit) <= 60:
        return None, "Đơn vị từ 2-60 ký tự"
    if query("SELECT 1 FROM users WHERE phone=? AND name<>?", (phone, me or "")):
        return None, "Số điện thoại này đã được dùng cho tài khoản khác"
    return (fullname, phone, hometown, unit), None

def profile_of(name, viewer):
    row = query("SELECT name,fullname,phone,hometown,unit FROM users WHERE name=?", (name,))
    if not row:
        return None
    n, fullname, phone, hometown, unit = row[0]
    out = {"name": n, "fullname": fullname or "", "unit": unit or "", "self": n == viewer,
           "complete": all([fullname, phone, hometown, unit])}
    if n == viewer or are_friends(n, viewer):    # SĐT và quê quán chỉ hiện với chính chủ và bạn bè
        out.update(phone=phone or "", hometown=hometown or "", full=True)
    return out

def sniff(raw):
    """Nhận dạng loại ảnh theo nội dung thật của file, không tin phần đuôi/tên do người dùng gửi."""
    if raw[:3] == b"\xff\xd8\xff": return "jpg"
    if raw[:8] == b"\x89PNG\r\n\x1a\n": return "png"
    if raw[:6] in (b"GIF87a", b"GIF89a"): return "gif"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP": return "webp"
    return None

def clean_name(name):
    """Tên tệp hiển thị: bỏ ký tự điều khiển và ký tự đường dẫn, giới hạn độ dài."""
    name = re.sub(r'[\x00-\x1f\x7f\\/:*?"<>|]', "_", name).strip(" .")
    return name[:100] or "tep"

def remove_upload(name):
    """Xóa tệp đã lưu trên đĩa (chỉ nhận đúng tên do server tạo)."""
    if name and (IMG_NAME.fullmatch(name) or FILE_NAME.fullmatch(name) or VIDEO_NAME.fullmatch(name)):
        try:
            (UPLOAD_DIR / name).unlink()
        except OSError:
            pass

def zoom_link(raw):
    """Chỉ nhận link https của zoom.us / zoom.com (chống chèn link lừa đảo vào thẻ cuộc họp)."""
    try:
        u = urlparse(raw)
        host = (u.hostname or "").lower()
    except ValueError:
        return None
    if u.scheme != "https" or u.username or u.password or u.port not in (None, 443):
        return None
    if not re.fullmatch(r"([a-z0-9-]+\.)*zoom\.(us|com)", host) or len(raw) > 300:
        return None
    return u.geturl()

def room_for(me, rid):
    """Phòng họp mà `me` được vào: phòng chung → mọi thành viên; phòng riêng → chỉ hai người trong cuộc trò chuyện."""
    row = query("SELECT id,creator,receiver,title,created,ended FROM rooms WHERE id=?", (rid,))
    if not row or (row[0][2] and me not in (row[0][1], row[0][2])):
        return None
    return row[0]

def room_open(r):
    return not r[5] and time.time() - r[4] < ROOM_TTL

def room_members(rid, me):
    return [x[0] for x in query("SELECT name FROM peers WHERE room=? AND last>? AND name<>? ORDER BY name",
                                (rid, time.time() - PRESENT, me))]

def are_friends(a, b):
    return bool(query("SELECT 1 FROM friendships WHERE status='accepted' AND "
                      "((requester=?1 AND addressee=?2) OR (requester=?2 AND addressee=?1))", (a, b)))

def unread(me):
    """Số tin chưa đọc của từng cuộc trò chuyện + tin mới nhất (để hiện thông báo)."""
    rows = query("""SELECT CASE WHEN m.receiver='' THEN '' ELSE m.sender END AS p, COUNT(*), MAX(m.id)
        FROM messages m
        WHERE m.sender<>?1 AND m.recalled=0 AND (m.receiver='' OR m.receiver=?1)
          AND m.id > COALESCE((SELECT r.last_id FROM reads r WHERE r.name=?1
                AND r.peer=CASE WHEN m.receiver='' THEN '' ELSE m.sender END), 0)
        GROUP BY p""", (me,))
    out = []
    for peer, count, top in rows:
        if peer and not are_friends(me, peer):
            continue
        sender, text, image, fname, mtitle, mroom, glat, video = query("SELECT sender,text,image,fname,mtitle,mroom,glat,video FROM messages WHERE id=?", (top,))[0]
        preview = (text[:80] if text else "📹 Phòng họp: " + mtitle[:60] if mroom
                   else "🎥 Cuộc họp Zoom: " + mtitle[:60] if mtitle
                   else "📍 Đã chia sẻ một vị trí" if glat is not None
                   else "📷 Đã gửi một ảnh" if image else "🎬 Đã gửi một video" if video else "📎 " + (fname or "Đã gửi một tệp")[:60])
        out.append({"peer": peer, "count": count, "id": top, "sender": sender, "preview": preview})
    return out

def issue_reset(name):
    """Tạo mã cấp lại mật khẩu dùng một lần (8 ký tự). Chỉ lưu bản băm; mã cũ của người này bị thay thế."""
    code = "".join(secrets.choice(RESET_ALPHABET) for _ in range(8))
    query("INSERT OR REPLACE INTO resets VALUES(?,?,?,0)", (name, tok_hash(code), time.time() + RESET_SECONDS))
    query("DELETE FROM reset_requests WHERE name=?", (name,))
    return code[:4] + "-" + code[4:]

def owner_name():
    if OWNER:
        return OWNER
    row = query("SELECT name FROM users ORDER BY rowid LIMIT 1")
    return row[0][0] if row else None

def delete_user(name):
    """Xóa tài khoản cùng toàn bộ tin nhắn, ảnh, tệp của người đó (người đăng ký lại tên này không thấy được gì cũ)."""
    for (pid,) in query("SELECT id FROM posts WHERE author=?", (name,)):
        delete_post(pid)
    query("DELETE FROM comments WHERE author=?", (name,))
    query("DELETE FROM likes WHERE name=?", (name,))
    for image, file, video in query("SELECT image,file,video FROM messages WHERE sender=?1 OR receiver=?1", (name,)):
        remove_upload(image)
        remove_upload(file)
        remove_upload(video)
    for sql in ("DELETE FROM messages WHERE sender=?1 OR receiver=?1",
                "DELETE FROM friendships WHERE requester=?1 OR addressee=?1",
                "DELETE FROM reads WHERE name=?1 OR peer=?1",
                "DELETE FROM peers WHERE name=?1",
                "DELETE FROM signals WHERE sender=?1 OR receiver=?1",
                "DELETE FROM rooms WHERE creator=?1 OR receiver=?1",
                "DELETE FROM sessions WHERE name=?1",
                "DELETE FROM resets WHERE name=?1",
                "DELETE FROM reset_requests WHERE name=?1",
                "DELETE FROM users WHERE name=?1"):
        query(sql, (name,))

def storage_full(me, size):
    used = lambda where, args=(): query("SELECT COALESCE(SUM(fsize),0) FROM messages " + where, args)[0][0]
    posted = lambda where, args=(): query("SELECT COALESCE(SUM(fsize),0) FROM posts " + where, args)[0][0]
    if shutil.disk_usage(UPLOAD_DIR).free - size < MIN_FREE_DISK:
        return True
    return (used("WHERE sender=?", (me,)) + posted("WHERE author=?", (me,)) + size > MAX_USER_STORAGE
            or used("") + posted("") + size > MAX_TOTAL_STORAGE)

def post_text(s):
    """Giữ xuống dòng, bỏ ký tự điều khiển."""
    return re.sub(r"[\x00-\x09\x0b-\x1f\x7f]", " ", s.replace("\r\n", "\n")).strip()

def posting_too_fast(table, me, limit):
    return query(f"SELECT COUNT(*) FROM {table} WHERE author=? AND time>datetime('now','+7 hours','-30 seconds')", (me,))[0][0] >= limit

def sniff_video(head):
    if head[4:8] == b"ftyp" and head[8:12] not in (b"heic", b"heix", b"heif", b"mif1", b"msf1", b"avif", b"avis"):
        return "mov" if head[8:12] == b"qt  " else "mp4"
    if head[:4] == b"\x1a\x45\xdf\xa3":
        return "webm"
    return None

def save_stream(env, first, size, name):
    """Ghi tệp tải lên xuống đĩa theo từng khối (không giữ cả tệp trong RAM). Trả về False nếu đứt giữa chừng."""
    part = UPLOAD_DIR / (name + ".part")
    try:
        with open(part, "wb") as f:
            f.write(first)
            left = size - len(first)
            while left > 0:
                chunk = env["wsgi.input"].read(min(left, 1 << 20))
                if not chunk:
                    return False
                f.write(chunk)
                left -= len(chunk)
        os.replace(part, UPLOAD_DIR / name)
        return True
    finally:
        if part.exists():
            part.unlink()

def can_see_video(me, name):
    return bool(query("SELECT 1 FROM messages WHERE video=? AND recalled=0 AND (receiver='' OR sender=? OR receiver=?)", (name, me, me))
                or query("SELECT 1 FROM posts WHERE video=?", (name,)))

def video_sign(name, user, expires):
    key = query("SELECT value FROM meta WHERE key='video_key'")[0][0]
    return hmac.new(key, f"{name}|{user}|{expires}".encode(), hashlib.sha256).hexdigest()

def serve_video(name, qs):
    """Thẻ <video> không gửi được token nên dùng link có chữ ký, hết hạn sau vài giờ."""
    user, sig = qs.get("u", [""])[0], qs.get("s", [""])[0]
    try:
        expires = int(qs.get("e", ["0"])[0])
    except ValueError:
        expires = 0
    if (not VIDEO_NAME.fullmatch(name) or expires < time.time()
            or not hmac.compare_digest(sig.encode(), video_sign(name, user, expires).encode())
            or not query("SELECT 1 FROM users WHERE name=? AND blocked=0", (user,))
            or not can_see_video(user, name) or not (UPLOAD_DIR / name).is_file()):
        return 404, {"error": "Không tìm thấy"}
    return 200, Stream(UPLOAD_DIR / name, VIDEO_TYPES[name.rsplit(".", 1)[1]])

class Stream:
    """Tệp trả về theo từng khối, hỗ trợ tải một đoạn (để tua video)."""
    def __init__(self, path, ctype, download=None):
        self.path, self.ctype, self.download = path, ctype, download

def read_chunks(path, start, length):
    with open(path, "rb") as f:
        f.seek(start)
        while length > 0:
            chunk = f.read(min(length, 1 << 20))
            if not chunk:
                return
            length -= len(chunk)
            yield chunk

def delete_post(pid):
    for image, video in query("SELECT image,video FROM posts WHERE id=?", (pid,)):
        remove_upload(image)
        remove_upload(video)
    for sql in ("DELETE FROM comments WHERE post=?", "DELETE FROM likes WHERE post=?", "DELETE FROM posts WHERE id=?"):
        query(sql, (pid,))

def feed(me):
    boss = me == owner_name()
    out = []
    for pid, author, text, image, when, video in query("SELECT id,author,text,image,time,video FROM posts ORDER BY id DESC LIMIT 50"):
        likers = [r[0] for r in query("SELECT name FROM likes WHERE post=? ORDER BY name", (pid,))]
        comments = query("SELECT id,author,text,time FROM comments WHERE post=? ORDER BY id", (pid,))
        out.append({"id": pid, "author": author, "text": text, "image": image or "", "video": video or "", "time": when,
                    "likes": len(likers), "likers": likers[:20], "liked": me in likers, "canDelete": boss or author == me,
                    "comments": [{"id": i, "author": a, "text": t, "time": w, "canDelete": boss or me in (a, author)}
                                 for i, a, t, w in comments]})
    return out

def new_post(env, me):
    """Body = nội dung chữ + byte 0 + ảnh hoặc video (có thể không có)."""
    try:
        size = int(env.get("CONTENT_LENGTH") or 0)
    except ValueError:
        size = 0
    if size <= 0:
        return 400, {"error": "Bài viết đang trống"}
    if size > MAX_VIDEO + 10_000:
        return 413, {"error": f"Video quá lớn (tối đa {MAX_VIDEO // 1024 // 1024} MB)"}
    start = env["wsgi.input"].read(min(size, 10_000))
    head, sep, first = start.partition(b"\0")
    media = size - len(head) - len(sep)       # số byte của ảnh/video
    text = post_text(head.decode("utf-8", "replace"))
    if len(text) > 2000 or (not sep and size > len(start)):
        return 400, {"error": "Bài viết tối đa 2000 ký tự"}
    if not text and media <= 0:
        return 400, {"error": "Bài viết đang trống"}
    if posting_too_fast("posts", me, 5):
        return 429, {"error": "Bạn đăng quá nhanh, hãy chờ một chút"}
    image = video = ""
    if media > 0:
        ext, vext = sniff(first), sniff_video(first)
        if not (ext or vext):
            return 400, {"error": "Chỉ nhận ảnh (JPG, PNG, GIF, WEBP) hoặc video (MP4, MOV, WEBM)"}
        if ext and media > MAX_IMAGE:
            return 413, {"error": "Ảnh quá lớn (tối đa 6 MB)"}
        if storage_full(me, media):
            return 413, {"error": "Hết dung lượng lưu trữ"}
        name = secrets.token_hex(16) + "." + (ext or vext)
        if not save_stream(env, first, media, name):
            return 400, {"error": "Tải lên bị gián đoạn, hãy thử lại"}
        image, video = (name, "") if ext else ("", name)
    query("INSERT INTO posts(author,text,image,video,fsize) VALUES(?,?,?,?,?)", (me, text, image, video, max(media, 0)))
    return 200, {"ok": True}

def handle(env):
    method, path = env["REQUEST_METHOD"], env.get("PATH_INFO", "/")
    token = env.get("HTTP_X_TOKEN", "")
    row = query("SELECT s.name FROM sessions s JOIN users u ON u.name=s.name WHERE s.token=? AND s.expires>? AND u.blocked=0",
                (tok_hash(token), time.time())) if token else None
    me = row[0][0] if row else None
    expired = (401, {"error": "Vui lòng đăng nhập lại"})

    if method == "GET":
        if path in ("/nhantin", "/nhantin/"):
            return 200, PAGE
        if path.startswith("/video/"):
            return serve_video(path[7:], parse_qs(env.get("QUERY_STRING", "")))
        if not me:
            return expired
        if path == "/api/me":
            boss = me == owner_name()
            return 200, {"owner": boss, "resets": query("SELECT COUNT(*) FROM reset_requests")[0][0] if boss else 0}
        if path == "/api/admin/users":
            if me != owner_name():
                return 403, {"error": "Chỉ chủ web mới có quyền này"}
            asked = {r[0] for r in query("SELECT name FROM reset_requests")}
            return 200, [{"name": n, "fullname": f or "", "blocked": bool(b), "reset": n in asked} for n, f, b in
                         query("SELECT name,fullname,blocked FROM users WHERE name<>? ORDER BY name", (me,))]
        if path == "/api/video":       # cấp link phát video cho người được xem
            name = parse_qs(env.get("QUERY_STRING", "")).get("name", [""])[0]
            if not VIDEO_NAME.fullmatch(name) or not can_see_video(me, name):
                return 404, {"error": "Không tìm thấy video"}
            expires = int(time.time()) + VIDEO_URL_SECONDS
            return 200, {"url": f"/video/{name}?u={quote(me)}&e={expires}&s={video_sign(name, me, expires)}"}
        if path == "/api/posts":
            return 200, feed(me)
        if path == "/api/users":
            return 200, [r[0] for r in query("SELECT name FROM users WHERE name<>? AND blocked=0 ORDER BY name", (me,))]
        if path == "/api/friends":
            out = {"friends": [], "incoming": [], "outgoing": []}
            for a, b, status in query("SELECT requester,addressee,status FROM friendships WHERE requester=?1 OR addressee=?1", (me,)):
                peer = b if a == me else a
                out["friends" if status == "accepted" else "outgoing" if a == me else "incoming"].append(peer)
            for v in out.values():
                v.sort()
            return 200, out
        if path == "/api/unread":
            return 200, unread(me)
        if path == "/api/profile":
            who = parse_qs(env.get("QUERY_STRING", "")).get("name", [""])[0].strip() or me
            prof = profile_of(who, me)
            return (200, prof) if prof else (404, {"error": "Không tìm thấy người dùng này"})
        if path == "/api/messages":
            qs = env.get("QUERY_STRING", "")
            other = parse_qs(qs).get("with", [""])[0]
            if other:
                where, args = "(sender=? AND receiver=?) OR (sender=? AND receiver=?)", (me, other, other, me)
            else:
                where, args = "receiver=''", ()
            rows = query(f"SELECT id,sender,text,time,image,file,fname,fsize,recalled,mtitle,mtime,mlink,mpass,mroom,glat,glng,gacc,video FROM (SELECT * FROM messages WHERE {where} ORDER BY id DESC LIMIT 200) ORDER BY id", args)
            return 200, [{"id": i, "sender": s, "text": t or "", "time": m, "image": g or "", "file": f or "",
                          "fname": fn or "", "fsize": fs or 0, "recalled": bool(rc), "video": vd or "",
                          "meeting": {"title": mt, "when": mw or "", "link": ml, "pass": mp or ""} if ml and not rc else None,
                          "room": {"id": mr, "title": mt} if mr and not rc else None,
                          "geo": {"lat": la, "lng": lo, "acc": ga or 0} if la is not None and not rc else None}
                         for i, s, t, m, g, f, fn, fs, rc, mt, mw, ml, mp, mr, la, lo, ga, vd in rows]
        if path == "/api/room/poll":     # nhịp tim + nhận gói tín hiệu gửi cho mình + danh sách người đang trong phòng
            qs = parse_qs(env.get("QUERY_STRING", ""))
            rid = qs.get("room", [""])[0]
            try:
                since = int(qs.get("since", ["0"])[0])
            except ValueError:
                since = 0
            r = room_for(me, rid)
            if not r:
                return 404, {"error": "Không tìm thấy phòng họp"}
            if not room_open(r):
                return 200, {"signals": [], "members": [], "ended": True}
            if not query("SELECT 1 FROM peers WHERE room=? AND name=?", (rid, me)):
                return 200, {"signals": [], "members": [], "gone": True}
            query("UPDATE peers SET last=? WHERE room=? AND name=?", (time.time(), rid, me))
            query("DELETE FROM signals WHERE time<?", (time.time() - 120,))
            sigs = query("SELECT id,sender,kind,data FROM signals WHERE room=? AND receiver=? AND id>? ORDER BY id LIMIT 100", (rid, me, since))
            return 200, {"signals": [{"id": i, "from": s, "kind": k, "data": json.loads(d)} for i, s, k, d in sigs],
                         "members": room_members(rid, me), "ended": False}
        if path.startswith("/img/"):
            name = path[5:]
            # chỉ người trong cuộc trò chuyện (hoặc phòng chung) mới xem được ảnh
            if not IMG_NAME.fullmatch(name) or not (query(
                    "SELECT 1 FROM messages WHERE image=? AND (receiver='' OR sender=? OR receiver=?)", (name, me, me))
                    or query("SELECT 1 FROM posts WHERE image=?", (name,))):
                return 404, {"error": "Không tìm thấy"}
            try:
                raw = (UPLOAD_DIR / name).read_bytes()
            except OSError:
                return 404, {"error": "Không tìm thấy"}
            return 200, (raw, IMAGE_TYPES[name.rsplit(".", 1)[1]])
        if path.startswith("/file/"):
            name = path[6:]
            row = query("SELECT fname FROM messages WHERE file=? AND recalled=0 AND (receiver='' OR sender=? OR receiver=?)",
                        (name, me, me)) if FILE_NAME.fullmatch(name) else None
            if not row:
                return 404, {"error": "Không tìm thấy"}
            if not (UPLOAD_DIR / name).is_file():
                return 404, {"error": "Không tìm thấy"}
            return 200, Stream(UPLOAD_DIR / name, "application/octet-stream", row[0][0] or "tep")   # luôn ép tải về, không cho trình duyệt mở/chạy
    if method != "POST":
        return 404, {"error": "Không tìm thấy"}

    if path == "/api/logout":
        query("DELETE FROM sessions WHERE token=?", (tok_hash(token),))
        return 200, {"ok": True}

    if path in ("/api/upload", "/api/upload-file", "/api/upload-video") and me and flooding(me):
        return 429, {"error": "Bạn gửi quá nhanh, hãy chờ vài giây"}

    if path == "/api/post":        # đăng bài lên bảng tin
        return new_post(env, me) if me else expired

    if path == "/api/upload":      # gửi ảnh: nội dung ảnh là body của request
        if not me:
            return expired
        try:
            size = int(env.get("CONTENT_LENGTH") or 0)
        except ValueError:
            size = 0
        if size <= 0:
            return 400, {"error": "Không có dữ liệu ảnh"}
        if size > MAX_IMAGE:
            return 413, {"error": "Ảnh quá lớn (tối đa 6 MB)"}
        if storage_full(me, size):
            return 413, {"error": "Hết dung lượng lưu trữ, hãy thu hồi bớt ảnh/tệp cũ"}
        raw = env["wsgi.input"].read(size)
        ext = sniff(raw)
        if not ext:
            return 400, {"error": "Chỉ nhận ảnh JPG, PNG, GIF hoặc WEBP"}
        to = parse_qs(env.get("QUERY_STRING", "")).get("to", [""])[0].strip()
        if to and not are_friends(me, to):
            return 403, {"error": "Chỉ nhắn tin riêng được với bạn bè"}
        name = secrets.token_hex(16) + "." + ext
        (UPLOAD_DIR / name).write_bytes(raw)
        query("INSERT INTO messages(sender,receiver,text,image,fsize) VALUES(?,?,?,?,?)", (me, to, "", name, len(raw)))
        return 200, {"ok": True}

    if path == "/api/upload-file":  # gửi tệp bất kỳ: nội dung tệp là body, tên gốc nằm trong ?name=
        if not me:
            return expired
        try:
            size = int(env.get("CONTENT_LENGTH") or 0)
        except ValueError:
            size = 0
        if size <= 0:
            return 400, {"error": "Không có dữ liệu tệp"}
        if size > MAX_FILE:
            return 413, {"error": f"Tệp quá lớn (tối đa {MAX_FILE // 1024 // 1024} MB)"}
        qs = parse_qs(env.get("QUERY_STRING", ""))
        to = qs.get("to", [""])[0].strip()
        if to and not are_friends(me, to):
            return 403, {"error": "Chỉ nhắn tin riêng được với bạn bè"}
        if storage_full(me, size):
            return 413, {"error": "Hết dung lượng lưu trữ, hãy thu hồi bớt ảnh/tệp cũ"}
        name = secrets.token_hex(16)    # tên lưu trên đĩa là chuỗi ngẫu nhiên, không có đuôi
        if not save_stream(env, b"", size, name):
            return 400, {"error": "Tải lên bị gián đoạn, hãy thử lại"}
        query("INSERT INTO messages(sender,receiver,text,file,fname,fsize) VALUES(?,?,?,?,?,?)",
              (me, to, "", name, clean_name(qs.get("name", [""])[0]), size))
        return 200, {"ok": True}

    if path == "/api/upload-video":
        if not me:
            return expired
        try:
            size = int(env.get("CONTENT_LENGTH") or 0)
        except ValueError:
            size = 0
        if size <= 0:
            return 400, {"error": "Không có dữ liệu video"}
        if size > MAX_VIDEO:
            return 413, {"error": f"Video quá lớn (tối đa {MAX_VIDEO // 1024 // 1024} MB)"}
        to = parse_qs(env.get("QUERY_STRING", "")).get("to", [""])[0].strip()
        if to and not are_friends(me, to):
            return 403, {"error": "Chỉ nhắn tin riêng được với bạn bè"}
        if storage_full(me, size):
            return 413, {"error": "Hết dung lượng lưu trữ, hãy thu hồi bớt tệp cũ"}
        first = env["wsgi.input"].read(min(size, 64))
        ext = sniff_video(first)
        if not ext:
            return 400, {"error": "Chỉ nhận video MP4, MOV hoặc WEBM"}
        name = secrets.token_hex(16) + "." + ext
        if not save_stream(env, first, size, name):
            return 400, {"error": "Tải lên bị gián đoạn, hãy thử lại"}
        query("INSERT INTO messages(sender,receiver,text,video,fsize) VALUES(?,?,?,?,?)", (me, to, "", name, size))
        return 200, {"ok": True}

    try:
        size = int(env.get("CONTENT_LENGTH") or 0)
        if not 0 < size <= (40_000 if path == "/api/room/signal" else 10_000):   # gói SDP của WebRTC lớn hơn tin thường
            raise ValueError
        data = json.loads(env["wsgi.input"].read(size))
        if not isinstance(data, dict):
            raise ValueError
    except ValueError:
        return 400, {"error": "Dữ liệu không hợp lệ"}
    field = lambda k: str(data.get(k, "")).strip()

    if path in ("/api/register", "/api/login"):
        name, pw = field("name"), field("password")
        registering = path == "/api/register"
        if not 2 <= len(name) <= 20 or not 1 <= len(pw) <= 100:
            return 400, {"error": "Tên 2-20 ký tự, mật khẩu không được để trống"}
        ip = client_ip(env)
        key = ("register:" + ip) if registering else f"login:{name}:{ip}"   # người khác nhập sai không khóa được bạn
        namekey = "name:" + name
        ipkey = "ip:" + ip
        if locked(key) or locked(ipkey, MAX_IP_FAILS) or (not registering and locked(namekey, MAX_NAME_FAILS)):
            return 429, {"error": "Sai quá nhiều lần, hãy thử lại sau 5 phút"}
        if registering:
            if not hmac.compare_digest(field("invite").encode(), INVITE_CODE.encode()):
                return fail("Sai mã mời", key, ipkey)
            if not NAME_OK.fullmatch(name):
                return 400, {"error": "Tên đăng nhập 2-20 ký tự, chỉ gồm chữ, số, dấu chấm, gạch ngang hoặc gạch dưới"}
            problem = strong_pw(pw, name)
            if problem:
                return 400, {"error": problem}
            prof, problem = read_profile(data)
            if problem:
                return 400, {"error": problem}
            if any(n.casefold() == name.casefold() for (n,) in query("SELECT name FROM users")):
                return 400, {"error": "Tên hoặc số điện thoại đã có người dùng"}
            salt = secrets.token_bytes(16)
            try:
                query("INSERT INTO users(name,salt,hash,fullname,phone,hometown,unit,iters) VALUES(?,?,?,?,?,?,?,?)",
                      (name, salt, hash_pw(pw, salt), *prof, PW_ITERS))
            except sqlite3.IntegrityError:
                return 400, {"error": "Tên hoặc số điện thoại đã có người dùng"}
            # người mới không bị báo "chưa đọc" cho các tin cũ trong phòng chung
            query("INSERT OR IGNORE INTO reads SELECT ?,'',COALESCE(MAX(id),0) FROM messages", (name,))
        user = query("SELECT salt,hash,iters FROM users WHERE name=?", (name,))
        salt, good, iters = user[0] if user else (*DUMMY, PW_ITERS)   # tên không tồn tại vẫn băm thử để không lộ qua thời gian phản hồi
        if not hmac.compare_digest(hash_pw(pw, salt, iters), good) or not user:
            return fail("Sai tên hoặc mật khẩu", key, ipkey, namekey)
        if query("SELECT 1 FROM users WHERE name=? AND blocked=1", (name,)):
            return 403, {"error": "Tài khoản này đã bị chủ web chặn"}
        if iters < PW_ITERS:        # tự nâng cấp mật khẩu cũ lên số vòng băm mới
            salt = secrets.token_bytes(16)
            query("UPDATE users SET salt=?,hash=?,iters=? WHERE name=?", (salt, hash_pw(pw, salt), PW_ITERS, name))
        token = secrets.token_hex(32)
        query("DELETE FROM sessions WHERE expires<?", (time.time(),))
        query("INSERT INTO sessions VALUES(?,?,?)", (tok_hash(token), name, time.time() + SESSION_SECONDS))
        query("DELETE FROM sessions WHERE name=? AND token NOT IN "
              "(SELECT token FROM sessions WHERE name=? ORDER BY expires DESC LIMIT ?)", (name, name, MAX_SESSIONS))
        return 200, {"token": token, "name": name, "complete": profile_of(name, name)["complete"]}

    if path == "/api/forgot":      # quên mật khẩu: gửi yêu cầu tới chủ web (luôn trả cùng một câu để không lộ tên nào tồn tại)
        name, ip = field("name"), client_ip(env)
        key = "forgot:" + ip
        if locked(key):
            return 429, {"error": "Bạn gửi yêu cầu quá nhiều lần, hãy thử lại sau 5 phút"}
        query("INSERT INTO fails VALUES(?,?)", (key, time.time()))
        if 2 <= len(name) <= 20 and query("SELECT 1 FROM users WHERE name=? AND blocked=0", (name,)):
            query("INSERT OR REPLACE INTO reset_requests VALUES(?,?)", (name, time.time()))
        return 200, {"message": "Đã ghi nhận yêu cầu. Hãy liên hệ quản trị viên để nhận mã cấp lại (hiệu lực 30 phút)."}

    if path == "/api/reset":       # đặt mật khẩu mới bằng mã do chủ web cấp
        name, pw = field("name"), field("password")
        code = re.sub(r"[\s\-]", "", field("code")).upper()
        ip = client_ip(env)
        key, ipkey = "reset:" + ip, "ip:" + ip
        if locked(key) or locked(ipkey, MAX_IP_FAILS):
            return 429, {"error": "Sai quá nhiều lần, hãy thử lại sau 5 phút"}
        problem = strong_pw(pw, name)
        if problem:
            return 400, {"error": problem}
        row = query("SELECT hash,expires,tries FROM resets WHERE name=?", (name,))
        if (not row or row[0][1] < time.time() or row[0][2] >= RESET_TRIES
                or not hmac.compare_digest(tok_hash(code), row[0][0])):
            if row:
                query("UPDATE resets SET tries=tries+1 WHERE name=?", (name,))   # sai quá RESET_TRIES lần thì mã vô hiệu
            query("INSERT INTO fails VALUES(?,?)", (key, time.time()))
            query("INSERT INTO fails VALUES(?,?)", (ipkey, time.time()))
            return 400, {"error": "Mã cấp lại không đúng hoặc đã hết hạn"}
        if query("SELECT 1 FROM users WHERE name=? AND blocked=1", (name,)):
            return 403, {"error": "Tài khoản này đã bị chủ web chặn"}
        salt = secrets.token_bytes(16)
        query("UPDATE users SET salt=?,hash=?,iters=? WHERE name=?", (salt, hash_pw(pw, salt), PW_ITERS, name))
        query("DELETE FROM resets WHERE name=?", (name,))
        query("DELETE FROM reset_requests WHERE name=?", (name,))
        query("DELETE FROM sessions WHERE name=?", (name,))          # đăng xuất mọi thiết bị đang dùng mật khẩu cũ
        query("DELETE FROM fails WHERE key=? OR key=? OR substr(key,1,?)=?",
              ("name:" + name, "pw:" + name, len("login:" + name + ":"), "login:" + name + ":"))
        return 200, {"ok": True}

    if not me:
        return expired
    if path == "/api/admin/reset":   # chủ web cấp mã đặt lại mật khẩu cho một người dùng
        if me != owner_name():
            return 403, {"error": "Chỉ chủ web mới có quyền này"}
        name = field("name")
        if name == me or not query("SELECT 1 FROM users WHERE name=?", (name,)):
            return 400, {"error": "Không tìm thấy người dùng này"}
        return 200, {"code": issue_reset(name), "minutes": RESET_SECONDS // 60}
    if path in ("/api/admin/block", "/api/admin/delete"):   # chỉ chủ web
        if me != owner_name():
            return 403, {"error": "Chỉ chủ web mới có quyền này"}
        name = field("name")
        if name == me or not query("SELECT 1 FROM users WHERE name=?", (name,)):
            return 400, {"error": "Không tìm thấy người dùng này"}
        if path == "/api/admin/delete":
            delete_user(name)
        else:
            blocked = 1 if data.get("blocked") is True else 0
            query("UPDATE users SET blocked=? WHERE name=?", (blocked, name))
            if blocked:     # đăng xuất ngay mọi thiết bị và đưa ra khỏi phòng họp
                query("DELETE FROM sessions WHERE name=?", (name,))
                query("DELETE FROM peers WHERE name=?", (name,))
        return 200, {"ok": True}
    if path.startswith("/api/post/"):   # like | comment | delete | uncomment
        try:
            pid = int(field("id"))
        except ValueError:
            return 400, {"error": "Dữ liệu không hợp lệ"}
        act = path[len("/api/post/"):]
        boss = me == owner_name()
        if act == "uncomment":
            row = query("SELECT c.author,p.author FROM comments c JOIN posts p ON p.id=c.post WHERE c.id=?", (pid,))
            if not row or not (boss or me in row[0]):
                return 403, {"error": "Bạn không xóa được bình luận này"}
            query("DELETE FROM comments WHERE id=?", (pid,))
            return 200, {"ok": True}
        row = query("SELECT author FROM posts WHERE id=?", (pid,))
        if not row:
            return 404, {"error": "Bài viết không còn tồn tại"}
        if act == "like":      # bấm lần nữa để bỏ thích
            if query("SELECT 1 FROM likes WHERE post=? AND name=?", (pid, me)):
                query("DELETE FROM likes WHERE post=? AND name=?", (pid, me))
            else:
                query("INSERT OR IGNORE INTO likes VALUES(?,?)", (pid, me))
        elif act == "comment":
            text = post_text(field("text"))
            if not 1 <= len(text) <= 500:
                return 400, {"error": "Bình luận từ 1-500 ký tự"}
            if posting_too_fast("comments", me, 10):
                return 429, {"error": "Bạn bình luận quá nhanh, hãy chờ một chút"}
            query("INSERT INTO comments(post,author,text) VALUES(?,?,?)", (pid, me, text))
        elif act == "delete":
            if not (boss or row[0][0] == me):
                return 403, {"error": "Bạn không xóa được bài viết này"}
            delete_post(pid)
        else:
            return 404, {"error": "Không tìm thấy"}
        return 200, {"ok": True}
    if path == "/api/profile":      # cập nhật hồ sơ của chính mình
        prof, problem = read_profile(data, me)
        if problem:
            return 400, {"error": problem}
        query("UPDATE users SET fullname=?,phone=?,hometown=?,unit=? WHERE name=?", (*prof, me))
        return 200, {"ok": True}
    if path == "/api/password":     # đổi mật khẩu: cần mật khẩu cũ; mọi thiết bị khác bị đăng xuất
        old, new = field("old"), field("new")
        key = "pw:" + me
        if locked(key):
            return 429, {"error": "Sai quá nhiều lần, hãy thử lại sau 5 phút"}
        salt, good, iters = query("SELECT salt,hash,iters FROM users WHERE name=?", (me,))[0]
        if not hmac.compare_digest(hash_pw(old, salt, iters), good):
            query("INSERT INTO fails VALUES(?,?)", (key, time.time()))
            return 400, {"error": "Mật khẩu hiện tại không đúng"}     # không dùng mã 401 để giao diện không tự đăng xuất
        problem = strong_pw(new, me)
        if problem:
            return 400, {"error": problem}
        salt = secrets.token_bytes(16)
        query("UPDATE users SET salt=?,hash=?,iters=? WHERE name=?", (salt, hash_pw(new, salt), PW_ITERS, me))
        query("DELETE FROM sessions WHERE name=? AND token<>?", (me, tok_hash(token)))
        return 200, {"ok": True}
    if path == "/api/messages":
        to, text = field("to"), field("text")
        if not text or len(text) > 1000:
            return 400, {"error": "Tin nhắn từ 1-1000 ký tự"}
        if to and not are_friends(me, to):
            return 403, {"error": "Chỉ nhắn tin riêng được với bạn bè"}
        if flooding(me):
            return 429, {"error": "Bạn gửi quá nhanh, hãy chờ vài giây"}
        query("INSERT INTO messages(sender,receiver,text) VALUES(?,?,?)", (me, to, text))
        return 200, {"ok": True}
    if path == "/api/meeting":     # tạo thẻ cuộc họp Zoom trong phòng chung hoặc cuộc trò chuyện riêng
        to, title, when, passcode = field("to"), clean_text(field("title")), field("when"), field("passcode")
        link = zoom_link(field("link"))
        if not 2 <= len(title) <= 80:
            return 400, {"error": "Tên cuộc họp từ 2-80 ký tự"}
        if not link:
            return 400, {"error": "Link phải là link mời Zoom (https://...zoom.us/j/...)"}
        if when:
            try:
                datetime.strptime(when, "%Y-%m-%dT%H:%M")
            except ValueError:
                return 400, {"error": "Thời gian họp không hợp lệ"}
        if len(passcode) > 30 or re.search(r"[^\w@#!.\-]", passcode):
            return 400, {"error": "Mật khẩu cuộc họp tối đa 30 ký tự (chữ, số hoặc @ # ! . - _)"}
        if to and not are_friends(me, to):
            return 403, {"error": "Chỉ nhắn tin riêng được với bạn bè"}
        if flooding(me):
            return 429, {"error": "Bạn gửi quá nhanh, hãy chờ vài giây"}
        query("INSERT INTO messages(sender,receiver,text,mtitle,mtime,mlink,mpass) VALUES(?,?,?,?,?,?,?)",
              (me, to, "", title, when.replace("T", " "), link, passcode))
        return 200, {"ok": True}
    if path == "/api/location":    # chia sẻ vị trí hiện tại (một lần, dạng ghim trên bản đồ) vào cuộc trò chuyện
        try:
            lat, lng = float(data.get("lat")), float(data.get("lng"))
            acc = int(float(data.get("acc") or 0))
        except (TypeError, ValueError, OverflowError):
            return 400, {"error": "Tọa độ không hợp lệ"}
        if not (math.isfinite(lat) and math.isfinite(lng) and -90 <= lat <= 90 and -180 <= lng <= 180):
            return 400, {"error": "Tọa độ không hợp lệ"}
        to, note = field("to"), clean_text(field("text"))[:500]
        if to and not are_friends(me, to):
            return 403, {"error": "Chỉ nhắn tin riêng được với bạn bè"}
        if flooding(me):
            return 429, {"error": "Bạn gửi quá nhanh, hãy chờ vài giây"}
        query("INSERT INTO messages(sender,receiver,text,glat,glng,gacc) VALUES(?,?,?,?,?,?)",
              (me, to, note, round(lat, 5), round(lng, 5), max(0, min(acc, 100000))))
        return 200, {"ok": True}
    if path == "/api/room/create":   # tạo phòng họp nội bộ + đăng thẻ phòng vào cuộc trò chuyện
        to, title = field("to"), clean_text(field("title"))
        if not 2 <= len(title) <= 80:
            return 400, {"error": "Tên phòng họp từ 2-80 ký tự"}
        if to and not are_friends(me, to):
            return 403, {"error": "Chỉ nhắn tin riêng được với bạn bè"}
        if flooding(me):
            return 429, {"error": "Bạn gửi quá nhanh, hãy chờ vài giây"}
        rid = secrets.token_hex(8)
        query("DELETE FROM peers WHERE last<?", (time.time() - 3600,))
        query("INSERT INTO rooms(id,creator,receiver,title,created) VALUES(?,?,?,?,?)", (rid, me, to, title, time.time()))
        query("INSERT INTO messages(sender,receiver,text,mtitle,mroom) VALUES(?,?,?,?,?)", (me, to, "", title, rid))
        return 200, {"room": rid}
    if path.startswith("/api/room/"):
        rid = field("room")
        r = room_for(me, rid)
        if not r:
            return 404, {"error": "Không tìm thấy phòng họp"}
        act = path[len("/api/room/"):]
        if act == "join":
            if not room_open(r):
                return 400, {"error": "Phòng họp đã kết thúc hoặc hết hạn"}
            others = room_members(rid, me)
            if len(others) >= MAX_ROOM and not query("SELECT 1 FROM peers WHERE room=? AND name=?", (rid, me)):
                return 403, {"error": f"Phòng đã đủ {MAX_ROOM} người"}
            query("INSERT OR REPLACE INTO peers VALUES(?,?,?)", (rid, me, time.time()))
            query("DELETE FROM signals WHERE room=? AND (receiver=? OR sender=?)", (rid, me, me))   # bỏ gói cũ của lần vào trước
            top = query("SELECT COALESCE(MAX(id),0) FROM signals")[0][0]
            return 200, {"title": r[3], "members": others, "since": top}
        if act == "leave":
            query("DELETE FROM peers WHERE room=? AND name=?", (rid, me))
            query("DELETE FROM signals WHERE room=? AND (receiver=? OR sender=?)", (rid, me, me))
            return 200, {"ok": True}
        if act == "signal":      # chuyển gói bắt tay (offer/answer/ice) từ mình tới một người đang trong phòng
            to, kind, sig = field("to"), field("kind"), data.get("data")
            if kind not in ("offer", "answer", "ice") or not isinstance(sig, dict) or not room_open(r):
                return 400, {"error": "Dữ liệu không hợp lệ"}
            payload = json.dumps(sig)
            if len(payload) > 30_000:
                return 400, {"error": "Dữ liệu quá lớn"}
            if not query("SELECT 1 FROM peers WHERE room=? AND name=? AND last>?", (rid, me, time.time() - PRESENT)) \
                    or not query("SELECT 1 FROM peers WHERE room=? AND name=?", (rid, to)):
                return 403, {"error": "Người nhận không còn trong phòng"}
            if query("SELECT COUNT(*) FROM signals WHERE sender=? AND time>?", (me, time.time() - 10))[0][0] >= MAX_SIGNALS:
                return 429, {"error": "Gửi quá nhanh"}
            query("INSERT INTO signals(room,sender,receiver,kind,data,time) VALUES(?,?,?,?,?,?)", (rid, me, to, kind, payload, time.time()))
            return 200, {"ok": True}
        return 404, {"error": "Không tìm thấy"}
    if path.startswith("/api/friend/"):   # request | accept | decline (từ chối / hủy lời mời) | remove (xóa bạn)
        act, name = path[len("/api/friend/"):], field("name")
        if act not in ("request", "accept", "decline", "remove"):
            return 404, {"error": "Không tìm thấy"}
        if not name or name == me or not query("SELECT 1 FROM users WHERE name=?", (name,)):
            return 400, {"error": "Không tìm thấy người dùng này"}
        rel = query("SELECT requester,status FROM friendships WHERE (requester=?1 AND addressee=?2) OR (requester=?2 AND addressee=?1)", (me, name))
        requester, status = rel[0] if rel else (None, None)
        if act == "request":
            if status == "accepted":
                return 400, {"error": "Hai bạn đã là bạn bè"}
            if status == "pending" and requester == me:
                return 400, {"error": "Bạn đã gửi lời mời rồi"}
            if status == "pending":      # đối phương đã mời mình trước → kết bạn luôn
                query("UPDATE friendships SET status='accepted' WHERE requester=? AND addressee=?", (name, me))
            else:
                query("INSERT INTO friendships VALUES(?,?,'pending')", (me, name))
        elif act == "accept":
            if status != "pending" or requester != name:
                return 400, {"error": "Không có lời mời từ người này"}
            query("UPDATE friendships SET status='accepted' WHERE requester=? AND addressee=?", (name, me))
        elif act == "decline":
            query("DELETE FROM friendships WHERE status='pending' AND ((requester=?1 AND addressee=?2) OR (requester=?2 AND addressee=?1))", (me, name))
        else:
            query("DELETE FROM friendships WHERE status='accepted' AND ((requester=?1 AND addressee=?2) OR (requester=?2 AND addressee=?1))", (me, name))
        return 200, {"ok": True}
    if path == "/api/recall":      # thu hồi tin của chính mình: xóa nội dung + xóa ảnh/tệp trên đĩa
        try:
            mid = int(field("id"))
        except ValueError:
            return 400, {"error": "Dữ liệu không hợp lệ"}
        row = query("SELECT sender,image,file,recalled,mroom,video FROM messages WHERE id=?", (mid,))
        if not row:
            return 404, {"error": "Không tìm thấy tin nhắn"}
        sender, image, file, recalled, mroom, video = row[0]
        if sender != me:
            return 403, {"error": "Chỉ thu hồi được tin nhắn của chính bạn"}
        if not recalled:
            query("UPDATE messages SET text='',video='',image='',file='',fname='',fsize=0,mtitle='',mtime='',mlink='',mpass='',mroom='',glat=NULL,glng=NULL,gacc=NULL,recalled=1 WHERE id=?", (mid,))
            if mroom:     # thu hồi thẻ phòng = kết thúc phòng họp
                query("UPDATE rooms SET ended=1 WHERE id=?", (mroom,))
            remove_upload(image)
            remove_upload(file)
            remove_upload(video)
        return 200, {"ok": True}
    if path == "/api/read":        # đánh dấu đã đọc tới tin số `id` trong cuộc trò chuyện với `peer`
        try:
            mid = int(field("id"))
        except ValueError:
            return 400, {"error": "Dữ liệu không hợp lệ"}
        peer = field("peer")
        if len(peer) > 20:
            return 400, {"error": "Dữ liệu không hợp lệ"}
        query("INSERT OR IGNORE INTO reads VALUES(?,?,0)", (me, peer))
        query("UPDATE reads SET last_id=MAX(last_id,?) WHERE name=? AND peer=?", (mid, me, peer))
        return 200, {"ok": True}
    return 404, {"error": "Không tìm thấy"}

SCRIPT_HASH = "'sha256-" + base64.b64encode(hashlib.sha256(
    PAGE.split("<script>", 1)[1].split("</script>", 1)[0].replace("\r\n", "\n").encode()).digest()).decode() + "'"

def application(env, start_response):
    code, data = handle(env)
    extra = []
    stream = None
    if isinstance(data, Stream):
        total = data.path.stat().st_size
        first, last = 0, total - 1
        ctype = data.ctype
        if data.download:
            extra.append(("Content-Disposition", "attachment; filename=\"tep\"; filename*=UTF-8''" + quote(data.download)))
        else:
            extra.append(("Accept-Ranges", "bytes"))
            m = re.fullmatch(r"bytes=(\d{0,12})-(\d{0,12})", env.get("HTTP_RANGE", ""))
            if m and (m[1] or m[2]):
                if m[1]:
                    first, last = int(m[1]), min(int(m[2]) if m[2] else last, last)
                else:
                    first = max(total - int(m[2]), 0)
                if first > last:
                    code, first, last = 416, 0, -1
                    extra.append(("Content-Range", f"bytes */{total}"))
                else:
                    code = 206
                    extra.append(("Content-Range", f"bytes {first}-{last}/{total}"))
        length = last - first + 1
        stream = read_chunks(data.path, first, length)
    elif isinstance(data, tuple):                      # ảnh: (bytes, mime) | tệp: (bytes, mime, tên tệp)
        body, ctype = data[0], data[1]
        if len(data) == 3:
            extra.append(("Content-Disposition", "attachment; filename=\"tep\"; filename*=UTF-8''" + quote(data[2])))
    elif isinstance(data, str):                      # trang web
        body, ctype = data.encode("utf-8"), "text/html; charset=utf-8"
    else:
        body, ctype = json.dumps(data).encode("utf-8"), "application/json; charset=utf-8"
    if stream is None:
        length = len(body)
    names = {200: "OK", 206: "Partial Content", 416: "Range Not Satisfiable", 400: "Bad Request", 401: "Unauthorized", 403: "Forbidden", 404: "Not Found",
             413: "Payload Too Large", 429: "Too Many Requests"}
    start_response(f"{code} {names[code]}", [
        ("Content-Type", ctype),
        ("Content-Length", str(length)),
        ("Cache-Control", "no-store"),
        ("X-Content-Type-Options", "nosniff"),
        *extra,
        ("X-Frame-Options", "DENY"),
        ("Content-Security-Policy", "default-src 'self'; img-src 'self' blob: data: https://tile.openstreetmap.org; style-src 'unsafe-inline'; script-src " + SCRIPT_HASH + "; "
                                    "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"),
        ("Strict-Transport-Security", "max-age=31536000; includeSubDomains"),
        ("Referrer-Policy", "strict-origin-when-cross-origin"),   # chỉ gửi tên miền (không gửi đường dẫn) — OpenStreetMap yêu cầu có Referer
        ("Permissions-Policy", "camera=(self), microphone=(self), display-capture=(self), geolocation=(self), payment=(), usb=()"),
        ("Cross-Origin-Opener-Policy", "same-origin"),
        ("Cross-Origin-Resource-Policy", "same-origin"),
    ])
    return stream if stream is not None else [body]

init_db()
INVITE_CODE = load_invite()
private_files()

class Server(ThreadingMixIn, WSGIServer):
    daemon_threads = True

if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--cap-ma":   # chủ web quên mật khẩu: python app1.py --cap-ma TEN
        if not query("SELECT 1 FROM users WHERE name=?", (sys.argv[2],)):
            sys.exit("Không có tài khoản " + sys.argv[2])
        print(f"Mã cấp lại cho {sys.argv[2]}: {issue_reset(sys.argv[2])} (hết hạn sau {RESET_SECONDS // 60} phút)")
        sys.exit(0)
    print("Mở trình duyệt: http://localhost:8000/nhantin  (Ctrl+C để dừng)")
    make_server("127.0.0.1", 8000, application, server_class=Server).serve_forever()
