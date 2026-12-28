resource "aws_sns_topic" "alarms" { name = "${local.name}-alarms" }

resource "aws_sns_topic_subscription" "email" {
  count     = var.alarm_email == "" ? 0 : 1
  topic_arn = aws_sns_topic.alarms.arn
  protocol  = "email"
  endpoint  = var.alarm_email
}

# The app logs one JSON line per finished job: {"msg": "job finished", "status": "failed", ...}
resource "aws_cloudwatch_log_metric_filter" "failed_jobs" {
  name           = "${local.name}-failed-jobs"
  log_group_name = aws_cloudwatch_log_group.app.name
  pattern        = "{ $.msg = \"job finished\" && $.status = \"failed\" }"
  metric_transformation {
    name          = "FailedExperiments"
    namespace     = "QRC"
    value         = "1"
    default_value = "0"
  }
}

resource "aws_cloudwatch_log_metric_filter" "ungrounded" {
  name           = "${local.name}-copilot-fallback"
  log_group_name = aws_cloudwatch_log_group.app.name
  pattern        = "{ $.msg = \"copilot answer\" && $.fallback = true }"
  metric_transformation {
    name          = "CopilotFallbacks"
    namespace     = "QRC"
    value         = "1"
    default_value = "0"
  }
}

locals {
  alarms = {
    failed-jobs = {
      namespace = "QRC", metric = "FailedExperiments", stat = "Sum", threshold = 3, dims = {}
    }
    alb-5xx = {
      namespace = "AWS/ApplicationELB", metric = "HTTPCode_Target_5XX_Count", stat = "Sum", threshold = 5,
      dims      = { LoadBalancer = aws_lb.this.arn_suffix }
    }
    unhealthy-api = {
      namespace = "AWS/ApplicationELB", metric = "UnHealthyHostCount", stat = "Maximum", threshold = 0,
      dims      = { LoadBalancer = aws_lb.this.arn_suffix, TargetGroup = aws_lb_target_group.api.arn_suffix }
    }
    rds-cpu = {
      namespace = "AWS/RDS", metric = "CPUUtilization", stat = "Average", threshold = 80,
      dims      = { DBInstanceIdentifier = aws_db_instance.this.identifier }
    }
  }
}

resource "aws_cloudwatch_metric_alarm" "this" {
  for_each            = local.alarms
  alarm_name          = "${local.name}-${each.key}"
  namespace           = each.value.namespace
  metric_name         = each.value.metric
  statistic           = each.value.stat
  dimensions          = each.value.dims
  period              = 300
  evaluation_periods  = 1
  threshold           = each.value.threshold
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alarms.arn]
}
