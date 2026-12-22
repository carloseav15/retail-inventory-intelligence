mock_provider "aws" {}
run "pilot" {
  command = plan
  variables { pilot_hours = 4 }
  assert {
    condition     = !aws_db_instance.demo.publicly_accessible && aws_db_instance.demo.storage_encrypted && !aws_db_instance.demo.multi_az && aws_db_instance.demo.instance_class == "db.t4g.micro"
    error_message = "The pilot requires private, encrypted single-AZ micro PostgreSQL."
  }
  assert {
    condition     = aws_s3_bucket_public_access_block.reports.block_public_policy && aws_ecs_task_definition.job.cpu == "512" && aws_ecs_task_definition.job.memory == "1024"
    error_message = "Check public access and Fargate sizing."
  }
}
run "reject_long_pilot" {
  command = plan
  variables { pilot_hours = 730 }
  expect_failures = [var.pilot_hours]
}
