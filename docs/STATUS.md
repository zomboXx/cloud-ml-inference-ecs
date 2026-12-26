# Trạng thái triển khai tuần 3

## Đã hoàn thành

- FastAPI và ONNX Runtime phục vụ model toxic-bert tiếng Anh trên ECS Fargate; ECR, S3, ALB nội bộ và Application Auto Scaling.
- Gateway Discord trên EC2 trong VPC gọi API qua ALB; chỉ xử lý các server được cấu hình, toxicity theo channel, spam theo server và cache TTL 60 giây.
- Hai chế độ observe/delete; delete yêu cầu danh sách channel riêng và quyền Manage Messages. Nội dung bị cắt, kết quả review, lỗi API và ngoài phạm vi không bị xóa.
- 78 tests local đạt. Lần thử AWS delete với bốn tin mới giữ hai tin hợp lệ và xóa hai tin toxic/spam; CloudWatch và Discord REST được đối chiếu theo message ID. Hai request /predict tương ứng.
- Token qua SSM SecureString; container non-root/read-only; Security Groups giới hạn luồng client → ALB → task.
- CloudWatch logs, dashboard ECS/ALB và hai alarm target tracking. Scaling min 1/max 2 task đã cấu hình, chưa kiểm thử scale-out/in dưới tải.
- Đã cleanup cả hai phiên AWS ngày 24/12; kết quả kiểm tra tài nguyên dự án đều về 0. Stack seed của Lab được giữ nguyên.
- Báo cáo tuần 1, tuần 2 R2 và tuần 3 đã được GVHD duyệt. Giờ cũ không xác định được giữ nguyên; nhật ký cá nhân và khai báo AI được quản lý riêng ngoài repository.

## Còn lại

- Tuần 4: benchmark k6, lưu thời điểm scale-out/in cùng số task, ALBRequestCountPerTarget và CPU; so sánh SageMaker theo quyền Learner Lab, chi phí, báo cáo cuối và demo.
- Phạm vi kiểm chứng là chức năng. Chưa có accuracy/F1 trên tập đại diện hoặc đánh giá ngưỡng 0,9.

## Nguồn

[Luồng observe](evidence/week3/end-to-end-discord-aws.json) · [Luồng delete](evidence/week3-delete/end-to-end-delete.json) · [Cleanup](evidence/week3-delete/cleanup-verification.json) · [Resource audit](evidence/week3-delete/cleanup-resource-audit.json) · [Gateway](discord-gateway.md) · [Triển khai](aws-week3.md) · [Kanban](management/KANBAN.md)
