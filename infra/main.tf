# One disposable synthetic pilot per account. No continuously running ECS service.
variable "pilot_hours" {
  description = "Planned duration for cost review. This does not automatically destroy resources."
  type        = number
  validation {
    condition     = var.pilot_hours > 0 && var.pilot_hours <= 24
    error_message = "Review the budget for a pilot of at most 24 hours."
  }
}

resource "aws_vpc" "demo" {
  cidr_block           = "10.86.0.0/16"
  enable_dns_hostnames = true
}
resource "aws_subnet" "db" {
  count             = 2
  vpc_id            = aws_vpc.demo.id
  availability_zone = "us-east-1${count.index == 0 ? "a" : "b"}"
  cidr_block        = "10.86.${count.index}.0/24"
}
resource "aws_subnet" "worker" {
  vpc_id            = aws_vpc.demo.id
  availability_zone = aws_subnet.db[0].availability_zone
  cidr_block        = "10.86.2.0/24"
}
resource "aws_internet_gateway" "demo" { vpc_id = aws_vpc.demo.id }
resource "aws_route_table" "worker" {
  vpc_id = aws_vpc.demo.id
  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.demo.id
  }
}
resource "aws_route_table_association" "worker" {
  subnet_id      = aws_subnet.worker.id
  route_table_id = aws_route_table.worker.id
}
resource "aws_security_group" "worker" {
  vpc_id = aws_vpc.demo.id
  egress {
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }
  egress {
    from_port   = 5432
    to_port     = 5432
    protocol    = "tcp"
    cidr_blocks = aws_subnet.db[*].cidr_block
  }
}
resource "aws_security_group" "db" {
  vpc_id = aws_vpc.demo.id
  ingress {
    from_port       = 5432
    to_port         = 5432
    protocol        = "tcp"
    security_groups = [aws_security_group.worker.id]
  }
}
resource "aws_db_subnet_group" "demo" { subnet_ids = aws_subnet.db[*].id }
resource "aws_db_instance" "demo" {
  identifier_prefix           = "inventory-iq-"
  db_name                     = "inventory"
  username                    = "iqpilot"
  manage_master_user_password = true
  instance_class              = "db.t4g.micro"
  engine                      = "postgres"
  engine_version              = "16"
  allocated_storage           = 20
  storage_type                = "gp3"
  storage_encrypted           = true
  publicly_accessible         = false
  multi_az                    = false
  db_subnet_group_name        = aws_db_subnet_group.demo.name
  vpc_security_group_ids      = [aws_security_group.db.id]
  backup_retention_period     = 1
  skip_final_snapshot         = true
  delete_automated_backups    = true
}
resource "aws_s3_bucket" "reports" {
  bucket_prefix = "inventory-iq-"
  force_destroy = false
}
resource "aws_s3_bucket_public_access_block" "reports" {
  bucket                  = aws_s3_bucket.reports.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}
resource "aws_ecr_repository" "worker" {
  name                 = "inventory-iq-${aws_vpc.demo.id}"
  image_tag_mutability = "IMMUTABLE"
}
resource "aws_cloudwatch_log_group" "worker" {
  name              = "/ecs/inventory-iq-${aws_vpc.demo.id}"
  retention_in_days = 3
}
resource "aws_cloudwatch_metric_alarm" "db" {
  alarm_name          = "inventory-iq-${aws_vpc.demo.id}-db-cpu"
  namespace           = "AWS/RDS"
  metric_name         = "CPUUtilization"
  dimensions          = { DBInstanceIdentifier = aws_db_instance.demo.identifier }
  statistic           = "Average"
  comparison_operator = "GreaterThanThreshold"
  threshold           = 80
  evaluation_periods  = 2
  period              = 300
  treat_missing_data  = "notBreaching"
}
resource "aws_ecs_cluster" "pilot" { name = "inventory-iq-${aws_vpc.demo.id}" }
locals {
  trust = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Principal = { Service = "ecs-tasks.amazonaws.com" }, Action = "sts:AssumeRole" }]
  })
}
resource "aws_iam_role" "execution" {
  name_prefix        = "iq-pull-"
  assume_role_policy = local.trust
}
resource "aws_iam_role" "job" {
  name_prefix        = "iq-write-"
  assume_role_policy = local.trust
}
resource "aws_iam_role_policy" "execution" {
  role = aws_iam_role.execution.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Effect = "Allow", Action = ["ecr:GetAuthorizationToken"], Resource = "*" },
      { Effect = "Allow", Action = ["ecr:BatchCheckLayerAvailability", "ecr:GetDownloadUrlForLayer", "ecr:BatchGetImage"], Resource = aws_ecr_repository.worker.arn },
      { Effect = "Allow", Action = ["logs:CreateLogStream", "logs:PutLogEvents"], Resource = "${aws_cloudwatch_log_group.worker.arn}:*" },
      { Effect = "Allow", Action = ["secretsmanager:GetSecretValue"], Resource = aws_db_instance.demo.master_user_secret[0].secret_arn }
    ]
  })
}
resource "aws_iam_role_policy" "job" {
  role = aws_iam_role.job.id
  policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Action = ["s3:PutObject"], Resource = "${aws_s3_bucket.reports.arn}/reports/rfid.json" }]
  })
}
resource "aws_ecs_task_definition" "job" {
  family                   = "inventory-iq-${aws_vpc.demo.id}"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = "512"
  memory                   = "1024"
  execution_role_arn       = aws_iam_role.execution.arn
  task_role_arn            = aws_iam_role.job.arn
  container_definitions = jsonencode([{
    name      = "verify"
    image     = "${aws_ecr_repository.worker.repository_url}:pilot"
    essential = true
    command   = ["python", "cloud_report.py"]
    environment = [
      { name = "PGHOST", value = aws_db_instance.demo.address },
      { name = "PGUSER", value = aws_db_instance.demo.username },
      { name = "PGDATABASE", value = aws_db_instance.demo.db_name },
      { name = "PGSSLMODE", value = "require" },
      { name = "REPORT_BUCKET", value = aws_s3_bucket.reports.id }
    ]
    secrets = [{ name = "PGPASSWORD", valueFrom = "${aws_db_instance.demo.master_user_secret[0].secret_arn}:password::" }]
    logConfiguration = {
      logDriver = "awslogs"
      options = {
        awslogs-group         = aws_cloudwatch_log_group.worker.name
        awslogs-region        = "us-east-1"
        awslogs-stream-prefix = "pilot"
      }
    }
  }])
}
output "pilot" {
  value = {
    vpc            = aws_vpc.demo.id
    database       = aws_db_instance.demo.identifier
    alarm          = aws_cloudwatch_metric_alarm.db.alarm_name
    log_group      = aws_cloudwatch_log_group.worker.name
    hours          = var.pilot_hours
    cluster        = aws_ecs_cluster.pilot.name
    task           = aws_ecs_task_definition.job.arn
    subnet         = aws_subnet.worker.id
    security_group = aws_security_group.worker.id
    repository     = aws_ecr_repository.worker.repository_url
    bucket         = aws_s3_bucket.reports.id
  }
}
