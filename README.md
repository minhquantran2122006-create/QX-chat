# DỰ ÁN CHAT NHÓM – QX Chat

Web nhắn tin nội bộ, chạy bằng Python thuần (không cần cài thư viện). Dùng trên máy tính, điện thoại và cài được như ứng dụng.

**Muốn dùng ngay:** mở https://qx-chat-kus0.onrender.com (lần đầu có thể chờ khoảng 1 phút). Máy Windows có thể tải `QX-Chat.exe` ở mục [Releases](../../releases). Cần mã mời của quản trị viên để đăng ký.
**Muốn tự mở một web chat riêng:** bấm **Code > Download ZIP** rồi xem [Chạy thử trên máy](#chạy-thử-trên-máy), hoặc [Đưa lên Render](#đưa-lên-render).

## Tính năng

- **Trò chuyện:** phòng chung, nhóm chat, nhắn riêng với bạn bè, Cloud của tôi (nhắn cho chính mình)
- **Tin nhắn:** trả lời, chuyển tiếp, ghim (tối đa 3 tin mỗi cuộc trò chuyện), thả cảm xúc, thu hồi, xóa ở phía tôi, tìm không cần gõ dấu, "Đã xem"
- **Gửi:** ảnh, video (100 MB), tệp (50 MB), tin nhắn thoại (5 phút), biểu tượng cảm xúc, vị trí, bình chọn, link họp Zoom
- **Hội thoại:** ảnh đại diện cho người và nhóm, ghim lên đầu, tắt thông báo, lọc Chưa đọc/Nhóm, kho ảnh, tệp và link
- **Gọi video nội bộ:** tối đa 6 người, có chia sẻ màn hình
- **Gợi ý trò chuyện:** bấm ✨ cạnh ô nhắn để nhận 3 câu gợi ý, chọn câu nào thì câu đó điền vào ô
- **Soát lỗi văn bản hành chính:** gửi tệp Word là app tự soát chính tả, viết hoa và thể thức theo Nghị định 30/2020/NĐ-CP, hỏi lại trước khi gửi nếu có lỗi; có thể nhờ AI đọc thêm (chỉ khi người dùng bấm đồng ý)
- **Chỉnh sửa và gửi lại:** tự sửa các lỗi đã chọn trong tệp .docx, sửa thêm từng đoạn ngay trong app, giữ nguyên định dạng, bảng, ảnh; gửi bản đã sửa, tải về hoặc thu hồi bản cũ. Tin nhắn chữ đã gửi cũng sửa rồi gửi lại được
- **Trò chơi:** bia 8 bi, Tiến lên miền Nam, bắn cá, đua xe, đấu võ; mời ngay trong cuộc trò chuyện, chơi một mình thì có máy (điểm cho vui, không dính tiền)
- **Hỏi AI** và **Tâm sự** (tùy chọn): hai khung chat riêng với AI
- **Nhật ký:** đăng bài, thích, bình luận
- **Quản trị:** đăng ký bằng mã mời, chặn/xóa người dùng, cấp lại mật khẩu

## Chạy thử trên máy

Windows: bấm đúp **CHAY_WEB.bat**, trình duyệt tự mở. Máy khác: chạy `python3 app1.py` rồi mở http://localhost:8000/nhantin. Cần Python 3.8 trở lên.

**Lần đầu**, trang web hiện ô *Tạo tài khoản quản trị*: chỉ cần đặt mật khẩu cho **Quản trị viên** rồi bấm nút. Từ lần sau đăng nhập bằng tên đó, gõ `quan tri vien` cũng được. Muốn tên khác thì ghi tên vào tệp `owner.txt` cạnh `app1.py` trước lần chạy đầu.

Lấy mã mời cho người khác đăng ký: nút **Cài đặt > Quản lý người dùng**.

## Cập nhật app

Tải `qx-chat.zip` mới về (để nguyên trong Downloads hoặc Documents, không cần giải nén), tắt web rồi bấm đúp **CHAY_WEB.bat**. App tự tìm thấy bản mới, hỏi, sao lưu và cập nhật; tài khoản và tin nhắn giữ nguyên. Người đang mở app được báo để tải lại trang.

Trên PythonAnywhere: tải zip vào cạnh `app1.py`, chạy `python3 cap_nhat.py` rồi bấm **Reload**. Muốn quay lại bản cũ: chép các tệp trong `backups/ma-nguon-...` trở lại.

## Đưa lên Render

Render miễn phí cho web ngủ sau 15 phút không ai dùng và **xóa ổ đĩa mỗi lần ngủ**. Vì vậy app cất dữ liệu ở một kho riêng tương thích S3, tự gửi lên sau mỗi thay đổi và tự lấy về khi thức dậy.

1. **Kho dữ liệu (Backblaze B2, 10 GB miễn phí, không cần thẻ):** đăng ký ở https://www.backblaze.com/sign-up/s3, tạo một Bucket kiểu **Private**, chép dòng **Endpoint**. Vào **Application Keys**, tạo key chỉ dùng cho bucket đó, quyền **Read and Write**, chép `keyID` và `applicationKey` (chỉ hiện một lần).
2. **Render:** đăng nhập https://dashboard.render.com bằng GitHub, chọn **New > Blueprint**, chọn kho mã này. Render đọc `render.yaml` và hỏi 5 ô:

   | Ô | Điền gì |
   |---|---|
   | `CHAT_OWNER` | tên tài khoản quản trị bạn muốn, tối đa 20 ký tự |
   | `KHO_URL` | `https://` + dòng Endpoint, ví dụ `https://s3.us-east-005.backblazeb2.com` |
   | `KHO_BUCKET` | tên bucket |
   | `KHO_KEY_ID` | `keyID` |
   | `KHO_KEY` | `applicationKey` |

3. Bấm **Apply**, chờ vài phút. Mở tab **Environment** của web, chép giá trị `CHAT_RECOVERY`: đây là mã để đặt mật khẩu quản trị lần đầu, và để đặt lại khi quên.
4. Mở địa chỉ `https://<tên web>.onrender.com`, đặt mật khẩu quản trị.

**Dùng Supabase thay cho Backblaze** (đăng nhập bằng GitHub, 1 GB, mỗi tệp tối đa 50 MB, bị tạm dừng nếu cả tuần không ai dùng): tạo project ở https://supabase.com/dashboard, vào **Storage** tạo bucket không công khai, vào **Storage > S3** tạo access key. `KHO_URL` là dòng Endpoint đầy đủ (`https://....supabase.co/storage/v1/s3`), điền thêm `KHO_REGION` là dòng Region.

Đẩy mã mới lên GitHub thì Render tự cập nhật web, dữ liệu giữ nguyên. Lần mở đầu sau khi web ngủ phải chờ khoảng 1 phút. Kho giữ thêm bản mỗi ngày trong 7 ngày (`ngay/...zip`); muốn quay lại ngày nào thì tải tệp đó về, đổi tên thành `du-lieu.zip` rồi tải lên lại lúc web đang tắt.

## Đưa lên PythonAnywhere

**Đã có web đang chạy (cập nhật):**

1. Tải bản sao lưu `chat.db`, `invite.txt`, `recovery.txt` và thư mục `uploads` về máy.
2. Tab **Files**: vào thư mục chứa `app1.py` (thường là `mysite`), tải tệp zip của dự án lên.
3. Mở **Bash console**, chạy (đổi `mysite` nếu thư mục của bạn tên khác):

       cd ~/mysite && unzip -o qx-chat.zip

4. Tab **Web**: bấm **Reload**.

Zip không chứa dữ liệu nên tài khoản và tin nhắn cũ được giữ nguyên. Cơ sở dữ liệu tự nâng cấp ở lần chạy đầu.

**Cài mới:**

1. Tab **Web** > Add a new web app > Manual configuration > chọn bản Python mới nhất.
2. Tải zip lên `mysite` và giải nén như trên.
3. Chạy `python3 setup_web.py`, nhập mã mời, rồi bấm **Reload**.
4. Mở trang web, đặt mật khẩu quản trị. Web hỏi thêm mã trong tệp `recovery.txt` (cạnh `app1.py`) để người lạ không chiếm được quyền.

Địa chỉ web: `https://<tên của bạn>.pythonanywhere.com/nhantin`

## Cài lên điện thoại

- **Android (Chrome):** nút Cài đặt > *Cài ứng dụng*, hoặc menu Chrome > *Thêm vào màn hình chính*
- **iPhone (Safari):** nút Chia sẻ > *Thêm vào MH chính*

Cần địa chỉ https. Thông báo chỉ hiện khi ứng dụng còn đang mở. Đóng hẳn, hoặc điện thoại đã cho ứng dụng nền "ngủ", thì không nhận được.

## Việc quản trị thường gặp

| Việc cần làm | Cách làm |
|---|---|
| Xem, đổi mã mời | Đăng nhập chủ web > Cài đặt > Quản lý người dùng (hoặc mở tệp `invite.txt`) |
| Quên mật khẩu chủ web | `python3 cap_quan_tri.py`, hoặc dùng mã trong `recovery.txt` ở ô "Quên mật khẩu?" |
| Người dùng quên mật khẩu | Cài đặt > Quản lý người dùng > 🔑 Mật khẩu: đặt mật khẩu mới (hoặc cấp mã để họ tự đặt) |
| Sao lưu | `python3 sao_luu.py` (thêm `--khong-tep` để bỏ ảnh/tệp cho nhẹ) |
| Kiểm tra sau khi sửa mã | `python3 -m unittest discover tests` |

## Gợi ý trò chuyện (nút ✨)

Không có key nào, app dùng các câu gợi ý có sẵn: miễn phí, không gửi gì ra ngoài. Có key Claude thì gợi ý được viết theo 12 tin gần nhất (kể cả tin của người khác, đã bỏ tên người gửi), các tin này được gửi tới Anthropic.

## Hỏi AI và Tâm sự

Chủ web dán key ở Cài đặt > Quản lý người dùng. Không có key thì hai khung này ẩn đi.

| Key | Bật được | Chi phí | Dữ liệu |
|---|---|---|---|
| Google Gemini (https://aistudio.google.com/apikey) | Hỏi AI | Miễn phí, giới hạn lượt (xem trong AI Studio) | Gói miễn phí: Google dùng nội dung để cải thiện sản phẩm và người của Google có thể đọc. Người dùng phải từ 18 tuổi |
| Z.AI, mô hình GLM (https://z.ai/manage-apikey/apikey-list) | Hỏi AI | Miễn phí, không cần thẻ; mỗi lúc chỉ trả lời một câu | Không dùng nội dung API để huấn luyện, xử lý tại Singapore. Người dưới 18 tuổi cần phụ huynh đồng ý |
| Claude (https://platform.claude.com) | Tâm sự, Hỏi AI, gợi ý ✨ | Trả theo lượt dùng | Gửi tới Anthropic để trả lời |

Có nhiều key thì Hỏi AI dùng Gemini trước, lỗi hoặc hết lượt thì sang Z.AI; chỉ dùng Claude khi không có hai key kia. **Tâm sự chỉ dùng Claude.**

**Về khung Tâm sự:** đây là AI lắng nghe, không phải dịch vụ y tế. Khi tin nhắn có dấu hiệu nguy hiểm, app gửi ngay các số hỗ trợ (115, 111, Ngày Mai 096 306 1414) mà không chờ AI. Nội dung nằm trong `chat.db`, người giữ tệp này đọc được; người dùng tự xóa bằng nút 🗑️. Hãy kiểm tra định kỳ các số điện thoại trong `CRISIS_CARD`, `CARE_PROMPT` (`app1.py`) và `web/index.html`.

Giới hạn chung 50 lượt/người và 500 lượt/cả web trong 24 giờ (`AI_PER_USER`, `AI_PER_DAY`).

## Cấu hình (biến môi trường, không bắt buộc)

| Biến | Ý nghĩa |
|---|---|
| `CHAT_DATA` | Thư mục lưu dữ liệu (mặc định: cạnh `app1.py`) |
| `CHAT_INVITE` | Mã mời, thay cho `invite.txt` |
| `CHAT_OWNER` | Tên tài khoản quản trị, tối đa 20 ký tự, thay cho `owner.txt` (đặt trước lần chạy đầu) |
| `CHAT_RECOVERY` | Mã khôi phục cố định của chủ web, thay cho `recovery.txt` |
| `KHO_REGION` | Vùng của kho, chỉ cần khi địa chỉ kho không ghi vùng (Supabase) |
| `KHO_URL`, `KHO_BUCKET`, `KHO_KEY_ID`, `KHO_KEY` | Kho dữ liệu ngoài, bắt buộc khi máy chủ xóa ổ đĩa (Render miễn phí) |
| `CHAT_HOST`, `CHAT_PORT` | Địa chỉ và cổng khi chạy trên máy (mặc định 127.0.0.1:8000) |
| `CHAT_TURN_URL`, `CHAT_TURN_USER`, `CHAT_TURN_PASS` | Máy chủ TURN, cần khi gọi video không nối được qua 4G hoặc mạng công ty |

Giới hạn dung lượng nằm ở đầu `app1.py` (`MAX_USER_STORAGE`, `MAX_TOTAL_STORAGE`).

## Cấu trúc

    CHAY_WEB.bat       bấm đúp để chạy trên Windows
    app1.py            máy chủ: tài khoản, tin nhắn, nhóm, phòng họp, bảng tin
    tienlen.py         luật chơi Tiến lên
    chinh_ta.py        luật chính tả, viết hoa
    van_ban.py         đọc tệp Word, soát thể thức văn bản hành chính
    sua_van_ban.py     sửa tệp Word, giữ nguyên định dạng
    web/               giao diện: index.html, app.css, app.js, games.js (trò chơi), vanban.js (soát lỗi văn bản), biểu tượng, sw.js
    kho.py             gửi và lấy dữ liệu ở kho ngoài (Backblaze B2, Cloudflare R2...)
    wsgi.py            cửa vào khi chạy trên Render; gunicorn.conf.py, render.yaml: cấu hình
    setup_web.py       cài lên PythonAnywhere, đổi mã mời
    cap_quan_tri.py    tạo hoặc đặt lại mật khẩu chủ web
    sao_luu.py         sao lưu dữ liệu
    cap_nhat.py        cập nhật từ qx-chat.zip mới
    tests/             kiểm thử tự động

## Bảo mật

`chat.db`, `invite.txt`, `recovery.txt`, `uploads/`, `backups/` là dữ liệu riêng: không gửi cho ai, không đưa lên GitHub (đã có trong `.gitignore`). `ai_key.txt`, `ai_key_gemini.txt` chứa API key, lộ ra là người khác dùng tiền của bạn. Tin nhắn không mã hóa đầu cuối: người giữ `chat.db` đọc được nội dung.
