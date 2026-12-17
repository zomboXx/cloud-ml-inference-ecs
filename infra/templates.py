"""CloudFormation templates without IAM resource creation or NAT gateways."""
import json
from pathlib import Path


def ref(name):
    return {"Ref": name}


def attr(name, key):
    return {"Fn::GetAtt": [name, key]}


def sub(value):
    return {"Fn::Sub": value}


TAGS = [{"Key": "Project", "Value": ref("Project")}, {"Key": "Owner", "Value": ref("Owner")}]
PARAMETERS = {"Project": {"Type": "String", "Default": "cloud-ml-inference-ecs"}, "Owner": {"Type": "String", "Default": "24110296"}}


def foundation():
    resources = {
        "Vpc": {"Type": "AWS::EC2::VPC", "Properties": {"CidrBlock": "10.42.0.0/16", "EnableDnsSupport": True, "EnableDnsHostnames": True, "Tags": TAGS}},
        "InternetGateway": {"Type": "AWS::EC2::InternetGateway", "Properties": {"Tags": TAGS}},
        "GatewayAttachment": {"Type": "AWS::EC2::VPCGatewayAttachment", "Properties": {"VpcId": ref("Vpc"), "InternetGatewayId": ref("InternetGateway")}},
        "RouteTable": {"Type": "AWS::EC2::RouteTable", "Properties": {"VpcId": ref("Vpc"), "Tags": TAGS}},
        "InternetRoute": {"Type": "AWS::EC2::Route", "DependsOn": "GatewayAttachment", "Properties": {"RouteTableId": ref("RouteTable"), "DestinationCidrBlock": "0.0.0.0/0", "GatewayId": ref("InternetGateway")}},
        "ClientSecurityGroup": {"Type": "AWS::EC2::SecurityGroup", "Properties": {"GroupDescription": "Outbound-only builder and future Discord gateway", "VpcId": ref("Vpc"), "Tags": TAGS}},
        "Cluster": {"Type": "AWS::ECS::Cluster", "Properties": {"ClusterName": ref("Project"), "Tags": TAGS}},
        "Repository": {"Type": "AWS::ECR::Repository", "Properties": {"RepositoryName": ref("Project"), "EmptyOnDelete": True, "ImageScanningConfiguration": {"ScanOnPush": True}, "ImageTagMutability": "IMMUTABLE", "EncryptionConfiguration": {"EncryptionType": "AES256"}, "Tags": TAGS}},
        "Bucket": {"Type": "AWS::S3::Bucket", "Properties": {"BucketName": sub("${Project}-${AWS::AccountId}-${AWS::Region}"), "PublicAccessBlockConfiguration": {"BlockPublicAcls": True, "IgnorePublicAcls": True, "BlockPublicPolicy": True, "RestrictPublicBuckets": True}, "BucketEncryption": {"ServerSideEncryptionConfiguration": [{"ServerSideEncryptionByDefault": {"SSEAlgorithm": "AES256"}}]}, "Tags": TAGS}},
    }
    for index, cidr in [(1, "10.42.1.0/24"), (2, "10.42.2.0/24")]:
        resources[f"Subnet{index}"] = {"Type": "AWS::EC2::Subnet", "Properties": {"VpcId": ref("Vpc"), "CidrBlock": cidr, "AvailabilityZone": {"Fn::Select": [index - 1, {"Fn::GetAZs": ""}]}, "MapPublicIpOnLaunch": True, "Tags": TAGS}}
        resources[f"SubnetAssociation{index}"] = {"Type": "AWS::EC2::SubnetRouteTableAssociation", "Properties": {"SubnetId": ref(f"Subnet{index}"), "RouteTableId": ref("RouteTable")}}
    outputs = {name: {"Value": ref(name)} for name in ["Vpc", "Subnet1", "Subnet2", "ClientSecurityGroup", "Cluster", "Bucket"]}
    outputs["RepositoryUri"] = {"Value": attr("Repository", "RepositoryUri")}
    return {"AWSTemplateFormatVersion": "2010-09-09", "Description": "Learner Lab ML foundations; references existing roles only", "Parameters": PARAMETERS, "Resources": resources, "Outputs": outputs}


def inference():
    parameters = {**PARAMETERS, **{name: {"Type": "String"} for name in ["VpcId", "Subnet1", "Subnet2", "ClientSecurityGroup", "ClusterName", "ImageUri", "LabRoleArn"]}}
    resources = {
        "AlbSecurityGroup": {"Type": "AWS::EC2::SecurityGroup", "Properties": {"GroupDescription": "Internal ALB accepts only builder/gateway security group", "VpcId": ref("VpcId"), "SecurityGroupIngress": [{"IpProtocol": "tcp", "FromPort": 80, "ToPort": 80, "SourceSecurityGroupId": ref("ClientSecurityGroup")}], "Tags": TAGS}},
        "TaskSecurityGroup": {"Type": "AWS::EC2::SecurityGroup", "Properties": {"GroupDescription": "API accepts only the ALB on port 8000", "VpcId": ref("VpcId"), "SecurityGroupIngress": [{"IpProtocol": "tcp", "FromPort": 8000, "ToPort": 8000, "SourceSecurityGroupId": ref("AlbSecurityGroup")}], "Tags": TAGS}},
        "LoadBalancer": {"Type": "AWS::ElasticLoadBalancingV2::LoadBalancer", "Properties": {"Scheme": "internal", "Type": "application", "Subnets": [ref("Subnet1"), ref("Subnet2")], "SecurityGroups": [ref("AlbSecurityGroup")], "Tags": TAGS}},
        "TargetGroup": {"Type": "AWS::ElasticLoadBalancingV2::TargetGroup", "Properties": {"VpcId": ref("VpcId"), "Protocol": "HTTP", "Port": 8000, "TargetType": "ip", "HealthCheckPath": "/health", "HealthCheckIntervalSeconds": 15, "HealthyThresholdCount": 2, "TargetGroupAttributes": [{"Key": "deregistration_delay.timeout_seconds", "Value": "15"}], "Tags": TAGS}},
        "Listener": {"Type": "AWS::ElasticLoadBalancingV2::Listener", "Properties": {"LoadBalancerArn": ref("LoadBalancer"), "Protocol": "HTTP", "Port": 80, "DefaultActions": [{"Type": "forward", "TargetGroupArn": ref("TargetGroup")}]}},
        "LogGroup": {"Type": "AWS::Logs::LogGroup", "Properties": {"LogGroupName": sub("/ecs/${Project}"), "RetentionInDays": 3, "Tags": TAGS}},
        "TaskDefinition": {"Type": "AWS::ECS::TaskDefinition", "Properties": {"Family": ref("Project"), "Cpu": "1024", "Memory": "4096", "RequiresCompatibilities": ["FARGATE"], "NetworkMode": "awsvpc", "ExecutionRoleArn": ref("LabRoleArn"), "TaskRoleArn": ref("LabRoleArn"), "RuntimePlatform": {"CpuArchitecture": "X86_64", "OperatingSystemFamily": "LINUX"}, "ContainerDefinitions": [{"Name": "api", "Image": ref("ImageUri"), "Essential": True, "PortMappings": [{"ContainerPort": 8000}], "Environment": [{"Name": "ORT_THREADS", "Value": "1"}], "LogConfiguration": {"LogDriver": "awslogs", "Options": {"awslogs-group": ref("LogGroup"), "awslogs-region": ref("AWS::Region"), "awslogs-stream-prefix": "api"}}}], "Tags": TAGS}},
        "Service": {"Type": "AWS::ECS::Service", "DependsOn": "Listener", "Properties": {"ServiceName": sub("${Project}-api"), "Cluster": ref("ClusterName"), "TaskDefinition": ref("TaskDefinition"), "DesiredCount": 1, "LaunchType": "FARGATE", "HealthCheckGracePeriodSeconds": 120, "DeploymentConfiguration": {"MinimumHealthyPercent": 0, "MaximumPercent": 100, "DeploymentCircuitBreaker": {"Enable": True, "Rollback": True}}, "NetworkConfiguration": {"AwsvpcConfiguration": {"AssignPublicIp": "ENABLED", "Subnets": [ref("Subnet1"), ref("Subnet2")], "SecurityGroups": [ref("TaskSecurityGroup")]}}, "LoadBalancers": [{"ContainerName": "api", "ContainerPort": 8000, "TargetGroupArn": ref("TargetGroup")}], "PropagateTags": "SERVICE", "Tags": TAGS}},
        "ScalingTarget": {"Type": "AWS::ApplicationAutoScaling::ScalableTarget", "Properties": {"MinCapacity": 1, "MaxCapacity": 2, "ResourceId": {"Fn::Join": ["/", ["service", ref("ClusterName"), attr("Service", "Name")]]}, "RoleARN": ref("LabRoleArn"), "ScalableDimension": "ecs:service:DesiredCount", "ServiceNamespace": "ecs"}},
        "ScalingPolicy": {"Type": "AWS::ApplicationAutoScaling::ScalingPolicy", "Properties": {"PolicyName": "requests-per-target", "PolicyType": "TargetTrackingScaling", "ScalingTargetId": ref("ScalingTarget"), "TargetTrackingScalingPolicyConfiguration": {"TargetValue": 600, "ScaleOutCooldown": 60, "ScaleInCooldown": 120, "PredefinedMetricSpecification": {"PredefinedMetricType": "ALBRequestCountPerTarget", "ResourceLabel": {"Fn::Join": ["/", [attr("LoadBalancer", "LoadBalancerFullName"), attr("TargetGroup", "TargetGroupFullName")]]}}}}},
    }
    outputs = {"ApiUrl": {"Value": {"Fn::Join": ["", ["http://", attr("LoadBalancer", "DNSName")]]}}, "ServiceName": {"Value": attr("Service", "Name")}, "TargetGroupArn": {"Value": ref("TargetGroup")}, "LoadBalancerArn": {"Value": ref("LoadBalancer")}}
    return {"AWSTemplateFormatVersion": "2010-09-09", "Description": "English toxicity API on ECS Fargate and internal ALB", "Parameters": parameters, "Resources": resources, "Outputs": outputs}


if __name__ == "__main__":
    folder = Path(__file__).resolve().parent
    for name, template in [("foundation", foundation()), ("inference", inference())]:
        (folder / f"{name}.json").write_text(json.dumps(template, indent=2) + "\n", encoding="utf-8")
        print(f"Generated {name}.json ({len(template['Resources'])} resources)")
