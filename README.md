# ML inference API on ECS Fargate

Đồ án Phase 1: FastAPI + ONNX Runtime CPU, ECS Fargate + ALB, auto scaling theo request và benchmark so sánh SageMaker. Môi trường triển khai: AWS Academy Learner Lab, `us-east-1` hoặc `us-west-2`, role có sẵn `LabRole`.

## Bản khởi đầu chạy cục bộ

Model: StandardScaler + LogisticRegression trên bộ ảnh chữ số `load_digits` của scikit-learn. Mỗi ảnh 8×8 có 64 mức xám trong khoảng 0–16, lớp đầu ra 0–9. Đây là baseline nhỏ để kiểm chứng hạ tầng; không phải model MNIST hay model nhận ảnh chụp tùy ý. Tách train/test có stratify, seed 42; chỉ fit trên train. Script kiểm tra đầu ra ONNX khớp scikit-learn trên toàn bộ test split trước khi lưu artifact.

Yêu cầu Python 3.12 và [uv](https://docs.astral.sh/uv/). Chạy tại thư mục repo trong PowerShell:

```powershell
$env:UV_CACHE_DIR = Join-Path $env:TEMP 'cloud-ml-ecs-uv-cache'
uv sync --frozen --extra train --extra test
uv run --no-sync python scripts/train_export.py
uv run --no-sync pytest -q
uv run --no-sync uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Mở terminal khác tại repo:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
$requestBody = Get-Content examples/request.json -Raw
Invoke-RestMethod http://127.0.0.1:8000/predict -Method Post -ContentType 'application/json' -Body $requestBody | ConvertTo-Json -Depth 5
```

Swagger: <http://127.0.0.1:8000/docs>. `POST /predict` nhận `{"instances": [[64 giá trị pixel]]}`, tối đa 64 ảnh/request. Trả label, xác suất theo thứ tự lớp 0–9, SHA-256 model và thời gian chạy ONNX. `inference_ms` chỉ đo session ONNX, không phải latency toàn request. Đầu vào sai trả HTTP 422. Model được nạp và warm up lúc startup; thiếu model thì process không khởi động.

Dòng `UV_CACHE_DIR` dùng cache riêng để tránh xung đột cache uv đã gặp trên máy phát triển. Request mẫu dự kiến trả chữ số **5**. Đây là nhãn của ảnh test, không phải giá trị được hardcode trong API.

`models/digits.onnx` và `models/metadata.json` được sinh cục bộ, không commit. Khi benchmark ECS và SageMaker, dùng cùng một artifact từ S3 và kiểm tra SHA-256; không train lại độc lập cho mỗi nhánh. Dataset: [scikit-learn load_digits](https://scikit-learn.org/stable/modules/generated/sklearn.datasets.load_digits.html), [UCI nguồn gốc và license CC BY 4.0](https://archive.ics.uci.edu/dataset/80/optical+recognition+of+handwritten+digits). Giữ ghi công nguồn khi sử dụng/phân phối dữ liệu.

## Docker

Tạo model trước khi build. Docker Desktop cần chạy Linux containers.

```powershell
docker build --platform linux/amd64 -t cloud-ml-inference-ecs:local .
docker run --rm --name ml-api -p 127.0.0.1:8000:8000 cloud-ml-inference-ecs:local
```

Chạy lại hai request trên để kiểm tra container. Dừng bằng `docker stop ml-api`. Image chỉ cài dependencies runtime đã khóa hash, chạy user không có quyền root, một worker và một ONNX intra-op thread. Giữ một thread làm điểm khởi đầu; đo tải rồi mới điều chỉnh tài nguyên và concurrency. ALB/ECS dùng `/health` cổng 8000.

Khi đổi dependencies, cập nhật lockfile và requirements trước khi build:

```powershell
uv lock
uv export --frozen --no-dev --no-emit-project --output-file requirements.txt
```

## Lộ trình Phase 1

1. Kiểm chứng local API, model và Docker; lưu kết quả thực tế.
2. Kiểm tra region, budget, LabRole, quyền ECS/Fargate, ECR, ALB, S3 và SageMaker trong Learner Lab.
3. Viết IaC tham chiếu role có sẵn; push image ECR và dựng ECS + ALB. SG task chỉ mở từ SG ALB. Gắn tag Project/Owner.
4. Bổ sung Application Auto Scaling theo `ALBRequestCountPerTarget`, CloudWatch logs/metrics. Đo baseline rồi chọn target và min/max task theo quota/budget.
5. Benchmark p50/p95/p99, throughput, lỗi, scale out/in; so sánh SageMaker với cùng model, payload, tải và điều kiện đo được ghi rõ.
6. Hoàn thiện deploy/cleanup có thể tái lập, chi phí thực, minh chứng gốc, báo cáo, demo, worklog và AI Declaration.

Xem [trạng thái kiểm chứng](docs/STATUS.md). Chưa có kết quả AWS hoặc benchmark cloud ở bản khởi đầu. Không đưa credentials vào repo; chỉ cấu hình temporary credentials Learner Lab ngoài source. API ban đầu chưa có xác thực: dùng local hoặc hạn chế nguồn truy cập ALB trong buổi lab trước khi mở endpoint ra mạng.
