"""Check SSM release submission and failure reporting without AWS access."""

import importlib.util
import json
from pathlib import Path
import shlex
from subprocess import CompletedProcess

import pytest


@pytest.fixture
def deployment(monkeypatch, tmp_path):
    path = Path(__file__).resolve().parents[1] / ".github/scripts/deploy_ec2.py"
    spec = importlib.util.spec_from_file_location("deploy_ec2", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    settings = {
        "DEPLOY_INSTANCE_ID": "i-0123456789abcdef0",
        "DEPLOY_DIRECTORY": "/home/ec2-user/production stack's directory",
        "DEPLOY_USER": "ec2-user",
        "API_IMAGE": "804363746695.dkr.ecr.us-east-1.amazonaws.com/"
        "nationalactsvip/nationalactsapi@sha256:" + "a" * 64,
        "GITHUB_SHA": "b" * 40,
        "GITHUB_STEP_SUMMARY": str(tmp_path / "summary.md"),
    }
    for key, value in settings.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(module.time, "sleep", lambda seconds: None)
    return module


@pytest.mark.parametrize("status,code", [("Success", 0), ("Failed", 1), ("TimedOut", -1)])
def test_deployment_waits_and_reports_remote_result(deployment, monkeypatch, status, code):
    calls = []
    results = iter([
        CompletedProcess([], 0, json.dumps({"Command": {"CommandId": "command-123"}}), ""),
        CompletedProcess([], 1, "", "InvocationDoesNotExist"),
        CompletedProcess([], 0, json.dumps({"Status": "InProgress"}), ""),
        CompletedProcess([], 0, json.dumps({"Status": status, "ResponseCode": code}), ""),
    ])

    def fake_aws(*args):
        calls.append(args)
        return next(results)

    monkeypatch.setattr(deployment, "aws", fake_aws)
    if status == "Success":
        deployment.main()
    else:
        with pytest.raises(RuntimeError, match="Deployment failed"):
            deployment.main()
    submission = calls[0]
    parameters = json.loads(submission[submission.index("--parameters") + 1])
    remote_command = shlex.split(parameters["commands"][0])
    assert remote_command[:7] == ["sudo", "-H", "-u", "ec2-user", "--", "bash", "-lc"]
    script = remote_command[7]
    assert "cd -- '/home/ec2-user/production stack'" in script
    assert script.index("docker login") < script.index('bash release-api.sh "$API_IMAGE"')
    assert script.index("release-api.sh \"$API_IMAGE\"") < script.index("tools.migrate current")
    assert parameters["executionTimeout"] == ["3600"]
    assert len(calls) == 4


def test_deployment_stops_when_submission_fails(deployment, monkeypatch):
    monkeypatch.setattr(deployment, "aws", lambda *args: CompletedProcess([], 1, "", "AccessDenied"))
    with pytest.raises(RuntimeError, match="AccessDenied"):
        deployment.main()


def test_deployment_rejects_mutable_image_before_sending(deployment, monkeypatch):
    monkeypatch.setenv("API_IMAGE", "repository:latest")
    monkeypatch.setattr(deployment, "aws", lambda *args: pytest.fail("AWS must not be called"))
    with pytest.raises(ValueError, match="immutable"):
        deployment.main()
