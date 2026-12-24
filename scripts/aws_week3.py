"""Discord gateway on the temporary VPC client; secret values never enter SSM commands."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import shlex
import sys
import tarfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from botocore.exceptions import ClientError

from app.discord_bot import load_config
from infra.monitoring import dashboard
from scripts.aws_lab import Lab, OWNER, PROJECT, ROOT

STATE = ROOT / "evidence-private" / "week3-state.json"
EVIDENCE = ROOT.parents[1] / "05_Minh_chung_AWS" / "Tuan_03" / "aws"
PARAMETER = f"/{PROJECT}/discord-gateway"
LOG_GROUP = f"/ecs/{PROJECT}-gateway"
TAGS = {"Project": PROJECT, "Owner": OWNER}
DASHBOARD = f"{PROJECT}-{OWNER}-week3"


def assert_owned(tags):
    if any(tags.get(key) != value for key, value in TAGS.items()):
        raise ValueError("Resource tags do not match this project; stopping")


class Week3Lab(Lab):
    def __init__(self):
        super().__init__(state_path=STATE, evidence_dir=EVIDENCE, image_prefix="week3-api")

    def snapshot(self):
        cluster = self.state["foundation"]["Cluster"]
        self.record("ecs-service", self.session.client("ecs").describe_services(
            cluster=cluster, services=[PROJECT + "-api"])["services"])
        if "inference" in self.state:
            self.record("alb-target-health", self.session.client("elbv2").describe_target_health(
                TargetGroupArn=self.state["inference"]["TargetGroupArn"]))
        self.record("auto-scaling", self.session.client("application-autoscaling").describe_scalable_targets(
            ServiceNamespace="ecs"))

    def build_gateway(self):
        foundation = self.state["foundation"]
        archive = ROOT / "evidence-private" / "gateway-source.tar.gz"
        with tarfile.open(archive, "w:gz") as tar:
            for name in ("app/__init__.py", "app/gateway.py", "app/policy.py", "app/discord_bot.py", "app/actions.py",
                         "requirements-gateway.txt", "Dockerfile.gateway"):
                tar.add(ROOT / name, arcname=name)
        bucket = foundation["Bucket"]
        self.session.client("s3").upload_file(str(archive), bucket, "build/gateway-source.tar.gz")
        tag = "week3-gateway-" + datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
        uri = foundation["RepositoryUri"] + ":" + tag
        self.state["gateway_image"] = uri
        self.persist()
        registry = foundation["RepositoryUri"].split("/")[0]
        self.command("gateway-image-build", [
            "mkdir -p /opt/ml-gateway-source",
            f"aws s3 cp s3://{bucket}/build/gateway-source.tar.gz /tmp/ml-gateway-source.tar.gz --only-show-errors",
            "tar -xzf /tmp/ml-gateway-source.tar.gz -C /opt/ml-gateway-source",
            "cd /opt/ml-gateway-source",
            f"docker build -f Dockerfile.gateway -t {shlex.quote(uri)} .",
            f"aws ecr get-login-password --region {self.region} | docker login --username AWS --password-stdin {registry}",
            f"docker push {shlex.quote(uri)}",
        ])
        self.record("gateway-ecr-image", self.session.client("ecr").describe_images(
            repositoryName=PROJECT, imageIds=[{"imageTag": tag}])["imageDetails"])

    def configure_gateway_secret(self):
        config = load_config()
        ssm = self.session.client("ssm")
        matches = ssm.describe_parameters(ParameterFilters=[
            {"Key": "Name", "Option": "Equals", "Values": [PARAMETER]}])["Parameters"]
        if matches:
            assert_owned({item["Key"]: item["Value"] for item in ssm.list_tags_for_resource(
                ResourceType="Parameter", ResourceId=PARAMETER)["TagList"]})
        value = {"token": config.token, "guild_ids": sorted(config.settings.guild_ids),
                 "toxicity_channels": sorted(config.settings.toxicity_channels),
                 "api_url": self.state["inference"]["ApiUrl"], "threshold": config.settings.threshold,
                 "mode": config.actions.mode, "delete_channels": sorted(config.actions.delete_channels)}
        self.state["gateway_parameter"] = PARAMETER
        self.persist()
        options = {"Name": PARAMETER, "Type": "SecureString", "Value": json.dumps(value),
                   "Overwrite": bool(matches)}
        if not matches:
            options["Tags"] = [{"Key": key, "Value": value} for key, value in TAGS.items()]
        result = ssm.put_parameter(**options)
        # Only non-secret API metadata is recorded.
        self.record("gateway-secret-metadata", {"Name": PARAMETER, "Type": "SecureString",
                                                "Version": result["Version"]})

    def start_gateway(self):
        self.configure_gateway_secret()
        logs = self.session.client("logs")
        try:
            logs.create_log_group(logGroupName=LOG_GROUP, tags=TAGS)
        except logs.exceptions.ResourceAlreadyExistsException:
            assert_owned(logs.list_tags_log_group(logGroupName=LOG_GROUP)["tags"])
        self.state["gateway_log_group"] = LOG_GROUP
        self.state["gateway_log_stream"] = "gateway-" + self.state["builder"]
        self.persist()
        logs.put_retention_policy(logGroupName=LOG_GROUP, retentionInDays=3)
        self.command("gateway-start", [
            "if docker container inspect ml-discord-gateway >/dev/null 2>&1; then echo 'Gateway container already exists; stop it before starting again'; exit 1; fi",
            "install -d -m 0700 /run/ml-gateway",
            f"umask 077; aws ssm get-parameter --region {self.region} --name {shlex.quote(PARAMETER)} --with-decryption --query Parameter.Value --output text > /run/ml-gateway/discord.json",
            "chown 10001:10001 /run/ml-gateway/discord.json; chmod 0400 /run/ml-gateway/discord.json",
            "docker run -d --name ml-discord-gateway --read-only --cap-drop ALL --security-opt no-new-privileges:true "
            "--tmpfs /tmp:rw,nosuid,noexec,size=16m "
            "--mount type=bind,source=/run/ml-gateway/discord.json,target=/run/secrets/discord.json,readonly "
            f"--log-driver awslogs --log-opt awslogs-region={self.region} "
            f"--log-opt awslogs-group={LOG_GROUP} --log-opt awslogs-stream={self.state['gateway_log_stream']} "
            + shlex.quote(self.state["gateway_image"]),
            "docker inspect --format '{{json .State}}' ml-discord-gateway",
        ])

    def stop_gateway(self):
        description = self.session.client("ec2").describe_instances(
            InstanceIds=[self.state["builder"]])["Reservations"][0]["Instances"][0]
        assert_owned({item["Key"]: item["Value"] for item in description.get("Tags", [])})
        if description["State"]["Name"] == "running":
            self.command("gateway-stop", [
                "if docker container inspect ml-discord-gateway >/dev/null 2>&1; then docker rm -f ml-discord-gateway; fi",
                "if test -f /run/ml-gateway/discord.json; then rm -f /run/ml-gateway/discord.json; fi",
            ])

    def collect(self):
        self.snapshot()
        logs = self.session.client("logs")
        if self.state.get("gateway_log_group"):
            try:
                data = logs.get_log_events(logGroupName=LOG_GROUP,
                                           logStreamName=self.state["gateway_log_stream"], startFromHead=True)
            except logs.exceptions.ResourceNotFoundException:
                data = {"events": [], "note": "Gateway log stream not created yet"}
            self.record("gateway-cloudwatch-events", data)
        streams = logs.describe_log_streams(logGroupName=f"/ecs/{PROJECT}",
                                            orderBy="LastEventTime", descending=True, limit=1)["logStreams"]
        if streams:
            self.record("api-cloudwatch-events", logs.get_log_events(
                logGroupName=f"/ecs/{PROJECT}", logStreamName=streams[0]["logStreamName"], startFromHead=True))

    def monitoring(self):
        cloudwatch = self.session.client("cloudwatch")
        existing = cloudwatch.list_dashboards(DashboardNamePrefix=DASHBOARD)["DashboardEntries"]
        if any(item["DashboardName"] == DASHBOARD for item in existing) and self.state.get("dashboard") != DASHBOARD:
            raise ValueError("Dashboard already exists outside the current deployment state")
        body = dashboard(self.region, self.state["foundation"]["Cluster"], PROJECT + "-api",
                         self.state["inference"]["LoadBalancerArn"], LOG_GROUP)
        result = cloudwatch.put_dashboard(DashboardName=DASHBOARD, DashboardBody=json.dumps(body))
        self.state["dashboard"] = DASHBOARD
        self.persist()
        self.record("dashboard", {"name": DASHBOARD, "definition": body, "response": result})
        if result.get("DashboardValidationMessages"):
            raise RuntimeError("Dashboard returned validation messages; inspect the recorded response")
        policies = self.session.client("application-autoscaling").describe_scaling_policies(
            ServiceNamespace="ecs", ResourceId="service/" + self.state["foundation"]["Cluster"] + "/" + PROJECT + "-api",
            ScalableDimension="ecs:service:DesiredCount")["ScalingPolicies"]
        self.record("scaling-policies", policies)
        alarms = [alarm["AlarmName"] for policy in policies for alarm in policy.get("Alarms", [])]
        if alarms:
            self.record("scaling-cloudwatch-alarms", cloudwatch.describe_alarms(AlarmNames=alarms))

    def cleanup(self):
        # Remove billable compute/network resources before optional secret/log cleanup.
        for name, key in (("ml-inference-api", "inference"), ("ml-inference-foundation", "foundation")):
            try:
                stack = self.session.client("cloudformation").describe_stacks(StackName=name)["Stacks"][0]
            except ClientError as error:
                if error.response["Error"]["Code"] != "ValidationError":
                    raise
                self.state.pop(key, None)
                continue
            assert_owned({item["Key"]: item["Value"] for item in stack.get("Tags", [])})
            outputs = {item["OutputKey"]: item["OutputValue"] for item in stack.get("Outputs", [])}
            if key == "foundation" and not outputs:
                cfn = self.session.client("cloudformation")
                cfn.delete_stack(StackName=name)
                cfn.get_waiter("stack_delete_complete").wait(StackName=name)
                self.state.pop(key, None)
            else:
                self.state[key] = outputs
        self.persist()
        super().cleanup()
        if self.state.get("dashboard"):
            if self.state["dashboard"] != DASHBOARD:
                raise ValueError("Unexpected dashboard name; refusing deletion")
            self.session.client("cloudwatch").delete_dashboards(DashboardNames=[DASHBOARD])
        ssm = self.session.client("ssm")
        parameters = ssm.describe_parameters(ParameterFilters=[
            {"Key": "Name", "Option": "Equals", "Values": [PARAMETER]}])["Parameters"]
        if parameters and self.state.get("gateway_parameter"):
            tags = ssm.list_tags_for_resource(ResourceType="Parameter", ResourceId=PARAMETER)["TagList"]
            assert_owned({item["Key"]: item["Value"] for item in tags})
            ssm.delete_parameter(Name=PARAMETER)
        logs = self.session.client("logs")
        if self.state.get("gateway_log_group"):
            try:
                assert_owned(logs.list_tags_log_group(logGroupName=LOG_GROUP)["tags"])
                logs.delete_log_group(logGroupName=LOG_GROUP)
            except logs.exceptions.ResourceNotFoundException:
                pass
        ec2 = self.session.client("ec2")
        project_filter = [{"Name": "tag:Project", "Values": [PROJECT]}, {"Name": "tag:Owner", "Values": [OWNER]}]
        instances = ec2.describe_instances(Filters=project_filter + [
            {"Name": "instance-state-name", "Values": ["pending", "running", "stopping", "stopped"]}])
        verification = {"active_project_ec2": sum(len(r["Instances"]) for r in instances["Reservations"]),
                        "project_vpcs_remaining": len(ec2.describe_vpcs(Filters=project_filter)["Vpcs"]),
                        "project_volumes_remaining": len(ec2.describe_volumes(Filters=project_filter)["Volumes"]),
                        "gateway_parameters_remaining": len(ssm.describe_parameters(ParameterFilters=[
                            {"Key": "Name", "Option": "Equals", "Values": [PARAMETER]}])["Parameters"]),
                        "gateway_log_groups_remaining": sum(group["logGroupName"] == LOG_GROUP for group in
                            logs.describe_log_groups(logGroupNamePrefix=LOG_GROUP)["logGroups"]),
                        "dashboards_remaining": sum(item["DashboardName"] == DASHBOARD for item in
                            self.session.client("cloudwatch").list_dashboards(DashboardNamePrefix=DASHBOARD)["DashboardEntries"])}
        self.record("cleanup-verification", verification)
        if any(verification.values()):
            raise RuntimeError("Project resources remain; inspect cleanup verification")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Week 3 gateway deployment; no new IAM roles")
    parser.add_argument("action", choices=["foundation", "start-builder", "build", "deploy", "test", "snapshot",
                                          "build-gateway", "start-gateway", "stop-gateway", "collect", "monitoring", "cleanup"])
    action = parser.parse_args().action
    lab = Week3Lab()
    getattr(lab, action.replace("-", "_"))()
