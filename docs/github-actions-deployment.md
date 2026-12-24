# Deploy the API from GitHub Actions

The **Deploy API to EC2** workflow is manually triggered on the repository's
default branch. It runs the full test suite against a disposable MariaDB service,
builds the API image, publishes its Git commit tag to ECR, and sends the resolved
image digest to the existing EC2 release script through AWS Systems Manager (SSM).
It waits for the remote result and fails if the release fails. The image digest
and SSM command ID appear in the workflow summary.

No production deployment occurs on a push or pull request. The existing
`migrations.yml` workflow continues running its checks independently.

## Configure EC2 once

- Make the instance a Systems Manager managed node: install/start SSM Agent,
  attach an instance role with `AmazonSSMManagedInstanceCore`, and provide network
  access to the required SSM endpoints over HTTPS.
- The instance role also needs ECR pull access for the API repository, plus
  `s3:PutObject` and `s3:GetObject` on
  `arn:aws:s3:::nationalactsvip-mysql-backup/pre-deploy/*`. Include KMS permissions
  if your bucket's encryption configuration requires them.
- Keep `docker-compose.yml`, `release-api.sh`, `release-common.sh`, and
  `rollback-api.sh` installed together in the **existing** production Compose
  directory. Install them using the instructions in [database-releases.md](database-releases.md).
  The workflow does not overwrite host scripts, secrets, Compose files, or `.env`.
  Update those host files separately when their contents change.
- The configured deployment user needs Bash, Docker Compose, AWS CLI, `flock`,
  gzip, and permission to use Docker and read the existing production secrets.
  SSM invokes the commands as this user through `sudo -H -u USER -- bash -lc`.
  The helper writes an ECR token into a private temporary Docker configuration,
  shared by the release and Compose commands, and removes it on exit. This avoids
  host credential-helper failures without changing `~/.docker/config.json`.
  Check that its shell startup files do not override the AWS instance role with
  expired credentials. Database baseline adoption must already be complete.
- The image is built on an x86-64 GitHub runner, matching an x86-64 EC2 instance.
  An ARM instance requires changing the image build platform first.

## Configure AWS access for GitHub once

Create the GitHub OIDC provider in account `804363746695` with provider URL
`https://token.actions.githubusercontent.com` and audience `sts.amazonaws.com`.
Create a role with a maximum session duration of at least **2 hours** and this
trust policy, replacing `OWNER/REPOSITORY`:

```json
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Principal": {
      "Federated": "arn:aws:iam::804363746695:oidc-provider/token.actions.githubusercontent.com"
    },
    "Action": "sts:AssumeRoleWithWebIdentity",
    "Condition": {
      "StringEquals": {
        "token.actions.githubusercontent.com:aud": "sts.amazonaws.com",
        "token.actions.githubusercontent.com:sub": "repo:OWNER/REPOSITORY:environment:production"
      }
    }
  }]
}
```

Attach this permissions policy, replacing `INSTANCE_ID` with your instance ID:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": "ecr:GetAuthorizationToken",
      "Resource": "*"
    },
    {
      "Effect": "Allow",
      "Action": [
        "ecr:DescribeRepositories", "ecr:ListImages", "ecr:DescribeImages",
        "ecr:BatchCheckLayerAvailability", "ecr:InitiateLayerUpload",
        "ecr:UploadLayerPart", "ecr:CompleteLayerUpload", "ecr:PutImage",
        "ecr:BatchGetImage"
      ],
      "Resource": "arn:aws:ecr:us-east-1:804363746695:repository/nationalactsvip/nationalactsapi"
    },
    {
      "Effect": "Allow",
      "Action": "ssm:SendCommand",
      "Resource": [
        "arn:aws:ssm:us-east-1::document/AWS-RunShellScript",
        "arn:aws:ec2:us-east-1:804363746695:instance/INSTANCE_ID"
      ]
    },
    {
      "Effect": "Allow",
      "Action": "ssm:GetCommandInvocation",
      "Resource": "*"
    }
  ]
}
```

Enable **IMMUTABLE** tags on the existing API ECR repository; the workflow checks
this before publishing. Retain older images for rollback. A rerun reuses an image
already published for the selected commit.

`ecr:BatchGetImage` is required for Docker's manifest existence checks during a
push. If publishing fails with a manifest `HEAD` request returning `403 Forbidden`,
confirm this action is allowed on the API repository by the GitHub deployment
role. Update its permissions policy in IAM; editing this guide alone does not
change the AWS role. Then rerun the failed job. If it still fails, check repository
policies, permissions boundaries, and organization policies for explicit denies.

References: [GitHub OIDC with AWS](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-aws)
and [SSM Run Command setup](https://docs.aws.amazon.com/en_en/systems-manager/latest/userguide/run-command-setting-up.html).

## Configure GitHub once

Under **Settings → Environments**, create `production`. Restrict deployment
branches to the repository's default branch. Add these environment variables:

| Variable | Value |
| --- | --- |
| `AWS_DEPLOY_ROLE_ARN` | ARN of the GitHub OIDC role above |
| `DEPLOY_INSTANCE_ID` | Your existing EC2 instance ID |
| `DEPLOY_DIRECTORY` | Absolute path to the existing EC2 Compose directory, for example `/home/ec2-user/nationalactsvip` if that is where your stack runs |
| `DEPLOY_USER` | Existing EC2 operator, typically `ec2-user` |

No AWS access keys, SSH private keys, or database passwords belong in GitHub.
Add required environment reviewers if you want a review before publishing and
deployment; this is optional.

## Run a deployment

1. Commit and push the workflow and helper to your default branch.
2. Open **Actions → Deploy API to EC2 → Run workflow** and select that branch.
3. Review the test, image publication, and EC2 release results.

The existing release script pulls both API and migration images, verifies an S3
database backup, applies/checks migrations, replaces only the API container, and
checks HTTP/database readiness. The workflow then prints the current migration
revision. Concurrent workflow releases are serialized and new runs do not cancel
an active release; the host's existing deployment lock also remains in effect.

If a release fails, inspect its SSM command and the existing `.releases` state on
EC2. The API can briefly be unavailable during replacement. Automatic schema
rollback is not attempted; use the documented `rollback-api.sh` process after
reviewing the failure. SSM's returned output is size limited; inspect EC2 and SSM
for additional diagnostics when needed.

Do not manually cancel a running release: stopping the Actions runner does not
necessarily stop the SSM command. If monitoring fails or times out, check the
printed SSM command ID before retrying. Remote commands have a one-hour execution
timeout. The workflow monitors for up to 70 minutes to include delivery time.
