# English toxicity inference on ECS Fargate

Đồ án: **Deploying an ML inference API (FastAPI + ONNX Runtime) on ECS with auto scaling**. Ngữ cảnh là kiểm duyệt tin nhắn tiếng Anh cho Discord; checkpoint tuần 2 triển khai phần API cốt lõi trên AWS Academy Learner Lab. Sinh viên: Nguyễn Đức Phát, 24110296, solo, lớp CLCO332779_04. GVHD: Huỳnh Xuân Phụng.

[Phạm vi](docs/SCOPE.md) · [Kanban](docs/management/KANBAN.md) · [Issues](https://github.com/zomboXx/cloud-ml-inference-ecs/issues) · [Milestones](https://github.com/zomboXx/cloud-ml-inference-ecs/milestones) · [Bằng chứng](docs/EVIDENCE.md) · [Trạng thái kiểm chứng](docs/STATUS.md)

![Kiến trúc v1; gateway Discord là kế hoạch tuần 3](docs/architecture-v1.png)

## Báo cáo checkpoint

| Checkpoint | Word | PDF | Markdown |
| --- | --- | --- | --- |
| Tuần 1, 6 trang, bổ sung sau hạn | [Word](docs/reports/week1.docx) | [PDF](docs/reports/week1.pdf) | [Nội dung](docs/reports/week1.md) |
| Tuần 2, 8 trang, core AWS đã kiểm chứng | [Word](docs/reports/week2.docx) | [PDF](docs/reports/week2.pdf) | [Nội dung](docs/reports/week2.md) |

Đã có phần kỹ thuật, ảnh Console và link issue/commit. Ngày/giờ thực tế trong worklog đang chờ sinh viên bổ sung trước khi nộp; chưa nộp lên projects-fit. Tài nguyên tính phí của phiên kiểm chứng đã cleanup và có [kết quả kiểm tra](docs/evidence/aws/cleanup-verification.json).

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
uv sync --frozen --extra test --extra aws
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

Swagger: <http://127.0.0.1:8000/docs>. Kết quả 17 tests là kiểm tra chức năng, không phải đánh giá accuracy/F1 đại diện. Prototype chữ số trước đó được giữ trong lịch sử commit `b3da7ab`; không dùng số liệu chữ số cho model toxicity.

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
uv run --no-sync python scripts/aws_lab.py foundation
uv run --no-sync python scripts/aws_lab.py start-builder
uv run --no-sync python scripts/aws_lab.py build
uv run --no-sync python scripts/aws_lab.py deploy
uv run --no-sync python scripts/aws_lab.py test
```

Các bước thực hiện: VPC hai AZ, S3 private, ECR, ECS cluster → EC2 t3.small tạm qua SSM → upload model/build source lên S3 → Docker build/run/push ECR → Fargate 1 vCPU/4 GiB sau ALB nội bộ → smoke test từ client trong VPC. Model đóng gói trong image; S3 giữ bản gốc. SG client không mở inbound; task chỉ nhận port 8000 từ ALB. Policy scaling min 1/max 2, target 600 requests/target/phút là điểm khởi đầu chưa benchmark.

Script lưu state triển khai cục bộ trong `evidence-private/` (bị ignore), không chứa credentials. Các kết quả kiểm chứng được lưu tại `docs/evidence/aws/`, có account/region/time. Bộ script hỗ trợ tạo lại sau cleanup; chưa phải bộ update/rollback tổng quát cho hệ thống production.

## Cleanup bắt buộc sau phiên

```powershell
uv run --no-sync python scripts/aws_lab.py cleanup
```

Xóa stack API, terminate EC2 tạm, xóa objects trong đúng bucket của dự án và xóa foundation stack/ECR. Script kiểm tra account, tên bucket và tag instance trước khi dọn. Không xóa tài nguyên khác của lab. Bằng chứng được lưu trong Git trước khi kết thúc; ảnh/log mô tả trạng thái tại thời điểm kiểm chứng, không khẳng định endpoint luôn online.

Budget ban đầu 50 USD do sinh viên xác nhận; cần xem lại dashboard sau phiên vì billing cập nhật trễ. Không mặc định hết phiên lab thì ALB/ECR/S3 và mọi tài nguyên khác tự hết phí. Credit cá nhân không dùng thay Learner Lab.

## Workload, worklog và AI

[Worklog tuần 1](docs/management/worklog_week1.csv) và [tuần 2](docs/management/worklog_week2.csv) giữ estimate tách biệt ngày/giờ thực. Người học chưa xác nhận thời gian chi tiết, nên chưa tự ghi đủ 8 giờ/tuần. Xem [quy trình và AI Declaration](docs/management/PROCESS.md).

Codex hỗ trợ source/tests/templates, kiểm tra, minh chứng và tài liệu trong phiên do sinh viên cung cấp. Sinh viên cần tự chạy lại, hiểu và giải thích trước khi nộp/bảo vệ. Gateway Discord, benchmark tải và so sánh SageMaker là các đầu việc tiếp theo; không ghi là đã hoàn thành khi chưa có minh chứng.
