# Ma trận truy vết bằng chứng

| Nội dung | Source và minh chứng |
| --- | --- |
| Phạm vi và kiến trúc ban đầu | [Scope](SCOPE.md), [kiến trúc v1](architecture-v1.png) |
| Model ONNX có pin revision/hash | [Manifest](evidence/model-manifest.json), [script tải](../scripts/download_model.py) |
| API và container tuần 2 | [Source](../app/main.py), [AWS smoke](evidence/aws/aws-api-smoke.json), [ECS](evidence/aws/ecs-service.json) |
| Discord qua AWS observe | [Bốn tin thật](evidence/week3/end-to-end-discord-aws.json) |
| Điều kiện và hành động xóa | [Actions](../app/actions.py), [tests](../tests/test_actions.py), [78 tests local](evidence/week3-delete/actions-local-2026-12-24.json) |
| Discord qua AWS delete | [Quyết định, hành động và trạng thái Discord](evidence/week3-delete/end-to-end-delete.json), [log gateway](evidence/week3-delete/gateway-cloudwatch-events.json) |
| Phạm vi và secret | [Runtime scope](evidence/week3-delete/runtime-scope.json), [SecureString metadata](evidence/week3-delete/gateway-secret-metadata.json) |
| ECS và ALB của lần thử delete | [ECS](evidence/week3-delete/ecs-service.json), [target health](evidence/week3-delete/alb-target-health.json) |
| Giám sát và tự động hóa | [Dashboard IaC](../infra/monitoring.py), [script triển khai/cleanup](../scripts/aws_week3.py) |
| Cleanup lần thử delete | [Verification](evidence/week3-delete/cleanup-verification.json), [resource audit](evidence/week3-delete/cleanup-resource-audit.json) |
| Backlog và trạng thái | [Kanban](management/KANBAN.md), [STATUS](STATUS.md), [issues](https://github.com/zomboXx/cloud-ml-inference-ecs/issues) |

Ảnh AWS Console nguyên gốc, Word/PDF, nhật ký cá nhân và khai báo AI được lưu cùng bộ báo cáo ngoài repository. Số liệu trên là kiểm chứng chức năng; benchmark tải, scale-out/in và SageMaker thuộc công việc tuần 4.
