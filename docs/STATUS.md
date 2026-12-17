# Trạng thái bắt đầu ngày 15/12/2026

- Người học đã xác nhận truy cập được AWS Academy Learner Lab trong chat ngày 15/12/2026.
- Repo gốc: https://github.com/zomboXx/cloud-ml-inference-ecs, trống khi kiểm tra đầu phiên.
- Đã tạo baseline local, lockfile uv và requirements runtime có hash. Môi trường kiểm tra: Windows, Python 3.12.10, ONNX Runtime 1.32.0.
- Script train/export chạy thành công: 1.437 ảnh train, 360 ảnh test, accuracy test 0,9722222222 (97,22%). Label ONNX khớp scikit-learn trên toàn bộ test split; probabilities khớp với atol=1e-5.
- Artifact kiểm tra có SHA-256 `a4d82312c86e146b7a845d1bbbafa104d8c8d04076a58439239544747ad613ff`.
- `python -m pytest -q`: 9 passed; một cảnh báo deprecation của Starlette TestClient về httpx, không có test lỗi.
- Đã chạy Uvicorn tại localhost:18000 và gọi HTTP thật bằng PowerShell: `/health` trả ready, `/predict` trả đúng label 5 cho request mẫu. Đây là smoke test local, không phải benchmark.
- Docker CLI 29.6.2 có sẵn, nhưng chưa kết nối được Linux Engine. Đã thử `docker desktop start --timeout 30`, kết quả timeout. Dockerfile đã chuẩn bị; chưa build/run container, chưa kiểm chứng runtime Linux.
- Chưa xác nhận region, budget, quota, quyền SageMaker hoặc khả năng dùng LabRole cho ECS trong phiên lab hiện tại.
- Chưa triển khai tài nguyên AWS. Không có minh chứng cloud hoặc số liệu benchmark cloud.
- Thay đổi source đang ở checkout cục bộ, chưa commit/push lên GitHub.

## AI Declaration cho phần khởi tạo

Codex hỗ trợ chọn baseline, sinh code FastAPI, script train/export ONNX, tests, Dockerfile và tài liệu. Các kiểm tra do agent chạy được ghi riêng; sinh viên cần tự chạy, đối chiếu và giải thích trước khi dùng làm bài nộp. Chưa ghi giờ làm của sinh viên hoặc coi các bước do agent chạy là minh chứng sinh viên tự triển khai.
