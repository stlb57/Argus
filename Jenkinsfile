pipeline {
    agent any

    tools {
        terraform 'terraform-latest'
    }

    environment {
        AWS_ACCESS_KEY_ID     = credentials('AWS_ACCESS_KEY_ID')
        AWS_SECRET_ACCESS_KEY = credentials('AWS_SECRET_ACCESS_KEY')
        TF_IN_AUTOMATION      = 'true'
    }

    stages {
        stage('Initialize Terraform') {
            steps {
                echo "Running terraform init..."
                sh 'terraform init'
            }
        }

        stage('Validate Code') {
            steps {
                echo "Validating Terraform code..."
                sh 'terraform fmt -check'
                sh 'terraform validate'
            }
        }

        stage('Deploy to AWS') {
            steps {
                echo "Applying Terraform plan to deploy Argus..."
                sh 'terraform apply -auto-approve'
            }
        }
    }

    post {
        always {
            script {
                echo "Pipeline finished. To clean up resources, run 'terraform destroy' manually from the workspace."
            }
        }
    }
}
