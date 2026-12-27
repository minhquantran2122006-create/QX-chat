// Service worker: cho phép cài QX như ứng dụng và hiện thông báo trên điện thoại.
// Cố ý KHÔNG lưu tin nhắn hay ảnh vào bộ nhớ đệm.
// Máy chủ miễn phí ngủ khi không ai dùng: trong lúc nó thức dậy (lỗi 502/503 hoặc trả lời chậm) hiện trang chờ, tự vào lại khi xong.
const WAIT = `<!DOCTYPE html><html lang="vi"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>QX</title>
<style>body{margin:0;background:#000;color:#fff;font:16px/1.5 system-ui,sans-serif;display:grid;place-items:center;min-height:100vh;text-align:center}
main{max-width:320px;padding:24px}h1{margin:0 0 16px}i{display:block;width:44px;height:44px;margin:0 auto 20px;border:4px solid #282828;border-top-color:#1ed760;border-radius:50%;animation:q 1s linear infinite}
@keyframes q{to{transform:rotate(1turn)}}p{margin:0 0 8px}small{color:#b3b3b3;font-size:14px}</style>
<main><i></i><h1>QX</h1><p id="t" role="status">Máy chủ đang thức dậy...</p><small id="s">Thường mất khoảng 1 phút. App sẽ tự vào, bạn không cần bấm gì.</small></main>
<script>
const say = (t, s) => { document.getElementById("t").textContent = t; document.getElementById("s").textContent = s; };
const from = Date.now();
(async () => {
  for(;;){
    await new Promise(r => setTimeout(r, 2000));
    if(!navigator.onLine){ say("Không có mạng", "Hãy kiểm tra kết nối. Có mạng lại là app tự vào."); continue; }
    try {
      const r = await fetch("/api/status", {cache: "no-store", signal: AbortSignal.timeout(30000)});
      if(r.ok && (r.headers.get("Content-Type") || "").includes("json")) return location.reload();
    } catch(e){}
    if(Date.now() - from > 180000) say("Máy chủ chưa trả lời", "App vẫn đang thử lại. Nếu quá 5 phút, hãy báo cho quản trị viên.");
    else say("Máy chủ đang thức dậy...", "Thường mất khoảng 1 phút. App sẽ tự vào, bạn không cần bấm gì.");
  }
})();
</script></html>`;
const waitPage = () => new Response(WAIT, {status: 503, headers: {"Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store"}});
let slowAt = 0;      // vừa cho chờ vì chậm thì lần sau không cắt nữa, kẻo mạng yếu bị quay vòng mãi
async function open(request){
  const real = fetch(request).then(r => [502, 503, 504].includes(r.status) ? waitPage() : r, waitPage);
  if(Date.now() - slowAt < 300000) return real;
  const slow = new Promise(r => setTimeout(r, 6000)).then(() => null);
  const first = await Promise.race([real, slow]);
  if(first) return first;
  slowAt = Date.now();
  return waitPage();
}
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", e => e.waitUntil(self.clients.claim()));
self.addEventListener("fetch", e => {
  if(e.request.mode === "navigate" && e.request.method === "GET" && ["/", "/nhantin", "/nhantin/"].includes(new URL(e.request.url).pathname)) e.respondWith(open(e.request));
});
self.addEventListener("notificationclick", e => {
  e.notification.close();
  e.waitUntil(self.clients.matchAll({type: "window"}).then(list => {
    if(!list.length) return self.clients.openWindow("/nhantin");
    list[0].postMessage({peer: e.notification.data.peer});
    return list[0].focus();
  }));
});
