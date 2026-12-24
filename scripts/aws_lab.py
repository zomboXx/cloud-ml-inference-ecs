"""Small, resumable Learner Lab deployment with raw evidence and explicit cleanup."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import shlex
import tarfile
import time
from zoneinfo import ZoneInfo

import boto3
from botocore.exceptions import ClientError

ROOT = Path(__file__).resolve().parents[1]
PROJECT = "cloud-ml-inference-ecs"
OWNER = "24110296"
STATE = ROOT / "evidence-private" / "lab-state.json"
EVIDENCE = ROOT / "docs" / "evidence" / "aws"


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")


class Lab:
    def __init__(self, state_path=None, evidence_dir=None, image_prefix="week2"):
        self.state_path = Path(state_path) if state_path is not None else STATE
        self.evidence_dir = Path(evidence_dir) if evidence_dir is not None else EVIDENCE
        self.image_prefix = image_prefix
        self.session = boto3.Session(profile_name="learner-lab-ml")
        if self.session.region_name not in {"us-east-1", "us-west-2"}:
            raise ValueError("Only Learner Lab regions are allowed")
        identity = self.session.client("sts").get_caller_identity()
        if ":assumed-role/voclabs/" not in identity["Arn"]:
            raise ValueError("Expected the Learner Lab voclabs session; do not use a personal account")
        self.account, self.region = identity["Account"], self.session.region_name
        self.role = f"arn:aws:iam::{self.account}:role/LabRole"
        self.state = json.loads(self.state_path.read_text()) if self.state_path.exists() else {}
        if self.state and self.state.get("account") != self.account:
            raise ValueError("State belongs to a different account")
        self.state.update(account=self.account, region=self.region)

    def record(self, name, data):
        save(self.evidence_dir / f"{name}.json", {"captured_at": datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).isoformat(), "account_id": self.account, "region": self.region, "source": "AWS SDK API or original SSM command output", "data": data})

    def persist(self):
        save(self.state_path, self.state)

    def stack(self, name, template, parameters=None):
        client = self.session.client("cloudformation")
        body = (ROOT / "infra" / f"{template}.json").read_text()
        validation = client.validate_template(TemplateBody=body)
        self.record(f"validate-{template}", validation)
        try:
            existing = client.describe_stacks(StackName=name)["Stacks"][0]
            tags = {item["Key"]: item["Value"] for item in existing.get("Tags", [])}
            if tags.get("Project") != PROJECT or tags.get("Owner") != OWNER:
                raise ValueError("Existing stack tags do not match this project")
            print(f"Existing {name}: {existing['StackStatus']}", flush=True)
        except ClientError as error:
            if error.response["Error"]["Code"] != "ValidationError":
                raise
            client.create_stack(StackName=name, TemplateBody=body, Parameters=[{"ParameterKey": key, "ParameterValue": value} for key, value in (parameters or {}).items()], RoleARN=self.role, Tags=[{"Key": "Project", "Value": PROJECT}, {"Key": "Owner", "Value": OWNER}])
        while True:
            stack = client.describe_stacks(StackName=name)["Stacks"][0]
            status = stack["StackStatus"]
            print(f"{name}: {status}", flush=True)
            if status.endswith("_COMPLETE") and "ROLLBACK" not in status:
                self.record(template + "-stack", stack)
                return {item["OutputKey"]: item["OutputValue"] for item in stack.get("Outputs", [])}
            if "FAILED" in status or "ROLLBACK" in status:
                self.record(template + "-failure", client.describe_stack_events(StackName=name)["StackEvents"])
                raise RuntimeError(f"Stack failed: {status}; inspect raw stack events")
            time.sleep(15)

    def foundation(self):
        if self.state.get("cleaned_up_at"):
            self.state = {"account": self.account, "region": self.region}
            self.persist()
        self.record("identity", self.session.client("sts").get_caller_identity())
        self.record("LabRole", self.session.client("iam").get_role(RoleName="LabRole")["Role"])
        self.state["foundation"] = self.stack("ml-inference-foundation", "foundation")
        self.persist()

    def start_builder(self):
        if self.state.get("builder"):
            print("Existing builder " + self.state["builder"], flush=True)
            return
        ami = self.session.client("ssm").get_parameter(Name="/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64")["Parameter"]["Value"]
        foundation = self.state["foundation"]
        resource_tags = [{"Key": "Project", "Value": PROJECT}, {"Key": "Owner", "Value": OWNER}]
        result = self.session.client("ec2").run_instances(ImageId=ami, InstanceType="t3.small", MinCount=1, MaxCount=1, IamInstanceProfile={"Name": "LabInstanceProfile"}, NetworkInterfaces=[{"DeviceIndex": 0, "SubnetId": foundation["Subnet1"], "Groups": [foundation["ClientSecurityGroup"]], "AssociatePublicIpAddress": True}], BlockDeviceMappings=[{"DeviceName": "/dev/xvda", "Ebs": {"VolumeSize": 20, "VolumeType": "gp3", "DeleteOnTermination": True}}], MetadataOptions={"HttpTokens": "required"}, TagSpecifications=[{"ResourceType": "instance", "Tags": resource_tags + [{"Key": "Name", "Value": "ml-temporary-builder"}]}, {"ResourceType": "volume", "Tags": resource_tags}])
        self.state["builder"] = result["Instances"][0]["InstanceId"]
        self.persist()
        self.record("builder-created", result["Instances"][0])
        print("Created temporary builder " + self.state["builder"], flush=True)

    def command(self, name, commands, timeout=1800):
        ssm = self.session.client("ssm")
        instance = self.state["builder"]
        for _ in range(40):
            nodes = ssm.describe_instance_information(Filters=[{"Key": "InstanceIds", "Values": [instance]}])["InstanceInformationList"]
            if nodes and nodes[0]["PingStatus"] == "Online":
                break
            print("Waiting for builder SSM agent...", flush=True)
            time.sleep(10)
        else:
            raise RuntimeError("SSM agent did not become available")
        command_id = ssm.send_command(InstanceIds=[instance], DocumentName="AWS-RunShellScript", Parameters={"commands": ["set -eu"] + commands, "executionTimeout": [str(timeout)]}, TimeoutSeconds=timeout)["Command"]["CommandId"]
        print(f"SSM {name}: {command_id}", flush=True)
        while True:
            try:
                result = ssm.get_command_invocation(CommandId=command_id, InstanceId=instance)
            except ssm.exceptions.InvocationDoesNotExist:
                time.sleep(3)
                continue
            if result["Status"] not in {"Pending", "InProgress", "Delayed"}:
                self.record(name, result)
                print(result.get("StandardOutputContent", "")[-7000:], flush=True)
                if result["Status"] != "Success":
                    print(result.get("StandardErrorContent", "")[-3000:], flush=True)
                    raise RuntimeError(f"SSM command failed: {result['Status']}")
                return result
            print(f"SSM {name}: {result['Status']}", flush=True)
            time.sleep(15)

    def build(self):
        foundation = self.state["foundation"]
        archive = ROOT / "evidence-private" / "source.tar.gz"
        with tarfile.open(archive, "w:gz") as tar:
            for name in ["app", "models/toxic-bert", "requirements.txt", "Dockerfile"]:
                tar.add(ROOT / name, arcname=name, filter=lambda entry: None if "__pycache__" in entry.name or entry.name.endswith(".part") else entry)
        bucket = foundation["Bucket"]
        s3 = self.session.client("s3")
        print(f"Uploading build source ({archive.stat().st_size // 1024**2} MiB)", flush=True)
        s3.upload_file(str(archive), bucket, "build/source.tar.gz")
        for name in ["model.onnx", "tokenizer.json", "config.json", "manifest.json"]:
            s3.upload_file(str(ROOT / "models" / "toxic-bert" / name), bucket, "models/toxic-bert/" + name)
        self.record("s3-artifacts", s3.list_objects_v2(Bucket=bucket)["Contents"])
        tag = self.image_prefix + "-" + datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
        uri = foundation["RepositoryUri"] + ":" + tag
        self.state["image"] = uri
        self.persist()
        registry = foundation["RepositoryUri"].split("/")[0]
        self.command("image-build-and-container-test", [
            "dnf install -y docker > /var/log/ml-docker-install.log 2>&1 || { tail -n 50 /var/log/ml-docker-install.log; exit 1; }",
            "systemctl enable --now docker", "mkdir -p /opt/ml-source",
            f"aws s3 cp s3://{bucket}/build/source.tar.gz /tmp/ml-source.tar.gz --only-show-errors",
            "tar -xzf /tmp/ml-source.tar.gz -C /opt/ml-source", "cd /opt/ml-source",
            f"docker build -t {shlex.quote(uri)} .",
            f"aws ecr get-login-password --region {self.region} | docker login --username AWS --password-stdin {registry}",
            f"docker push {shlex.quote(uri)}",
            f"docker run -d --name ml-smoke -p 127.0.0.1:8000:8000 {shlex.quote(uri)}",
            "for attempt in $(seq 1 60); do if curl -sf http://127.0.0.1:8000/health > /tmp/ml-health.json; then break; fi; sleep 3; done",
            "cat /tmp/ml-health.json",
            "curl -fsS http://127.0.0.1:8000/predict -H 'Content-Type: application/json' -d '{\"texts\":[\"Thank you for your help.\",\"You are a stupid idiot.\"]}'",
            "docker stop ml-smoke && docker rm ml-smoke",
        ], timeout=2400)
        self.record("ecr-image", self.session.client("ecr").describe_images(repositoryName=PROJECT, imageIds=[{"imageTag": tag}])["imageDetails"])

    def deploy(self):
        f = self.state["foundation"]
        parameters = {"VpcId": f["Vpc"], "Subnet1": f["Subnet1"], "Subnet2": f["Subnet2"], "ClientSecurityGroup": f["ClientSecurityGroup"], "ClusterName": f["Cluster"], "ImageUri": self.state["image"], "LabRoleArn": self.role}
        self.state["inference"] = self.stack("ml-inference-api", "inference", parameters)
        self.persist()
        self.snapshot()

    def snapshot(self):
        f = self.state["foundation"]
        self.record("ecs-service", self.session.client("ecs").describe_services(cluster=f["Cluster"], services=[PROJECT + "-api"])["services"])
        if "inference" in self.state:
            self.record("alb-target-health", self.session.client("elbv2").describe_target_health(TargetGroupArn=self.state["inference"]["TargetGroupArn"]))
        self.record("auto-scaling", self.session.client("application-autoscaling").describe_scalable_targets(ServiceNamespace="ecs"))
        self.record("sagemaker-access-check", self.session.client("sagemaker").list_endpoints(MaxResults=10))

    def test(self):
        url = self.state["inference"]["ApiUrl"]
        self.command("aws-api-smoke", [f"printf 'Account={self.account} Region={self.region} UTC='; date -u +%FT%TZ", f"curl -fsS {url}/health", f"curl -fsS {url}/predict -H 'Content-Type: application/json' -d '{{\"texts\":[\"Thank you for your help.\",\"You are a stupid idiot.\"]}}'", f"curl -s -o /tmp/invalid-response.json -w '\\ninvalid_http_status=%{{http_code}}\\n' {url}/predict -H 'Content-Type: application/json' -d '{{\"texts\":[]}}'", "cat /tmp/invalid-response.json"])
        self.snapshot()

    def cleanup(self):
        # Only delete exact resources recorded from this project's stack in this account.
        cfn = self.session.client("cloudformation")
        if "inference" in self.state:
            cfn.delete_stack(StackName="ml-inference-api")
            print("Deleting inference stack...", flush=True)
            cfn.get_waiter("stack_delete_complete").wait(StackName="ml-inference-api", WaiterConfig={"Delay": 10, "MaxAttempts": 90})
        if self.state.get("builder"):
            ec2 = self.session.client("ec2")
            description = ec2.describe_instances(InstanceIds=[self.state["builder"]])["Reservations"][0]["Instances"][0]
            tags = {item["Key"]: item["Value"] for item in description.get("Tags", [])}
            if tags.get("Project") != PROJECT or tags.get("Owner") != OWNER:
                raise ValueError("Builder tags do not match; refusing termination")
            ec2.terminate_instances(InstanceIds=[self.state["builder"]])
            ec2.get_waiter("instance_terminated").wait(InstanceIds=[self.state["builder"]], WaiterConfig={"Delay": 10, "MaxAttempts": 60})
        if "foundation" in self.state:
            bucket = self.state["foundation"]["Bucket"]
            if bucket != f"{PROJECT}-{self.account}-{self.region}":
                raise ValueError("Unexpected bucket; refusing deletion")
            s3 = self.session.client("s3")
            for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket):
                if page.get("Contents"):
                    s3.delete_objects(Bucket=bucket, Delete={"Objects": [{"Key": item["Key"]} for item in page["Contents"]]})
            cfn.delete_stack(StackName="ml-inference-foundation")
            print("Deleting foundation stack...", flush=True)
            cfn.get_waiter("stack_delete_complete").wait(StackName="ml-inference-foundation", WaiterConfig={"Delay": 10, "MaxAttempts": 90})
        self.record("cleanup", {"status": "project stacks deleted; temporary builder terminated", "stacks": cfn.list_stacks(StackStatusFilter=["CREATE_COMPLETE", "UPDATE_COMPLETE"])["StackSummaries"]})
        self.state["cleaned_up_at"] = datetime.now(timezone.utc).isoformat()
        self.persist()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["foundation", "start-builder", "build", "deploy", "test", "snapshot", "cleanup"])
    args = parser.parse_args()
    lab = Lab()
    getattr(lab, args.action.replace("-", "_"))()
