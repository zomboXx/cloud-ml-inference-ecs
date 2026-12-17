# Quản lý backlog, workload và worklog

Repo dùng Kanban theo checkpoint tuần, lấy 4 milestone gốc tạo ngày 10/12 làm sprint. Không khẳng định đã tổ chức đầy đủ Scrum ceremonies hoặc daily stand-up trong các tuần đã qua.

- [Backlog gốc](https://github.com/zomboXx/cloud-ml-inference-ecs/issues?q=is%3Aissue)
- [Bốn sprint/milestone](https://github.com/zomboXx/cloud-ml-inference-ecs/milestones)
- [Kanban snapshot trong repo](KANBAN.md)
- [Danh mục task chi tiết và estimate](github_tasks.json)

Các issue gốc #1, #3–#11 là đầu việc tổng. Task S1-/S2- là các phần chi tiết để gắn tiêu chí và bằng chứng; không cộng estimate của cả cha và con hai lần.

## Trạng thái

Todo → In progress → Review/Done. Blocked là công việc có phụ thuộc chưa được đáp ứng. Issue đóng khi có artifact và kết quả kiểm chứng gắn link; xác nhận tác quyền/thời gian cá nhân được theo dõi riêng, không suy từ việc agent đóng issue.

`sprint:1`, `sprint:2` phân checkpoint; `type:*` phân loại công việc; `status:*` ghi trạng thái. Giữ lại labels gốc của repo. Git tag là mốc phiên bản source; không dùng ngày tag để chứng minh công việc đã hoàn thành trước thời điểm thực tế.

## Workload và worklog

Workload là estimate/khối lượng dự kiến trong backlog. Worklog là thời gian thực tế từng cá nhân, gồm ngày, việc, vai trò, giờ thực và minh chứng. Không đổi estimate thành giờ thực; không suy số giờ từ số commit hoặc thời gian agent chạy.

Ảnh yêu cầu ghi mỗi sinh viên ít nhất 8 giờ/tuần. Hiện người học chưa xác nhận ngày/giờ chi tiết; các cột giờ thực để trống/chờ xác nhận, không khẳng định đã đủ yêu cầu. Người học đã xác nhận solo ngày 18/12/2026.

## Definition of Done

1. Có source/tài liệu đúng phạm vi và acceptance criteria rõ.
2. Kiểm tra phù hợp đã chạy; kết quả lưu nguyên gốc, gắn link commit/issue.
3. Với task AWS: có account, region, thời gian, trạng thái thành phần và cleanup.
4. Cập nhật Kanban, worklog và AI Declaration; không ghi kết quả dự kiến thành kết quả thực tế.
5. Sinh viên phải tự kiểm tra và giải thích phần AI hỗ trợ trước khi sử dụng làm bài nộp/bảo vệ.

## AI Declaration

Codex hỗ trợ nghiên cứu/phạm vi, sinh và sửa source/tests/templates, thực thi các kiểm tra trong phiên được người học cung cấp, tạo issue/labels, thu thập log và soạn báo cáo. Người học đã tự mở Learner Lab, cung cấp credentials qua cửa sổ cục bộ và xác nhận budget. Việc agent thực thi không tự chứng minh sinh viên đã tự làm/hiểu; worklog và kiểm chứng cá nhân đang chờ sinh viên bổ sung.
