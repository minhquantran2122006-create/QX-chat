const $ = id => document.getElementById(id);
const pref = {
  get(k){ try { return localStorage.getItem(k); } catch(e) { return null; } },
  set(k, v){ try { localStorage.setItem(k, v); } catch(e) {} },
  del(k){ try { localStorage.removeItem(k); } catch(e) {} }
};
// Phiên của tab này (sessionStorage) được ưu tiên, nên mỗi tab vẫn đăng nhập được một tài khoản riêng;
// không có thì dùng phiên đã chọn "Giữ đăng nhập" (localStorage)
let token = sessionStorage.getItem("token"), me = sessionStorage.getItem("name");
if(!token && pref.get("token")){ token = pref.get("token"); me = pref.get("name"); }
const PAGE_SIZE = 50;
let other = "", sig = "", limit = PAGE_SIZE, more = false, timer, pinned = true, sending = false, firstPoll = true, unreadMap = {};
let avatars = {}, pins = [], listFilter = "all";
let msgs = [], seen = {}, chatList = [], replyTo = null, jumpTo = 0;
let tab = "chat", friendsData = {friends: [], incoming: [], outgoing: []}, allUsers = [];
let knownIn = new Set(), knownOut = new Set(), firstFriends = true;
const notified = {}, pending = [], blobs = new Map();
const MAX_PENDING = 5, MAX_SIDE = 1600;
let MAX_FILE_MB = 50, MAX_VIDEO_MB = 100;
const VIDEO_MIME = ["video/mp4", "video/webm", "video/quicktime"];
let soundOn = pref.get("sound") !== "off";
// Nhớ mã mời: lưu trên thiết bị (localStorage) nếu người dùng tick; tự điền lại ở lần sau
const savedInvite = pref.get("invite");
if(savedInvite){ $("invite").value = savedInvite; $("remInvite").checked = true; }

async function api(path, body){
  const res = await fetch(path, {method: body ? "POST" : "GET", headers: {"X-Token": token || ""}, body: body && JSON.stringify(body)});
  const data = await res.json().catch(() => ({}));
  if(!res.ok){
    if(res.status === 401 && token) logout();
    if(data.mustChange) $("must").hidden = false;
    const err = new Error(data.error || "Máy chủ không phản hồi (mã " + res.status + ")"); err.status = res.status; throw err;
  }
  return data;
}
function el(tag, text, cls){ const e = document.createElement(tag); e.textContent = text; if(cls) e.className = cls; return e; }
async function logout(){
  const t = token; token = null; sessionStorage.clear();
  if(pref.get("token") === t){ pref.del("token"); pref.del("name"); }
  if(t) await fetch("/api/logout", {method:"POST", headers:{"X-Token":t}}).catch(() => {});
  location.reload();
}
const visible = () => document.visibilityState === "visible" && document.hasFocus();
const scrollDown = () => { $("box").scrollTop = $("box").scrollHeight; };
$("box").onscroll = () => { const b = $("box"); pinned = b.scrollHeight - b.scrollTop - b.clientHeight < 150; $("toBottom").hidden = pinned; };
$("toBottom").onclick = () => { pinned = true; scrollDown(); };
const narrow = matchMedia("(max-width:700px)");
const paneOpen = () => !narrow.matches || $("app").classList.contains("open");   // điện thoại: danh sách và khung chat là hai màn hình
function showPane(){
  if(narrow.matches && !$("app").classList.contains("open")) history.pushState({pane: 1}, "");   // để nút Quay lại của điện thoại về danh sách
  $("app").classList.add("open");
}
window.addEventListener("popstate", () => { $("app").classList.remove("open"); pauseVideos(); if(feedOpen) showFeed(false); });
document.querySelectorAll(".back").forEach(b => { b.onclick = () => { if(history.state && history.state.pane) history.back(); else $("app").classList.remove("open"); }; });
const HUES = [168, 205, 240, 262, 300, 330, 352, 16];
const FIXED = {"Cloud của tôi": 205, "Phòng chung": 215, "Hỏi AI": 272, "Tâm sự": 160};
function hueOf(name){
  name = name.split(/ [(·]/)[0];      // "lan (Nguyễn Lan)" vẫn cùng màu với "lan"
  if(name in FIXED) return FIXED[name];
  let h = 0; for(const c of name) h = (h * 31 + c.codePointAt(0)) % 9973;
  return HUES[h % HUES.length];
}
const KIND_ICON = {room: "🌐", group: "👥", ai: "🤖", care: "💚", cloud: "☁️"};
const chatAv = c => { const a = avatar(c.name, KIND_ICON[c.kind], c.avatar); if(c.online) a.classList.add("on"); return a; };
// So khớp khi tìm kiếm: bỏ dấu và chữ hoa
const plain = s => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/đ/gi, "d").toLowerCase();
const found = name => plain(name).includes(plain($("sideFind").value.trim()));
function avatar(name, icon, file){
  const a = el("span", icon || name.slice(0, 1).toUpperCase(), "av"); a.setAttribute("aria-hidden", "true");
  const h = hueOf(name);
  a.style.background = "linear-gradient(135deg,hsl(" + h + " 68% 42%),hsl(" + (h + 40) + " 65% 24%))";
  if(icon) a.classList.add("sq");
  const photo = file || (!icon && avatars[name.split(/ [(·]/)[0]]);
  if(photo) imageUrl(photo).then(u => { a.style.background = 'center/cover url("' + u + '")'; a.textContent = ""; }).catch(() => {});
  return a;
}
// Biến link trong tin nhắn thành link bấm được (tạo bằng DOM, không chèn HTML)
function linkify(text, cls){
  const d = el("div", "", cls);
  text.split(/(https?:\/\/[^\s<>"]+)/).forEach((part, i) => {
    if(i % 2 === 0){ d.append(part); return; }
    const tail = part.match(/[.,;:!?)\]]*$/)[0], url = part.slice(0, part.length - tail.length);
    const a = el("a", url, "lnk"); a.href = url; a.target = "_blank"; a.rel = "noopener noreferrer";
    d.append(a, tail);
  });
  return d;
}

// ---------- Ảnh ----------
// Ảnh cần đăng nhập mới xem được, nên tải bằng fetch kèm token rồi tạo blob URL
function imageUrl(name, base = "/img/"){
  if(!blobs.has(name)){
    blobs.set(name, fetch(base + name, {headers: {"X-Token": token || ""}})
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
        const p = {kind: "file", blob: f, name: f.name || "tep", size: f.size};
        pending.push(p); vbWatch(p);
      }
      renderPending();
    } catch(err) { alert(err.message); }
  }
}
function dropPending(p){ if(p.url) URL.revokeObjectURL(p.url); pending.splice(pending.indexOf(p), 1); }
function renderPending(){
  syncSend();
  $("preview").hidden = !pending.length;
  $("preview").replaceChildren(...pending.map(p => {
    const w = document.createElement("div"); w.className = "pv";
    let thumb;
    if(p.kind === "image"){ thumb = document.createElement("img"); thumb.src = p.url; }
    else { thumb = document.createElement("div"); thumb.className = "chip"; thumb.append(el("i", p.kind === "video" ? "🎬" : "📎"), el("span", p.name + " (" + fmtSize(p.size) + ")")); if(p.vb){ thumb.classList.add("vbc"); thumb.append(vbBadge(p)); } }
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
let actx, swReg = null;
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
  if(swReg){ swReg.showNotification(title, {body, tag: "chat-" + peer, icon: "/web/icon-192.png", data: {peer}}).catch(() => {}); return; }
  try {
    const n = new Notification(title, {body, tag: "chat-" + peer});
    n.onclick = () => { window.focus(); openChat(peer); n.close(); };
  } catch(e) {}   // một số trình duyệt di động không cho tạo thông báo trực tiếp
}
function syncButtons(){
  $("bell").hidden = !("Notification" in window) || Notification.permission !== "default";
  $("snd").textContent = "Âm thanh: " + (soundOn ? "bật" : "tắt");
}
$("bell").onclick = async () => { try { await Notification.requestPermission(); } catch(e) {} syncButtons(); };
$("snd").onclick = () => { soundOn = !soundOn; pref.set("sound", soundOn ? "on" : "off"); syncButtons(); beep(); };
function markRead(peer, id){ api("/api/read", {peer, id}).catch(() => {}); }

function handleUnread(list){
  const here = visible() && !feedOpen && paneOpen();
  const counts = {};
  let total = 0, fresh = false;
  for(const u of list){
    const viewing = u.peer === other && here;
    if(viewing) markRead(u.peer, u.id);
    else {
      const muted = (chatOf(u.peer) || {}).muted;
      counts[u.peer] = u.count; if(!muted) total += u.count;
      if(!muted && !firstPoll && u.id > (notified[u.peer] || 0)){
        const title = u.peer === u.sender ? u.sender : chatName(u.peer) + " · " + u.sender;
        if(visible()) toast(title, u.preview, u.peer); else systemNotify(title, u.preview, u.peer);
        fresh = true;
      }
    }
    notified[u.peer] = Math.max(notified[u.peer] || 0, u.id);
  }
  if(firstPoll && total) toast("Tin nhắn chưa đọc", "Bạn có " + total + " tin nhắn mới", other);
  if(fresh) beep();
  firstPoll = false;
  unreadMap = counts;
  $("chatBadge").hidden = !total; $("chatBadge").textContent = total > 99 ? "99+" : total;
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
  try { await api("/api/recall", {id}); start(); }
  catch(err) { alert(err.message); }
}
const JUMBO = /^(?:\p{Extended_Pictographic}(?:\uFE0F|\u200D\p{Extended_Pictographic}|[\u{1F3FB}-\u{1F3FF}])*\s*){1,3}$/u;
function bubble(m, first){
  const d = document.createElement("div");
  d.className = "msg" + (m.sender === me ? " me" : "");
  d.dataset.id = m.id;
  if(m.sender !== me){
    d.classList.add("wa");
    if(first){
      const c = chatOf(other), a = avatar(m.sender, isBot(c) ? KIND_ICON[c.kind] : ""); a.classList.add("mav");
      if(!isBot(c)){ a.title = m.sender; a.onclick = () => showProfile(m.sender); }
      d.append(a);
    }
  }
  const named = m.sender !== me && first && (!other || other[0] === "#");      // chỉ ghi tên ở tin đầu của mỗi lượt, như trong nhóm Zalo
  d.append(el("small", (named ? m.sender + " · " : "") + m.time.slice(11, 16)));
  if(m.recalled){
    d.classList.add("gone");
    d.append(el("div", m.sender === me ? "Bạn đã thu hồi một tin nhắn" : "Tin nhắn đã được thu hồi"));
    return d;
  }
  if(m.reply){
    const q = document.createElement("div"); q.className = "quote";
    q.append(el("b", m.reply.sender), el("span", m.reply.text));
    if(m.reply.id) q.onclick = () => jump(m.reply.id);
    d.append(q);
  }
  if(m.video) d.append(videoEl(m.video, "chat:"));
  if(m.file){
    const f = document.createElement("div"); f.className = "fl"; f.title = "Bấm để tải về";
    const info = document.createElement("div"); info.style.minWidth = "0";
    info.append(el("div", m.fname, "fn"), el("small", fmtSize(m.fsize)));
    f.append(el("span", "📄", "ic"), info);
    f.onclick = () => download(m);
    d.append(f);
    if(/\.docx?$/i.test(m.fname || "")) d.append(vbLinks(m));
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
  if(m.room && m.room.game) d.append(gameCard(m.room));
  else if(m.room){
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
  if(m.audio) d.append(voiceEl(m.audio));
  if(m.poll) d.append(pollEl(m.poll));
  if(m.text) d.append(linkify(m.text));
  if(JUMBO.test(m.text) && !m.reply) d.classList.add("jumbo");      // chỉ có 1-3 biểu tượng: hiện to, không khung
  const rs = Object.entries(m.reacts);
  if(rs.length){
    const row = document.createElement("div"); row.className = "reacts";
    for(const [e, names] of rs){
      const b = el("button", e + " " + names.length, names.includes(me) ? "mine" : ""); b.type = "button"; b.title = names.join(", ");
      b.onclick = () => react(m.id, e); row.append(b);
    }
    d.append(row);
  }
  const dots = el("button", "⋯", "dots"); dots.type = "button"; dots.setAttribute("aria-label", "Tùy chọn tin nhắn");
  dots.onclick = () => {
    const open = d.querySelector(".acts");
    document.querySelectorAll(".acts").forEach(x => x.remove());
    if(open) return;
    const bar = document.createElement("div"); bar.className = "acts";
    for(const e of EMOJI){ const b = el("button", e); b.type = "button"; b.onclick = () => { bar.remove(); react(m.id, e); }; bar.append(b); }
    const add = (label, fn) => { const b = el("button", label, "txt"); b.type = "button"; b.onclick = () => { bar.remove(); fn(); }; bar.append(b); };
    add("Trả lời", () => setReply(m));
    if(m.sender === me && m.text && !m.file && !m.image && !m.video && !m.room && !m.poll && !m.meeting && !isBot(chatOf(other))) add("Sửa và gửi lại", () => setReply(m, true));
    if(m.text) add("Sao chép", () => navigator.clipboard && navigator.clipboard.writeText(m.text).catch(() => {}));
    if(!m.room && !m.poll) add("Chuyển tiếp", () => openForward(m));
    if(!isBot(chatOf(other))){ const on = pins.some(p => p.id === m.id); add(on ? "Bỏ ghim" : "Ghim", () => pinMsg(m.id, !on)); }
    add("Xóa ở phía tôi", async () => { if(!confirm("Xóa tin này ở phía bạn? Người khác vẫn thấy.")) return; try { await api("/api/hide", {id: m.id}); start(); } catch(err) { alert(err.message); } });
    if(m.sender === me) add("Thu hồi", () => recall(m.id));
    d.append(bar); bar.scrollIntoView({block: "nearest"});
  };
  d.append(dots);
  return d;
}
const EMOJI = ["👍", "❤️", "😂", "😮", "😢", "🙏"];
async function react(id, emoji){ try { await api("/api/react", {id, emoji}); start(); } catch(err) { alert(err.message); } }
function briefOf(m){ return m.text || (m.audio ? "🎤 Tin nhắn thoại" : m.poll ? "📊 " + m.poll.question : "") || (m.room ? (m.room.game ? "" : "📹 ") + m.room.title : m.meeting ? "🎥 " + m.meeting.title : m.geo ? "📍 Vị trí" : m.image ? "📷 Ảnh" : m.video ? "🎬 Video" : "📎 " + m.fname); }
function setReply(m, edit){      // edit: sửa tin đã gửi, gửi xong thì thu hồi tin cũ
  if(replyTo && replyTo.edit && !m) $("text").value = "";
  replyTo = m ? {id: m.id, sender: m.sender, text: briefOf(m).slice(0, 80), edit: !!edit} : null;
  if(edit) $("text").value = m.text;
  drawReply(); if(replyTo) $("text").focus(); fitText();
}
function drawReply(){
  $("replyBar").hidden = !replyTo;
  if(replyTo){ $("replyWho").textContent = replyTo.edit ? "Đang sửa tin đã gửi" : "Trả lời " + (replyTo.sender === me ? "chính mình" : replyTo.sender); $("replyText").textContent = replyTo.text; }
}
$("replyX").onclick = () => setReply(null);

// Vẽ danh sách tin: chỉ thêm/bớt/thay đúng tin có thay đổi, giữ nguyên vị trí đang đọc và video đang phát
const nodes = new Map();
function node(key, state, make){
  const old = nodes.get(key);
  if(old && old.state === state) return old.el;
  const e = make(); nodes.set(key, {state, el: e}); return e;
}
function dayLabel(day){
  const iso = d => d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
  const now = new Date();
  if(day === iso(now)) return "Hôm nay";
  if(day === iso(new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1))) return "Hôm qua";
  return day.slice(8, 10) + "/" + day.slice(5, 7) + "/" + day.slice(0, 4);
}
function renderMessages(){
  const box = $("box"), want = [], keys = new Set();
  const put = (key, state, make) => { keys.add(key); want.push(node(key, state, make)); };
  if(more) put("more", "1", () => { const b = el("button", "Xem tin cũ hơn", "ghost sm older"); b.type = "button"; b.onclick = () => { limit += PAGE_SIZE; start(); }; return b; });
  if(!msgs.length) { const k = (chatOf(other) || {}).kind; put("empty", other + k, () => el("p", EMPTY[k] || "Chưa có tin nhắn nào. Hãy gửi lời chào đầu tiên!", "hint mid" + (EMPTY[k] ? " intro" : ""))); }
  let day = "", prev = "";
  for(const m of msgs){
    const d = m.time.slice(0, 10);
    if(d !== day){ day = d; prev = ""; put("day:" + d, dayLabel(d), () => el("div", dayLabel(d), "day")); }
    const first = m.sender !== prev; prev = m.sender;
    put("m:" + m.id, JSON.stringify([m, first, avatars[m.sender]]), () => bubble(m, first));
  }
  const lastMsg = msgs[msgs.length - 1];
  if(other && other !== me && !isBot(chatOf(other)) && lastMsg && lastMsg.sender === me && !lastMsg.recalled){
    const readers = Object.keys(seen).filter(n => seen[n] >= lastMsg.id).sort();
    const text = !readers.length ? "✓ Đã gửi" : other[0] !== "#" ? "✓✓ Đã xem" : "✓✓ " + readers.slice(0, 5).join(", ") + (readers.length > 5 ? " và " + (readers.length - 5) + " người khác" : "") + " đã xem";
    put("seen", text, () => el("div", text, "seenBy"));
  }
  if(aiWait[other]) put("wait", "1", () => el("div", other === "Tâm sự" ? "Đang lắng nghe và trả lời..." : "🤖 AI đang trả lời...", "seenBy wait"));
  for(const k of [...nodes.keys()]) if(!keys.has(k)) nodes.delete(k);
  const top = box.getBoundingClientRect().top;   // mốc: tin đầu tiên đang nhìn thấy
  const anchor = pinned ? null : want.find(n => n.isConnected && n.dataset.id && n.getBoundingClientRect().bottom > top);
  const before = anchor && anchor.getBoundingClientRect().top;
  const keep = new Set(want);
  [...box.children].forEach(c => { if(!keep.has(c)) c.remove(); });
  let cur = box.firstChild;
  for(const n of want){ if(n === cur) cur = cur.nextSibling; else box.insertBefore(n, cur); }
  if(jumpTo){ const id = jumpTo; jumpTo = 0; flash(id); }
  else if(pinned) scrollDown();
  else if(anchor) box.scrollTop += anchor.getBoundingClientRect().top - before;
}
function flash(id){
  const n = $("box").querySelector('[data-id="' + id + '"]');
  if(!n) return false;
  pinned = false; n.scrollIntoView({block: "center"});
  n.classList.remove("flash"); void n.offsetWidth; n.classList.add("flash");
  return true;
}
function jump(id, depth){
  if(flash(id)) return;
  if(!depth && more){ depth = limit + 200; }
  if(!depth || depth > 2000){ alert("Tin nhắn này quá cũ, không mở được"); return; }
  limit = Math.max(limit, depth + 10); jumpTo = id; pinned = false; start();
}
const chatOf = peer => chatList.find(c => c.peer === peer);
const chatName = peer => { const c = chatOf(peer); return c ? c.name : peer ? (peer[0] === "#" ? "Nhóm" : peer) : "Phòng chung"; };
// Mỗi cuộc trò chuyện giữ riêng phần đang soạn (chữ, tệp đính kèm, tin đang trả lời) để không gửi nhầm người
const composing = {};
function openChat(peer){
  showFeed(false); showPane();
  if(peer !== other){
    pauseVideos(); hideSug(); closePops(); stopRec(false); if(playing) playing.pause();
    composing[other] = {text: $("text").value, files: pending.splice(0), reply: replyTo};
    other = peer; sig = ""; msgs = []; seen = {}; more = false; limit = PAGE_SIZE; pinned = true; jumpTo = 0;
    const c = composing[peer] || {text: "", files: [], reply: null};
    $("text").value = c.text; pending.push(...c.files); renderPending(); fitText();
    replyTo = c.reply; drawReply();
    pins = []; pinAt = 0; renderPins();
    nodes.clear(); $("box").replaceChildren(); $("find").hidden = true; $("toBottom").hidden = true;
    renderHead({}); if(infoOpen){ if(narrow.matches) showInfo(false); else renderInfo(); }
  }
  start();
}
// ---------- Tìm tin nhắn ----------
$("findBtn").onclick = () => { $("find").hidden = !$("find").hidden; $("findList").replaceChildren(); if(!$("find").hidden){ $("findText").value = ""; $("findText").focus(); } };
$("findForm").onsubmit = async e => {
  e.preventDefault();
  try {
    const rows = await api("/api/search?with=" + encodeURIComponent(other) + "&q=" + encodeURIComponent($("findText").value.trim()));
    $("findList").replaceChildren(...(rows.length ? rows.map(r => {
      const b = document.createElement("button"); b.type = "button"; b.className = "hit";
      b.append(el("small", r.sender + " · " + r.time.slice(8, 10) + "/" + r.time.slice(5, 7) + " " + r.time.slice(11, 16)), el("span", r.text));
      b.onclick = () => { $("find").hidden = true; jump(r.id, r.depth); };
      return b;
    }) : [el("p", "Không tìm thấy tin nào", "hint")]));
  } catch(err) { $("findList").replaceChildren(el("p", err.message, "hint")); }
};
// ---------- Nhóm chat ----------
let groupPeer = "";
function gMsg(t){ $("gMsg").textContent = t; }
function openNewGroup(withName){
  groupPeer = ""; gMsg("");
  $("gAvRow").hidden = true; $("gTitle").textContent = "Tạo nhóm chat"; $("gName").value = ""; $("gName").disabled = false;
  $("gSub").textContent = "Chọn thành viên từ danh sách bạn bè";
  $("gList").replaceChildren(...(friendsData.friends.length ? friendsData.friends.map(n => {
    const l = document.createElement("label"); l.className = "chk pick";
    const c = document.createElement("input"); c.type = "checkbox"; c.value = n; c.checked = n === withName;
    l.append(c, avatar(n), el("span", n)); return l;
  }) : [el("p", "Bạn chưa có bạn bè nào. Hãy kết bạn trước rồi tạo nhóm.", "hint")]));
  $("gSave").textContent = "Tạo nhóm"; $("gSave").hidden = false; $("gLeave").hidden = $("gDelete").hidden = true;
  $("group").hidden = false; $("gName").focus();
}
async function openGroup(peer){
  try {
    const g = await api("/api/group?id=" + peer.slice(1)), boss = g.owner === me;
    groupPeer = peer; gMsg("");
    $("gAvRow").hidden = !boss; $("gAv").replaceChildren(avatar(g.name, "👥", (chatOf(peer) || {}).avatar));
    $("gTitle").textContent = "Quản lý nhóm"; $("gName").value = g.name; $("gName").disabled = !boss;
    $("gSub").textContent = "Thành viên (" + g.members.length + ")";
    const act = (a, member) => groupAct(a, {id: +peer.slice(1), member}).then(ok => { if(ok) openGroup(peer); });
    const rows = g.members.map(n => frRow(n + (n === g.owner ? " · trưởng nhóm" : "") + (n === me ? " (bạn)" : ""),
      ...(boss && n !== me ? [["Mời ra", () => { if(confirm("Mời " + n + " ra khỏi nhóm?")) act("kick", n); }, "sm ghost"]] : [])));
    const free = friendsData.friends.filter(n => !g.members.includes(n));
    if(boss && free.length) rows.push(el("h4", "Thêm bạn bè vào nhóm"), ...free.map(n => frRow(n, ["Thêm", () => act("add", n)])));
    $("gList").replaceChildren(...rows);
    $("gSave").textContent = "Lưu tên nhóm"; $("gSave").hidden = $("gDelete").hidden = !boss; $("gLeave").hidden = false;
    $("group").hidden = false;
  } catch(err) { alert(err.message); }
}
async function groupAct(act, body){
  try { const r = await api("/api/group/" + act, body); start(); return r; }
  catch(err) { gMsg(err.message); return null; }
}
$("newGroup").onclick = () => openNewGroup();
$("gClose").onclick = () => { $("group").hidden = true; };
$("gform").onsubmit = async e => {
  e.preventDefault();
  const name = $("gName").value.trim();
  if(groupPeer){ if(await groupAct("rename", {id: +groupPeer.slice(1), name})) $("group").hidden = true; return; }
  const members = [...$("gList").querySelectorAll("input:checked")].map(c => c.value);
  const r = await groupAct("create", {name, members});
  if(r){ knownGroups.add(r.peer); $("group").hidden = true; openChat(r.peer); }
};
async function quitGroup(act, question){
  if(confirm(question) && await groupAct(act, {id: +groupPeer.slice(1)})) $("group").hidden = true;
}
$("gLeave").onclick = () => quitGroup("leave", "Rời nhóm này? Bạn sẽ không xem được tin nhắn của nhóm nữa.");
$("gDelete").onclick = () => quitGroup("delete", "Giải tán nhóm? Toàn bộ tin nhắn, ảnh, tệp của nhóm sẽ bị xóa, không khôi phục được.");

// ---------- Kết bạn ----------
function showTab(t){
  tab = t;
  $("users").hidden = $("chips").hidden = t !== "chat"; $("friends").hidden = t !== "friends";
  syncTabs();
  if(t === "friends") renderFriends(); else { listSig = ""; renderList(); }
}
function syncTabs(){
  const cloud = !!me && other === me && !narrow.matches;      // điện thoại: thanh này chỉ hiện ở màn hình danh sách
  $("tabChat").classList.toggle("active", tab === "chat" && !feedOpen && !cloud);
  $("cloudBtn").classList.toggle("active", tab === "chat" && !feedOpen && cloud);
  $("tabFr").classList.toggle("active", tab === "friends" && !feedOpen);
  $("feedBtn").classList.toggle("active", feedOpen);
}
function frRow(name, ...btns){
  const r = document.createElement("div"); r.className = "fr";
  r.append(avatar(name), el("span", name, "nm"));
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
  const q = $("sideFind").value.trim(), hit = list => q ? list.filter(found) : list;
  const info = n => ["Hồ sơ", () => showProfile(n), "sm ghost"];
  sec("Lời mời đến (" + f.incoming.length + ")", hit(f.incoming).map(n => frRow(n,
    ["Chấp nhận", () => friendAct("accept", n)], ["Từ chối", () => friendAct("decline", n), "sm ghost"], info(n))));
  sec("Đã gửi lời mời", hit(f.outgoing).map(n => frRow(n, ["Hủy", () => friendAct("decline", n), "sm ghost"], info(n))));
  sec("Bạn bè (" + f.friends.length + ")", hit(f.friends).map(n => frRow(n,
    ["Nhắn tin", () => { showTab("chat"); openChat(n); }, "sm ghost"], info(n))));
  const rel = new Set([...f.friends, ...f.incoming, ...f.outgoing]);
  sec("Gợi ý", hit(allUsers.filter(n => !rel.has(n))).map(n => frRow(n, ["Kết bạn", () => friendAct("request", n)], info(n))));
  if(!rows.length) rows.push(el("p", q ? "Không tìm thấy ai tên như vậy" : "Chưa có ai khác. Hãy mời bạn bè đăng ký!", "hint"));
  $("frList").replaceChildren(...rows);
  $("frBadge").hidden = !f.incoming.length;
  $("frBadge").textContent = f.incoming.length;
}
let friendSig = "";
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
  const now = JSON.stringify([fr, allUsers, avatars]), changed = now !== friendSig;
  friendsData = fr;
  if(changed){ friendSig = now; renderFriends(); }
}

let listSig = "", knownGroups = null;
function ago(s){ return s < 45 ? "đang hoạt động" : s < 3600 ? "hoạt động " + Math.max(1, Math.round(s / 60)) + " phút trước" : s < 86400 ? "hoạt động " + Math.round(s / 3600) + " giờ trước" : s < 86400 * 365 ? "hoạt động " + Math.round(s / 86400) + " ngày trước" : ""; }
function renderHead(r){
  const c = chatOf(other);
  $("title").textContent = chatName(other);
  if(c && $("headAv").dataset.k !== c.peer + (c.avatar || avatars[c.peer] || "") + c.online){ $("headAv").dataset.k = c.peer + (c.avatar || avatars[c.peer] || "") + c.online; $("headAv").replaceChildren(chatAv(c)); }
  $("main").style.setProperty("--h", hueOf(chatName(other)));      // màu đầu khung trùng màu ảnh đại diện
  $("status").textContent = !other ? "Mọi thành viên" : other[0] === "#" ? (c ? c.count + " thành viên" : "") : r.lastSeen == null ? "" : ago(r.lastSeen);
  $("status").className = r.lastSeen != null && r.lastSeen < 45 ? "on" : "";
  const bot = isBot(c);
  if(bot){ $("status").textContent = c.kind === "care" ? "AI lắng nghe, không thay thế chuyên gia" : c.via.map(v => ({gemini: "Google Gemini", zai: "Z.AI", claude: "Claude"})[v]).join(" + ") + (c.via.includes("gemini") ? " · đừng gửi thông tin riêng tư" : " · AI có thể sai"); $("status").className = ""; }
  const cloud = !!c && c.kind === "cloud";
  if(cloud){ $("status").textContent = "Lưu ghi chú, ảnh, tệp cho riêng bạn"; $("status").className = ""; }
  $("playBtn").hidden = cloud;
  $("pollBtn").hidden = !!other && other[0] !== "#";
  $("infoBtn").hidden = bot; $("clearBtn").hidden = !bot; $("care").hidden = !(c && c.kind === "care");
  document.querySelectorAll("#form .icon").forEach(i => { i.hidden = bot; });
  $("sugBtn").hidden = bot || cloud;
  $("roomBtn").hidden = bot || cloud; $("form").classList.toggle("bot", bot); syncSend();
  syncTabs();
  $("text").placeholder = !bot ? "Nhập tin nhắn..." : c.kind === "care" ? "Hôm nay bạn thấy thế nào?" : "Hỏi AI...";
}
function shortTime(t){ const d = dayLabel(t.slice(0, 10)); return d === "Hôm nay" ? t.slice(11, 16) : d === "Hôm qua" ? d : d.slice(0, 5); }
function renderList(){
  const q = $("sideFind").value.trim();
  const state = JSON.stringify([chatList, unreadMap, other, feedOpen, avatars, listFilter, q]);
  if(state === listSig) return;
  listSig = state;
  $("meAv").replaceChildren(avatar(me));
  const rows = chatList.filter(c => q ? found(c.name) : listFilter === "unread" ? unreadMap[c.peer] : listFilter === "group" ? c.kind === "group" || c.kind === "room" : true);
  const list = rows.map(c => {
    const b = document.createElement("button"); b.type = "button";
    const mid = document.createElement("span"); mid.className = "mid";
    mid.append(el("span", c.name, "nm"));
    if(c.last) mid.append(el("small", (c.kind === "cloud" || isBot(c) ? "" : c.last.sender === me ? "Bạn: " : c.kind === "dm" ? "" : c.last.sender + ": ") + c.last.text));
    const end = document.createElement("span"); end.className = "end";
    if(c.last) end.append(el("small", shortTime(c.last.time)));
    const marks = document.createElement("span"); marks.className = "marks";
    if(c.muted) marks.append(icon("mute", "Đã tắt thông báo"));
    if(c.pinned) marks.append(icon("pinned", "Đã ghim"));
    const n = unreadMap[c.peer];
    if(n){ marks.append(el("span", n > 99 ? "99+" : String(n), "badge" + (c.muted ? " off" : ""))); b.classList.add("new"); }
    end.append(marks);
    if(c.peer === other && !feedOpen) b.classList.add("active");
    b.append(chatAv(c), mid, end); b.onclick = () => openChat(c.peer);
    return b;
  });
  if(!list.length) list.push(el("p", q ? "Không tìm thấy ai tên như vậy" : listFilter === "unread" ? "Bạn đã đọc hết tin nhắn" : "Chưa có nhóm nào", "hint"));
  else if(!q && listFilter === "all" && !friendsData.friends.length) list.push(el("p", "Chưa có bạn bè. Mở Danh bạ để kết bạn, nhắn riêng và tạo nhóm.", "hint"));
  $("users").replaceChildren(...list);
}
function icon(name, title){
  const s = document.createElementNS("http://www.w3.org/2000/svg", "svg"), u = document.createElementNS("http://www.w3.org/2000/svg", "use");
  s.setAttribute("viewBox", "0 0 24 24"); s.setAttribute("class", "i"); u.setAttribute("href", "#i-" + name); s.append(u);
  if(title){ s.setAttribute("role", "img"); s.setAttribute("aria-label", title); }
  return s;
}
$("sideFind").addEventListener("input", () => { if(tab === "friends") renderFriends(); else renderList(); });
for(const b of $("chips").children) b.onclick = () => { listFilter = b.dataset.f; [...$("chips").children].forEach(x => x.classList.toggle("active", x === b)); renderList(); };
$("addBtn").onclick = () => { showFeed(false); showTab("friends"); $("addName").focus(); };
$("cloudBtn").onclick = () => { showTab("chat"); openChat(me); };
$("menuProfile").onclick = () => showProfile("");
// ---------- Tin ghim ----------
let pinAt = 0;
function renderPins(){
  $("pinBar").hidden = !pins.length;
  if(!pins.length) return;
  pinAt %= pins.length;
  const p = pins[pinAt];
  $("pinWho").textContent = "Tin ghim · " + p.sender; $("pinText").textContent = p.text;
  $("pinMore").hidden = pins.length < 2; $("pinMore").textContent = (pinAt + 1) + "/" + pins.length;
}
$("pinBar").onclick = e => { if(!e.target.closest("button")) jump(pins[pinAt].id); };
$("pinMore").onclick = () => { pinAt++; renderPins(); };
$("pinX").onclick = () => pinMsg(pins[pinAt].id, false);
async function pinMsg(id, on){ try { await api("/api/pin", {peer: other, id, on}); pinAt = 0; start(); } catch(err) { alert(err.message); } }
// ---------- Chuyển tiếp ----------
let fwId = 0;
function openForward(m){
  fwId = m.id; $("fwMsg").textContent = ""; $("fwWhat").textContent = briefOf(m).slice(0, 120);
  $("fwList").replaceChildren(...chatList.filter(c => !isBot(c)).map(c => {
    const l = document.createElement("label"); l.className = "chk pick";
    const i = document.createElement("input"); i.type = "checkbox"; i.value = c.peer;
    l.append(i, chatAv(c), el("span", c.name)); return l;
  }));
  $("fwd").hidden = false;
}
$("fwX").onclick = () => { $("fwd").hidden = true; };
$("fwForm").onsubmit = async e => {
  e.preventDefault();
  const to = [...$("fwList").querySelectorAll("input:checked")].map(i => i.value);
  if(!to.length){ $("fwMsg").textContent = "Chọn ít nhất một nơi nhận"; return; }
  try { await api("/api/forward", {id: fwId, to}); $("fwd").hidden = true; toast("Chuyển tiếp", "Đã gửi tới " + to.map(chatName).join(", "), to[0]); start(); }
  catch(err) { $("fwMsg").textContent = err.message; }
};
// ---------- Bình chọn ----------
$("pollBtn").onclick = () => { $("pollForm").reset(); $("pollMsg").textContent = ""; $("poll").hidden = false; $("pollQ").focus(); };
$("pollX").onclick = () => { $("poll").hidden = true; };
$("pollForm").onsubmit = async e => {
  e.preventDefault();
  try { await api("/api/poll/create", {to: other, question: $("pollQ").value, options: $("pollO").value.split("\n"), multi: $("pollM").checked}); $("poll").hidden = true; pinned = true; start(); }
  catch(err) { $("pollMsg").textContent = err.message; }
};
async function pollAct(act, body){ try { await api("/api/poll/" + act, body); start(); } catch(err) { alert(err.message); } }
function pollEl(p){
  const d = document.createElement("div"); d.className = "poll";
  const people = new Set(p.options.flatMap(o => o.voters)).size;
  d.append(el("b", p.question), el("small", (p.closed ? "Đã khóa" : p.multi ? "Chọn được nhiều" : "Chọn một") + " · " + people + " người đã chọn"));
  p.options.forEach((o, idx) => {
    const b = document.createElement("button"); b.type = "button"; b.disabled = p.closed;
    const bar = document.createElement("i"); bar.style.width = (people ? o.voters.length / people * 100 : 0) + "%";
    b.append(bar, el("span", (o.voters.includes(me) ? "✓ " : "") + o.text), el("em", String(o.voters.length)));
    if(o.voters.includes(me)) b.className = "mine";
    b.title = o.voters.join(", ") || "Chưa ai chọn"; b.onclick = () => pollAct("vote", {id: p.id, idx});
    d.append(b);
  });
  if(p.creator === me && !p.closed){ const c = el("span", "Khóa bình chọn", "del"); c.onclick = () => { if(confirm("Khóa bình chọn? Mọi người sẽ không chọn thêm được.")) pollAct("close", {id: p.id}); }; d.append(c); }
  return d;
}
// ---------- Tin nhắn thoại ----------
const mmss = s => Math.floor(s / 60) + ":" + String(Math.floor(s % 60)).padStart(2, "0");
let playing = null;
function voiceEl(a){
  const d = document.createElement("div"); d.className = "voice";
  const b = document.createElement("button"); b.type = "button"; b.setAttribute("aria-label", "Nghe tin nhắn thoại"); b.append(icon("play"));
  const track = document.createElement("div"); track.className = "track"; const fill = document.createElement("i"); track.append(fill);
  const time = el("small", mmss(a.dur)); d.append(b, track, time);
  let au = null;
  const show = on => { b.replaceChildren(icon(on ? "pause" : "play")); };
  b.onclick = async () => {
    if(au && !au.paused){ au.pause(); return; }
    try {
      if(!au){
        au = new Audio(await imageUrl(a.name, "/audio/"));
        au.ontimeupdate = () => { fill.style.width = Math.min(100, au.currentTime / a.dur * 100) + "%"; time.textContent = mmss(Math.max(0, a.dur - au.currentTime)); };
        au.onplay = () => show(true); au.onpause = () => show(false);
        au.onended = () => { fill.style.width = "0"; time.textContent = mmss(a.dur); show(false); };
      }
      if(playing && playing !== au) playing.pause();
      playing = au; await au.play();
    } catch(e) { alert("Không phát được tin nhắn thoại trên trình duyệt này"); }
  };
  track.onclick = e => { if(au) au.currentTime = e.offsetX / track.clientWidth * a.dur; };
  return d;
}
let rec = null;
$("micBtn").onclick = async () => {
  if(rec) return;
  if(!navigator.mediaDevices || !window.MediaRecorder){ alert("Trình duyệt này không ghi âm được (cần HTTPS và trình duyệt mới)"); return; }
  const to = other;
  let st;
  try { st = await navigator.mediaDevices.getUserMedia({audio: true}); }
  catch(e) { alert("Bạn chưa cho phép dùng micro. Hãy bật quyền Micro cho trang này."); return; }
  if(other !== to){ st.getTracks().forEach(t => t.stop()); return; }
  const type = ["audio/webm;codecs=opus", "audio/mp4", "audio/ogg;codecs=opus"].find(t => MediaRecorder.isTypeSupported(t));
  const r = new MediaRecorder(st, {...(type ? {mimeType: type} : {}), audioBitsPerSecond: 32000}), parts = [];
  rec = {r, to, reply: null, ms: 0, last: Date.now(), send: false};
  const mine = rec;
  r.ondataavailable = e => { if(e.data.size) parts.push(e.data); };
  r.onstop = async () => {
    clearInterval(mine.timer); st.getTracks().forEach(t => t.stop());
    rec = null; $("recBar").hidden = true; $("form").classList.remove("rec");
    if(!mine.send) return;
    try {
      const res = await fetch("/api/upload-voice?to=" + encodeURIComponent(to) + "&dur=" + Math.max(1, Math.round(mine.ms / 1000)), {method: "POST", headers: {"X-Token": token || ""}, body: new Blob(parts)});
      const data = await res.json().catch(() => ({}));
      if(!res.ok) throw new Error(data.error || "Không gửi được tin nhắn thoại");
      pinned = true; start();
    } catch(err) { alert(err.message); }
  };
  mine.timer = setInterval(() => {
    const now = Date.now(); if(r.state === "recording") mine.ms += now - mine.last; mine.last = now;
    $("recTime").textContent = mmss(mine.ms / 1000);
    if(mine.ms >= 300000 && r.state === "recording"){ r.pause(); $("recText").textContent = "Đã đủ 5 phút"; }
  }, 200);
  $("recTime").textContent = "0:00"; $("recText").textContent = "Đang ghi âm..."; $("recBar").hidden = false; $("form").classList.add("rec");
  r.start(1000);
};
function stopRec(send){ if(!rec || rec.r.state === "inactive") return; rec.send = send && rec.ms >= 500; if(send && !rec.send) toast("Tin nhắn thoại", "Ghi âm quá ngắn", other, () => {}); rec.r.stop(); }
$("recX").onclick = () => stopRec(false);
$("recSend").onclick = () => stopRec(true);
// ---------- Bảng thông tin hội thoại ----------
let infoOpen = false;
function showInfo(on){ infoOpen = on; $("info").hidden = !on; $("app").classList.toggle("wide", on); if(on) renderInfo(); }
$("infoX").onclick = () => showInfo(false);
async function setPref(peer, key, on){ try { await api("/api/pref", {peer, key, on}); await refresh(); if(infoOpen) renderInfo(); } catch(err) { alert(err.message); } }
async function renderInfo(){
  const peer = other, c = chatOf(peer);
  if(!c || isBot(c)){ showInfo(false); return; }
  const top = document.createElement("div"); top.className = "itop";
  top.append(chatAv(c), el("b", c.name));
  const acts = document.createElement("div"); acts.className = "iacts";
  const act = (name, label, fn, on) => { const b = document.createElement("button"); b.type = "button"; if(on) b.className = "on"; b.append(icon(name), el("span", label)); b.onclick = fn; acts.append(b); };
  if(c.kind !== "cloud") act("mute", c.muted ? "Bật thông báo" : "Tắt thông báo", () => setPref(peer, "muted", !c.muted), c.muted);
  act("pinned", c.pinned ? "Bỏ ghim" : "Ghim hội thoại", () => setPref(peer, "pinned", !c.pinned), c.pinned);
  if(c.kind === "group") act("people", "Quản lý nhóm", () => openGroup(peer));
  if(c.kind === "dm"){ act("info", "Xem hồ sơ", () => showProfile(peer)); act("addgroup", "Tạo nhóm", () => openNewGroup(peer)); }
  const body = [top, acts];
  let r; try { r = await api("/api/media?with=" + encodeURIComponent(peer)); } catch(e) { return; }
  if(peer !== other || !infoOpen) return;
  const sec = (title, box, n) => { const s = document.createElement("details"); s.open = true; s.append(el("summary", title + (n ? " (" + n + (n >= 60 ? "+" : "") + ")" : ""))); s.append(n ? box : el("p", "Chưa có", "hint")); body.push(s); };
  const grid = document.createElement("div"); grid.className = "igrid";
  for(const m of r.media){
    const b = document.createElement("button"); b.type = "button"; b.title = "Mở";
    if(m.image) imageUrl(m.image).then(u => { b.style.backgroundImage = 'url("' + u + '")'; b.onclick = () => zoom(u); }).catch(() => {});
    else { b.append(icon("play")); b.onclick = () => jumpFrom(m.id); }
    grid.append(b);
  }
  sec("Ảnh / Video", grid, r.media.length);
  const rows = (list, make) => { const d = document.createElement("div"); d.append(...list.map(make)); return d; };
  sec("Tệp", rows(r.files, f => { const b = document.createElement("button"); b.type = "button"; b.className = "hit"; b.append(el("span", "📄 " + f.fname), el("small", fmtSize(f.fsize) + " · " + f.sender + " · " + shortTime(f.time))); b.onclick = () => download(f); return b; }), r.files.length);
  sec("Link", rows(r.links, l => { const a = document.createElement("a"); a.className = "hit"; a.href = l.url; a.target = "_blank"; a.rel = "noopener noreferrer"; a.append(el("span", l.url, "lnk"), el("small", l.sender + " · " + shortTime(l.time))); return a; }), r.links.length);
  if(c.kind === "dm"){ const b = el("button", "Xóa bạn", "ghost danger"); b.type = "button"; b.onclick = () => { if(confirm("Xóa " + peer + " khỏi danh sách bạn bè?")) friendAct("remove", peer); }; body.push(b); }
  $("infoBody").replaceChildren(...body);
}
function jumpFrom(id){ if(narrow.matches) showInfo(false); jump(id); }
// ---------- Ảnh đại diện ----------
async function squarePhoto(file){
  let bmp; try { bmp = await createImageBitmap(file); } catch(e) { throw new Error("Không đọc được ảnh này"); }
  const s = Math.min(bmp.width, bmp.height), c = document.createElement("canvas"); c.width = c.height = 320;
  const g = c.getContext("2d"); g.fillStyle = "#fff"; g.fillRect(0, 0, 320, 320);
  g.drawImage(bmp, (bmp.width - s) / 2, (bmp.height - s) / 2, s, s, 0, 0, 320, 320);
  return new Promise(r => c.toBlob(r, "image/jpeg", 0.86));
}
async function sendAvatar(input, gid){
  const file = input.files[0]; input.value = "";
  if(!file) return null;
  const res = await fetch("/api/avatar" + (gid ? "?group=" + gid : ""), {method: "POST", headers: {"X-Token": token || ""}, body: await squarePhoto(file)});
  const data = await res.json().catch(() => ({}));
  if(!res.ok) throw new Error(data.error || "Không đổi được ảnh");
  return data.avatar;
}
$("pAvFile").onchange = async e => {
  try { const a = await sendAvatar(e.target); if(a){ avatars[me] = a; $("pAv").replaceChildren(avatar(me)); pMsg("Đã đổi ảnh đại diện", true); start(); } } catch(err) { pMsg(err.message, false); }
};
$("gAvFile").onchange = async e => {
  try { const a = await sendAvatar(e.target, groupPeer.slice(1)); if(a){ $("gAv").replaceChildren(avatar(chatName(groupPeer), "👥", a)); await refresh(); if(infoOpen) renderInfo(); } } catch(err) { gMsg(err.message); }
};
async function refresh(){
  const room = other, want = limit;
  const r = await api("/api/sync?with=" + encodeURIComponent(room) + "&limit=" + want + "&sig=" + sig);
  if(room !== other || want !== limit) return;
  if(r.version !== document.body.dataset.v){      // máy chủ đã lên bản mới: không vướng gì thì tự tải lại, đang dở việc thì chỉ báo
    const busy = call || G || sending || pending.length || $("text").value || $("postText").value || document.querySelector(".modal:not([hidden])") || Object.values(composing).some(c => c.text || c.files.length);
    if(document.hidden && !busy && sessionStorage.getItem("reloaded") !== r.version){ sessionStorage.setItem("reloaded", r.version); location.reload(); return; }
    $("newVer").hidden = false;
  }
  allUsers = r.users; chatList = r.chats; avatars = r.avatars;
  handleFriends(r.friends);
  const groups = chatList.filter(c => c.kind === "group");
  if(knownGroups) groups.filter(g => !knownGroups.has(g.peer)).forEach(g => { toast("Nhóm mới", "Bạn được thêm vào nhóm " + g.name, g.peer); beep(); });
  knownGroups = new Set(groups.map(g => g.peer));
  if(!r.valid){      // không còn là bạn / không còn trong nhóm → về phòng chung
    toast("Cuộc trò chuyện đã đóng", "Bạn không còn nhắn được ở đây", "", () => {});
    openChat(""); if(narrow.matches) history.back(); return;
  }
  handleUnread(r.unread);
  renderList(); renderHead(r);
  if(r.messages){ msgs = r.messages; more = r.more; }
  sig = r.sig; seen = r.seen || {};
  if(JSON.stringify(r.pins) !== JSON.stringify(pins)){ pins = r.pins; renderPins(); }
  if(r.messages && infoOpen) renderInfo();
  renderMessages();
  if(feedOpen) await loadFeed();
}
async function start(){
  clearTimeout(timer);
  if(!token) return;
  $("auth").hidden = true; $("app").hidden = false;
  $("meName").textContent = "@" + me;
  try { await refresh(); $("net").hidden = true; }
  catch(e) { console.error(e); if(!e.status || e.status >= 500) $("net").hidden = false; }
  clearTimeout(timer);
  timer = setTimeout(start, document.hidden ? 10000 : 3000);   // tự cập nhật; tab ẩn thì thưa hơn để đỡ tải máy chủ
}
let registering = false, setup = false;
// Nút hiện/ẩn cho mọi ô mật khẩu
document.querySelectorAll('input[type="password"]').forEach(i => {
  const w = document.createElement("div"); w.className = "pwbox"; i.replaceWith(w);
  const b = el("button", "Hiện"); b.type = "button"; b.tabIndex = -1;
  b.onclick = () => { showPw(i, i.type === "password"); i.focus(); };
  w.append(i, b);
});
function showPw(i, on){ i.type = on ? "text" : "password"; i.nextElementSibling.textContent = on ? "Ẩn" : "Hiện"; }
// Lần chạy đầu: chưa có tài khoản quản trị thì trang đăng nhập thành trang tạo quản trị
async function checkSetup(){
  let s; try { s = await api("/api/status"); } catch(e) { return; }
  if(!s.setup) return;
  setMode(false); setup = true;
  $("setupNote").hidden = false; $("modeBtn").hidden = $("forgotBtn").hidden = true;
  $("name").value = s.owner; $("name").readOnly = true;
  $("setupCode").hidden = !s.code; $("setupCode").required = s.code;
  $("setupTemp").hidden = !s.temp;
  $("password").autocomplete = "new-password"; $("password").placeholder = "Đặt mật khẩu quản trị"; showPw($("password"), true);
  $("authBtn").textContent = "Tạo tài khoản quản trị"; $("password").focus();
}
function endSetup(){
  setup = false; $("setupNote").hidden = $("setupCode").hidden = true; $("setupCode").required = false; $("setupCode").value = "";
  $("modeBtn").hidden = $("forgotBtn").hidden = false; $("name").readOnly = false;
  $("password").placeholder = "Mật khẩu"; showPw($("password"), false);
}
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
    const r = setup ? await api("/api/setup", {password: $("password").value, code: $("setupCode").value}) : await api("/api/" + (registering ? "register" : "login"), {
      name: $("name").value, password: $("password").value, invite: $("invite").value,
      fullname: $("fullname").value, phone: $("phone").value, hometown: $("hometown").value, unit: $("unit").value});
    if(setup) endSetup();
    token = r.token; me = r.name;
    sessionStorage.setItem("token", token); sessionStorage.setItem("name", me);
    if($("remLogin").checked){ pref.set("token", token); pref.set("name", me); }
    // chỉ lưu mã khi đăng ký thành công (lúc đó server đã xác nhận mã đúng); bỏ tick thì xóa mã đã lưu
    const inv = $("invite").value.trim();
    if(!$("remInvite").checked) pref.del("invite");
    else if(registering && inv) pref.set("invite", inv);
    $("password").value = $("password2").value = "";
    syncButtons(); start(); checkOwner();
    if(r.mustChange){ $("must").hidden = false; $("mustNew").focus(); return; }
    if(r.resetByAdmin) toast("Mật khẩu đã được đặt lại", "Quản trị viên vừa đặt lại mật khẩu của bạn. Nếu bạn không yêu cầu, hãy hỏi lại và đổi mật khẩu trong Hồ sơ.", "", () => showProfile(""));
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
    $("pAv").replaceChildren(avatar(p.name)); $("pAvBtn").hidden = !p.self;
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
  const geoTo = other;      // chốt người nhận lúc bấm, phòng khi chuyển sang chat khác trong lúc định vị
  $("geoBtn").style.opacity = ".4";
  toast("Chia sẻ vị trí", "Đang lấy vị trí của bạn...", other, () => {});
  navigator.geolocation.getCurrentPosition(async pos => {
    try {
      const note = $("text").value.trim();
      await api("/api/location", {to: geoTo, lat: pos.coords.latitude, lng: pos.coords.longitude, acc: Math.round(pos.coords.accuracy || 0), text: note});
      $("text").value = ""; fitText(); start();
    } catch(err) { alert(err.message); }
    $("geoBtn").style.opacity = "";
  }, err => {
    $("geoBtn").style.opacity = "";
    alert(err.code === 1 ? "Bạn chưa cho phép web truy cập vị trí. Hãy bật quyền Vị trí cho trang này trong trình duyệt." :
          err.code === 2 ? "Không xác định được vị trí. Hãy bật GPS/định vị rồi thử lại." : "Lấy vị trí quá lâu, hãy thử lại.");
  }, {enableHighAccuracy: true, timeout: 15000, maximumAge: 0});
};
// ---------- Phòng họp video nội bộ (WebRTC, kết nối trực tiếp giữa các máy; server chỉ chuyển gói bắt tay) ----------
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
  const draw = () => { const g = c.getContext("2d"); g.fillStyle = "#181818"; g.fillRect(0, 0, 640, 360); g.fillStyle = "#b3b3b3"; g.font = "28px sans-serif"; g.textAlign = "center"; g.fillText(me, 320, 190); };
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
  const pc = new RTCPeerConnection({iceServers: call.ice});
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
  } catch(e) {
    console.error(e);
    if(e.status === 404 && call === c){ alert("Bạn không còn trong phòng họp này"); leaveRoom(); return; }
  }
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
  call = {id, ice: r.ice, since: r.since, pcs: {}, queue: {}, cam: media.cam, mic: media.mic, vtrack, blank: blank && blank.timer, screen: null,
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
$("title").onclick = $("infoBtn").onclick = () => { if(!isBot(chatOf(other))) showInfo(!infoOpen); };
// ---------- Khung "Hỏi AI" và "Tâm sự" ----------
const aiWait = {};      // khung nào đang chờ AI trả lời
const isBot = c => !!c && (c.kind === "ai" || c.kind === "care");
async function askAI(id, peer){
  aiWait[peer] = (aiWait[peer] || 0) + 1;
  try { await api("/api/ai", {id}); } catch(err) { toast(peer, err.message, peer); }
  aiWait[peer]--; start();
}
$("clearBtn").onclick = async () => {
  if(!confirm("Xóa hẳn cuộc trò chuyện này? Không khôi phục được.")) return;
  try { await api("/api/ai/clear", {to: other}); start(); } catch(err) { alert(err.message); }
};
const EMPTY = {
  cloud: "Nơi lưu ghi chú, ảnh, tệp và link cho riêng bạn.\n\nGửi vào đây trên máy này, mở ở máy khác vẫn thấy.",
  care: "Đây là nơi bạn nói ra điều đang bận lòng, vui hay buồn đều được.\n\nNgười trả lời là AI, không phải bác sĩ hay chuyên gia tâm lý. Tin nhắn được gửi tới Anthropic để trả lời và lưu trên máy chủ của web này, nên người quản lý máy chủ có thể đọc được. Bạn xóa bất cứ lúc nào bằng nút 🗑️.",
  ai: "Hỏi AI bất cứ điều gì: giải thích bài học, viết tin nhắn, dịch, gợi ý ý tưởng... AI có thể sai, hãy kiểm tra lại điều quan trọng."
};
// ---------- Gợi ý câu trả lời ----------
function hideSug(){ $("sug").hidden = true; $("sug").replaceChildren(); }
$("sugBtn").onclick = async () => {
  if(!$("sug").hidden){ hideSug(); return; }
  const peer = other;
  $("sug").hidden = false; $("sug").replaceChildren(el("small", "✨ Đang nghĩ..."));
  try {
    const r = await api("/api/suggest", {to: peer});
    if(peer !== other || $("sug").hidden) return;
    const chips = r.replies.map(t => {
      const b = el("button", t, "ghost sm"); b.type = "button";
      b.onclick = () => { $("text").value = t; fitText(); hideSug(); $("text").focus(); };     // chỉ điền vào ô, người dùng tự bấm Gửi
      return b;
    });
    $("sug").replaceChildren(el("small", r.note || (r.ai ? "✨ AI gợi ý từ các tin gần nhất:" : "✨ Gợi ý:")), ...chips);
  } catch(err) { if(peer === other) $("sug").replaceChildren(el("small", err.message)); }
};
// Nút gửi kiểu Messenger: ô trống là 👍 (bấm để gửi nhanh), có nội dung thì thành máy bay giấy
function syncSend(){
  const empty = !$("text").value.trim() && !pending.length, like = empty && !$("form").classList.contains("bot");
  $("sendBtn").classList.toggle("like", like);
  $("sendBtn").setAttribute("aria-label", like ? "Gửi thích" : "Gửi");
  $("form").classList.toggle("typing", !!$("text").value);
}
$("sendBtn").addEventListener("click", async e => {
  if(!$("sendBtn").classList.contains("like")) return;
  e.preventDefault();
  const to = other, reply = replyTo;
  setReplyQuiet();
  try { await api("/api/messages", {to, text: "👍", reply: reply ? reply.id : 0}); pinned = true; start(); } catch(err) { alert(err.message); }
});
function setReplyQuiet(){ replyTo = null; $("replyBar").hidden = true; }
// Bảng ➕ và bảng biểu tượng cảm xúc
const POPS = [["plusBtn", "plusMenu"], ["emoBtn", "emoPanel"], ["menuBtn", "menu"]];
function closePops(except){ for(const [b, p] of POPS) if(p !== except){ $(p).hidden = true; $(b).setAttribute("aria-expanded", "false"); $(b).classList.remove("on"); } }
for(const [b, p] of POPS) $(b).onclick = () => { closePops(p); const open = $(p).hidden; $(p).hidden = !open; $(b).setAttribute("aria-expanded", String(open)); $(b).classList.toggle("on", open); };
for(const m of ["plusMenu", "menu"]) $(m).addEventListener("click", e => { if(e.target.id !== "snd") setTimeout(closePops, 0); });
document.addEventListener("click", e => { if(!e.target.closest("#plusBtn,#emoBtn,#menuBtn,.pop")) closePops(); });
document.addEventListener("keydown", e => { if(e.key === "Escape") closePops(); });
const EMOS = "😀 😁 😂 🤣 😊 😍 😘 😎 🥰 😇 🙂 😉 😋 😜 🤪 🤔 😏 😐 🙄 😴 😪 😮 😲 😳 🥺 😢 😭 😤 😡 🤯 😱 🥶 🥳 🤗 🤭 🤫 🤝 👍 👎 👌 ✌️ 🙏 👏 💪 👋 🔥 ✨ 🎉 🎂 🌹 🌸 ☕ 🍜 🍻 ⚽ 🎵 ❤️ 🧡 💚 💙 💜 💔 💯 ✅".split(" ");
$("emoPanel").append(...EMOS.map(x => { const b = el("button", x); b.type = "button"; b.onclick = () => {
  const t = $("text"), at = t.selectionStart;
  if(t.value.length + x.length > 1000) return;
  t.setRangeText(x, at, t.selectionEnd, "end"); fitText();
  if(!matchMedia("(pointer:coarse)").matches) t.focus();      // điện thoại: không bật lại bàn phím che mất bảng
}; return b; }));
function fitText(){ syncSend(); const t = $("text"); t.style.height = "auto"; t.style.height = Math.min(t.scrollHeight + 2, 130) + "px"; }
$("text").addEventListener("input", fitText);
$("text").addEventListener("keydown", e => {      // máy tính: Enter gửi, Shift+Enter xuống dòng; điện thoại: Enter xuống dòng
  if(e.key === "Enter" && !e.shiftKey && !e.isComposing && !matchMedia("(pointer:coarse)").matches){ e.preventDefault(); $("form").requestSubmit(); }
});
$("form").onsubmit = async e => {
  e.preventDefault();
  if(sending) return;
  const text = $("text").value.trim(), reply = replyTo, to = other, files = pending.slice();
  if(!text && !files.length) return;
  sending = true; $("sendBtn").disabled = true;
  try {
    if(!await vbGate(files, text)) return;      // văn bản hành chính có lỗi: cho xem trước, bấm "Vẫn gửi" mới gửi
    for(const p of files){ await upload(p, to); if(pending.includes(p)){ dropPending(p); renderPending(); } else if(composing[to]) composing[to].files = composing[to].files.filter(x => x !== p); }
    if(text){
      const sent = await api("/api/messages", {to, text, reply: reply && !reply.edit ? reply.id : 0}); if(other === to) hideSug();
      if(reply && reply.edit) await api("/api/recall", {id: reply.id}).catch(() => {});
      if(sent.ai) askAI(sent.ai, to);
      if(other === to){ if($("text").value.trim() === text) $("text").value = ""; setReply(null); fitText(); }
      else if(composing[to]){ composing[to].text = ""; composing[to].reply = null; }
    }
    if(other === to) pinned = true;
    start();
  } catch(err) { alert(err.message); }
  finally { sending = false; $("sendBtn").disabled = false; }
};
$("newVer").onclick = () => location.reload();

$("tabChat").onclick = () => { showFeed(false); showTab("chat"); start(); };
$("tabFr").onclick = () => { showFeed(false); showTab("friends"); };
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
  $("main").hidden = on; $("feed").hidden = !on; if(on) showInfo(false);
  syncTabs(); listSig = "";
}
$("feedBtn").onclick = () => { pauseVideos(); showFeed(true); showPane(); feedSig = ""; start(); };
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
  h.append(avatar(author), who, el("span", time.slice(8, 10) + "/" + time.slice(5, 7) + " " + time.slice(11, 16), "when grow"));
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
    MAX_FILE_MB = r.file || MAX_FILE_MB; MAX_VIDEO_MB = r.video || MAX_VIDEO_MB;
    $("adminBtn").hidden = !r.owner;
    $("adminBtn").textContent = "Quản lý người dùng" + (r.resets ? " (" + r.resets + " yêu cầu)" : "");
    $("menuBtn").classList.toggle("dot", r.resets > 0);
  }).catch(() => {});
}
setInterval(() => { if(token) checkOwner(); }, 30000);   // chủ web thấy yêu cầu cấp lại mật khẩu mới
let rpwName = "";
function openReset(name){
  rpwName = name; $("rpwWho").textContent = name; $("rpwNew").value = ""; $("rpwForce").checked = true; $("rpwMsg").textContent = "";
  $("rpwEdit").hidden = false; $("rpwDone").hidden = true; $("rpw").hidden = false;
}
function resetDone(label, secret, note){
  $("rpwEdit").hidden = true; $("rpwDone").hidden = false; $("rpwMsg").textContent = "";
  $("rpwLabel").textContent = label; $("rpwOut").textContent = secret; $("rpwNote").textContent = note; $("rpwCopy").textContent = "Sao chép";
  loadAdmin(); checkOwner();
}
$("rpwForm").onsubmit = async e => {
  e.preventDefault();
  if($("rpwEdit").hidden) return;
  const force = $("rpwForce").checked;
  try {
    const r = await api("/api/admin/password", {name: rpwName, password: $("rpwNew").value, force});
    resetDone("Mật khẩu mới của " + rpwName, r.password, "Chỉ hiện một lần, hãy sao chép ngay. Báo trực tiếp cho đúng người (gọi điện hoặc gặp mặt), không gửi qua nhóm." + (force ? " Khi đăng nhập, họ phải đặt mật khẩu riêng." : ""));
  } catch(err) { $("rpwMsg").textContent = err.message; }
};
$("rpwCode").onclick = async () => {
  try {
    const r = await api("/api/admin/reset", {name: rpwName});
    resetDone("Mã cấp lại cho " + rpwName, r.code, "Hết hạn sau " + r.minutes + " phút, dùng một lần. Người này bấm \"Quên mật khẩu?\" ở trang đăng nhập rồi nhập mã. Mật khẩu cũ vẫn dùng được cho tới lúc đó.");
  } catch(err) { $("rpwMsg").textContent = err.message; }
};
$("rpwCopy").onclick = async () => { try { await navigator.clipboard.writeText($("rpwOut").textContent); $("rpwCopy").textContent = "Đã sao chép ✓"; } catch(e) { $("rpwMsg").textContent = "Hãy bôi đen rồi nhấn Ctrl+C"; } };
$("rpwX").onclick = () => { $("rpw").hidden = true; $("rpwOut").textContent = ""; };
$("mustForm").onsubmit = async e => {
  e.preventDefault();
  if($("mustNew").value !== $("mustNew2").value){ $("mustMsg").textContent = "Hai lần nhập mật khẩu chưa giống nhau"; return; }
  try {
    await api("/api/password", {new: $("mustNew").value});
    $("mustForm").reset(); $("mustMsg").textContent = ""; $("must").hidden = true;
    toast("Đã đổi mật khẩu", "Từ lần sau hãy đăng nhập bằng mật khẩu mới.", "", () => {});
    start(); checkOwner();
    api("/api/profile").then(p => { if(!p.complete) showProfile("", true); }).catch(() => {});
  } catch(err) { $("mustMsg").textContent = err.message; }
};
$("mustOut").onclick = logout;
async function loadAdmin(){
  try {
    const users = await api("/api/admin/users");
    const rows = users.map(u => { const r = frRow(u.name + (u.fullname ? " (" + u.fullname + ")" : "") + (u.blocked ? " · đã chặn" : ""),
      [u.blocked ? "Bỏ chặn" : "Chặn", () => {
        if(u.blocked || confirm("Chặn " + u.name + "? Người này sẽ bị đăng xuất và không đăng nhập được.")) adminAct("block", {name: u.name, blocked: !u.blocked});
      }],
      ["🔑 Mật khẩu", () => openReset(u.name), "sm ghost"],
      ["Xóa", () => {
        if(confirm("Xóa hẳn " + u.name + " cùng toàn bộ tin nhắn, ảnh, tệp? Không khôi phục được.")) adminAct("delete", {name: u.name});
      }, "sm ghost"]);
      if(u.reset) r.children[1].after(el("span", "⚠ xin cấp lại mật khẩu", "req"));
      return r; });
    $("aList").replaceChildren(...(rows.length ? rows : [el("p", "Chưa có người dùng nào khác.", "hint")]));
  } catch(err) { $("aMsg").textContent = err.message; }
}
async function adminAct(act, body){
  $("aMsg").textContent = ""; $("aMsg").className = "";
  try { await api("/api/admin/" + act, body); await loadAdmin(); start(); }
  catch(err) { $("aMsg").textContent = err.message; }
}
$("adminBtn").onclick = () => { $("aMsg").textContent = ""; $("aMsg").className = ""; $("admin").hidden = false; loadAdmin(); loadInvite(); loadAI(); };
function aSay(text, ok){ $("aMsg").textContent = text; $("aMsg").className = ok ? "ok" : ""; }
const AI_LIST = [
  ["gemini", "gemini", "Google Gemini", "Miễn phí. Bật Hỏi AI. Google có thể đọc câu hỏi", "https://aistudio.google.com/apikey"],
  ["zai", "zai", "Z.AI (GLM-4.7-Flash)", "Miễn phí. Bật Hỏi AI. Không dùng câu hỏi để huấn luyện", "https://z.ai/manage-apikey/apikey-list"],
  ["claude", "on", "Claude", "Tính phí. Bật Tâm sự, Hỏi AI và gợi ý ✨ thông minh", "https://platform.claude.com/settings/keys"]];
function aiShow(r){
  $("aiKey").value = "";
  $("aiKeys").replaceChildren(...AI_LIST.map(([kind, field, name, what, link]) => {
    const row = document.createElement("div"); row.className = "aik";
    const info = document.createElement("div"); info.className = "grow";
    info.append(el("b", (r[field] ? "🟢 " : "⚪ ") + name), el("small", what));
    row.append(info);
    if(r[field]){
      const off = el("button", "Tắt", "ghost sm"); off.type = "button";
      off.onclick = async () => { if(!confirm("Tắt " + name + " và xóa key đã lưu?")) return; try { aiShow(await api("/api/admin/ai", {kind, key: ""})); aSay("Đã tắt " + name, true); start(); } catch(err) { aSay(err.message, false); } };
      row.append(off);
    } else { const a = el("a", "Lấy key ↗", "ghost sm"); a.href = link; a.target = "_blank"; a.rel = "noopener noreferrer"; row.append(a); }
    return row;
  }));
}
async function loadAI(){ try { aiShow(await api("/api/admin/ai")); } catch(err) { aSay(err.message, false); } }
$("aiSave").onclick = async () => {
  const key = $("aiKey").value.trim();
  if(!key){ aSay("Dán key vào ô trước rồi bấm Thêm", false); return; }
  $("aiSave").disabled = true; aSay("Đang thử key...", true);
  try {
    const r = await api("/api/admin/ai", {key}), name = AI_LIST.find(x => x[0] === r.kind)[2];
    aiShow(r); start();
    if(r.warning) aSay("Đã lưu key " + name + ", nhưng thử chưa được: " + r.warning, false);
    else aSay("Key " + name + " chạy tốt. Mở khung " + (r.kind === "claude" ? "Tâm sự hoặc Hỏi AI" : "Hỏi AI") + " trong danh sách chat để dùng.", true);
  } catch(err) { aSay(err.message, false); }
  $("aiSave").disabled = false;
};
async function loadInvite(){ try { $("aInvite").value = (await api("/api/admin/invite")).code; } catch(err) { aSay(err.message, false); } }
async function saveInvite(code){
  try { $("aInvite").value = (await api("/api/admin/invite", {code})).code; aSay("Đã đổi mã mời. Mã cũ không dùng được nữa.", true); }
  catch(err) { aSay(err.message, false); }
}
$("admin").querySelector("form").onsubmit = e => { e.preventDefault(); $("aSaveInv").click(); };
$("aSaveInv").onclick = () => { const c = $("aInvite").value.trim(); if(c) saveInvite(c); else aSay("Nhập mã mời trước", false); };
$("aNewInv").onclick = () => { if(confirm("Tạo mã mời mới? Mã cũ sẽ hết hiệu lực.")) saveInvite(""); };
$("aCopy").onclick = async () => {
  try { await navigator.clipboard.writeText($("aInvite").value); aSay("Đã sao chép mã mời", true); }
  catch(e) { $("aInvite").select(); aSay("Hãy nhấn Ctrl+C để sao chép", false); }
};
$("aClose").onclick = () => { $("admin").hidden = true; };
document.addEventListener("visibilitychange", () => { if(token && visible()) start(); });
window.addEventListener("focus", () => { if(token) start(); });
document.addEventListener("keydown", e => {      // Esc đóng hộp thoại đang mở (trừ khi bắt buộc bổ sung hồ sơ)
  if(e.key !== "Escape") return;
  for(const id of ["pClose", "gClose", "aClose", "fClose", "mClose", "fwX", "pollX", "rpwX", "gpX", "vbX"]) if(!$(id).hidden && !$(id).closest(".modal").hidden) $(id).click();
});
// ---------- Cài như ứng dụng ----------
if("serviceWorker" in navigator){
  navigator.serviceWorker.register("/sw.js").then(() => navigator.serviceWorker.ready).then(r => { swReg = r; }).catch(() => {});
  navigator.serviceWorker.addEventListener("message", e => { if(token && e.data && typeof e.data.peer === "string") openChat(e.data.peer); });
}
let installEvent = null;
window.addEventListener("beforeinstallprompt", e => { e.preventDefault(); installEvent = e; $("install").hidden = false; });
$("install").onclick = async () => { if(installEvent){ installEvent.prompt(); await installEvent.userChoice; installEvent = null; $("install").hidden = true; } };
syncButtons();
document.addEventListener("DOMContentLoaded", () => {      // chờ games.js nạp xong
 if(token){
  start(); checkOwner();
  api("/api/profile").then(p => { if(!p.complete) showProfile("", true); }).catch(() => {});
} else checkSetup();
});
