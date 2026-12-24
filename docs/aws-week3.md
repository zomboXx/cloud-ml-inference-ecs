# Discord qua ALB nội bộ trong Learner Lab

Model tiếp tục chạy trên ECS Fargate. Gateway Discord dùng EC2 build/client tạm trong cùng VPC, với ClientSecurityGroup đã được ALB cho phép. Gateway kết nối outbound tới Discord; instance không mở inbound. Dùng LabRole/LabInstanceProfile có sẵn.

## Thành phần bổ sung

- `Dockerfile.gateway` và `requirements-gateway.txt`: image gateway riêng, không chứa ONNX model. Dependencies được xuất từ dependency group `gateway` trong `uv.lock` và cài bằng `--require-hashes`.
- `scripts/aws_week3.py`: kế thừa các bước nền tảng, build, ECS/ALB và kiểm tra API; thêm build/start/stop gateway, thu log và cleanup.
- State tại `evidence-private/week3-state.json`. Minh chứng tại `../../05_Minh_chung_AWS/Tuan_03/aws` tính từ repository, tách khỏi bộ minh chứng tuần 2.

## Credentials và token

Nhập credentials Learner Lab mới bằng `scripts/configure_lab.py`; profile là `learner-lab-ml`, region `us-east-1` hoặc `us-west-2`. Script kiểm tra STS session `voclabs`.

Token được đọc từ cấu hình Discord cục bộ và lưu vào SSM Parameter Store dạng **SecureString**, kèm tag Project/Owner. Script chỉ ghi tên, loại và version parameter. Lệnh SSM trên EC2 chứa tên parameter; AWS CLI lấy giá trị vào tệp trong `/run`, không in ra stdout. Tệp có mode `0400`, owner UID 10001 và được mount chỉ đọc vào container. Token không nằm trong image, biến môi trường container, CloudFormation hoặc nội dung lệnh SSM.

`mode` và `delete_channels` được chuyển cùng cấu hình vào SecureString. Mặc định vẫn là `observe`; để thử chức năng xóa, cấu hình `delete` với danh sách channel thử nghiệm trước khi chạy `start-gateway`. Gateway image bao gồm `app/actions.py`. Cần build lại image khi thay đổi mã hành động; lần triển khai observe trước đó không kiểm chứng việc xóa tin.

Gateway chạy non-root, filesystem chỉ đọc, bỏ Linux capabilities và bật `no-new-privileges`. Log JSON được Docker chuyển thẳng vào `/ecs/cloud-ml-inference-ecs-gateway`, retention ba ngày.

## Trình tự

Tại repository, sau khi cấu hình credentials:

```powershell
uv run --no-sync python scripts/aws_week3.py foundation
uv run --no-sync python scripts/aws_week3.py start-builder
uv run --no-sync python scripts/aws_week3.py build
uv run --no-sync python scripts/aws_week3.py deploy
uv run --no-sync python scripts/aws_week3.py test
uv run --no-sync python scripts/aws_week3.py build-gateway
```

Dừng gateway local trước khi khởi động gateway AWS để chỉ có một tiến trình xử lý cùng bot token. API local có thể được giữ lại để đối chiếu.

```powershell
uv run --no-sync python scripts/aws_week3.py start-gateway
uv run --no-sync python scripts/aws_week3.py monitoring
uv run --no-sync python scripts/aws_week3.py collect
```

Chỉ gửi các tin thử sau khi CloudWatch có `gateway_ready`. Gửi riêng bốn tin: câu cảm ơn, câu toxic, lặp câu cảm ơn hai lần trong 30 giây. Đối chiếu bốn message ID với log; kỳ vọng hai request API, một cache hit và một quyết định spam lặp. Đây là kiểm thử chức năng, không phải benchmark hoặc đánh giá chất lượng model.

## Thu minh chứng và cleanup

Sau thử nghiệm, chạy `collect` để lưu log API/gateway, ECS service, ALB target health và scaling target. Lưu ảnh Console nguyên gốc có account/region/thời gian khi hiển thị; chọn nội dung phù hợp trước khi công khai.

```powershell
uv run --no-sync python scripts/aws_week3.py collect
uv run --no-sync python scripts/aws_week3.py cleanup
```

Cleanup giữ kiểm tra account và tags trước khi xóa tài nguyên của dự án, dọn compute/network trước secret/log phụ trợ, rồi kiểm tra EC2/VPC/EBS, parameter/log group gateway và dashboard còn lại. Dashboard có tên chứa Project và Owner; chỉ xóa dashboard được ghi trong state của phiên. Lưu và đối chiếu log trước cleanup vì các log group của phiên được xóa.

## Giám sát và kết quả kiểm chứng

`monitoring` tạo dashboard từ `infra/monitoring.py`: CPU/memory của ECS service, RequestCount và TargetResponseTime của ALB, cùng log quyết định của gateway. Script cũng thu cấu hình target tracking và hai alarm CloudWatch do Application Auto Scaling quản lý. Dashboard không hỗ trợ gắn tag qua PutDashboard; quyền quản lý được giới hạn bằng tên duy nhất của dự án/sinh viên và state cục bộ.

Ngày 24/12/2026, API qua ALB trả health ready, scores cho hai câu mẫu và HTTP 422 với batch rỗng. Bốn tin Discord thật được đối chiếu theo message ID với CloudWatch: hai quyết định từ API, một từ cache và một từ quy tắc spam lặp. Log API ghi nhận hai request `/predict` tương ứng. Parameter Store và kiểm tra trên EC2 xác nhận token được cấp bằng SecureString. Đây là kiểm chứng chức năng, chưa chứng minh chất lượng model trên dữ liệu đại diện hoặc khả năng scale-out/in khi tải cao.
