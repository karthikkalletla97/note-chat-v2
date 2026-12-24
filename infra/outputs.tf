output "app_url" {
  value = "http://${aws_lb.main.dns_name}"
}

output "image_repository" {
  description = "Save as the IMAGE_REPOSITORY variable on GitHub."
  value       = aws_ecr_repository.app.repository_url
}

output "deploy_role" {
  description = "Save as the DEPLOY_ROLE variable on GitHub."
  value       = aws_iam_role.deploy.arn
}
