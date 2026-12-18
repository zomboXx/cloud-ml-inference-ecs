# Trạng thái kiểm chứng ngày 18/12/2026

## Đã thực hiện

- Solo: Nguyễn Đức Phát, 24110296. Ảnh đề tài mới hiển thị đã duyệt.
- Giữ 4 milestone và backlog gốc ngày 10/12, bổ sung 14 task có acceptance criteria, estimate và bằng chứng; 12 task kỹ thuật đã hoàn thành, 2 task còn chờ ngày/giờ thực tế worklog.
- Model unitary/toxic-bert tiếng Anh, bản ONNX FP32 do Xenova chuyển đổi, pin revision và đối chiếu hash. Không tự nhận huấn luyện/export weights.
- 17 tests local đạt; kiểm tra input, scores, truncation, batch, startup và chính sách spam/cache. Đây không phải accuracy/F1 benchmark.
- Trong Learner Lab us-east-1: VPC hai AZ, S3/ECR, ECS Fargate 1 vCPU/4 GiB, internal ALB, LabRole/LabInstanceProfile; tags Project/Owner.
- Docker build/run/push trên EC2 t3.small tạm trong đúng Learner Lab vì Docker Desktop local chưa chạy Linux Engine.
- API qua ALB: health ready, dự đoán thật hai câu mẫu, invalid input trả 422. CloudWatch logs và policy scaling 1–2 task đã cấu hình; chưa benchmark scale-out/in hoặc tối ưu target.
- Hai báo cáo Word/PDF/Markdown được lập ngày 18/12: tuần 1 là bản bổ sung sau hạn 11/12; tuần 2 có core AWS và minh chứng thực.
- Cleanup đã kiểm tra: API/foundation stacks deleted; EC2 tạm terminated; còn 0 EC2 hoạt động, 0 VPC, 0 EBS volume thuộc tag dự án. Không tác động stack seed của lab.

## Còn phải hoàn thiện

- Sinh viên bổ sung ngày/giờ thực tế, tự chạy lại/đối chiếu và giải thích code/cấu hình; chưa xác nhận đủ 8 giờ/tuần. Không quy thời gian agent thành giờ của sinh viên.
- Chưa nộp báo cáo lên projects-fit; chưa có xác nhận chấp thuận nộp muộn tuần 1.
- Tuần 3: gateway Discord, chính sách hành động, secrets và monitoring hoàn chỉnh.
- Tuần 4: benchmark latency/throughput/scaling, so sánh SageMaker, chi phí thực và demo cuối kỳ. SageMaker mới kiểm tra list/quota, chưa có endpoint so sánh.
- Budget đầu phiên là 0/50 USD do người học xác nhận. Cost Explorer trả dữ liệu estimated/chưa đủ; không khẳng định chi phí sau phiên bằng 0.

## Liên kết

[Scope](SCOPE.md) · [Kanban](management/KANBAN.md) · [Bằng chứng](EVIDENCE.md) · [Cleanup](evidence/aws/cleanup-verification.json) · [Tuần 1](reports/week1.md) · [Tuần 2](reports/week2.md)

## AI Declaration

Codex hỗ trợ nghiên cứu, code/tests/templates, GitHub, thực thi kiểm tra trên phiên lab do người học mở, thu minh chứng và soạn báo cáo. Người học xác nhận solo, mở lab và nhập credentials cục bộ. Việc tự kiểm chứng/hiểu và thời gian thực tế của sinh viên cần xác nhận riêng. Prototype chữ số ngày 15/12 được giữ trong lịch sử commit 41c16bb; các số liệu chữ số không áp dụng cho toxicity.
