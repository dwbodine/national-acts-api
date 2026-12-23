"""Run the installed EC2 release tooling through SSM and report its result."""

import json
import os
import re
import shlex
import subprocess
import time
from pathlib import Path


def aws(*args):
    """Return an AWS CLI result without invoking a local shell."""
    return subprocess.run(
        ["aws", *args, "--output", "json", "--no-cli-pager"],
        capture_output=True, text=True, timeout=90, check=False,
    )


def main():
    instance = os.environ["DEPLOY_INSTANCE_ID"]
    directory = os.environ["DEPLOY_DIRECTORY"]
    user = os.environ["DEPLOY_USER"]
    image = os.environ["API_IMAGE"]
    if not re.fullmatch(r"i-[a-f0-9]+", instance):
        raise ValueError("DEPLOY_INSTANCE_ID must be an EC2 instance ID")
    if not directory.startswith("/") or directory == "/":
        raise ValueError("DEPLOY_DIRECTORY must be the existing absolute Compose directory")
    if not re.fullmatch(r"[a-z_][a-z0-9_-]*", user):
        raise ValueError("Invalid DEPLOY_USER")
    if not re.fullmatch(
        r"804363746695\.dkr\.ecr\.us-east-1\.amazonaws\.com/"
        r"nationalactsvip/nationalactsapi@sha256:[a-f0-9]{64}", image
    ):
        raise ValueError("API_IMAGE must be the immutable API image reference")

    # SSM runs as root. Use the existing operator's identity and Docker credentials.
    script = "\n".join([
        "set -Eeuo pipefail",
        f"cd -- {shlex.quote(directory)}",
        f"export API_IMAGE={shlex.quote(image)}",
        "export AWS_REGION=us-east-1 AWS_DEFAULT_REGION=us-east-1",
        "export BACKUP_S3_PREFIX=s3://nationalactsvip-mysql-backup/pre-deploy",
        "test -f docker-compose.yml && test -f release-api.sh && test -f release-common.sh",
        "aws ecr get-login-password --region us-east-1 | "
        "docker login --username AWS --password-stdin 804363746695.dkr.ecr.us-east-1.amazonaws.com",
        'bash release-api.sh "$API_IMAGE"',
        "docker compose --profile migration run --rm --no-deps migrate python -m tools.migrate current",
    ])
    command = f"sudo -H -u {shlex.quote(user)} -- bash -lc {shlex.quote(script)}"
    result = aws(
        "ssm", "send-command", "--instance-ids", instance,
        "--document-name", "AWS-RunShellScript", "--timeout-seconds", "300",
        "--comment", f"GitHub API release {os.environ['GITHUB_SHA']}",
        "--parameters", json.dumps({"commands": [command], "executionTimeout": ["3600"]}),
    )
    if result.returncode:
        raise RuntimeError(result.stderr)
    command_id = json.loads(result.stdout)["Command"]["CommandId"]
    print(f"SSM command: {command_id}\nInstance: {instance}\nImage: {image}", flush=True)
    with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as summary:
        summary.write(f"API image: `{image}`\n\nSSM command: `{command_id}`\n\n")

    deadline = time.monotonic() + 4200
    previous_status = None
    while time.monotonic() < deadline:
        result = aws("ssm", "get-command-invocation", "--command-id", command_id,
                     "--instance-id", instance)
        if result.returncode:
            # Run Command is eventually consistent just after submission.
            if "InvocationDoesNotExist" in result.stderr:
                time.sleep(10)
                continue
            raise RuntimeError(f"Cannot monitor SSM command {command_id}: {result.stderr}")
        invocation = json.loads(result.stdout)
        status = invocation["Status"]
        if status != previous_status:
            print(f"SSM status: {status}", flush=True)
            previous_status = status
        if status in {"Pending", "InProgress", "Delayed", "Cancelling"}:
            time.sleep(10)
            continue
        print(invocation.get("StandardOutputContent", ""), flush=True)
        print(invocation.get("StandardErrorContent", ""), flush=True)
        with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as summary:
            summary.write(f"Deployment result: **{status}**\n")
        if status != "Success" or invocation.get("ResponseCode") != 0:
            raise RuntimeError(f"Deployment failed: {status}. Review SSM command {command_id}.")
        return
    raise RuntimeError(f"Monitoring timed out. Inspect SSM command {command_id} before retrying.")


if __name__ == "__main__":
    main()
