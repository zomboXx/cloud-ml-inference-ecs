# Ma trận truy vết bằng chứng

| Yêu cầu | Artifact / minh chứng |
| --- | --- |
| Phạm vi, model và giới hạn | [SCOPE](SCOPE.md) |
| Kiến trúc v1 | [PNG](architecture-v1.png) |
| Backlog / worklog | [Kanban](management/KANBAN.md), [issues](https://github.com/zomboXx/cloud-ml-inference-ecs/issues) |
| Nền tảng AWS | [Stack JSON](evidence/aws/foundation-stack.json), [ảnh Console](evidence/screenshots/foundation-overview.png) |
| Model ONNX | [Manifest](evidence/model-manifest.json), [script tải/hash](../scripts/download_model.py) |
| Tests local | [Output đã ghi nhận](evidence/local-tests.txt) |
| Build/container/ECR | [SSM output](evidence/aws/image-build-and-container-test.json), [ECR](evidence/aws/ecr-image.json) |
| Core API trên AWS | [ECS](evidence/aws/ecs-service.json), [ALB health](evidence/aws/alb-target-health.json), [HTTP smoke](evidence/aws/aws-api-smoke.json) |
| Tái lập / cleanup | [Templates](../infra), [Script](../scripts/aws_lab.py), [Cleanup](evidence/aws/cleanup.json) |

Các liên kết tới bước đang thực hiện chỉ trở thành bằng chứng khi file kết quả tồn tại; trạng thái cuối được ghi trong STATUS.md.
