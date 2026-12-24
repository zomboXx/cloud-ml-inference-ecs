"""CloudWatch dashboard scoped to one ECS service, ALB and gateway log group."""


def dashboard(region, cluster, service, load_balancer_arn, log_group):
    load_balancer = load_balancer_arn.split(":loadbalancer/", 1)[1]
    return {"start": "-PT1H", "periodOverride": "inherit", "widgets": [
        {"type": "metric", "x": 0, "y": 0, "width": 12, "height": 6, "properties": {
            "region": region, "title": "ECS CPU and memory (%)", "period": 60, "stat": "Average",
            "metrics": [["AWS/ECS", name, "ClusterName", cluster, "ServiceName", service]
                        for name in ("CPUUtilization", "MemoryUtilization")],
            "yAxis": {"left": {"min": 0, "max": 100}}}},
        {"type": "metric", "x": 12, "y": 0, "width": 12, "height": 6, "properties": {
            "region": region, "title": "Internal ALB requests per minute", "period": 60, "stat": "Sum",
            "metrics": [["AWS/ApplicationELB", "RequestCount", "LoadBalancer", load_balancer]]}},
        {"type": "metric", "x": 0, "y": 6, "width": 12, "height": 6, "properties": {
            "region": region, "title": "ALB target response time (seconds)", "period": 60, "stat": "Average",
            "metrics": [["AWS/ApplicationELB", "TargetResponseTime", "LoadBalancer", load_balancer]]}},
        {"type": "log", "x": 12, "y": 6, "width": 12, "height": 6, "properties": {
            "region": region, "title": "Recent moderation decisions", "view": "table",
            "query": f"SOURCE '{log_group}' | fields @timestamp, @message "
                     "| filter @message like /moderation_decision/ | sort @timestamp desc | limit 20"}},
    ]}
