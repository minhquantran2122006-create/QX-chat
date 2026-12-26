"use strict";
// ---------- Soát lỗi văn bản hành chính (chính tả, viết hoa, thể thức theo Nghị định 30/2020/NĐ-CP) ----------
const VB_GROUPS = {"chinh-ta": "Chính tả", "viet-hoa": "Viết hoa", "the-thuc": "Thể thức", ai: "AI gợi ý"};
const vbLooksOfficial = t => t.length >= 120 && [/C[ỘộÔô]NG H\S+ X\S+ H[ỘộÔôỐố]I/i, /Kính gửi/i, /(^|\n)\s*Căn cứ /i, /Nơi nhận/i, /\/(QĐ|TB|KH|BC|TTr|CT|NQ|HD|BB|CTr)-/, /(^|\n)\s*Điều \d+\./].filter(r => r.test(t)).length >= 1;
let V = null, vbTextOk = "";
const vbAutoOn = () => { try { return localStorage.getItem("vbAuto") !== "0"; } catch(e){ return true; } };

const vbQuery = src => {
  const q = new URLSearchParams();
  if(src.file) q.set("file", src.file);
  if(src.name) q.set("name", src.name);
  if(src.text !== undefined) q.set("text", "1");
  return q;
};
// Gọi máy chủ sửa văn bản: out = "preview" (từng đoạn) hoặc "file" (tệp .docx đã sửa)
async function vbFixCall(src, want, out){
  const q = vbQuery(src), json = new TextEncoder().encode(JSON.stringify(want)), head = new Uint8Array(4);
  new DataView(head.buffer).setUint32(0, json.length); q.set("out", out);
  const res = await fetch("/api/fix-doc?" + q, {method: "POST", headers: {"X-Token": token || ""}, body: new Blob([head, json, src.file ? "" : src.text !== undefined ? src.text : src.blob])});
  if(res.ok && out === "file") return res.blob();
  const data = await res.json().catch(() => ({}));
  if(!res.ok){ if(res.status === 401) logout(); throw new Error(data.error || "Không sửa được, hãy thử lại"); }
  return data;
}
async function vbCall(src, ai){
  const q = vbQuery(src);
  if(ai) q.set("ai", "1");
  const res = await fetch("/api/check-doc?" + q, {method: "POST", headers: {"X-Token": token || ""}, body: src.file ? "" : src.text !== undefined ? src.text : src.blob});
  const data = await res.json().catch(() => ({}));
  if(!res.ok){ if(res.status === 401) logout(); throw new Error(data.error || "Không soát được, hãy thử lại"); }
  return data;
}
const vbCount = (r, level) => r.loi.filter(x => !level || x.muc === level).reduce((n, x) => n + x.so, 0);
const vbSay = r => {
  const a = vbCount(r, "loi"), b = vbCount(r, "xem");
  return !a && !b ? "Không thấy lỗi" : [a ? a + " lỗi" : "", b ? b + " chỗ nên xem lại" : ""].filter(Boolean).join(", ");
};

// Chọn tệp Word để gửi: soát luôn trong lúc người dùng gõ tiếp
function vbWatch(p){
  if(!/\.docx?$/i.test(p.name) || p.size > 20 * 1024 * 1024 || !vbAutoOn()) return;
  p.vb = {wait: true};
  p.vb.done = vbCall({blob: p.blob, name: p.name}).then(r => { p.vb.res = r; }, e => { p.vb.err = e.message; }).then(() => { p.vb.wait = false; if(pending.includes(p)) renderPending(); });
}
function vbBadge(p){
  const v = p.vb, b = el("button", v.wait ? "Đang soát lỗi…" : v.err ? "Chưa soát được" : vbSay(v.res), "vbB");
  b.type = "button";
  if(v.err) b.title = v.err;
  if(v.res){ b.classList.add(vbCount(v.res, "loi") ? "bad" : v.res.loi.length ? "warn" : "ok"); b.onclick = () => vbShow({blob: p.blob, name: p.name}, v.res, {p}); }
  else b.disabled = true;
  return b;
}
function vbLinks(m){
  const box = document.createElement("div"); box.className = "vbLs";
  const add = (label, wait, fn) => {
    const b = el("button", label, "vbL"); b.type = "button";
    b.onclick = async () => { b.disabled = true; b.textContent = wait; try { await fn(); } catch(e) { alert(e.message); } b.disabled = false; b.textContent = label; };
    box.append(b);
  };
  const src = {file: m.file, name: m.fname};
  add("Soát lỗi văn bản", "Đang soát…", async () => vbShow(src, await vbCall(src), null, m));
  if(/\.docx$/i.test(m.fname)) add("Sửa và gửi lại", "Đang mở…", async () => {
    const res = await vbCall(src); vbShow(src, res, null, m);
    V.on = new Set(); try { await vbEditor(true); } catch(e) { vbClose(); throw e; }
  });
  return box;
}
// Chặn trước khi gửi: true = gửi luôn, false = đã mở bảng lỗi cho người dùng xem
async function vbGate(files, text){
  for(const p of files){
    if(!p.vb || p.vbOk) continue;
    if(p.vb.wait) await Promise.race([p.vb.done, new Promise(r => setTimeout(r, 12000))]);
    const r = p.vb.res;
    if(r && (r.hanh_chinh && r.loi.length || r.mat)){ vbShow({blob: p.blob, name: p.name}, r, {p}); return false; }
  }
  if(text && text !== vbTextOk && vbAutoOn() && vbLooksOfficial(text)){
    const r = await vbCall({text}).catch(() => null);
    if(r && (vbCount(r, "loi") || r.mat)){ vbShow({text}, r, {text}); return false; }
  }
  return true;
}

function vbOpen(){
  V = null; $("vbTitle").textContent = "Soát lỗi văn bản hành chính";
  $("vbIn").hidden = false; $("vbOut").hidden = $("vbEd").hidden = true; $("vbForm").classList.remove("wide"); $("vbMsg").textContent = ""; $("vbText").value = "";
  $("vbAuto").checked = vbAutoOn(); $("vbAutoL").hidden = false; $("vb").hidden = false;
}
function vbShow(src, res, send, msg){
  V = {src, res, send: send || null, msg: msg || null, tab: "", to: other};
  V.on = new Set(res.loi.map((x, k) => x.tu_sua && x.muc === "loi" ? k : -1).filter(k => k >= 0));      // lỗi chắc chắn: chọn sẵn; chỗ nên xem: để người dùng tự chọn
  vbResults();
}
const vbCanEdit = () => V.src.text !== undefined || /\.docx$/i.test(V.src.name || "");
function vbResults(){
  $("vbIn").hidden = $("vbEd").hidden = true; $("vbOut").hidden = false; $("vbForm").classList.remove("wide"); $("vbAutoL").hidden = false; $("vbTitle").textContent = "Soát lỗi văn bản hành chính"; $("vbMsg").textContent = ""; $("vbAuto").checked = vbAutoOn();
  $("vb").hidden = false; vbDraw(); $("vb").scrollTop = 0;
}
function vbDraw(){
  const r = V.res, gate = !!V.send;
  $("vbSum").replaceChildren(el("b", vbSay(r)), el("span", (r.loai || (r.hanh_chinh ? "Văn bản hành chính" : "Chỉ soát chính tả và viết hoa")) + " · " + r.so_chu.toLocaleString("vi-VN") + " chữ"));
  $("vbSum").className = vbCount(r, "loi") ? "bad" : r.loi.length ? "warn" : "ok";
  const notes = r.ghi_chu.map(t => el("p", t));
  if(!vbCanEdit() && r.loi.length) notes.push(el("p", "App chỉ sửa được tệp .docx. Hãy mở tệp này bằng Word, chọn Lưu thành .docx rồi gửi lại."));
  if(r.mat) notes.unshift(el("p", "Văn bản có dấu chỉ mức độ mật. Không gửi tài liệu bí mật nhà nước qua ứng dụng nhắn tin.", "bad"));
  $("vbNotes").replaceChildren(...notes);
  const used = Object.keys(VB_GROUPS).filter(g => r.loi.some(x => x.nhom === g));
  $("vbTabs").hidden = used.length < 2;
  $("vbTabs").replaceChildren(...["", ...used].map(g => {
    const b = el("button", (g ? VB_GROUPS[g] : "Tất cả") + " " + r.loi.filter(x => !g || x.nhom === g).reduce((n, x) => n + x.so, 0), "ghost sm" + (V.tab === g ? " on" : ""));
    b.type = "button"; b.setAttribute("aria-pressed", V.tab === g); b.onclick = () => { V.tab = g; vbDraw(); };
    return b;
  }));
  $("vbList").replaceChildren(...used.flatMap(g => r.loi.filter(x => x.nhom === g && (!V.tab || V.tab === g))).map(x => {
    const at = r.loi.indexOf(x);
    const d = document.createElement("div"); d.className = "vbI " + (x.muc === "loi" ? "bad" : "warn");
    const top = el("small", (x.muc === "loi" ? "Lỗi" : "Nên xem") + " · " + VB_GROUPS[x.nhom] + (x.so > 1 ? " · " + x.so + " chỗ" : ""), "k");
    if(x.tu_sua && vbCanEdit()){
      const l = document.createElement("label"), c = document.createElement("input"); l.className = "pickL"; c.type = "checkbox"; c.checked = V.on.has(at);
      c.onchange = () => { c.checked ? V.on.add(at) : V.on.delete(at); vbPicked(); };
      l.append(c, "Tự sửa"); top.append(l);
    }
    d.append(top);
    if(x.nhom === "the-thuc") d.append(el("p", x.ly_do));
    if(x.sai){ const q = document.createElement("p"); q.className = "q"; q.append(x.truoc, el("mark", x.sai), x.sau); d.append(q); }
    if(x.dung){ const f = document.createElement("p"); f.className = "f"; f.append("Sửa thành: ", el("b", x.dung.trim())); d.append(f); }
    const why = [x.nhom === "the-thuc" ? "" : x.ly_do[0].toUpperCase() + x.ly_do.slice(1), x.can_cu].filter(Boolean).join(" · ");
    if(why) d.append(el("small", why));
    return d;
  }));
  $("vbSend").hidden = !gate; $("vbEdit").hidden = !vbCanEdit(); $("vbActs").hidden = !gate && !vbCanEdit();
  $("vbEdit").textContent = gate ? "Sửa rồi gửi" : "Sửa và gửi lại"; vbPicked();
  $("vbCopy").hidden = !r.loi.length; $("vbAI").hidden = !(r.ai || []).length || r.mat || V.aiDone;
}
function vbPicked(){
  const can = V.res.loi.filter(x => x.tu_sua).length;
  $("vbPickd").hidden = !vbCanEdit() || !can;
  $("vbPickd").textContent = "App sẽ tự sửa " + V.on.size + "/" + can + " lỗi đang chọn. Bạn xem lại và sửa thêm trước khi gửi.";
}

// ---------- Chỉnh sửa rồi gửi lại ----------
const vbFit = t => { t.style.height = "auto"; t.style.height = t.scrollHeight + "px"; };
async function vbEditor(direct){
  const now = V, want = {ids: [...now.on]};
  const r = await vbFixCall(now.src, want, "preview");
  if(V !== now) return;
  now.doan = r.doan || [{i: 0, cu: now.src.text, moi: r.text, can: "left"}]; now.direct = !!direct;
  for(const p of now.doan) p.goc = p.moi;      // chữ sau khi tự sửa, để biết người dùng có sửa tay thêm không
  $("vbOut").hidden = true; $("vbEd").hidden = false; $("vbForm").classList.add("wide"); $("vbAutoL").hidden = true;
  const fixed = [...now.on].reduce((n, k) => n + now.res.loi[k].so, 0), left = r.con || now.res.loi.filter((x, k) => !now.on.has(k));
  $("vbTitle").textContent = "Chỉnh sửa và gửi lại"; $("vbBack").hidden = now.direct;
  $("vbEdSum").replaceChildren(...(fixed ? [el("b", "Đã tự sửa " + fixed + " chỗ")] : []), el("span", "Gửi tới " + chatName(now.to)));
  $("vbLeft").hidden = !left.length;
  $("vbLeft").querySelector("summary").textContent = "Còn " + left.length + " chỗ cần bạn tự xem";
  $("vbLeft").querySelector("ul").replaceChildren(...left.map(x => el("li", x.ly_do[0].toUpperCase() + x.ly_do.slice(1) + (x.sai ? ": “" + x.sai.trim() + "”" : "") + (x.dung ? " → “" + x.dung.trim() + "”" : ""))));
  $("vbPaper").replaceChildren(...now.doan.map((p, k) => {
    const t = document.createElement("textarea"); t.rows = 1; t.value = p.moi; t.spellcheck = false; t.setAttribute("aria-label", "Đoạn " + (k + 1));
    t.style.textAlign = {center: "center", right: "right", both: "justify"}[p.can] || "left"; t.style.fontWeight = p.dam ? "700" : "400"; t.style.fontStyle = p.nghieng ? "italic" : "normal";
    const mark = () => t.classList.toggle("moi", t.value !== p.cu);
    t.oninput = () => { p.moi = t.value; mark(); vbFit(t); }; mark();
    return t;
  }));
  $("vbPaper").classList.toggle("chu", now.src.text !== undefined);
  $("vbPaper").querySelectorAll("textarea").forEach(vbFit); $("vb").scrollTop = 0;
  $("vbOldL").hidden = !(now.msg && now.msg.sender === me); $("vbOld").checked = false;
  $("vbDown").textContent = now.src.text !== undefined ? "Sao chép" : "Tải về";
}
const vbWant = now => ({ids: [...now.on], texts: Object.fromEntries(now.doan.filter(p => p.moi !== p.cu || p.goc !== undefined && p.goc !== p.cu).map(p => [p.i, p.moi]))});
const vbNewName = name => {
  const m = /^(.*?)(?: \(đã sửa(?: (\d+))?\))?\.docx$/i.exec(name || "van-ban.docx") || [0, "van-ban"];
  const again = / \(đã sửa/.test(name || "");
  return m[1].slice(0, 80) + " (đã sửa" + (again ? " " + ((+m[2] || 1) + 1) : "") + ").docx";
};
async function vbWork(btn, label, fn){
  const was = btn.textContent, all = [$("vbGo"), $("vbDown"), $("vbBack")];
  $("vbMsg").textContent = ""; all.forEach(b => { b.disabled = true; }); btn.textContent = label;
  try { await fn(); } catch(e) { $("vbMsg").textContent = e.message; }
  all.forEach(b => { b.disabled = false; }); btn.textContent = was;
}
$("vbEdit").onclick = () => {
  $("vbEdit").disabled = true; $("vbMsg").textContent = "";
  vbEditor().catch(e => { $("vbMsg").textContent = e.message; }).then(() => { $("vbEdit").disabled = false; });
};
$("vbBack").onclick = () => { if(!V) return; if(V.doan && V.doan.some(p => p.moi !== p.goc) && !confirm("Bỏ phần vừa sửa tay?")) return; if(V.direct) vbClose(); else { vbResults(); } };
$("vbGo").onclick = () => vbWork($("vbGo"), "Đang gửi…", async () => {
  const now = V;
  if(now.src.text !== undefined){
    const text = now.doan[0].moi.trim();
    if(!text) throw new Error("Chưa có nội dung để gửi");
    if(text.length > 1000) throw new Error("Tin nhắn tối đa 1.000 chữ cái. Hãy bấm Sao chép rồi dán vào Word, sau đó gửi tệp.");
    const sent = await api("/api/messages", {to: now.to, text, reply: 0}); if(sent.ai) askAI(sent.ai, now.to);
    if(now.send && other === now.to && $("text").value.trim() === now.send.text){ $("text").value = ""; fitText(); }
  } else {
    const blob = await vbFixCall(now.src, vbWant(now), "file");
    await upload({kind: "file", blob, name: vbNewName(now.src.name)}, now.to);
    const p = now.send && now.send.p;
    if(p){ if(pending.includes(p)){ dropPending(p); renderPending(); } else if(composing[now.to]) composing[now.to].files = composing[now.to].files.filter(x => x !== p); }
    if($("vbOld").checked && now.msg) await api("/api/recall", {id: now.msg.id});
  }
  if(V === now) vbClose();
  if(other === now.to) pinned = true;
  start();
});
$("vbDown").onclick = () => vbWork($("vbDown"), "Đang làm…", async () => {
  const now = V;
  if(now.src.text !== undefined){ await navigator.clipboard.writeText(now.doan[0].moi); toast("Đã sao chép", "Dán vào Word hoặc nơi bạn cần", other); return; }
  const u = URL.createObjectURL(await vbFixCall(now.src, vbWant(now), "file")), a = document.createElement("a");
  a.href = u; a.download = vbNewName(now.src.name); document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(u), 10000);
});
const vbClose = () => { $("vb").hidden = true; V = null; };
$("vbBtn").onclick = () => { closePops(); vbOpen(); };
$("vbX").onclick = () => { if(V && !$("vbEd").hidden && V.doan.some(p => p.moi !== p.goc) && !confirm("Đóng và bỏ phần vừa sửa?")) return; vbClose(); };
$("vbAuto").onchange = e => { try { localStorage.setItem("vbAuto", e.target.checked ? "1" : "0"); } catch(err){} };
$("vbSend").onclick = () => {
  const s = V && V.send; vbClose();
  if(!s) return;
  if(s.p) s.p.vbOk = true; else vbTextOk = s.text;
  $("form").requestSubmit();
};
async function vbStart(src){
  $("vbMsg").textContent = ""; $("vbRun").disabled = true; $("vbRun").textContent = "Đang soát…";
  try { const r = await vbCall(src); if(!$("vb").hidden) vbShow(src, r); }
  catch(e) { $("vbMsg").textContent = e.message; }
  $("vbRun").disabled = false; $("vbRun").textContent = "Soát lỗi";
}
$("vbForm").onsubmit = e => {
  e.preventDefault();
  if($("vbIn").hidden) return;
  const text = $("vbText").value;
  if(!text.trim()){ $("vbMsg").textContent = "Hãy chọn tệp Word hoặc dán nội dung vào ô trên"; return; }
  vbStart({text});
};
$("vbFile").onchange = e => { const f = e.target.files[0]; e.target.value = ""; if(f) vbStart({blob: f, name: f.name}); };
$("vbCopy").onclick = async () => {
  const lines = V.res.loi.map((x, i) => (i + 1) + ". [" + VB_GROUPS[x.nhom] + "] " + (x.sai ? "“" + x.sai.trim() + "”" + (x.dung ? " → “" + x.dung.trim() + "”" : "") + ": " : "") + x.ly_do + (x.can_cu ? " (" + x.can_cu + ")" : ""));
  try { await navigator.clipboard.writeText((V.src.name ? V.src.name + "\n" : "") + lines.join("\n")); $("vbCopy").textContent = "Đã chép"; }
  catch(e) { $("vbMsg").textContent = "Trình duyệt không cho sao chép"; }
  setTimeout(() => { $("vbCopy").textContent = "Sao chép danh sách"; }, 1500);
};
$("vbAI").onclick = async () => {
  if(!confirm("Nội dung văn bản sẽ được gửi tới " + V.res.ai[0] + ", một dịch vụ AI bên ngoài. Không dùng cho văn bản mật hoặc có thông tin cần giữ kín. Tiếp tục?")) return;
  const now = V; $("vbAI").disabled = true; $("vbAI").textContent = "AI đang đọc…"; $("vbMsg").textContent = "";
  try {
    const r = await vbCall(now.src, true);
    now.aiDone = true;
    now.res = {...now.res, loi: now.res.loi.concat(r.loi), ghi_chu: now.res.ghi_chu.concat(r.loi.length ? [] : ["AI đọc thêm và không thấy lỗi nào khác."], r.cat ? ["AI chỉ đọc 12.000 chữ cái đầu của văn bản."] : [])};
    if(V === now){ if(r.loi.length) now.tab = "ai"; vbDraw(); }
  } catch(e) { $("vbMsg").textContent = e.message; }
  $("vbAI").disabled = false; $("vbAI").textContent = "✨ Nhờ AI đọc thêm";
};
