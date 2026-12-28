# AWS plan

Terraform in `infra/terraform` describes the stack below. It passes `terraform fmt -check` and
`terraform validate` (AWS provider 6.75). It has **never been applied**: no account, no cost so far.

```mermaid
flowchart LR
  U[Browser / client] -->|HTTP 80, allowed_cidr| ALB
  ALB --> API[ECS Fargate: api x1]
  API -->|enqueue| R[(ElastiCache Redis)]
  W[ECS Fargate: worker x1] -->|RQ jobs + retries| R
  API --> PG[(RDS Postgres 17)]
  W --> PG
  S[EventBridge Scheduler 01:30 UTC Tue-Sat] -->|RunTask qrc paper-step| W2[one-off worker task]
  W2 --> PG
  API & W & W2 --> CW[CloudWatch Logs JSON]
  CW --> MF[Metric filters: failed jobs, copilot fallbacks] --> AL[Alarms] --> SNS
  SM[Secrets Manager: RDS-managed password, optional Anthropic key] -.-> API & W
```

## Choices

| Choice | Why | Cost of the choice |
|---|---|---|
| Fargate, no EC2 | nothing to patch | higher unit price |
| Tasks in public subnets, no NAT | saves the NAT gateway | tasks get public IPs (inbound only from the ALB SG) |
| RDS `manage_master_user_password` | password never in Terraform state or code | app builds the URL from `DB_*` parts |
| Anthropic key secret created empty (`enable_llm`) | Terraform never holds the key | set by hand once |
| Paper step as a scheduled one-off task | no always-on cron container | one cold start per day |
| Alarms from JSON log metric filters | no extra agent | metrics only as good as the log lines |

## Monthly cost, rough estimate

Not checked against the AWS Pricing Calculator; us-east-1 on-demand list prices as remembered,
24/7 uptime. Treat as an order of magnitude and confirm before applying.

| Item | Size | Estimate (USD/month) |
|---|---|---|
| Fargate api | 0.5 vCPU, 1 GB | ~18 |
| Fargate worker | 1 vCPU, 2 GB | ~36 |
| ALB | 1, low traffic | ~18 |
| RDS Postgres | db.t4g.micro, 20 GB | ~15 |
| ElastiCache Redis | cache.t4g.micro | ~12 |
| Public IPv4 | ~4 addresses | ~15 |
| Logs, secrets, S3, scheduler | small | ~5 |
| **Total** | | **~120** |

Cheaper: scale the worker to 0 when idle, or run API + worker in one task for a demo.

## Observability

- **Logs**: one JSON line per request (`request_id`, route, status, duration) and per job
  (`experiment_id`, status) and per copilot answer (mode, grounded, refused, fallback).
- **Metrics**: `/metrics` (Prometheus) exposes request counts and latency, copilot answers by
  grounding and refusal, experiments by status and retried runs. In AWS the same signals come
  from log metric filters; scraping `/metrics` needs a collector (gap).
- **Alarms** (SNS, optional e-mail): failed experiments > 3 in 5 min, ALB 5xx > 5, any unhealthy
  API target, RDS CPU > 80%.
- **Health**: `/health` checks the database and Redis; the ALB and ECS use it.

## Deploy steps (when approved; not done)

1. Create a state bucket and enable the `backend "s3"` block in `versions.tf`.
2. `terraform apply -var allowed_cidr=<your IP>/32` (the API has no auth).
3. Build and push the image to the ECR output, tag immutable, set `image_tag`.
4. Optional: `enable_llm=true`, then put the key into the secret by hand.
5. Run an experiment, then set `paper_experiment_id` to start the daily paper step.
