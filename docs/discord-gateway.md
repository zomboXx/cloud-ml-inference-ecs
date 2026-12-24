# Discord gateway

Gateway tiếp nhận sự kiện từ Discord và gọi API FastAPI/ONNX qua HTTP. Chế độ mặc định `observe` ghi quyết định vào stdout. Chế độ `delete` cho phép xóa tin bị gắn cờ trong danh sách channel riêng được cấu hình tường minh. Lõi phân loại nằm trong `app/gateway.py`, điều kiện/hành động xóa trong `app/actions.py`, adapter Discord trong `app/discord_bot.py`. Gateway không kick, ban hoặc gửi tin trả lời.

## Luồng xử lý

1. Bỏ qua DM, server ngoài danh sách, tin do chính gateway gửi, webhook và sự kiện không có văn bản. Tin nhắn của bot khác vẫn được xử lý trong server đã cho phép.
2. Đếm tần suất và nội dung lặp trên toàn bộ channel gateway nhìn thấy trong các server được cho phép. Tin đã bị quy tắc spam đánh dấu không gọi model.
3. Chỉ chạy toxicity trên channel được cấu hình. Cache scores theo server, revision và nội dung; cache hit vẫn cập nhật bộ đếm spam.
4. Xác minh revision, SHA-256 model, sáu nhãn và miền giá trị của kết quả API. Chỉ cache kết quả đầy đủ, chưa bị cắt token.
5. Trả `flagged`, `unflagged`, `review` hoặc `skipped`. Timeout, kết quả không hợp lệ, giới hạn 4.000 ký tự, quá tải gateway và phần văn bản bị cắt đều được xử lý rõ ràng; kết quả chưa được phân loại đầy đủ không được gọi là an toàn.
6. Trong chế độ `delete`, chỉ xóa tin `flagged` với lý do `toxicity`, `spam_duplicate` hoặc `spam_frequency`, thuộc server được phép và channel có trong `delete_channels`. Kết quả có `truncated=true` không được xóa dù điểm model vượt ngưỡng. Cấu hình channel cho toxicity và channel cho hành động xóa được quản lý độc lập.

Ngưỡng ban đầu là 0,9 cho bất kỳ nhãn toxicity nào, chưa được tối ưu bằng tập đánh giá đại diện. Mỗi gateway cho phép tối đa hai HTTP request suy luận đồng thời; thời gian chờ chỗ trống là 0,25 giây và timeout HTTP là 5 giây. Cache/state nằm trong RAM của một tiến trình; khởi động lại sẽ mất state. Không chạy nhiều bản sao gateway đồng thời với cùng token trong PoC này.

## Chuẩn bị Discord

1. Tạo một server thử nghiệm và một text channel.
2. Tạo ứng dụng tại <https://discord.com/developers/applications>, mở mục Bot và bật **Message Content Intent**.
3. Cài bot vào server bằng scope `bot`, cấp quyền **View Channels** cho các channel thử nghiệm. Chế độ observe chỉ đọc sự kiện và ghi log.
4. Bật Developer Mode trong Discord, sao chép Server ID và Channel ID. Giữ token trong cấu hình cục bộ.

## Chạy local

Tại thư mục repository trong PowerShell:

```powershell
uv sync --frozen --extra bot --extra test
uv run --no-sync python scripts/configure_discord.py
```

Cửa sổ cấu hình lưu token, danh sách server/channel, URL API và ngưỡng vào `%USERPROFILE%/.config/cloud-ml-inference-ecs/discord.json`, ngoài repository. Token được che khi nhập. Không đưa tệp này vào build context, ảnh minh chứng hoặc báo cáo.

Terminal thứ nhất chạy API:

```powershell
uv run --no-sync uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Terminal thứ hai chạy gateway:

```powershell
uv run --no-sync python -m app.discord_bot
```

Gateway kiểm tra `/health` và model identity trước khi bắt đầu nhận sự kiện. Có thể chỉ định tệp riêng bằng `--config`; biến môi trường `DISCORD_BOT_TOKEN`, `DISCORD_GUILD_IDS`, `TOXICITY_CHANNEL_IDS`, `INFERENCE_API_URL`, `TOXICITY_THRESHOLD` sẽ ghi đè các giá trị trong tệp. Danh sách ID dùng dấu phẩy. Không đặt token trực tiếp trong dòng lệnh.

Để bật xóa tin, đặt `mode=delete` và `delete_channels` trong giao diện cấu hình cục bộ; ban đầu chỉ chọn channel thử nghiệm. Bot cần quyền **View Channels** và **Manage Messages** tại chính channel đó. `mode=delete` với danh sách channel rỗng bị từ chối. Tệp cũ không có hai trường mới tiếp tục chạy `observe`. Các biến môi trường tương ứng là `MODERATION_MODE` và `DELETE_CHANNEL_IDS`.

Mỗi quyết định tạo một dòng JSON có message/server/channel ID, trạng thái, lý do, cache hit và thời gian xử lý. Với tin bị gắn cờ, gateway ghi thêm `moderation_action`: `observed`, `skipped`, `deleted`, `already_absent` hoặc `failed`. Chỉ ghi `deleted` sau khi Discord xác nhận thao tác thành công. Thiếu quyền, tin đã bị xóa, lỗi HTTP hoặc lỗi mạng có mã kết quả riêng; không ghi response body. Log không chứa nội dung tin nhắn, author ID hoặc token. `review` là kết quả cần xem lại, không phải quyết định xóa tin tự động.

## Kiểm thử hành động xóa

Chạy kiểm thử local trước khi bật `delete` trên Discord. Ca tích hợp dùng model ONNX thật qua ASGI, còn thao tác Discord được giả lập: tin hợp lệ giữ lại, tin toxic gọi xóa, tin lặp lấy cache được giữ lại, tin lặp lần ba gọi xóa vì spam. Các kiểm thử khác xác nhận giới hạn server/channel, chế độ observe, nội dung bị cắt và lỗi quyền/API.

Để kiểm chứng thật, chỉ gửi tin mới trong channel thử nghiệm sau khi `gateway_ready` ghi `mode=delete`. Đối chiếu cùng message ID giữa `moderation_decision`, `moderation_action` và việc tin biến mất trên Discord. Lần thử `observe` đã lưu ngày 24/12 không phải bằng chứng chức năng xóa.

## Đưa lên AWS Learner Lab

Các lệnh triển khai, cấp token qua SecureString, thu CloudWatch logs và cleanup được mô tả tại [hướng dẫn AWS tuần 3](aws-week3.md).

ALB tuần 2 là **internal**, nên gateway phải chạy trong cùng VPC hoặc mạng có kết nối phù hợp. Gateway dùng SG client đã được ALB cho phép và cần kết nối outbound tới Discord. Chạy gateway trên máy cá nhân không tự tạo được đường truy cập ALB này.

Trình tự kiểm chứng là dựng lại hạ tầng từ IaC tuần 2, build/deploy API, chờ target healthy, chạy gateway trong VPC với URL ALB rồi gửi các tin thử từ Discord. Cần chuẩn bị cách cấp token cho tiến trình gateway trước khi triển khai; không chèn token vào source, image, CloudFormation hoặc lệnh SSM được lưu làm minh chứng. Kết thúc phiên phải lưu log/ảnh phù hợp và cleanup tài nguyên.

Ngày 24/12/2026 đã kiểm chứng gateway với Discord thật ở cả local và AWS. Trên AWS, bốn tin nhắn đi qua gateway EC2 trong VPC và API sau internal ALB; log gateway được đưa vào CloudWatch. Kết quả theo thứ tự là `api`, `api`, `cache`, `policy` (spam lặp). Hai request `/predict` được đối chiếu với log API; nội dung bốn tin thử được đối chiếu theo message ID từ Discord. Đây là kiểm thử chức năng, chưa phải benchmark tải hoặc đánh giá chất lượng model.

## Kiểm thử

```powershell
uv run --no-sync pytest -q
```

`tests/test_gateway.py` kiểm tra phạm vi server/channel, spam, cache, timeout, phản hồi sai model, giới hạn đồng thời, nội dung bị cắt, cấu hình và adapter Discord. Ca tích hợp local chạy qua FastAPI với ONNX thật; các ca lỗi dùng HTTP transport giả lập. Đây là kiểm thử chức năng, chưa phải đánh giá chất lượng model hoặc benchmark tải.
