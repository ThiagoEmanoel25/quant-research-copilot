# Daily paper step: a one-off worker task runs `qrc paper-step`. 01:30 UTC Tue-Sat, so the
# previous US session's bar is complete (fetch drops the bar of the current UTC day).
data "aws_iam_policy_document" "scheduler_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["scheduler.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "scheduler" {
  count              = var.paper_experiment_id == "" ? 0 : 1
  name_prefix        = "${local.name}-sched-"
  assume_role_policy = data.aws_iam_policy_document.scheduler_assume.json
}

data "aws_iam_policy_document" "scheduler" {
  statement {
    actions   = ["ecs:RunTask"]
    resources = ["${aws_ecs_task_definition.worker.arn_without_revision}:*"]
  }
  statement {
    actions   = ["iam:PassRole"]
    resources = [aws_iam_role.execution.arn, aws_iam_role.task.arn]
  }
}

resource "aws_iam_role_policy" "scheduler" {
  count  = var.paper_experiment_id == "" ? 0 : 1
  role   = aws_iam_role.scheduler[0].id
  policy = data.aws_iam_policy_document.scheduler.json
}

resource "aws_scheduler_schedule" "paper_step" {
  count               = var.paper_experiment_id == "" ? 0 : 1
  name                = "${local.name}-paper-step"
  schedule_expression = "cron(30 1 ? * TUE-SAT *)"
  flexible_time_window { mode = "OFF" }
  target {
    arn      = aws_ecs_cluster.this.arn
    role_arn = aws_iam_role.scheduler[0].arn
    ecs_parameters {
      task_definition_arn = aws_ecs_task_definition.worker.arn
      launch_type         = "FARGATE"
      network_configuration {
        subnets          = aws_subnet.public[*].id
        security_groups  = [aws_security_group.app.id]
        assign_public_ip = true
      }
    }
    input = jsonencode({
      containerOverrides = [{
        name    = "worker"
        command = ["qrc", "paper-step", var.paper_experiment_id, "--symbol", var.paper_symbol]
      }]
    })
    retry_policy { maximum_retry_attempts = 2 }
  }
}
