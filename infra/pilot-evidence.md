# Inventory IQ AWS pilot · December 21, 2026 (Eastern time)

Scope: a disposable reconciliation job in us-east-1 with synthetic records. No public web application, real inventory, model calls or production credentials are part of this exercise. Times below use UTC on December 22.

## Controls

- Verified an active AWS Free plan before deployment. No paid upgrade. Created and read back a fixed USD 1 cost budget for the remainder of December, excluding credits and refunds. The account-wide amount at the start was USD 0.00.
- AWS Budgets uses delayed billing data. Its threshold does not stop resources. The pilot used a local fallback process with a 45-minute deadline for cleanup attempts. This relies on the host, session and network staying available.
- Reviewed a Terraform plan for 22 additions, zero replacements or edits and zero deletions. One private encrypted PostgreSQL 16.13 instance (db.t4g.micro, 20 GB gp3), a Fargate task definition (Linux amd64, 0.5 vCPU and 1 GB), private S3 output and ECR. No NAT gateway, load balancer, ECS service or recurring task.
- Terraform apply started at 02:29:38 UTC. The backend image digest started with 786af8d5786f. The job assumes a role that can write only the synthetic report object. The execution role obtains the database credential at runtime.

## Observations

| UTC | Observation |
| --- | --- |
| 02:33:31 | RDS reported the instance created. Its initial automated snapshot reached 100%. |
| 02:37:42 | Terraform finished with 22 additions, no changes and no deletions. |
| 02:37:45 | First task requested. CloudWatch alarm was manually set to ALARM and then OK. Both states were read back. No notification delivery or CPU overload was tested. |
| 02:38:15 | First S3 object written with AES256 encryption. Readback matched the four expected fields. |
| 02:38:53 | The replay replaced the same key with identical values. A subsequent SQL check found exactly two imports. |
| 02:39:41 | The recovery task exited successfully. All three ECS tasks reported exit code 0. |
| 02:39:51 | Cleanup started. Verified no running tasks, removed only the report key and pilot image and reviewed the destroy plan for the same 22 resources. |

The two S3 readbacks returned `{"expected":10,"initial":8,"verified":9,"pending":1}`. The recovery task captured a 4,912-byte PostgreSQL binary COPY of the RFID readings. It created an isolated database from the original template within the same RDS instance. Deleting search readings in that copy changed the result to 10/8/8/2. Reloading the binary export restored 10/8/9/1. The task dropped the copy. This exercise covered logical recovery. A separate RDS snapshot restore and failover remain untested.

## Teardown and billing

Terraform reported 22 destroyed and an empty state at 02:41:58 UTC, 12 minutes 20 seconds from the start. The normal shutdown completed before the fallback deadline. The first AWS audit returned zero matching databases, retained automated backups, managed secrets, active ECS clusters or task definitions, ECR repositories, S3 buckets, alarm and log groups, project IAM roles, network interfaces, subnets, security groups, route tables, internet gateways, subnet groups and VPCs. The inactive ECS revision was submitted for deletion.

The snapshot listing still returned one entry for the deleted instance immediately after teardown. Its later status, the two AWS-created service-linked roles and the delayed billing amount require a fresh session. The budget last showed USD 0.00 during execution, before billing had settled. The one-month tracking budget excludes credits, has no notification subscription or action and ends January 1, 2027 UTC. It is not an enforced spending cap.
