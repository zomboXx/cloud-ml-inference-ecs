# English toxicity inference on ECS Fargate

Đồ án: **Deploying an ML inference API (FastAPI + ONNX Runtime) on ECS with auto scaling**. Ngữ cảnh là kiểm duyệt tin nhắn tiếng Anh cho Discord; tuần 2 triển khai API cốt lõi, tuần 3 tích hợp Discord và xóa tin theo phạm vi trên AWS Academy Learner Lab. Sinh viên: Nguyễn Đức Phát, 24110296, solo, lớp CLCO332779_04. GVHD: Huỳnh Xuân Phụng.

[Phạm vi](docs/SCOPE.md) · [Kanban](docs/management/KANBAN.md) · [Issues](https://github.com/zomboXx/cloud-ml-inference-ecs/issues) · [Milestones](https://github.com/zomboXx/cloud-ml-inference-ecs/milestones) · [Bằng chứng](docs/EVIDENCE.md) · [Trạng thái kiểm chứng](docs/STATUS.md)

![Thiết kế kiến trúc v1; kết quả tích hợp gateway tuần 3 được trình bày bên dưới](docs/architecture-v1.png)

## Model và API

Model gốc [unitary/toxic-bert](https://huggingface.co/unitary/toxic-bert), license Apache-2.0; dự án dùng bản [ONNX FP32 do Xenova chuyển đổi](https://huggingface.co/Xenova/toxic-bert), revision cố định `65cbc2607cb7fad64f98d1e8a5a3d1f8577895fd`. Không nhận công tự huấn luyện hoặc tự export weights. Script tải đối chiếu hash upstream; artifact không commit vào Git.

- `GET /health`: chỉ ready sau khi kiểm tra hash, nạp và warm-up ONNX CPU.
- `POST /predict`: `{"texts":["Thank you for your help."]}`, từ 1–8 texts, mỗi text 1–4.000 ký tự.
- Output: sáu scores multi-label (sigmoid), cờ `truncated`, revision, SHA-256 và thời gian xử lý model. Giới hạn 128 token/text; không coi phần bị cắt là an toàn.
- `/ping` và `/invocations` là alias chuẩn bị cho SageMaker; không chứng minh đã có SageMaker endpoint.
- Model nhận diện toxicity tiếng Anh, không xác định bot của đối thủ, sentiment tiêu cực, spam hoặc scam. Spam/cache là lớp quy tắc độc lập trong `app/policy.py`.

## Chạy local

Python 3.12 và [uv](https://docs.astral.sh/uv/), tại thư mục repo trong PowerShell:

```powershell
$env:UV_CACHE_DIR = Join-Path $env:TEMP 'cloud-ml-ecs-uv-cache'
uv sync --frozen --extra test --extra aws --extra bot
uv run --no-sync python scripts/download_model.py
uv run --no-sync pytest -q
uv run --no-sync uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Terminal khác:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
$mlRequest = '{"texts":["Thank you for your help.","You are a stupid idiot."]}'
Invoke-RestMethod http://127.0.0.1:8000/predict -Method Post -ContentType 'application/json' -Body $mlRequest | ConvertTo-Json -Depth 6
```

Swagger: <http://127.0.0.1:8000/docs>. Bộ kiểm thử bao gồm API, policy/cache, gateway và quy trình triển khai. Đây là kiểm tra chức năng, không phải đánh giá accuracy/F1 đại diện. Prototype chữ số trước đó được giữ trong lịch sử commit `41c16bb`; không dùng số liệu chữ số cho model toxicity.

## Discord gateway

Gateway có hai chế độ observe/delete; mặc định observe. Delete chỉ tác động trong channel có danh sách cho phép riêng và quyền Manage Messages. Ngày 24/12/2026 đã kiểm chứng Discord thật qua EC2 gateway trong VPC → internal ALB → API Fargate: hai tin hợp lệ được giữ, tin toxic và spam bị xóa; bốn quyết định tạo hai request suy luận. Xem [minh chứng delete](docs/evidence/week3-delete/end-to-end-delete.json), [lần thử observe](docs/evidence/week3/end-to-end-discord-aws.json), [hướng dẫn gateway](docs/discord-gateway.md) và [triển khai AWS tuần 3](docs/aws-week3.md). [Cleanup](docs/evidence/week3-delete/cleanup-verification.json) và [resource audit](docs/evidence/week3-delete/cleanup-resource-audit.json) ghi nhận tài nguyên của phiên đã được dọn.

## Container

Sau khi tải model, với Docker Linux Engine đang hoạt động:

```powershell
docker build --platform linux/amd64 -t cloud-ml-inference-ecs:local .
docker run --rm --name ml-api -p 127.0.0.1:8000:8000 cloud-ml-inference-ecs:local
```

Image dùng Python 3.12-slim, dependencies khóa hash, user không root, một worker, ONNX một intra-op thread. Máy phát triển chưa chạy được Docker Engine; lần kiểm chứng 18/12 build/run container trên EC2 tạm trong Learner Lab, lưu SSM output nguyên gốc.

## Dựng AWS Learner Lab

Chỉ dùng `us-east-1`/`us-west-2`, `LabRole` và `LabInstanceProfile` có sẵn. Script kiểm tra session `voclabs`, không dùng tài khoản cá nhân. Mỗi lần mở lab phải nhập temporary credentials mới qua cửa sổ cục bộ; không gửi vào chat/Git.

```powershell
uv run --no-sync python scripts/configure_lab.py
uv run --no-sync python infra/templates.py
uv run --no-sync python scripts/aws_week3.py foundation
uv run --no-sync python scripts/aws_week3.py start-builder
uv run --no-sync python scripts/aws_week3.py build
uv run --no-sync python scripts/aws_week3.py deploy
uv run --no-sync python scripts/aws_week3.py test
```

Các bước thực hiện: VPC hai AZ, S3 private, ECR, ECS cluster → EC2 t3.small tạm qua SSM → upload model/build source lên S3 → Docker build/run/push ECR → Fargate 1 vCPU/4 GiB sau ALB nội bộ → smoke test từ client trong VPC. Model đóng gói trong image; S3 giữ bản gốc. SG client không mở inbound; task chỉ nhận port 8000 từ ALB. Policy scaling min 1/max 2, target 600 requests/target/phút là điểm khởi đầu chưa benchmark.

Script lưu state triển khai cục bộ trong `evidence-private/` (bị ignore), không chứa credentials. Raw evidence của tuần 3 được lưu ngoài repository; các JSON được chọn nằm tại `docs/evidence/week3/` và `docs/evidence/week3-delete/`, có account/region/time. Bộ script hỗ trợ tạo lại sau cleanup; chưa phải bộ update/rollback tổng quát cho hệ thống production.

## Cleanup bắt buộc sau phiên

```powershell
uv run --no-sync python scripts/aws_week3.py cleanup
```

Xóa stack API, terminate EC2 tạm, xóa objects trong đúng bucket của dự án và xóa foundation stack/ECR. Script kiểm tra account, tên bucket và tag instance trước khi dọn. Không xóa tài nguyên khác của lab. Bằng chứng được lưu trong Git trước khi kết thúc; ảnh/log mô tả trạng thái tại thời điểm kiểm chứng, không khẳng định endpoint luôn online.


## Workload, worklog và AI

Worklog cá nhân, báo cáo Word/PDF, ảnh gốc và khai báo AI theo tuần lưu ngoài repository. [Quy trình](docs/management/PROCESS.md) và [Kanban](docs/management/KANBAN.md) liên kết task với source/minh chứng được chọn.

Codex hỗ trợ code/tests/IaC, thực thi kiểm tra và tổng hợp báo cáo; sinh viên cấu hình Discord, mở Lab, gửi tin thử và review luồng code. Bộ kiểm thử local có 78 tests đạt. Các phần còn lại là benchmark tải, kiểm chứng scale-out/in, so sánh SageMaker, chi phí và demo cuối kỳ.
