resource "aws_db_subnet_group" "main" {
  name       = "note-chat"
  subnet_ids = aws_subnet.private[*].id
}

resource "aws_db_instance" "postgres" {
  identifier             = "note-chat"
  engine                 = "postgres"
  engine_version         = "17"
  instance_class         = "db.t4g.micro"
  allocated_storage      = 20
  storage_type           = "gp3"
  storage_encrypted      = true
  db_name                = "notechat"
  username               = "postgres"
  db_subnet_group_name   = aws_db_subnet_group.main.name
  vpc_security_group_ids = [aws_security_group.data.id]

  # AWS makes the password and keeps it in Secrets Manager. It never appears in this code or in
  # Terraform's state. AWS changes it every 7 days, and the app needs a new deploy to pick that up.
  manage_master_user_password = true

  # Right for a demo with sample data. Real customer data needs backups, a final snapshot and
  # protection against deletion.
  backup_retention_period = 0
  skip_final_snapshot     = true
}

resource "aws_elasticache_subnet_group" "main" {
  name       = "note-chat"
  subnet_ids = aws_subnet.private[*].id
}

resource "aws_elasticache_replication_group" "redis" {
  replication_group_id       = "note-chat"
  description                = "Search cache and question limit"
  engine                     = "redis"
  engine_version             = "7.1"
  node_type                  = "cache.t4g.micro"
  num_cache_clusters         = 1
  subnet_group_name          = aws_elasticache_subnet_group.main.name
  security_group_ids         = [aws_security_group.data.id]
  at_rest_encryption_enabled = true
  transit_encryption_enabled = true
}
