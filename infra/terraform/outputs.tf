output "url" { value = "http://${aws_lb.this.dns_name}" }
output "ecr_repository" { value = aws_ecr_repository.this.repository_url }
output "artifacts_bucket" { value = aws_s3_bucket.artifacts.bucket }
output "db_secret_arn" { value = aws_db_instance.this.master_user_secret[0].secret_arn }
output "alarm_topic" { value = aws_sns_topic.alarms.arn }
