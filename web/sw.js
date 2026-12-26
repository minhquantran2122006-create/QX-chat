// Service worker: cho phép cài QX như ứng dụng và hiện thông báo trên điện thoại.
// Cố ý KHÔNG lưu tin nhắn hay ảnh vào bộ nhớ đệm.
const OFFLINE = `<!DOCTYPE html><html lang="vi"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>QX</title>
<body style="background:#000;color:#fff;font:16px system-ui;display:grid;place-items:center;height:90vh;text-align:center"><div><h1>QX</h1><p>Không có mạng. Hãy kiểm tra kết nối rồi mở lại.</p></div></body></html>`;
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", e => e.waitUntil(self.clients.claim()));
self.addEventListener("fetch", e => {
  if(e.request.mode === "navigate")
    e.respondWith(fetch(e.request).catch(() => new Response(OFFLINE, {headers: {"Content-Type": "text/html; charset=utf-8"}})));
});
self.addEventListener("notificationclick", e => {
  e.notification.close();
  e.waitUntil(self.clients.matchAll({type: "window"}).then(list => {
    if(!list.length) return self.clients.openWindow("/nhantin");
    list[0].postMessage({peer: e.notification.data.peer});
    return list[0].focus();
  }));
});
