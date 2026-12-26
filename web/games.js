// ===== Trò chơi trong QX Chat =====
// Đánh bài: máy chủ giữ bài và luật. Các trò còn lại: các máy nối thẳng với nhau (WebRTC), máy chủ chỉ chuyển gói bắt tay;
// mạng nào chặn nối thẳng thì tự chuyển sang gửi qua máy chủ (chậm hơn).
const GAMES = {
  bia: {name: "Bia 8 bi", icon: "🎱", max: 2, hint: "Kéo ngược hướng muốn đánh rồi thả, bắt đầu kéo từ đâu cũng được. Kéo càng dài, đánh càng mạnh."},
  bai: {name: "Tiến lên miền Nam", icon: "🃏", max: 4, hint: "Chọn lá bài rồi bấm Đánh. Tính điểm cho vui, không ăn tiền."},
  ca: {name: "Bắn cá", icon: "🐠", max: 4, hint: "Giữ chuột hoặc ngón tay để bắn. Ai nhiều điểm nhất sau 90 giây thì thắng."},
  xe: {name: "Đua xe", icon: "🏎️", max: 4, hint: "Phím mũi tên hoặc A D W S. Đua 5 vòng, ra ngoài đường sẽ bị chậm.", touch: "Giữ Ga để chạy, ◀ ▶ để lái. Đua 5 vòng, ra ngoài đường sẽ bị chậm."},
  dau: {name: "Đấu võ", icon: "🥊", max: 2, hint: "A D di chuyển, W nhảy, S đỡ, J đấm, K đá, L tung chưởng. Thắng 2 hiệp là thắng.", touch: "Giữ Đỡ để giảm đòn. Đánh trúng để đầy thanh xanh rồi tung Chưởng. Thắng 2 hiệp là thắng."}
};
const GW = 1000, GH = 560, GCOL = ["#1ed760", "#ff7b88", "#6fb7ff", "#ffb84d"];
let G = null;
const gCanvas = $("gmCanvas"), gx = gCanvas.getContext("2d");
const rnd = seed => () => { seed |= 0; seed = seed + 0x6D2B79F5 | 0; let t = Math.imul(seed ^ seed >>> 15, 1 | seed); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; };
const clamp = (v, a, b) => Math.max(a, Math.min(b, v)), lerp = (a, b, k) => a + (b - a) * k;
function sfx(freq, dur = .09, type = "square", vol = .05){
  if(!soundOn) return;
  const a = audio(); if(!a) return;
  try { const o = a.createOscillator(), g = a.createGain(), t = a.currentTime; o.type = type; o.frequency.setValueAtTime(freq, t); o.frequency.exponentialRampToValueAtTime(Math.max(40, freq * .6), t + dur);
    g.gain.setValueAtTime(vol, t); g.gain.exponentialRampToValueAtTime(.0008, t + dur); o.connect(g); g.connect(a.destination); o.start(t); o.stop(t + dur); } catch(e) {}
}

// ---------- Chọn trò và mời ----------
function openGames(){
  $("gpMsg").textContent = "";
  $("gpTo").replaceChildren(...chatList.filter(c => !isBot(c) && c.kind !== "cloud").map(c => { const o = el("option", c.name); o.value = c.peer; o.selected = c.peer === other; return o; }));
  $("gpList").replaceChildren(...Object.entries(GAMES).map(([kind, g]) => {
    const b = document.createElement("button"); b.type = "button"; b.className = "gtile";
    b.append(el("i", g.icon), el("b", g.name), el("small", g.max === 2 ? "2 người" : "1-4 người")); b.onclick = () => createGame(kind);
    return b;
  }));
  $("gpick").hidden = false;
}
$("gameBtn").onclick = openGames;
$("playBtn").onclick = openGames;
$("gpX").onclick = () => { $("gpick").hidden = true; };
$("gpForm").onsubmit = e => e.preventDefault();
async function createGame(kind){
  if(G){ $("gpMsg").textContent = "Bạn đang ở trong một trò chơi"; return; }
  try { const r = await api("/api/game/create", {to: $("gpTo").value, kind}); $("gpick").hidden = true; start(); joinGame(r.room); }
  catch(err) { $("gpMsg").textContent = err.message; }
}
function gameCard(room){
  const g = GAMES[room.game], d = document.createElement("div"); d.className = "gcard";
  d.append(el("i", g ? g.icon : "🎮"));
  const t = document.createElement("div"); t.append(el("b", g ? g.name : room.title), el("small", "Mời mọi người vào chơi"));
  const b = el("button", "Vào chơi", "join"); b.type = "button"; b.onclick = () => joinGame(room.id);
  t.append(b); d.append(t); return d;
}

// ---------- Kết nối ----------
const gHost = () => G.members.includes(G.creator) ? G.creator : [...G.members].sort()[0];      // người điều khiển ván
const isHost = () => gHost() === me;
const seats = () => [...G.members].sort((a, b) => (b === gHost()) - (a === gHost()) || (a < b ? -1 : 1));
function relay(to, msg){ api("/api/room/signal", {room: G.id, to, kind: "game", data: msg}).catch(() => {}); }
function gSend(msg, fast = false, only = null){
  const text = JSON.stringify(msg);
  for(const n of G.members){
    if(n === me || (only && n !== only)) continue;
    const c = G.ch[n] && G.ch[n][fast ? "u" : "r"];
    if(c && c.readyState === "open"){ if(!fast || c.bufferedAmount < 20000) c.send(text); }
    else if(!fast) relay(n, msg);
    else if(performance.now() - (G.relayAt[n] || 0) > 300){ G.relayAt[n] = performance.now(); relay(n, msg); }
  }
}
function gPeer(name){
  if(G.pcs[name]) G.pcs[name].close();
  const pc = new RTCPeerConnection({iceServers: G.ice}), g = G;
  G.pcs[name] = pc; G.queue[name] = [];
  const ch = {r: pc.createDataChannel("r", {negotiated: true, id: 0}), u: pc.createDataChannel("u", {negotiated: true, id: 1, ordered: false, maxRetransmits: 0})};
  G.ch[name] = ch;
  for(const c of [ch.r, ch.u]) c.onmessage = e => { if(G === g){ let m; try { m = JSON.parse(e.data); } catch(x) { return; } gGot(name, m); } };
  ch.r.onopen = () => { if(G === g) gBar(); };
  pc.onicecandidate = e => { if(e.candidate && G === g) api("/api/room/signal", {room: g.id, to: name, kind: "ice", data: e.candidate.toJSON()}).catch(() => {}); };
  return pc;
}
async function gSignal(s){
  const n = s.from;
  if(s.kind === "game"){ gGot(n, s.data); return; }
  try {
    if(s.kind === "offer"){
      const pc = gPeer(n); await pc.setRemoteDescription(s.data); await pc.setLocalDescription(await pc.createAnswer());
      await api("/api/room/signal", {room: G.id, to: n, kind: "answer", data: pc.localDescription.toJSON()});
    } else if(s.kind === "answer" && G.pcs[n] && G.pcs[n].signalingState === "have-local-offer") await G.pcs[n].setRemoteDescription(s.data);
    else if(s.kind === "ice" && G.pcs[n]){ if(!G.pcs[n].remoteDescription){ G.queue[n].push(s.data); return; } await G.pcs[n].addIceCandidate(s.data).catch(() => {}); }
    if(G && G.pcs[n] && G.pcs[n].remoteDescription) for(const c of G.queue[n].splice(0)) await G.pcs[n].addIceCandidate(c).catch(() => {});
  } catch(e) { console.error(e); }
}
function gGot(from, msg){ if(G && G.members.includes(from) && msg && typeof msg.t === "string") try { G.play.got(from, msg); } catch(e) { console.error(e); } }
const linked = n => G.ch[n] && G.ch[n].r.readyState === "open";
async function gPoll(){
  const g = G; if(!g) return;
  try {
    const r = await api("/api/room/poll?room=" + g.id + "&since=" + g.since);
    if(G !== g) return;
    if(r.ended || r.gone){ quitGame(); if(r.ended) toast("Trò chơi", "Phòng chơi đã đóng", "", () => {}); return; }
    const now = [me, ...r.members], came = now.filter(n => !g.members.includes(n)), left = g.members.filter(n => !now.includes(n));
    if(came.length || left.length){
      g.members = now;
      for(const n of left){ if(g.pcs[n]) g.pcs[n].close(); delete g.pcs[n]; delete g.ch[n]; delete g.met[n]; gNote(n + " đã rời trận"); }
      for(const n of came){ gNote(n + " vừa vào"); sfx(660); setTimeout(() => { if(G === g && g.members.includes(n) && isHost() && g.play.joined) g.play.joined(n); }, 1500); }
      if(g.play.seats) g.play.seats(); gBar();
    }
    for(const s of r.signals){ g.since = Math.max(g.since, s.id); await gSignal(s); if(G !== g) return; }
  } catch(e) { console.error(e); if(e.status === 404 && G === g){ quitGame(); return; } }
  if(G === g) g.timer = setTimeout(gPoll, g.kind === "bai" || g.members.every(n => n === me || linked(n)) ? 1000 : 300);
}
async function joinGame(id){
  if(G) return;
  let r; try { r = await api("/api/room/join", {room: id}); } catch(err) { alert(err.message); return; }
  if(!GAMES[r.game]) return;
  G = {id, kind: r.game, creator: r.creator, since: r.since, ice: r.ice, members: [me, ...r.members], pcs: {}, ch: {}, queue: {}, relayAt: {}, met: {}, keys: {}, mouse: null};
  const info = GAMES[r.game], g = G;
  $("gmTitle").textContent = info.icon + " " + info.name; $("gmHint").textContent = matchMedia("(pointer:coarse)").matches ? (info.touch || info.hint) + " Xoay ngang điện thoại để hình to hơn." : info.hint; $("gmNote").textContent = "";
  $("game").hidden = false; $("game").dataset.kind = r.game; $("gmCards").hidden = r.game !== "bai"; gCanvas.hidden = r.game === "bai";
  G.play = {bia: Pool, bai: Cards, ca: Fish, xe: Race, dau: Fight}[r.game]();
  gPads(G.play.pads || []); gSize(); gBar(); gPoll();
  if(r.game !== "bai") for(const n of r.members){
    const pc = gPeer(n);
    pc.setLocalDescription().then(() => { if(G === g) return api("/api/room/signal", {room: id, to: n, kind: "offer", data: pc.localDescription.toJSON()}); }).catch(e => console.error(e));
  }
  let last = performance.now();
  const frame = t => {
    if(G !== g) return;
    const dt = Math.min(.05, Math.max(0, (t - last) / 1000)); last = t;
    if(g.kind !== "bai"){ g.play.step(dt, t / 1000); gx.setTransform(gCanvas.width / GW, 0, 0, gCanvas.height / GH, 0, 0); g.play.draw(gx, t / 1000); }
    requestAnimationFrame(frame);
  };
  requestAnimationFrame(frame);
}
function quitGame(){
  if(!G) return;
  const g = G; G = null; clearTimeout(g.timer); if(g.play.stop) g.play.stop();
  Object.values(g.pcs).forEach(pc => pc.close());
  fetch("/api/room/leave", {method: "POST", headers: {"X-Token": token || ""}, body: JSON.stringify({room: g.id}), keepalive: true}).catch(() => {});
  $("game").hidden = true;
}
$("gmQuit").onclick = quitGame;
$("gmStart").onclick = () => G && G.play.begin && G.play.begin();
window.addEventListener("pagehide", quitGame);
let noteTimer;
function gNote(text, stay){ $("gmNote").textContent = text; clearTimeout(noteTimer); if(!stay) noteTimer = setTimeout(() => { $("gmNote").textContent = ""; }, 3500); }
function gBar(){
  if(!G) return;
  const p = G.play, extra = p && p.score ? p.score : () => "";
  $("gmPlayers").replaceChildren(...(p && p.names ? p.names() : seats()).map((n, i) => {
    const s = document.createElement("span"); s.className = "gp" + (p && p.active && p.active(n) ? " on" : "");
    const dot = document.createElement("i"); dot.style.background = GCOL[i % 4]; s.append(dot, el("span", n + (n === me ? " (bạn)" : "")));
    const x = extra(n); if(x !== "") s.append(el("b", String(x)));
    if(G.kind !== "bai" && G.members.includes(n) && n !== me && !linked(n)) {
      const g = G; if(!g.met[n]){ g.met[n] = performance.now(); setTimeout(() => { if(G === g) gBar(); }, 9000); }
      s.append(el("small", performance.now() - g.met[n] < 8500 ? "đang nối..." : "qua máy chủ"));      // không nối thẳng được thì đi vòng, chậm hơn
    }
    return s;
  }));
  const b = p && p.button ? p.button() : null; $("gmStart").hidden = !b; if(b) $("gmStart").textContent = b;
}
function gSize(){ if(!G) return; const r = Math.min(2, window.devicePixelRatio || 1), w = gCanvas.clientWidth || 800; gCanvas.width = Math.round(w * r); gCanvas.height = Math.round(w * r * GH / GW); }
window.addEventListener("resize", gSize);
const gPoint = e => { const b = gCanvas.getBoundingClientRect(); return {x: (e.clientX - b.left) / b.width * GW, y: (e.clientY - b.top) / b.height * GH}; };
gCanvas.addEventListener("pointerdown", e => { if(!G) return; e.preventDefault(); gCanvas.setPointerCapture(e.pointerId); G.mouse = gPoint(e); if(G.play.down) G.play.down(G.mouse); });
gCanvas.addEventListener("pointermove", e => { if(!G) return; const p = gPoint(e); if(G.mouse) G.mouse = p; if(G.play.move) G.play.move(p, !!G.mouse); });
const gUp = e => { if(!G || !G.mouse) return; G.mouse = null; const f = e.type === "pointercancel" ? G.play.cancel : G.play.up; if(f) f(); };
gCanvas.addEventListener("pointerup", gUp); gCanvas.addEventListener("pointercancel", gUp);
const KEYMAP = {ArrowLeft: "left", KeyA: "left", ArrowRight: "right", KeyD: "right", ArrowUp: "up", KeyW: "up", ArrowDown: "down", KeyS: "down", Space: "up", KeyJ: "a", KeyK: "b", KeyL: "c"};
const gKey = on => e => {
  if(!G || G.kind === "bai" || e.ctrlKey || e.metaKey || e.altKey || !KEYMAP[e.code]) return;
  e.preventDefault(); const k = KEYMAP[e.code];
  if(on && !G.keys[k] && G.play.press) G.play.press(k);
  G.keys[k] = on;
};
window.addEventListener("keydown", gKey(true)); window.addEventListener("keyup", gKey(false));
window.addEventListener("blur", () => { if(G) G.keys = {}; });
function gPads(list){
  $("game").classList.toggle("pads", list.length > 0);
  $("gmPad").replaceChildren(...list.map(side => {
    const d = document.createElement("div");
    d.append(...side.map(([k, label]) => {
      const b = el("button", label); b.type = "button"; b.setAttribute("aria-label", {left: "Trái", right: "Phải"}[k] || label);
      const set = on => e => { e.preventDefault(); if(!G) return; if(on && !G.keys[k] && G.play.press) G.play.press(k); G.keys[k] = on; b.classList.toggle("on", on); };
      b.addEventListener("pointerdown", set(true)); for(const x of ["pointerup", "pointercancel", "pointerleave"]) b.addEventListener(x, set(false));
      b.addEventListener("contextmenu", e => e.preventDefault());
      return b;
    }));
    return d;
  }));
}
function gText(c, text, x, y, size, color = "#fff", align = "center", weight = 700){
  c.font = weight + " " + size + 'px "Segoe UI",system-ui,sans-serif'; c.textAlign = align; c.textBaseline = "middle";
  c.lineWidth = size / 7; c.strokeStyle = "#000a"; c.lineJoin = "round"; c.strokeText(text, x, y); c.fillStyle = color; c.fillText(text, x, y);
}
const rrect = (c, x, y, w, h, r) => { c.beginPath(); c.roundRect(x, y, w, h, r); };

// ================= BIA 8 BI =================
function Pool(){
  const X0 = 70, Y0 = 70, W = 860, H = 430, R = 11.5, PR = 23, DT = 1 / 300, MAXV = 1500;
  const PK = [[X0 - 3, Y0 - 3], [X0 + W / 2, Y0 - 9], [X0 + W + 3, Y0 - 3], [X0 - 3, Y0 + H + 3], [X0 + W / 2, Y0 + H + 9], [X0 + W + 3, Y0 + H + 3]];
  const COL = ["#fff", "#f4c20d", "#1f5fd6", "#d62f2f", "#6a35b0", "#ef7d1a", "#1b8a4b", "#8c2336", "#161616"];
  const SOLO = "Bên kia", HEAD = [X0 + W * .25, Y0 + H / 2];
  let s, moving = false, acc = 0, ev = null, shooter = "", pendingEnd = null, aim = null, drag = null, aimAt = 0;
  const pair = () => { const q = seats(); return q.length > 1 ? q.slice(0, 2) : [me, SOLO]; };
  const group = n => n === 8 ? "" : n < 8 ? "tron" : "soc";
  function rack(first){
    const balls = [{n: 0, x: HEAD[0], y: HEAD[1], vx: 0, vy: 0, in: false}], order = [1, 9, 2, 10, 8, 3, 11, 4, 12, 5, 13, 6, 14, 7, 15];
    let k = 0;
    for(let c = 0; c < 5; c++) for(let r = 0; r <= c; r++) balls.push({n: order[k++], x: X0 + W * .72 + c * (R * 1.76), y: Y0 + H / 2 + (r - c / 2) * (R * 2.04), vx: 0, vy: 0, in: false});
    return {balls, turn: first, groups: null, hand: false, win: "", names: pair(), brk: true};
  }
  const mine = () => s && !s.win && !moving && (s.turn === me || (s.names.includes(SOLO) && s.names.includes(me)));
  const foe = n => s.names.find(x => x !== n);
  const cleared = n => s.groups && s.balls.every(b => b.n === 0 || b.n === 8 || b.in || group(b.n) !== s.groups[n]);
  function fresh(){ const q = pair(); s = rack(q[Math.floor(Math.random() * 2)]); moving = false; pendingEnd = null; drag = aim = null; gSend({t: "state", s}); say(); }
  function say(){ if(s.win) gNote("🏆 " + s.win + " thắng!", true); else gNote(s.turn === me ? (s.hand ? "Lượt bạn: chạm vào chỗ muốn đặt bi trắng, rồi kéo để đánh" : "Tới lượt bạn") : "Lượt của " + s.turn); gBar(); }
  function shoot(a, p, who){
    const c = s.balls[0]; c.vx = Math.cos(a) * p * MAXV; c.vy = Math.sin(a) * p * MAXV;
    moving = true; acc = 0; shooter = who; ev = {first: 0, potted: [], was8: !!cleared(s.turn)}; s.hand = false; aim = null; sfx(300, .07, "triangle", .12);
  }
  function tick(){
    const B = s.balls; let alive = false;
    for(const b of B){
      if(b.in) continue;
      const v = Math.hypot(b.vx, b.vy);
      if(v){ const k = Math.max(0, v - (170 + v * .28) * DT) / v; b.vx *= k; b.vy *= k; if(v < 5) b.vx = b.vy = 0; else alive = true; b.x += b.vx * DT; b.y += b.vy * DT; }
      let near = false;
      for(const [px, py] of PK){ const d = Math.hypot(b.x - px, b.y - py); if(d < PR + 9) near = true; if(d < PR){ b.in = true; b.vx = b.vy = 0; ev.potted.push(b.n); sfx(180, .16, "sine", .14); break; } }
      if(b.in || near) continue;
      if(b.x < X0 + R && b.vx < 0){ b.x = X0 + R; b.vx *= -.8; } if(b.x > X0 + W - R && b.vx > 0){ b.x = X0 + W - R; b.vx *= -.8; }
      if(b.y < Y0 + R && b.vy < 0){ b.y = Y0 + R; b.vy *= -.8; } if(b.y > Y0 + H - R && b.vy > 0){ b.y = Y0 + H - R; b.vy *= -.8; }
    }
    for(let i = 0; i < B.length; i++) for(let j = i + 1; j < B.length; j++){
      const a = B[i], b = B[j]; if(a.in || b.in) continue;
      const dx = b.x - a.x, dy = b.y - a.y, d2 = dx * dx + dy * dy;
      if(d2 >= 4 * R * R || !d2) continue;
      const d = Math.sqrt(d2), nx = dx / d, ny = dy / d, push = (2 * R - d) / 2;
      a.x -= nx * push; a.y -= ny * push; b.x += nx * push; b.y += ny * push;
      const rel = (a.vx - b.vx) * nx + (a.vy - b.vy) * ny;
      if(rel <= 0) continue;
      const imp = rel * .97; a.vx -= imp * nx; a.vy -= imp * ny; b.vx += imp * nx; b.vy += imp * ny;
      if(i === 0 && !ev.first) ev.first = b.n;
      if(rel > 60) sfx(900 + rel / 3, .03, "triangle", Math.min(.12, rel / 5000));
    }
    return alive;
  }
  function judge(){      // chỉ người đánh tính kết quả, rồi gửi cho bên kia
    const who = s.turn, opp = foe(who), my = s.groups && s.groups[who], cue = ev.potted.includes(0);
    const foul = cue || !ev.first || (my ? ev.first !== 8 && group(ev.first) !== my || (ev.first === 8 && !ev.was8) : ev.first === 8);
    const brk = s.brk; s.brk = false;
    if(brk && ev.potted.includes(8)){ s = rack(who); gSend({t: "end", s}); say(); gNote("Bi 8 vào lỗ ngay cú phá: xếp lại bàn"); return; }
    if(ev.potted.includes(8)) s.win = !foul && ev.was8 ? who : opp;      // phải dọn hết nhóm bi của mình từ trước cú này
    else {
      const got = ev.potted.filter(n => n > 0);
      if(!s.groups && got.length && !foul) s.groups = {[who]: group(got[0]), [opp]: group(got[0]) === "tron" ? "soc" : "tron"};
      if(foul || !got.some(n => group(n) === s.groups[who])) s.turn = opp;
      s.hand = foul;
    }
    if(cue && !s.win){ const c = s.balls[0]; c.in = false; [c.x, c.y] = HEAD; while(hit(c.x, c.y)) c.x += 6; }
    gSend({t: "end", s}); say(); if(foul && !s.win) gNote("Phạm lỗi! " + s.turn + " được đặt bi trắng"); sfx(s.win ? 880 : 520, .2, "sine", .1);
  }
  const hit = (x, y) => s.balls.some(b => b.n && !b.in && Math.hypot(b.x - x, b.y - y) < 2 * R + 1);
  const calc = p => { const q = drag.from, dx = q.x - p.x, dy = q.y - p.y; return {a: Math.atan2(dy, dx), p: clamp((Math.hypot(dx, dy) - 24) / 230, 0, 1)}; };
  const tell = () => { const c = s.balls[0]; gSend({t: "aim", x: c.x, y: c.y, a: aim ? aim.a : 0, p: aim ? aim.p : -1}, true); };
  s = rack(pair()[0]); setTimeout(() => { if(G) say(); }, 50);
  return {
    names: () => s ? s.names : pair(), active: n => s && !s.win && s.turn === n,
    score: n => !s ? "" : s.groups ? (s.groups[n] === "tron" ? "● trơn" : "◐ sọc") + " · còn " + s.balls.filter(b => b.n && b.n !== 8 && !b.in && group(b.n) === s.groups[n]).length : "",
    button: () => isHost() ? "Ván mới" : null, begin(){ if(s.win || s.brk || confirm("Bỏ ván đang chơi và xếp lại bàn?")) fresh(); }, joined: fresh, seats: () => { if(!G.members.includes(s.names[0]) || (s.names[1] !== SOLO && !G.members.includes(s.names[1]))) { s = rack(me); s.names = pair(); s.turn = me; moving = false; say(); } },
    got(from, m){
      if(m.t === "state" && from === gHost()){ s = m.s; moving = false; pendingEnd = null; say(); }
      else if(m.t === "shot" && from === s.turn && !moving){ s.balls[0].x = m.x; s.balls[0].y = m.y; shoot(m.a, m.p, from); }
      else if(m.t === "end" && from === shooter){ if(moving) pendingEnd = m.s; else { s = m.s; say(); } }
      else if(m.t === "aim" && from === s.turn && !moving){ aim = m.p >= 0 ? {a: m.a, p: m.p} : null; s.balls[0].x = m.x; s.balls[0].y = m.y; }
    },
    down(p){ if(!mine()) return; const c = s.balls[0]; aim = null; drag = {x: p.x, y: p.y, moved: false, from: Math.hypot(p.x - c.x, p.y - c.y) < 40 ? {x: c.x, y: c.y} : p}; },
    move(p, pressed){
      if(!pressed || !drag || !mine()) return;
      if(!drag.moved && Math.hypot(p.x - drag.x, p.y - drag.y) < 10) return;      // chạm nhẹ thì chưa ngắm
      drag.moved = true; aim = calc(p); if(performance.now() - aimAt > 90){ aimAt = performance.now(); tell(); }
    },
    up(){
      if(!drag) return; const d = drag, c = s.balls[0]; drag = null; if(!mine()) return;
      if(!d.moved){ if(s.hand){ const x = clamp(d.x, X0 + R, X0 + W - R), y = clamp(d.y, Y0 + R, Y0 + H - R); if(hit(x, y)) gNote("Chỗ này vướng bi khác"); else { c.x = x; c.y = y; tell(); } } return; }
      if(!aim || aim.p < .03){ aim = null; tell(); return; }
      const q = {...aim}; gSend({t: "shot", x: c.x, y: c.y, ...q}); shoot(q.a, q.p, me);
    },
    cancel(){ drag = aim = null; },
    step(dt){
      if(!moving) return; acc += dt;
      while(acc >= DT){ acc -= DT; if(!tick()){ moving = false; if(shooter === me) judge(); else if(pendingEnd){ s = pendingEnd; pendingEnd = null; say(); } break; } }
    },
    draw(c){
      c.fillStyle = "#121212"; c.fillRect(0, 0, GW, GH);
      c.fillStyle = "#5b3218"; rrect(c, X0 - 42, Y0 - 42, W + 84, H + 84, 26); c.fill(); c.fillStyle = "#3d200e"; rrect(c, X0 - 14, Y0 - 14, W + 28, H + 28, 10); c.fill();
      const g = c.createRadialGradient(GW / 2, Y0 + H / 2, 60, GW / 2, Y0 + H / 2, 560); g.addColorStop(0, "#15914f"); g.addColorStop(1, "#0a5a30"); c.fillStyle = g; c.fillRect(X0, Y0, W, H);
      c.strokeStyle = "#ffffff22"; c.lineWidth = 2; c.beginPath(); c.moveTo(HEAD[0], Y0); c.lineTo(HEAD[0], Y0 + H); c.stroke();
      c.fillStyle = "#000"; for(const [x, y] of PK){ c.beginPath(); c.arc(x, y, PR, 0, 7); c.fill(); }
      if(!s) return;
      const cue = s.balls[0];
      if(aim && !moving && !cue.in){
        const ux = Math.cos(aim.a), uy = Math.sin(aim.a); let best = 1200, tgt = null;
        for(const b of s.balls){ if(!b.n || b.in) continue; const dx = b.x - cue.x, dy = b.y - cue.y, t = dx * ux + dy * uy, off = dx * dx + dy * dy - t * t; if(t > 0 && off < 4 * R * R){ const q = t - Math.sqrt(4 * R * R - off); if(q < best){ best = q; tgt = b; } } }
        const wall = Math.min(ux > 0 ? (X0 + W - R - cue.x) / ux : ux < 0 ? (X0 + R - cue.x) / ux : 1e4, uy > 0 ? (Y0 + H - R - cue.y) / uy : uy < 0 ? (Y0 + R - cue.y) / uy : 1e4);
        if(wall < best){ best = wall; tgt = null; }
        const ex = cue.x + ux * best, ey = cue.y + uy * best;
        c.setLineDash([7, 7]); c.strokeStyle = "#ffffffb0"; c.lineWidth = 1.6; c.beginPath(); c.moveTo(cue.x, cue.y); c.lineTo(ex, ey); c.stroke(); c.setLineDash([]);
        c.beginPath(); c.arc(ex, ey, R, 0, 7); c.stroke();
        if(tgt){ const d = Math.hypot(tgt.x - ex, tgt.y - ey); c.beginPath(); c.moveTo(tgt.x, tgt.y); c.lineTo(tgt.x + (tgt.x - ex) / d * 46, tgt.y + (tgt.y - ey) / d * 46); c.stroke(); }
        const back = 18 + aim.p * 90; c.lineCap = "round"; c.lineWidth = 7; c.strokeStyle = "#e0b46c"; c.beginPath(); c.moveTo(cue.x - ux * back, cue.y - uy * back); c.lineTo(cue.x - ux * (back + 260), cue.y - uy * (back + 260)); c.stroke(); c.lineCap = "butt";
        c.fillStyle = "#0008"; rrect(c, GW - 24, 110, 12, 340, 6); c.fill(); c.fillStyle = `hsl(${120 - aim.p * 120} 80% 50%)`; rrect(c, GW - 24, 110 + 340 * (1 - aim.p), 12, 340 * aim.p, 6); c.fill();
      }
      for(const b of s.balls){
        if(b.in) continue;
        c.fillStyle = "#0005"; c.beginPath(); c.ellipse(b.x + 3, b.y + 5, R, R * .8, 0, 0, 7); c.fill();
        c.fillStyle = b.n > 8 ? "#fff" : COL[b.n]; c.beginPath(); c.arc(b.x, b.y, R, 0, 7); c.fill();
        if(b.n > 8){ c.save(); c.beginPath(); c.arc(b.x, b.y, R, 0, 7); c.clip(); c.fillStyle = COL[b.n - 8]; c.fillRect(b.x - R, b.y - R * .55, 2 * R, R * 1.1); c.restore(); }
        if(b.n){ c.fillStyle = "#fff"; c.beginPath(); c.arc(b.x, b.y, R * .52, 0, 7); c.fill(); c.fillStyle = "#000"; c.font = "700 8.5px sans-serif"; c.textAlign = "center"; c.textBaseline = "middle"; c.fillText(b.n, b.x, b.y + .5); }
        c.fillStyle = "#fff8"; c.beginPath(); c.arc(b.x - R * .36, b.y - R * .4, R * .2, 0, 7); c.fill();
      }
      if(s.hand && mine()){ c.strokeStyle = "#fff"; c.lineWidth = 2; c.beginPath(); c.arc(cue.x, cue.y, R + 7, 0, 7); c.stroke(); }
    }
  };
}

// ================= ĐUA XE =================
function Race(){
  const CP = [[150, 430], [130, 250], [190, 110], [340, 90], [430, 190], [520, 280], [620, 200], [660, 90], [830, 90], [900, 210], [850, 330], [890, 440], [770, 500], [610, 440], [450, 400], [330, 480]];
  const N = 480, HALF = 38, LAPS = 5, P = [];
  for(let i = 0; i < N; i++){
    const f = i / N * CP.length, k = Math.floor(f), t = f - k, q = d => CP[(k + d + CP.length) % CP.length], [a, b, c, d] = [q(-1), q(0), q(1), q(2)];
    P.push([0, 1].map(z => .5 * (2 * b[z] + (c[z] - a[z]) * t + (2 * a[z] - 5 * b[z] + 4 * c[z] - d[z]) * t * t + (3 * b[z] - a[z] - 3 * c[z] + d[z]) * t * t * t)));
  }
  const dir = i => { const a = P[(i + N) % N], b = P[(i + 3) % N]; return Math.atan2(b[1] - a[1], b[0] - a[0]); };
  const trees = (() => { const r = rnd(7), o = []; for(let k = 0; k < 400 && o.length < 46; k++){ const x = r() * GW, y = r() * GH; if(P.every(p => Math.hypot(p[0] - x, p[1] - y) > HALF + 22)) o.push([x, y, 9 + r() * 10]); } return o; })();
  let cars = {}, phase = "wait", go = 0, clock = 0, sent = 0, order = [], beeps = 0;
  const grid = (i) => { const k = N - 8 - Math.floor(i / 2) * 9, a = dir(k), o = i % 2 ? 15 : -15; return {x: P[k][0] - Math.sin(a) * o, y: P[k][1] + Math.cos(a) * o, a, v: 0, vx: 0, vy: 0, idx: k, prog: k - N, done: 0}; };
  function line(names){ cars = {}; names.forEach((n, i) => { cars[n] = {...grid(i), n, i, bot: n.startsWith("Máy ")}; }); order = []; clock = 0; beeps = 0; }
  const roster = () => { const q = seats(); return q.length > 1 ? q : [me, "Máy 1", "Máy 2", "Máy 3"]; };
  function begin(names){ line(names); phase = "count"; go = performance.now() + 3400; gNote(""); gBar(); }
  function track(c){
    let best = 1e9, bi = c.idx;
    for(let k = -28; k <= 28; k++){ const j = (c.idx + k + N) % N, d = Math.hypot(P[j][0] - c.x, P[j][1] - c.y); if(d < best){ best = d; bi = j; } }
    let d = bi - c.idx; if(d > N / 2) d -= N; if(d < -N / 2) d += N;
    c.idx = bi; c.prog += d; c.off = best > HALF; c.far = best > HALF * 2.6;
  }
  function drive(c, k, dt){
    const top = c.off ? 95 : 262, v = c.vx * Math.cos(c.a) + c.vy * Math.sin(c.a);
    c.a += ((k.right ? 1 : 0) - (k.left ? 1 : 0)) * 3.3 * clamp(v / 110, -1, 1) * dt;
    let nv = v + (k.up ? 235 : 0) * dt - (k.down ? 330 : 0) * dt; nv -= nv * (k.up ? .12 : .7) * dt; if(nv > top) nv = lerp(nv, top, Math.min(1, 4 * dt)); nv = Math.max(-70, nv);
    const side = (-c.vx * Math.sin(c.a) + c.vy * Math.cos(c.a)) * Math.exp(-7 * dt);      // trượt ngang khi vào cua
    c.vx = Math.cos(c.a) * nv - Math.sin(c.a) * side; c.vy = Math.sin(c.a) * nv + Math.cos(c.a) * side; c.v = nv;
    c.x = clamp(c.x + c.vx * dt, 8, GW - 8); c.y = clamp(c.y + c.vy * dt, 8, GH - 8); track(c);
    c.lost = c.off ? (c.lost || 0) + (c.far ? 2.5 : 1) * dt : 0;
    if(c.lost > 4 && !c.done){ c.lost = 0; c.x = P[c.idx][0]; c.y = P[c.idx][1]; c.a = dir(c.idx); c.vx = c.vy = c.v = 0; c.off = false; if(c.n === me){ gNote("Đã đưa xe về đường đua"); sfx(330, .15, "sine", .1); } }
  }
  function finish(c, time){ if(c.done) return; c.done = time; order.push(c.n); order.sort((a, b) => cars[a].done - cars[b].done); if(c.n === me){ gNote("Bạn về đích, hạng " + (order.indexOf(me) + 1), true); sfx(880, .4, "sine", .12); } gBar(); if(order.length === Object.keys(cars).length || (cars[me] && cars[me].done && Object.values(cars).every(x => x.bot || x.done))){ phase = "end"; gNote("🏆 " + order[0] + " thắng cuộc đua!", true); gBar(); } }
  const left = () => { const w = order.find(n => cars[n] && !cars[n].bot); return w && Object.values(cars).some(c => !c.bot && !c.done) ? Math.max(0, Math.ceil(cars[w].done + 45 - clock)) : null; };      // có người về đích thì chờ người còn lại 45 giây
  line(roster()); setTimeout(() => { if(G) gNote(isHost() ? "Bấm Bắt đầu khi mọi người đã vào" : "Chờ chủ phòng bắt đầu", true); }, 50);
  return {
    pads: [[["left", "◀"], ["right", "▶"]], [["down", "Phanh"], ["up", "Ga"]]],
    names: () => Object.keys(cars), score: n => cars[n] ? cars[n].done ? "🏁 " + cars[n].done.toFixed(1) + "s" : "vòng " + clamp(Math.floor(cars[n].prog / N) + 1, 1, LAPS) + "/" + LAPS : "",
    button: () => isHost() && (phase === "wait" || phase === "end") ? (phase === "end" ? "Đua lại" : "Bắt đầu") : null,
    begin(){ const names = roster(); gSend({t: "go", names}); begin(names); },
    seats(){ if(phase === "wait") line(roster()); else for(const n of Object.keys(cars)) if(!cars[n].bot && !G.members.includes(n)){ delete cars[n]; order = order.filter(x => x !== n); } },
    got(from, m){
      if(m.t === "go" && from === gHost() && Array.isArray(m.names)) begin(m.names.slice(0, 4));
      else if(m.t === "c" && cars[from]) cars[from].to = m;
      else if(m.t === "fin" && cars[from]) finish(cars[from], +m.time || 999);
    },
    step(dt){
      if(phase === "count"){ const left = Math.ceil((go - performance.now() - 400) / 1000); if(left < 4 - beeps && left >= 0){ beeps = 4 - left; sfx(left ? 440 : 880, .18, "sine", .12); } if(performance.now() >= go - 400){ phase = "run"; gNote("Xuất phát!"); gBar(); } }
      if(phase !== "run" && phase !== "end") return;
      if(phase === "run") clock += dt;
      if(phase === "run" && left() === 0){ phase = "end"; gNote("🏆 " + order[0] + " thắng cuộc đua!", true); gBar(); }
      for(const c of Object.values(cars)){
        if(c.n === me){ if(!c.done) drive(c, G.keys, dt); else drive(c, {down: c.v > 5}, dt); }
        else if(c.bot){ const t = P[(c.idx + 13) % N], w = Math.atan2(Math.sin(Math.atan2(t[1] - c.y, t[0] - c.x) - c.a), Math.cos(Math.atan2(t[1] - c.y, t[0] - c.x) - c.a)); drive(c, {up: c.v < 172 + c.i * 11 && Math.abs(w) < .9 && !c.done, left: w < -.05, right: w > .05, down: c.done && c.v > 5}, dt); }
        else if(c.to){ const m = c.to, k = Math.min(1, 12 * dt); m.x += Math.cos(m.a) * m.v * dt; m.y += Math.sin(m.a) * m.v * dt; c.x = lerp(c.x, m.x, k); c.y = lerp(c.y, m.y, k); c.a += Math.atan2(Math.sin(m.a - c.a), Math.cos(m.a - c.a)) * k; c.prog = m.p; c.v = m.v; }
        if((c.n === me || c.bot) && !c.done && c.prog >= LAPS * N){ finish(c, clock); if(c.n === me) gSend({t: "fin", time: clock}); }
      }
      const mineCar = cars[me];
      if(mineCar) for(const o of Object.values(cars)){ if(o === mineCar) continue; const dx = mineCar.x - o.x, dy = mineCar.y - o.y, d = Math.hypot(dx, dy); if(d < 21 && d > 0){ const f = (21 - d) / d; mineCar.x += dx * f; mineCar.y += dy * f; mineCar.vx *= .95; mineCar.vy *= .95; if(o.bot){ o.x -= dx * f * .5; o.y -= dy * f * .5; } } }
      if(mineCar && performance.now() - sent > 60){ sent = performance.now(); gSend({t: "c", x: mineCar.x, y: mineCar.y, a: mineCar.a, v: mineCar.v, p: mineCar.prog}, true); }
      if(Math.floor(clock * 2) !== this.k){ this.k = Math.floor(clock * 2); gBar(); }
    },
    draw(c){
      const g = c.createLinearGradient(0, 0, 0, GH); g.addColorStop(0, "#2f8f4a"); g.addColorStop(1, "#1c6a35"); c.fillStyle = g; c.fillRect(0, 0, GW, GH);
      const path = () => { c.beginPath(); P.forEach((p, i) => i ? c.lineTo(p[0], p[1]) : c.moveTo(p[0], p[1])); c.closePath(); };
      c.lineJoin = "round"; path(); c.strokeStyle = "#f4f4f4"; c.lineWidth = HALF * 2 + 12; c.stroke(); c.setLineDash([20, 20]); c.strokeStyle = "#d8343c"; c.stroke(); c.setLineDash([]);
      path(); c.strokeStyle = "#3a3d44"; c.lineWidth = HALF * 2; c.stroke(); path(); c.setLineDash([16, 22]); c.strokeStyle = "#ffffff59"; c.lineWidth = 2; c.stroke(); c.setLineDash([]);
      const a0 = dir(0); c.save(); c.translate(P[0][0], P[0][1]); c.rotate(a0); for(let y = 0; y < 10; y++) for(let x = 0; x < 2; x++){ c.fillStyle = (x + y) % 2 ? "#fff" : "#111"; c.fillRect(x * 7 - 7, y * 7.6 - 38, 7, 7.6); } c.restore();
      for(const [x, y, r] of trees){ c.fillStyle = "#0004"; c.beginPath(); c.arc(x + 4, y + 5, r, 0, 7); c.fill(); c.fillStyle = "#14532d"; c.beginPath(); c.arc(x, y, r, 0, 7); c.fill(); c.fillStyle = "#1f7a42"; c.beginPath(); c.arc(x - r * .25, y - r * .3, r * .55, 0, 7); c.fill(); }
      for(const k of Object.values(cars)){
        c.save(); c.translate(k.x, k.y); c.rotate(k.a); c.fillStyle = "#0005"; rrect(c, -13, -6, 30, 16, 5); c.fill();
        c.fillStyle = "#111"; for(const [x, y] of [[-10, -10], [6, -10], [-10, 7], [6, 7]]) c.fillRect(x, y, 7, 3);
        c.fillStyle = GCOL[k.i % 4]; rrect(c, -15, -8, 31, 16, 5); c.fill(); c.fillStyle = "#0b1620"; rrect(c, -2, -6, 8, 12, 2); c.fill(); c.fillStyle = "#ffffffb0"; c.fillRect(-13, -2, 9, 4); c.fillStyle = "#fff6b0"; c.fillRect(14, -6, 3, 4); c.fillRect(14, 2, 3, 4); c.restore();
        gText(c, k.n === me ? "Bạn" : k.n, k.x, k.y - 21, 12);
      }
      if(phase === "count"){ const left = Math.ceil((go - performance.now() - 400) / 1000); gText(c, left > 0 ? String(left) : "ĐI!", GW / 2, GH / 2, 130, "#fff"); }
      const rank = Object.values(cars).sort((a, b) => (a.done || 1e9) - (b.done || 1e9) || b.prog - a.prog), m = cars[me];
      if(m && phase !== "wait"){ gText(c, "Hạng " + (rank.indexOf(m) + 1) + "/" + rank.length, 20, 28, 24, "#fff", "left"); gText(c, clock.toFixed(1) + "s", GW - 20, 28, 22, "#fff", "right"); if(m.prog < -20 && m.v > 60 && phase === "run") gText(c, "Ngược chiều!", GW / 2, 60, 26, "#ff7b88"); }
      if(phase === "run" && left() !== null) gText(c, "Còn " + left() + "s để về đích", GW / 2, 28, 22, "#ffd75e");
      if(phase === "end") order.forEach((n, i) => gText(c, (i + 1) + ". " + n + "  " + cars[n].done.toFixed(1) + "s", GW / 2, 220 + i * 40, 28, i ? "#fff" : "#ffd75e"));
    }
  };
}

// ================= BẮN CÁ =================
function Fish(){
  const KIND = [["🐟", 38, 1, 2, 105], ["🐠", 42, 2, 4, 90], ["🐡", 48, 3, 7, 75], ["🐙", 58, 5, 12, 60], ["🐢", 62, 7, 18, 48], ["🦈", 86, 12, 35, 85], ["🐋", 120, 22, 70, 42]];      // hình, cỡ, máu, điểm, tốc độ
  const PICK = [0, 0, 0, 0, 1, 1, 1, 2, 2, 3, 3, 4, 5], LEN = 90;
  let list = [], hp = {}, dead = new Set(), score = {}, phase = "wait", t0 = 0, bullets = [], pops = [], cool = 0, angle = {}, names = [], seed = 1;
  const bubbles = Array.from({length: 26}, (_, i) => [i * 39 + 10, (i * 137) % GH, 2 + i % 5]);
  function plan(sd){
    seed = sd; const r = rnd(sd); list = [];
    for(let i = 0, t = -6; t < LEN; i++, t += .34 + r() * .3){ const big = i % 45 === 44, k = KIND[big ? 6 : PICK[Math.floor(r() * PICK.length)]]; list.push({id: i, k, t, d: r() < .5 ? 1 : -1, y: 60 + r() * 330, amp: 10 + r() * 34, w: .8 + r() * 1.6, ph: r() * 6, v: k[4] * (.8 + r() * .5)}); }
    hp = {}; list.forEach(f => { hp[f.id] = f.k[2]; });
  }
  const pos = (f, t) => { const s = -90 + f.v * (t - f.t); return {x: f.d > 0 ? s : GW - s, y: f.y + Math.sin((t - f.t) * f.w + f.ph) * f.amp}; };
  const live = t => list.filter(f => !dead.has(f.id) && t >= f.t && f.v * (t - f.t) < GW + 180);
  const now = () => (performance.now() - t0) / 1000;
  const gun = n => { const i = Math.max(0, names.indexOf(n)); return {x: GW * (i + 1) / (names.length + 1), y: GH - 16}; };
  function begin(m){ names = m.names; plan(m.seed); dead = new Set(m.dead || []); score = m.score || Object.fromEntries(names.map(n => [n, 0])); t0 = performance.now() - (m.at || 0) * 1000; phase = "run"; bullets = []; gNote("Bắt đầu săn cá!"); gBar(); }
  function kill(id, by){ if(dead.has(id)) return; dead.add(id); const f = list[id]; if(!f) return; score[by] = (score[by] || 0) + f.k[3]; const p = pos(f, now()); pops.push({x: p.x, y: p.y, a: 0, s: "+" + f.k[3], c: GCOL[Math.max(0, names.indexOf(by)) % 4]}); sfx(by === me ? 760 : 420, .12, "sine", .1); gBar(); }
  function claim(ids, by){ for(const id of ids.slice(0, 12)){ if(dead.has(id) || !(id in hp)) continue; if(--hp[id] <= 0){ gSend({t: "kill", id, by}); kill(id, by); } } }
  plan(3); names = seats(); names.forEach(n => { score[n] = 0; }); t0 = performance.now(); setTimeout(() => { if(G) gNote(isHost() ? "Bấm Bắt đầu khi mọi người đã vào" : "Chờ chủ phòng bắt đầu", true); }, 50);
  const top = () => Object.entries(score).sort((a, b) => b[1] - a[1]);
  function over(){ phase = "end"; const [w, x] = top(); gNote(x && x[1] === w[1] ? "Hòa nhau, " + w[1] + " điểm!" : "🏆 " + w[0] + " thắng với " + w[1] + " điểm!", true); sfx(880, .4, "sine", .12); gBar(); }
  return {
    names: () => names, score: n => score[n] || 0,
    button: () => isHost() && phase !== "run" ? (phase === "end" ? "Chơi lại" : "Bắt đầu") : null,
    begin(){ const m = {t: "round", seed: Math.floor(Math.random() * 1e9), names: seats()}; gSend(m); begin(m); },
    seats(){ if(phase !== "run"){ names = seats(); names.forEach(n => { score[n] = score[n] || 0; }); } },
    joined(n){ if(phase === "run"){ if(!names.includes(n) && names.length < 4) names.push(n); score[n] = score[n] || 0; gSend({t: "round", seed, names, dead: [...dead], score, at: now()}); gBar(); } },
    got(from, m){
      if(m.t === "round" && from === gHost()) begin(m);
      else if(m.t === "hit" && isHost() && phase === "run" && Array.isArray(m.ids)) claim(m.ids, from);
      else if(m.t === "kill" && from === gHost()) kill(m.id, m.by);
      else if(m.t === "over" && from === gHost() && m.score){ score = m.score; over(); }      // điểm cuối lấy theo máy chủ phòng
      else if(m.t === "shot"){ const p = gun(from); angle[from] = m.a; bullets.push({x: p.x, y: p.y, a: m.a, by: from}); }
    },
    move(p){ const q = gun(me); angle[me] = Math.atan2(p.y - q.y, p.x - q.x); },
    down(p){ this.move(p); },
    step(dt){
      cool -= dt; const t = now();
      if(phase === "run"){
        if(G.mouse && cool <= 0){ const p = gun(me), a = clamp(Math.atan2(G.mouse.y - p.y, G.mouse.x - p.x), -Math.PI + .12, -.12); angle[me] = a; bullets.push({x: p.x, y: p.y, a, by: me}); gSend({t: "shot", a}, true); cool = .2; sfx(520, .04, "square", .025); }
        if(t >= LEN + (isHost() ? 0 : 2)){ if(isHost()) gSend({t: "over", score}); over(); }
      }
      const fish = live(t);
      bullets = bullets.filter(b => {
        b.x += Math.cos(b.a) * 720 * dt; b.y += Math.sin(b.a) * 720 * dt;
        if(b.x < -20 || b.x > GW + 20 || b.y < -20 || b.y > GH + 20) return false;
        if(!fish.some(f => { const p = pos(f, t); return Math.hypot(p.x - b.x, (p.y - b.y) * 1.3) < f.k[1] * .5; })) return true;
        pops.push({x: b.x, y: b.y, a: 0, net: true, c: GCOL[Math.max(0, names.indexOf(b.by)) % 4]});
        if(b.by === me && phase === "run"){ const ids = fish.filter(f => { const p = pos(f, t); return Math.hypot(p.x - b.x, p.y - b.y) < 34 + f.k[1] * .4; }).map(f => f.id); if(isHost()) claim(ids, me); else gSend({t: "hit", ids}, false, gHost()); }
        return false;
      });
      pops = pops.filter(p => (p.a += dt) < (p.net ? .35 : 1));
    },
    draw(c, time){
      const g = c.createLinearGradient(0, 0, 0, GH); g.addColorStop(0, "#1c8fc4"); g.addColorStop(.6, "#0b4f86"); g.addColorStop(1, "#062a4d"); c.fillStyle = g; c.fillRect(0, 0, GW, GH);
      c.fillStyle = "#ffffff0d"; for(let i = 0; i < 6; i++){ const x = i * 190 + Math.sin(time * .3 + i) * 30; c.beginPath(); c.moveTo(x, 0); c.lineTo(x + 60, 0); c.lineTo(x - 60, GH); c.lineTo(x - 170, GH); c.fill(); }
      c.fillStyle = "#ffffff30"; for(const [x, y, r] of bubbles){ const yy = GH - ((y + time * (14 + r * 6)) % (GH + 20)); c.beginPath(); c.arc(x + Math.sin(time + x) * 6, yy, r, 0, 7); c.fill(); }
      c.fillStyle = "#c9a56a"; c.beginPath(); c.moveTo(0, GH); for(let x = 0; x <= GW; x += 40) c.lineTo(x, GH - 26 - Math.sin(x * .02) * 9); c.lineTo(GW, GH); c.fill();
      const t = now();
      for(const f of live(t)){ const p = pos(f, t); c.save(); c.translate(p.x, p.y); c.scale(f.d > 0 ? -1 : 1, 1); c.font = f.k[1] + "px sans-serif"; c.textAlign = "center"; c.textBaseline = "middle"; c.fillStyle = "#000"; c.fillText(f.k[0], 0, 0); c.restore(); }
      for(const b of bullets){ c.fillStyle = GCOL[Math.max(0, names.indexOf(b.by)) % 4]; c.beginPath(); c.arc(b.x, b.y, 6, 0, 7); c.fill(); c.fillStyle = "#fff"; c.beginPath(); c.arc(b.x, b.y, 2.6, 0, 7); c.fill(); }
      for(const p of pops){ if(p.net){ c.globalAlpha = 1 - p.a / .35; c.strokeStyle = p.c; c.lineWidth = 3; for(const r of [18, 32]){ c.beginPath(); c.arc(p.x, p.y, r + p.a * 60, 0, 7); c.stroke(); } c.globalAlpha = 1; } else { c.globalAlpha = 1 - p.a; gText(c, p.s, p.x, p.y - p.a * 50, 32, p.c); c.globalAlpha = 1; } }
      names.forEach((n, i) => { const p = gun(n), a = n in angle ? angle[n] : -Math.PI / 2; c.save(); c.translate(p.x, p.y); c.rotate(a); c.fillStyle = "#e8edf2"; rrect(c, 0, -9, 52, 18, 7); c.fill(); c.fillStyle = GCOL[i % 4]; rrect(c, 38, -11, 12, 22, 4); c.fill(); c.restore(); c.fillStyle = GCOL[i % 4]; c.beginPath(); c.arc(p.x, p.y, 23, 0, 7); c.fill(); c.fillStyle = "#0b1a28"; c.beginPath(); c.arc(p.x, p.y, 13, 0, 7); c.fill(); gText(c, (n === me ? "Bạn" : n) + " · " + (score[n] || 0), p.x, GH - 56, 15); });
      if(phase === "run") gText(c, Math.max(0, Math.ceil(LEN - t)) + "s", GW / 2, 28, 28);
      if(phase === "end") top().forEach(([n, v], i) => gText(c, (i + 1) + ". " + n + "  " + v + " điểm", GW / 2, 200 + i * 42, 30, i ? "#fff" : "#ffd75e"));
    }
  };
}

// ================= ĐẤU VÕ =================
function Fight(){
  const FLOOR = 470, BOT = "Máy", MOVE = {a: {n: "a", dur: .27, on: .07, off: .17, reach: 66, d: 6, k: 170}, b: {n: "b", dur: .42, on: .13, off: .27, reach: 88, d: 10, k: 300}, c: {n: "c", dur: .5, on: .2, off: .21, d: 14, k: 340}};
  let F = {}, names = [], wins = {}, phase = "wait", tEnd = 0, tNext = 0, balls = [], sparks = [], sent = 0, brain = 0, shake = 0, msg = "";
  const pair = () => { const q = seats(); return q.length > 1 ? q.slice(0, 2) : [me, BOT]; };
  const spawn = (n, i) => ({n, i, x: i ? 700 : 300, y: FLOOR, vx: 0, vy: 0, f: i ? -1 : 1, act: "", at: 0, did: false, hp: 100, en: 30, bl: false, hurt: 0, walk: 0});
  const local = f => f && (f.n === me || f.n === BOT), opp = f => F[names.find(n => n !== f.n)];
  function setup(keep){ names = pair(); if(!keep) wins = Object.fromEntries(names.map(n => [n, 0])); F = {}; names.forEach((n, i) => { F[n] = spawn(n, i); }); balls = []; }
  function round(m){ if(m){ names = m.names; wins = m.wins; F = {}; names.forEach((n, i) => { F[n] = spawn(n, i); }); balls = []; } phase = "ready"; tNext = performance.now() + 1600; msg = "Hiệp " + (wins[names[0]] + wins[names[1]] + 1); gBar(); }
  function newRound(first){ if(first) setup(); else { F = {}; names.forEach((n, i) => { F[n] = spawn(n, i); }); balls = []; } gSend({t: "round", names, wins}); round(); }
  function lose(name){ if(phase !== "fight") return; phase = "ko"; const w = names.find(n => n !== name); wins[w]++; F[name].act = "ko"; F[name].at = 0; tNext = performance.now() + 2600; msg = wins[w] >= 2 ? "🏆 " + w + " THẮNG!" : "K.O.!"; if(wins[w] >= 2){ gNote("🏆 " + w + " thắng trận!", true); } sfx(140, .5, "sawtooth", .12); shake = .35; gBar(); if(isHost()) gSend({t: "res", n: name, wins}); }
  function draw(){ if(phase !== "fight") return; phase = "ko"; tNext = performance.now() + 2600; msg = "HẾT GIỜ, HÒA!"; }
  function act(f, k){ if(phase !== "fight" || f.act || f.hurt > .12 || (k === "c" && f.en < 40)) return; f.act = k; f.at = 0; f.did = false; if(k === "c") f.en -= 40; sfx(k === "a" ? 340 : 260, .06, "triangle", .08); }
  function damage(f, m){      // chạy ở máy của người bị đánh
    if(phase !== "fight" || f.hp <= 0) return; const guard = f.bl && f.f === -m.dir;
    f.hp = Math.max(0, f.hp - m.d * (guard ? .15 : 1)); f.vx = m.dir * m.k * (guard ? .4 : 1); f.hurt = guard ? .06 : .24; if(!guard){ f.act = ""; if(m.k > 280) f.vy = -230; } f.en = Math.min(100, f.en + 6);
    spark(f.x, f.y - 74, guard); if(f.hp <= 0){ gSend({t: "ko", n: f.n}); lose(f.n); }
  }
  function spark(x, y, guard){ for(let i = 0; i < 9; i++) sparks.push({x, y, vx: (Math.random() - .5) * 420, vy: (Math.random() - .7) * 380, a: 0, c: guard ? "#9fd0ff" : "#ffd75e"}); sfx(guard ? 700 : 170, .08, "square", .07); if(!guard) shake = .12; }
  function strike(f, m){ const o = opp(f), h = {t: "hit", d: m.d, k: m.k, dir: f.f, n: o.n}; f.en = Math.min(100, f.en + m.d * 1.4); if(local(o)) damage(o, h); else { gSend(h); spark(o.x, o.y - 74, o.bl && o.f === -f.f); } }
  function run(f, k, dt){
    const busy = f.act || f.hurt > 0, o = opp(f), ground = f.y >= FLOOR;
    f.bl = !!k.down && ground && !busy; f.hurt = Math.max(0, f.hurt - dt);
    const want = f.hurt > 0 || f.bl || f.act === "c" ? 0 : ((k.right ? 1 : 0) - (k.left ? 1 : 0)) * (f.act ? 170 : 285);      // vừa đi vừa đánh thì chậm hơn
    if(f.hurt <= 0) f.vx = lerp(f.vx, want, Math.min(1, (ground ? 16 : 5) * dt)); else f.vx *= Math.exp(-5 * dt);
    if(k.up && ground && !busy && !f.bl){ f.vy = -760; }
    f.vy += 2050 * dt; f.x += f.vx * dt; f.y += f.vy * dt; if(f.y >= FLOOR){ f.y = FLOOR; f.vy = 0; }
    if(o && !f.act) f.f = o.x >= f.x ? 1 : -1;
    if(o && Math.abs(o.x - f.x) < 44 && Math.abs(o.y - f.y) < 90) f.x += (f.x <= o.x ? -1 : 1) * 150 * dt;
    f.x = clamp(f.x, 40, GW - 40); f.walk += Math.abs(f.vx) * dt * .045; f.en = Math.min(100, f.en + 5 * dt);
    if(f.act && MOVE[f.act]){
      const m = MOVE[f.act]; f.at += dt;
      if(!f.did && f.at >= m.on && f.at <= m.off){
        if(f.act === "c"){ f.did = true; const b = {x: f.x + f.f * 46, y: f.y - 82, d: f.f, by: f.n}; balls.push(b); if(f.n === me) gSend({t: "ball", ...b}); sfx(420, .25, "sawtooth", .07); }
        else if(o && Math.abs(o.x - f.x) < m.reach && (o.x - f.x) * f.f > -12 && Math.abs(o.y - f.y) < 95){ f.did = true; strike(f, m); }
      }
      if(f.at >= m.dur) f.act = "";
    }
  }
  function think(f, dt){      // máy đánh tập
    brain -= dt; const o = opp(f), d = Math.abs(o.x - f.x), k = f.k || (f.k = {}); if(brain > 0) return k;
    brain = .16 + Math.random() * .22; const r = Math.random(); f.k = {};
    if(d > 95){ f.k[o.x > f.x ? "right" : "left"] = r < .85; f.k.up = r > .93; if(d > 260 && f.en >= 40 && r < .3) act(f, "c"); }
    else if(o.act && r < .45) f.k.down = true; else if(r < .75) act(f, r < .42 ? "a" : "b"); else f.k[o.x > f.x ? "left" : "right"] = true;
    return f.k;
  }
  function person(c, f, time){
    const col = GCOL[f.i], dark = f.i ? "#9c2f3d" : "#0c7a35", m = MOVE[f.act], p = m ? clamp(f.at / m.on, 0, 1) * clamp((m.dur - f.at) / (m.dur - m.off), 0, 1) : 0, ko = f.act === "ko" ? Math.min(1, f.at * 2.4) : 0;
    c.fillStyle = "#0006"; c.beginPath(); c.ellipse(f.x, FLOOR + 6, 38, 9, 0, 0, 7); c.fill();
    c.save(); c.translate(f.x, f.y); c.scale(f.f, 1); if(ko){ c.translate(-30 * ko, -8 * ko); c.rotate(-1.45 * ko); } if(f.hurt > .1) c.rotate(-.16);
    const air = f.y < FLOOR - 4, w = Math.abs(f.vx) > 25 && !air ? Math.sin(f.walk * 3) : 0, bob = Math.sin(time * 5 + f.i) * 1.6, crouch = f.bl ? 9 : 0;
    const limb = (x1, y1, x2, y2, x3, y3, wd, color) => { c.strokeStyle = color; c.lineWidth = wd; c.lineCap = c.lineJoin = "round"; c.beginPath(); c.moveTo(x1, y1); c.lineTo(x2, y2); c.lineTo(x3, y3); c.stroke(); };
    const hy = -50 + crouch, sy = -92 + bob + crouch, skin = "#f0c09a", kick = f.act === "b" ? p : 0, hit = f.act === "a" ? p : 0, cast = f.act === "c" ? p : 0;
    limb(-4, hy, -14 + w * 12, hy + 24, -16 + w * 20 - (air ? 8 : 0), air ? hy + 34 : 0, 13, dark);
    if(kick) limb(4, hy, 30 * kick + 6, hy - 4, 84 * kick + 4, hy - 16 * kick, 13, col); else limb(4, hy, 14 - w * 12, hy + 24, 14 - w * 20 + (air ? 6 : 0), air ? hy + 30 : 0, 13, col);
    limb(-6, sy + 6, -16, sy + 24, 6 + cast * 34, sy + 26 - cast * 14, 10, dark);
    c.fillStyle = col; rrect(c, -15, sy - 4, 30, 48, 11); c.fill(); c.fillStyle = "#111"; c.fillRect(-15, hy - 6, 30, 7);
    if(f.bl) limb(6, sy + 6, 22, sy + 10, 17, sy - 20, 11, col); else limb(6, sy + 6, 18 + hit * 14 + cast * 10, sy + 20 - (hit + cast) * 14, 26 + hit * 40 + cast * 20, sy + 12 - hit * 8 - cast * 4, 11, col);
    c.fillStyle = "#fff"; c.beginPath(); c.arc(f.bl ? 17 : 26 + hit * 40 + cast * 20, f.bl ? sy - 22 : sy + 12 - hit * 8 - cast * 4, 8, 0, 7); c.fill();
    c.fillStyle = skin; c.beginPath(); c.arc(3, sy - 20, 15, 0, 7); c.fill(); c.fillStyle = "#1c1210"; c.beginPath(); c.arc(1, sy - 24, 15, Math.PI * .95, Math.PI * 1.95); c.fill(); c.fillStyle = col; c.fillRect(-12, sy - 26, 30, 5); limb(-11, sy - 24, -22, sy - 20 + bob * 2, -30, sy - 25 - bob * 3, 4, col);
    c.fillStyle = "#111"; c.beginPath(); c.arc(10, sy - 17, 2, 0, 7); c.fill(); c.restore();
  }
  setup(); setTimeout(() => { if(G) gNote(isHost() ? (names.includes(BOT) ? "Bấm Bắt đầu để tập với máy, hoặc chờ bạn vào" : "Bấm Bắt đầu") : "Chờ chủ phòng bắt đầu", true); }, 50);
  return {
    pads: [[["left", "◀"], ["right", "▶"], ["up", "Nhảy"]], [["down", "Đỡ"], ["a", "Đấm"], ["b", "Đá"], ["c", "Chưởng"]]],
    names: () => names, score: n => "★".repeat(wins[n] || 0) || "", button: () => isHost() && (phase === "wait" || phase === "end") ? (phase === "end" ? "Đấu lại" : "Bắt đầu") : null,
    begin(){ newRound(true); gNote(""); }, seats(){ const q = pair(); if(q.join() !== names.join()){ setup(); phase = "wait"; msg = ""; gNote(isHost() ? "Bấm Bắt đầu" : "Chờ chủ phòng bắt đầu", true); gBar(); } },
    press(k){ if(MOVE[k] && F[me]) act(F[me], k); },
    got(from, m){
      const f = F[from];
      if(m.t === "round" && from === gHost()){ round(m); gNote(""); }
      else if(m.t === "s" && f) f.to = m;
      else if(m.t === "hit" && m.n === me && F[me]) damage(F[me], {d: clamp(+m.d || 0, 0, 14), k: clamp(+m.k || 0, 0, 340), dir: m.dir > 0 ? 1 : -1});
      else if(m.t === "ball" && f) balls.push({x: m.x, y: m.y, d: m.d > 0 ? 1 : -1, by: from});
      else if(m.t === "ko" && m.n === from && f){ f.hp = 0; lose(from); }
      else if(m.t === "res" && from === gHost() && F[m.n] && m.wins){      // cùng gục một lúc: theo kết quả của chủ phòng
        if(phase === "fight") lose(m.n);
        if(names.some(n => wins[n] !== m.wins[n])){
          wins = m.wins; names.forEach(n => { F[n].act = n === m.n ? "ko" : ""; F[n].at = 0; });
          const w = names.find(n => n !== m.n); msg = wins[w] >= 2 ? "🏆 " + w + " THẮNG!" : "K.O.!"; gNote(wins[w] >= 2 ? "🏆 " + w + " thắng trận!" : "", true); gBar();
        }
      }
      else if(m.t === "time" && from === gHost()){ if(F[m.n]) lose(m.n); else draw(); }
    },
    step(dt, time){
      const t = performance.now(); shake = Math.max(0, shake - dt); sparks = sparks.filter(s => { s.vy += 900 * dt; s.x += s.vx * dt; s.y += s.vy * dt; return (s.a += dt) < .4; });
      if(phase === "ready" && t > tNext){ phase = "fight"; tEnd = t + 60000; msg = ""; sfx(880, .2, "sine", .12); }
      if(phase === "ko" && t > tNext){ if(Math.max(...Object.values(wins)) >= 2){ phase = "end"; gBar(); } else if(isHost()) newRound(false); else tNext = t + 1e9; }
      for(const f of Object.values(F)){
        if(f.act === "ko"){ f.at += dt; continue; }
        if(f.n === me) run(f, phase === "fight" ? G.keys : {}, dt); else if(f.n === BOT) run(f, phase === "fight" ? think(f, dt) : {}, dt);
        else if(f.to){ const m = f.to, k = Math.min(1, 16 * dt); f.x = lerp(f.x, m.x, k); f.y = lerp(f.y, m.y, k); f.walk += Math.abs(m.vx) * dt * .045; if(f.act !== m.a) f.at = m.at; else f.at += dt; Object.assign(f, {vx: m.vx, f: m.f, act: m.a, hp: m.hp, en: m.en, bl: m.b, hurt: m.h}); }
      }
      balls = balls.filter(b => {
        b.x += b.d * 540 * dt; if(b.x < -30 || b.x > GW + 30) return false;
        const v = F[names.find(n => n !== b.by)]; if(!v || phase !== "fight" || Math.abs(v.x - b.x) > 30 || b.y < v.y - 128 || b.y > v.y + 6) return true;
        if(local(v)) damage(v, {d: MOVE.c.d, k: MOVE.c.k, dir: b.d}); else spark(b.x, b.y, v.bl); return false;
      });
      if(phase === "fight" && isHost() && t > tEnd){ const [a, b] = names.map(n => F[n]); if(a.hp === b.hp){ gSend({t: "time", n: ""}); draw(); } else { const n = a.hp < b.hp ? a.n : b.n; gSend({t: "time", n}); lose(n); } }
      const f = F[me]; if(f && t - sent > 45){ sent = t; gSend({t: "s", x: f.x, y: f.y, vx: f.vx, f: f.f, a: f.act, at: f.at, hp: f.hp, en: f.en, b: f.bl, h: f.hurt}, true); }
    },
    draw(c, time){
      c.save(); if(shake > 0) c.translate((Math.random() - .5) * 12, (Math.random() - .5) * 8);
      const g = c.createLinearGradient(0, 0, 0, GH); g.addColorStop(0, "#241046"); g.addColorStop(.55, "#b0405f"); g.addColorStop(.84, "#f0955a"); c.fillStyle = g; c.fillRect(-20, -20, GW + 40, GH + 40);
      c.fillStyle = "#ffd98a"; c.beginPath(); c.arc(500, 300, 92, 0, 7); c.fill(); c.fillStyle = "#3a1a45"; c.beginPath(); c.moveTo(-20, 420); for(const [x, y] of [[90, 330], [210, 395], [340, 300], [480, 385], [640, 315], [790, 390], [900, 325], [1020, 400]]) c.lineTo(x, y); c.lineTo(1020, 480); c.lineTo(-20, 480); c.fill();
      c.fillStyle = "#1d0f24"; for(const x of [110, 850]){ c.fillRect(x, 330, 9, 130); c.fillRect(x + 62, 330, 9, 130); c.beginPath(); c.moveTo(x - 24, 334); c.quadraticCurveTo(x + 35, 306, x + 95, 334); c.lineTo(x + 86, 318); c.lineTo(x - 15, 318); c.fill(); }
      const fl = c.createLinearGradient(0, 455, 0, GH); fl.addColorStop(0, "#5a3626"); fl.addColorStop(1, "#27140d"); c.fillStyle = fl; c.fillRect(-20, 455, GW + 40, 130); c.strokeStyle = "#0004"; c.lineWidth = 2; for(let x = -100; x < 1100; x += 80){ c.beginPath(); c.moveTo(500 + (x - 500) * .8, 455); c.lineTo(500 + (x - 500) * 1.3, GH); c.stroke(); }
      for(const f of Object.values(F).sort((a, b) => !!a.act - !!b.act)) person(c, f, time);
      for(const b of balls){ const r = c.createRadialGradient(b.x, b.y, 2, b.x, b.y, 26); r.addColorStop(0, "#fff"); r.addColorStop(.4, GCOL[names.indexOf(b.by)] || "#fff"); r.addColorStop(1, "#0000"); c.fillStyle = r; c.beginPath(); c.arc(b.x, b.y, 26, 0, 7); c.fill(); }
      for(const s of sparks){ c.globalAlpha = 1 - s.a / .4; c.fillStyle = s.c; c.fillRect(s.x, s.y, 5, 5); } c.globalAlpha = 1; c.restore();
      names.forEach((n, i) => { const f = F[n]; if(!f) return; const x = i ? 560 : 40, w = 400; c.fillStyle = "#000a"; rrect(c, x - 4, 22, w + 8, 28, 8); c.fill(); c.fillStyle = f.hp > 30 ? GCOL[i] : "#ffb300"; const hw = w * f.hp / 100; rrect(c, i ? x + w - hw : x, 26, hw, 20, 5); c.fill(); c.fillStyle = "#000a"; rrect(c, i ? x + w - 206 : x - 4, 53, 210, 12, 6); c.fill(); c.fillStyle = f.en >= 40 ? "#6fd3ff" : "#4b7f99"; const ew = 202 * f.en / 100; rrect(c, i ? x + w - ew : x, 56, ew, 6, 3); c.fill(); gText(c, (n === me ? "Bạn" : n) + "  " + "★".repeat(wins[n] || 0), i ? x + w : x, 82, 18, "#fff", i ? "right" : "left"); });
      if(phase === "fight") gText(c, String(Math.max(0, Math.ceil((tEnd - performance.now()) / 1000))), GW / 2, 38, 34); if(msg) gText(c, msg, GW / 2, 220, Math.min(66, 1300 / msg.length), "#ffe08a");
    }
  };
}

// ================= TIẾN LÊN =================
function Cards(){
  const RANK = "3 4 5 6 7 8 9 10 J Q K A 2".split(" "), SUIT = ["♠", "♣", "♦", "♥"];
  let v = null, here = [], pick = new Set(), timer, busy = false, bots = 0, shown = "";
  const card = (c, on) => { const b = document.createElement(on ? "button" : "span"); b.className = "pc" + (c % 4 > 1 ? " red" : "") + (on && pick.has(c) ? " up" : ""); b.append(el("b", RANK[c >> 2]), el("i", SUIT[c % 4])); if(on){ b.type = "button"; b.setAttribute("aria-label", RANK[c >> 2] + SUIT[c % 4]); b.onclick = () => { if(pick.has(c)) pick.delete(c); else pick.add(c); render(); }; } return b; };
  const btn = (label, fn, cls) => { const b = el("button", label, cls || ""); b.type = "button"; b.disabled = busy; b.onclick = fn; return b; };
  async function act(a, more){ if(busy) return; busy = true; try { const r = await api("/api/game/cards", {room: G.id, act: a, ...more}); if(!G) return; pick.clear(); v = r.game; sfx(a === "pass" ? 260 : 540, .08, "triangle", .1); } catch(err) { gNote(err.message); } busy = false; shown = ""; if(G) render(); }
  async function load(){
    const g = G; if(!g) return;
    try { const r = await api("/api/game/cards?room=" + g.id); if(G !== g) return; const was = v && v.turn; here = r.here; v = r.game; if(v && !v.over && v.turn === me && was !== me) sfx(700, .15, "sine", .12); render(); } catch(e) { if(e.status === 404 && G === g && v){ quitGame(); return; } }
    if(G === g) timer = setTimeout(load, 1000);
  }
  function render(){
    const box = $("gmCards"), state = JSON.stringify([v, here, [...pick], busy, bots]); if(state === shown) return; shown = state; gBar();
    const kids = [];
    if(!v || v.over){
      const d = document.createElement("div"); d.className = "clobby";
      if(v){ d.append(el("h3", "🏆 " + v.players.find(p => p.place === 1).name + " về nhất!")); for(const p of [...v.players].sort((a, b) => a.place - b.place)) d.append(el("p", p.place + ". " + p.name + " · tổng " + p.score + " điểm")); }
      else d.append(el("h3", "Bàn Tiến lên"), el("p", "Đang có: " + (here.join(", ") || me)));
      const room = 4 - Math.max(1, here.length), row = document.createElement("div"); row.className = "crow"; bots = clamp(bots, here.length < 2 ? 1 : 0, room);
      if(room > 0){ row.append(btn("−", () => { bots--; render(); }, "ghost"), el("span", bots + " máy chơi cùng"), btn("+", () => { bots++; render(); }, "ghost")); d.append(row); }
      d.append(btn(v ? "Chơi ván nữa" : "Chia bài", () => act("start", {bots}), "big")); kids.push(d);
    } else {
      const i = Math.max(0, v.players.findIndex(p => p.name === me)), seat = document.createElement("div"); seat.className = "cseats";
      for(let k = 1; k < v.players.length; k++){ const p = v.players[(i + k) % v.players.length], s = document.createElement("div"); s.className = "cseat" + (v.turn === p.name ? " on" : "") + (p.passed ? " off" : ""); const fan = document.createElement("div"); fan.className = "cfan"; fan.append(...Array.from({length: Math.min(13, p.count)}, () => el("i", ""))); s.append(avatar(p.name), el("b", p.name), el("small", p.place ? "Hạng " + p.place : p.passed ? "Bỏ lượt" : p.count + " lá"), fan); seat.append(s); }
      const mid = document.createElement("div"); mid.className = "ctable"; const row = document.createElement("div"); row.className = "crow"; row.append(...v.table.map(c => card(c)));
      mid.append(el("p", v.table.length ? v.note : (v.turn === me ? "Bạn được đi đầu" : v.turn + " đi đầu")), row, el("small", v.turn === me ? "Tới lượt bạn · còn " + v.left + "s" : "Đang chờ " + v.turn, v.turn === me ? "you" : ""));
      const acts = document.createElement("div"); acts.className = "crow"; const my = v.turn === me;
      const a = btn("Đánh", () => act("play", {cards: [...pick]}), "big"), b = btn("Bỏ lượt", () => act("pass"), "ghost"), c = btn("Bỏ chọn", () => { pick.clear(); render(); }, "ghost"); a.disabled = busy || !my || !pick.size; b.disabled = busy || !my || !v.table.length; c.disabled = !pick.size;
      const hand = document.createElement("div"); hand.className = "chand"; for(const x of [...pick]) if(!v.hand.includes(x)) pick.delete(x); hand.append(...v.hand.map(x => card(x, true)));
      kids.push(seat, mid); if(v.players[i].name === me){ if(v.hand.length) kids.push(acts, hand); else kids.push(el("p", "Bạn đã hết bài, chờ mọi người đánh xong", "cwait")); acts.append(b, c, a); } else kids.push(el("p", "Ván đang chơi, bạn sẽ vào ván sau", "cwait"));
    }
    box.replaceChildren(...kids);
  }
  setTimeout(() => { if(G){ load(); render(); } }, 0);
  return {names: () => v && !v.over ? v.players.map(p => p.name) : seats(), active: n => v && !v.over && v.turn === n, score: n => { const p = v && v.players.find(x => x.name === n); return p ? p.score + " điểm" : ""; }, got(){}, seats: render, step(){}, draw(){}, stop(){ clearTimeout(timer); }};
}
