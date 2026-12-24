"""Check SSM release submission and failure reporting without AWS access."""

import base64
import importlib.util
import json
import os
from pathlib import Path
import shlex
import shutil
import secrets
import subprocess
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
    assert script.index("get-authorization-token") < script.index('bash release-api.sh "$API_IMAGE"')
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


@pytest.mark.parametrize("release_code", [0, 1])
def test_remote_credentials_are_isolated_and_cleaned(deployment, monkeypatch, tmp_path, release_code):
    """Execute the remote shell with fake AWS/Docker, including release failure."""
    bash = shutil.which("bash")
    if os.name == "nt":
        bash = "C:/Program Files/Git/bin/bash.exe"
    if not bash or not Path(bash).exists():
        pytest.skip("Bash required for remote shell checks")
    project = tmp_path / "stack"
    project.mkdir()
    for name in ("docker-compose.yml", "release-common.sh"):
        (project / name).touch()
    (project / "release-api.sh").write_text(
        'test -f "$DOCKER_CONFIG/config.json" || exit 99\n'
        'cp "$DOCKER_CONFIG/config.json" "$TEST_ROOT/captured.json"\n'
        'printf "%s" "$DOCKER_CONFIG" > "$TEST_ROOT/config-path"\n'
        f"exit {release_code}\n", encoding="utf-8", newline="\n",
    )
    host_config = tmp_path / "host-docker"
    host_config.mkdir()
    original = '{"credsStore":"broken-helper"}'
    (host_config / "config.json").write_text(original, encoding="utf-8")
    project_path = project.as_posix()
    if os.name == "nt":
        project_path = "/" + project_path[0].lower() + project_path[2:]
    monkeypatch.setenv("DEPLOY_DIRECTORY", project_path)
    submitted = []

    def submit(*args):
        submitted.append(args)
        return CompletedProcess([], 1, "", "capture-only")

    monkeypatch.setattr(deployment, "aws", submit)
    with pytest.raises(RuntimeError, match="capture-only"):
        deployment.main()
    args = submitted[0]
    parameters = json.loads(args[args.index("--parameters") + 1])
    script = shlex.split(parameters["commands"][0])[7]
    # Generate a disposable mock credential; never use a real AWS token here.
    fake_password = secrets.token_urlsafe(32)
    fake_token = base64.b64encode(f"AWS:{fake_password}".encode()).decode()
    harness = (
        'aws() { printf "%s\\n" "$TEST_ECR_AUTH_TOKEN"; }\n'
        'docker() { test -r "$DOCKER_CONFIG/config.json"; }\n'
        + script
    )
    result = subprocess.run(
        [bash, "-c", harness], capture_output=True, text=True, timeout=20,
        env={
            **os.environ,
            "DOCKER_CONFIG": host_config.as_posix(),
            "TEST_ROOT": tmp_path.as_posix(),
            "TEST_ECR_AUTH_TOKEN": fake_token,
        },
    )
    assert result.returncode == release_code, result.stderr
    assert json.loads((tmp_path / "captured.json").read_text()) == {
        "auths": {"804363746695.dkr.ecr.us-east-1.amazonaws.com": {"auth": fake_token}}
    }
    # Check cleanup in Bash too, since Git Bash's /tmp is not a Windows path.
    cleanup = subprocess.run(
        [bash, "-c", 'test ! -e "$(cat "$TEST_ROOT/config-path")/config.json"'],
        env={**os.environ, "TEST_ROOT": tmp_path.as_posix()}, capture_output=True,
    )
    assert cleanup.returncode == 0
    assert (host_config / "config.json").read_text() == original
    for output in (result.stdout, result.stderr):
        assert fake_token not in output
        assert fake_password not in output
