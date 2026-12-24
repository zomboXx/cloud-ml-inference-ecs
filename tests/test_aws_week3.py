import json
from pathlib import Path
import tarfile
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.gateway import GatewaySettings
from app.actions import ActionSettings
from scripts import aws_lab, aws_week3


def lab_fixture(monkeypatch):
    lab = aws_week3.Week3Lab.__new__(aws_week3.Week3Lab)
    lab.state = {"inference": {"ApiUrl": "http://internal-alb.example"},
                 "builder": "i-0123456789abcdef0", "gateway_image": "registry/project:gateway"}
    lab.region = "us-east-1"
    lab.session = Mock()
    lab.persist = Mock()
    lab.record = Mock()
    lab.command = Mock()
    monkeypatch.setattr(aws_week3, "load_config", lambda: SimpleNamespace(
        token="test-placeholder-token", settings=GatewaySettings(frozenset({1}), frozenset({10})),
        actions=ActionSettings()))
    return lab


def test_week3_state_and_evidence_are_separate_from_week2(monkeypatch, tmp_path):
    original_state = aws_lab.STATE.read_bytes() if aws_lab.STATE.exists() else None
    session = Mock(region_name="us-east-1")
    session.client.return_value.get_caller_identity.return_value = {
        "Account": "905418371575", "Arn": "arn:aws:sts::905418371575:assumed-role/voclabs/test"}
    monkeypatch.setattr(aws_lab.boto3, "Session", lambda **kwargs: session)
    monkeypatch.setattr(aws_week3, "STATE", tmp_path / "new-state.json")
    monkeypatch.setattr(aws_week3, "EVIDENCE", tmp_path / "evidence")
    lab = aws_week3.Week3Lab()
    lab.persist()
    lab.record("test", {"status": "ok"})
    assert json.loads((tmp_path / "new-state.json").read_text())["account"] == "905418371575"
    assert (tmp_path / "evidence/test.json").exists()
    assert (aws_lab.STATE.read_bytes() if aws_lab.STATE.exists() else None) == original_state
    assert lab.image_prefix == "week3-api"


def test_gateway_secret_uses_secure_string_without_recording_value(monkeypatch):
    lab = lab_fixture(monkeypatch)
    ssm = lab.session.client.return_value
    ssm.describe_parameters.return_value = {"Parameters": []}
    ssm.put_parameter.return_value = {"Version": 1}
    lab.configure_gateway_secret()
    options = ssm.put_parameter.call_args.kwargs
    assert options["Type"] == "SecureString" and options["Overwrite"] is False
    stored = json.loads(options["Value"])
    assert stored["api_url"] == "http://internal-alb.example"
    assert stored["token"] == "test-placeholder-token"
    assert stored["mode"] == "observe" and stored["delete_channels"] == []
    assert "test-placeholder-token" not in repr(lab.record.call_args_list) + repr(lab.state)


def test_foreign_parameter_is_not_overwritten(monkeypatch):
    lab = lab_fixture(monkeypatch)
    ssm = lab.session.client.return_value
    ssm.describe_parameters.return_value = {"Parameters": [{"Name": aws_week3.PARAMETER}]}
    ssm.list_tags_for_resource.return_value = {"TagList": [{"Key": "Owner", "Value": "someone-else"}]}
    with pytest.raises(ValueError, match="tags"):
        lab.configure_gateway_secret()
    ssm.put_parameter.assert_not_called()


def test_gateway_secret_preserves_explicit_delete_scope(monkeypatch):
    lab = lab_fixture(monkeypatch)
    monkeypatch.setattr(aws_week3, "load_config", lambda: SimpleNamespace(
        token="test-placeholder-token", settings=GatewaySettings(frozenset({1}), frozenset({10})),
        actions=ActionSettings("delete", frozenset({10}))))
    ssm = lab.session.client.return_value
    ssm.describe_parameters.return_value = {"Parameters": []}
    ssm.put_parameter.return_value = {"Version": 1}
    lab.configure_gateway_secret()
    stored = json.loads(ssm.put_parameter.call_args.kwargs["Value"])
    assert stored["mode"] == "delete" and stored["delete_channels"] == [10]
    assert "test-placeholder-token" not in repr(lab.record.call_args_list)


def test_gateway_start_commands_do_not_contain_token(monkeypatch):
    lab = lab_fixture(monkeypatch)
    lab.configure_gateway_secret = Mock()
    lab.start_gateway()
    commands = lab.command.call_args.args[1]
    serialized = "\n".join(commands)
    assert "test-placeholder-token" not in serialized
    assert "--with-decryption" in serialized
    assert "--read-only" in serialized and "--cap-drop ALL" in serialized
    assert "chmod 0400" in serialized and "--log-driver awslogs" in serialized
    assert "--env DISCORD_BOT_TOKEN" not in serialized


def test_gateway_build_context_does_not_include_model_or_credentials(monkeypatch, tmp_path):
    lab = lab_fixture(monkeypatch)
    lab.state["foundation"] = {"Bucket": "project-bucket", "RepositoryUri": "registry/project"}
    names = ("app/__init__.py", "app/gateway.py", "app/policy.py", "app/discord_bot.py", "app/actions.py",
             "requirements-gateway.txt", "Dockerfile.gateway")
    for name in names + ("models/model.onnx", "evidence-private/discord.json"):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("test")
    monkeypatch.setattr(aws_week3, "ROOT", tmp_path)
    lab.session.client.return_value.describe_images.return_value = {"imageDetails": []}
    lab.build_gateway()
    with tarfile.open(tmp_path / "evidence-private/gateway-source.tar.gz") as archive:
        assert set(archive.getnames()) == set(names)


def test_compute_cleanup_runs_before_a_secret_cleanup_failure(monkeypatch):
    lab = lab_fixture(monkeypatch)
    lab.state["gateway_parameter"] = aws_week3.PARAMETER
    cfn, ssm = Mock(), Mock()
    lab.session.client.side_effect = lambda name: {"cloudformation": cfn, "ssm": ssm}[name]
    cfn.describe_stacks.return_value = {"Stacks": [{
        "Tags": [{"Key": key, "Value": value} for key, value in aws_week3.TAGS.items()],
        "Outputs": [{"OutputKey": "Bucket", "OutputValue": "project-bucket"}]}]}
    ssm.describe_parameters.return_value = {"Parameters": [{"Name": aws_week3.PARAMETER}]}
    ssm.list_tags_for_resource.return_value = {"TagList": [
        {"Key": key, "Value": value} for key, value in aws_week3.TAGS.items()]}
    cleanup = Mock()
    monkeypatch.setattr(aws_lab.Lab, "cleanup", cleanup)

    def fail_secret_delete(**kwargs):
        cleanup.assert_called_once()
        raise RuntimeError("simulated secret cleanup failure")

    ssm.delete_parameter.side_effect = fail_secret_delete
    with pytest.raises(RuntimeError, match="simulated"):
        lab.cleanup()
    cleanup.assert_called_once()
