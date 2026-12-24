variable "allowed_ip" {
  description = "Your home internet address. Only this address can open the app, because it has no login."
  type        = string

  validation {
    condition     = can(cidrhost("${var.allowed_ip}/32", 0)) && var.allowed_ip != "0.0.0.0"
    error_message = "Use one IPv4 address, such as 203.0.113.7."
  }
}

variable "alert_email" {
  description = "Gets an email when the month's AWS cost passes the budget."
  type        = string
}

variable "monthly_budget_usd" {
  type    = number
  default = 10
}

variable "github_subject" {
  description = "The only repository and branch that may deploy. The numbers are GitHub's ids, so a different repo with the same name can't."
  type        = string
  default     = "repo:karthikkalletla97@286536872/note-chat-v2@1507987940:ref:refs/heads/main"
}
