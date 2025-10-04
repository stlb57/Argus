terraform {
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

provider "aws" {
  region = "us-east-1"
}

resource "aws_iam_role" "argus_role" {
  name = "argus_lambda_execution_role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Action = "sts:AssumeRole"
        Effect = "Allow"
        Principal = {
          Service = "lambda.amazonaws.com"
        }
      },
    ]
  })
}

resource "aws_iam_policy" "argus_policy" {
  name        = "argus_scanner_permissions"
  description = "Permissions for the Argus cloud auditor to scan resources."

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Action = [
          "logs:CreateLogGroup",
          "logs:CreateLogStream",
          "logs:PutLogEvents",
          "ec2:DescribeRegions",
          "ec2:DescribeVolumes",
          "ec2:DescribeInstances",
          "ec2:DescribeSecurityGroups",
          "cloudwatch:GetMetricStatistics",
          "s3:ListAllMyBuckets",
          "s3:GetBucketPublicAccessBlock",
          "s3:GetBucketLocation"
        ]
        Effect   = "Allow"
        Resource = "*"
      },
    ]
  })
}

resource "aws_iam_role_policy_attachment" "argus_policy_attach" {
  role       = aws_iam_role.argus_role.name
  policy_arn = aws_iam_policy.argus_policy.arn
}

data "archive_file" "argus_zip" {
  type        = "zip"
  source_file = "${path.module}/argus_final.py"
  output_path = "${path.module}/argus_package.zip"
}

resource "aws_lambda_function" "argus_lambda" {
  filename         = data.archive_file.argus_zip.output_path
  function_name    = "ProjectArgusScanner"
  role             = aws_iam_role.argus_role.arn
  handler          = "argus_final.main"
  source_code_hash = data.archive_file.argus_zip.output_base64sha256
  runtime          = "python3.9"
  timeout          = 300

  environment {
    variables = {
      PROJECT = "Argus"
    }
  }
}

resource "aws_cloudwatch_event_rule" "argus_schedule" {
  name                = "daily-argus-scan"
  description         = "Run Argus scanner daily at 4 AM UTC"
  schedule_expression = "cron(0 4 * * ? *)"
}

resource "aws_cloudwatch_event_target" "argus_lambda_target" {
  rule      = aws_cloudwatch_event_rule.argus_schedule.name
  target_id = "RunArgusLambda"
  arn       = aws_lambda_function.argus_lambda.arn
}

resource "aws_lambda_permission" "allow_cloudwatch" {
  statement_id  = "AllowExecutionFromCloudWatch"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.argus_lambda.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.argus_schedule.arn
}
