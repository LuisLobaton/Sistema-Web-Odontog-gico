resource "aws_backup_vault" "database" {
  name = "${local.prefix}-postgres"
}

resource "aws_backup_plan" "database" {
  name = "${local.prefix}-postgres"

  rule {
    rule_name         = "postgres-cada-cuatro-horas"
    target_vault_name = aws_backup_vault.database.name
    schedule          = "cron(0 0/4 * * ? *)"
    start_window      = 60
    completion_window = 120

    lifecycle {
      delete_after = 7
    }
  }
}

resource "aws_iam_role" "backup" {
  name = "${local.prefix}-backup"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { Service = "backup.amazonaws.com" }
    }]
  })
}

resource "aws_iam_role_policy_attachment" "backup" {
  role       = aws_iam_role.backup.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSBackupServiceRolePolicyForBackup"
}

resource "aws_backup_selection" "database" {
  name         = "${local.prefix}-postgres"
  iam_role_arn = aws_iam_role.backup.arn
  plan_id      = aws_backup_plan.database.id
  resources    = [aws_db_instance.postgres.arn]
  depends_on   = [aws_iam_role_policy_attachment.backup]
}
