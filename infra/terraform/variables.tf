variable "region" {
  type    = string
  default = "us-east-1"
}

variable "env" {
  type    = string
  default = "dev"
}

variable "image_tag" {
  type        = string
  default     = "latest"
  description = "Tag pushed to the ECR repository by CI."
}

variable "api_count" {
  type    = number
  default = 1
}

variable "worker_count" {
  type    = number
  default = 1
}

variable "enable_llm" {
  type        = bool
  default     = false
  description = "Create an empty Secrets Manager secret for ANTHROPIC_API_KEY. Its value is set by hand, never in Terraform."
}

variable "paper_experiment_id" {
  type        = string
  default     = ""
  description = "Experiment to forward-test daily. Empty disables the schedule."
}

variable "paper_symbol" {
  type    = string
  default = "SPY"
}

variable "alarm_email" {
  type    = string
  default = ""
}

variable "allowed_cidr" {
  type        = string
  default     = "0.0.0.0/0"
  description = "Who can reach the load balancer. Narrow this: the API has no auth yet."
}
