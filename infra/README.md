# Inventory IQ infrastructure and cost review

## Local verification without AWS

From the repository root use Docker Compose v2, uv, Python 3.12 and Terraform 1.17.3. Run `bash checks.sh`. The GitHub workflow runs the same command on manual dispatch with read-only repository access. It has no AWS credentials, cloud deployment step or scheduled trigger.

For the stack alone run `uv run --locked python check_stack.py`. Each run creates an isolated project with random passwords, a private PostgreSQL 16 service, a one-shot bootstrap container, a read-only FastAPI service and Next.js on a random loopback port. Only store 1 is visible. The assistant uses local mode and the existing usage limits. The check verifies access boundaries and the two synthetic RFID sessions, restores a dump into a second database and removes the test project. No existing host database is mounted. The local web demo and mobile launcher remain independent.

To check the infrastructure alone, run the following in this folder.

```sh
terraform fmt -check
terraform init -backend=false -lockfile=readonly
terraform validate
terraform test
python3 costs.py --hours 4
```

Terraform tests use a mock AWS provider. They do not check account permissions, subnet availability, live quotas, physical recovery or notifications.

## Cost decision before deployment

US East (N. Virginia), USD on demand, 730 hours per month, estimate dated 2026-12-21. No discounts or credits assumed. The calculator uses regional [AWS public price lists](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/index.json). Refresh before a new pilot.

| Scenario | RDS lifetime | Fargate runtime | Estimate |
| --- | ---: | ---: | ---: |
| Local containers | 0 | 0 | $0 AWS |
| Disposable reconciliation | 4 hours | 1 hour | $0.16 |
| Retained database and one monthly run | 730 hours | 1 hour | $14.68 |
| Illustrative public web, one task and ALB | 730 hours | 730 hours | $60.63 |

- [RDS PostgreSQL](https://aws.amazon.com/rds/postgresql/pricing/) single-AZ db.t4g.micro at $0.016/hour plus 20 GB gp3 at $0.115/GB-month. RDS accounts for $13.98 per full month.
- [Linux x86 Fargate](https://aws.amazon.com/fargate/pricing/) at $0.04048/vCPU-hour and $0.004445/GB-hour. One task uses 0.5 vCPU and 1 GB. [IPv4](https://aws.amazon.com/vpc/pricing/) costs $0.005/address-hour. No NAT gateway.
- The hypothetical public service adds an [application load balancer](https://aws.amazon.com/elasticloadbalancing/pricing/) at $0.0225/hour, 0.1 average LCU at $0.008/LCU-hour, and two more IPv4 addresses. It is outside this Terraform stack. Public access would require TLS, an updated origin check, authentication and load testing.
- Allow one [managed secret](https://aws.amazon.com/secrets-manager/pricing/) at $0.40/month, one standard [CloudWatch](https://aws.amazon.com/cloudwatch/pricing/) alarm at $0.10/month and 0.1 GB ingested at $0.50/GB. Allow 1 GB each of [ECR](https://aws.amazon.com/ecr/pricing/) and [S3 Standard](https://aws.amazon.com/s3/pricing/) at $0.10 and $0.023 per GB-month. Storage estimates assume cleanup at the end of each scenario.
- Estimates exclude tax, requests, transfer, additional backups, CPU credit overages, log storage, CI minutes, domain and external AI calls. Actual billed duration includes setup and cleanup. A timed pilot is a target, never a spending cap. A separate restore instance would cost extra.

## Proposed AWS rehearsal, pending approval

1. Confirm account, region, cost window and teardown owner. Review a fresh plan for the disposable environment only. Protect state outside version control. The required pilot_hours input records intent and rejects values over 24. It does **not** schedule cleanup.
2. Provision only after cost approval. Build Docker target backend for linux/amd64 and push to the output ECR repository with immutable tag pilot. The template creates a task definition, not a scheduler. Run a single Fargate task with the output cluster, subnet, security group and public IP assignment enabled. The task has no inbound rules. Only the worker can reach the private RDS instance on port 5432.
3. The one-off bootstrap uses the RDS-managed database owner secret to create synthetic fixtures in its dedicated database. It checks the 10/8/9/1 result, writes only reports/rfid.json to the private bucket and exits. The job role cannot list or read objects. Inspect its exit status, CloudWatch logs and the object with an operator role. Repeat to verify idempotence.
4. Verify the CPU alarm changes state using a controlled alarm test. It has no notification subscription. Test recovery by restoring to an isolated temporary database and comparing the evidence. Record the outcome and remove the restore instance and temporary snapshots.
5. Stop outstanding tasks. Remove only the pilot report and pilot image after review. Their stores reject deletion while nonempty. Review the destroy plan and destroy only this disposable stack. RDS intentionally skips the final snapshot for synthetic data. Verify database, snapshots, secrets, log group, alarm, roles, VPC, ECR and bucket removal. Review billing after usage posts.

## Pilot preflight and evidence

From the repository root, run `uv run --locked --extra aws python -m infra.rehearse` to execute the real task entrypoint twice against disposable PostgreSQL. Botocore intercepts both S3 writes and checks the exact payload offline. This test cannot establish AWS access or billing.

For the approved trial the intended AWS spend is at most USD 1. The four-hour estimate is USD 0.16 before variable charges. Keep the run attended. Review access to delete resources as well as provision them. Do not leave a deployment waiting for a login, a decision or the next session.

The VPC ID scopes the pilot cluster, task family, repository, log group and alarm. Record the Terraform outputs privately before cleanup. Compare the account and region with the originals, inspect the destroy plan, and check the named resources directly after destroying. Confirm the absence of retained RDS snapshots, restore instances, running tasks, chargeable IPs, log groups and secrets. A clean Terraform state alone does not verify the bill. Record elapsed times, actual test results and delayed cost data separately. Never put credentials, authentication links or state in the evidence.

See the [live pilot evidence](pilot-evidence.md) for the measured run, recovery scope and teardown status.
