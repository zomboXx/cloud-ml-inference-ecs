# Phạm vi và quyết định thiết kế

Đề tài đăng ký: **Deploying an ML inference API (FastAPI + ONNX Runtime) on ECS with auto scaling**. Ngữ cảnh triển khai là kiểm duyệt tin nhắn tiếng Anh trong một Discord server thử nghiệm. Giảng viên hướng dẫn: Huỳnh Xuân Phụng. Sinh viên thực hiện solo: Nguyễn Đức Phát, MSSV 24110296, lớp CLCO332779_04.

## Phase 1

- FastAPI phục vụ model `unitary/toxic-bert`, dùng bản ONNX FP32 do Xenova chuyển đổi. Không nhận công huấn luyện hoặc tự export artifact này.
- Model trả sáu scores độc lập: toxic, severe_toxic, obscene, threat, insult, identity_hate. Có thể nhiều nhãn cùng cao; đây là multi-label, dùng sigmoid.
- Input tiếng Anh, tối đa 8 texts/request, mỗi text tối đa 4.000 ký tự; tokenizer giới hạn 128 token và trả cờ truncated. Không xem phần văn bản bị cắt hoặc ngôn ngữ chưa kiểm chứng là an toàn.
- Spam là lớp quy tắc tần suất/nội dung lặp, độc lập với model. Cache scores theo guild/model/text; vẫn đếm từng sự kiện spam.
- ECR, ECS Fargate, ALB nội bộ, Application Auto Scaling theo request, S3, CloudWatch; SageMaker là nhánh đối chiếu ở giai đoạn benchmark.
- Gateway Discord tách khỏi API, dự kiến tích hợp tuần 3. Chỉ xử lý guild/channel được cho phép; không kết luận ai đứng sau một tài khoản hoặc chiến dịch.
- Model được đóng gói trong image để cố định phiên bản và đơn giản hóa startup. S3 giữ bản artifact gốc; SHA-256 cho phép đối chiếu cùng model giữa ECS/SageMaker.

## Phạm vi checkpoint

| Tuần | Sản phẩm |
| --- | --- |
| 1, hạn 11/12/2026 | Phạm vi, kiến trúc v1, lý do chọn dịch vụ, Git/Kanban, tagging, nền tảng AWS, worklog |
| 2, hạn 18/12/2026 | Model/API/container chạy thật trên AWS, kiểm tra từng thành phần, source/IaC đã commit, minh chứng và worklog |
| 3, hạn 25/12/2026 | Discord integration, bảo mật, monitoring, hoàn thiện automation |
| 4, hạn 01/01/2027 | Benchmark/scaling, so sánh SageMaker, chi phí, cleanup, báo cáo và demo cuối kỳ |

Tuần 1 được lập báo cáo bổ sung ngày 18/12; không đổi ngày commit, ngày tạo tài nguyên hoặc gán lại công việc thành đã hoàn thành trước 11/12. Issue/milestone gốc đã có từ 10/12; checkbox trên issue chỉ là trạng thái ghi nhận, cần đối chiếu artifact thực.

## Giới hạn lab và chi phí

Region us-east-1; tài khoản Learner Lab được kiểm tra bằng STS, dùng LabRole và LabInstanceProfile có sẵn. Không tạo IAM user/group/role. Tag Project=cloud-ml-inference-ecs, Owner=24110296. Budget ban đầu 50 USD, đã dùng 0 USD theo người học xác nhận đầu phiên 18/12; số này không thay thế billing sau triển khai.

Docker Desktop trên máy chưa khởi động được Linux Engine; phương án thực tế là dùng EC2 t3.small tạm trong Learner Lab để build image, kiểm tra container và gửi request tới ALB nội bộ. Instance không mở inbound và được quản lý qua SSM; phải terminate sau phiên.

Gateway Discord và SageMaker endpoint chưa được coi là đã chạy nếu chưa có minh chứng tương ứng. Không đặt yêu cầu model versioning/A-B test/dynamic batching/quantization của Phase 2–3 vào checkpoint tuần 2.

## Nguồn

- [Trang đề tài topic=746](https://projects-fit.hcmute.edu.vn/?view=student-mytopic&topic=746); topic ID chưa được xác nhận là ProjectNo.
- [Model gốc và license Apache-2.0](https://huggingface.co/unitary/toxic-bert)
- [Bản ONNX có sẵn](https://huggingface.co/Xenova/toxic-bert/tree/main/onnx)
- [Discord Gateway và Message Content Intent](https://docs.discord.com/developers/events/gateway)
- [Discord delete-message và quyền MANAGE_MESSAGES](https://docs.discord.com/developers/resources/message)
