resource "yandex_container_registry" "notes" {
  name = "${var.prefix}-notes"
}

locals {
  files = setunion(fileset("${path.module}/../app", "*.py"), fileset("${path.module}/../app", "templates/*.html"), toset(["Dockerfile", ".dockerignore", "requirements.txt"]))
  tag   = substr(sha256(join("", [for f in sort(tolist(local.files)) : "${f}:${filesha256("${path.module}/../app/${f}")}"])), 0, 16)
  image = "cr.yandex/${yandex_container_registry.notes.id}/${var.prefix}-notes:${local.tag}"
}

resource "terraform_data" "cleanup" {
  input = yandex_container_registry.notes.id
  provisioner "local-exec" {
    when    = destroy
    command = "bash clean.sh ${self.input}"
  }
}

resource "terraform_data" "push" {
  triggers_replace = local.image
  depends_on       = [terraform_data.cleanup]
  provisioner "local-exec" {
    command = "bash build.sh ${local.image}"
  }
}

resource "yandex_serverless_container" "app" {
  for_each           = local.apps
  name               = "${var.prefix}-notes-${each.key}"
  memory             = each.key == "web" ? 512 : 4096
  cores              = each.key == "web" ? 1 : 2
  core_fraction      = 100
  concurrency        = each.key == "web" ? 4 : 1
  execution_timeout  = each.key == "web" ? "60s" : "360s"
  service_account_id = yandex_iam_service_account.sa[each.key].id
  image {
    url = local.image
    environment = {
      MODE   = each.key
      FOLDER = var.folder_id
      BUCKET = yandex_storage_bucket.files.bucket
      QUEUE  = yandex_message_queue.jobs.id
    }
  }
  dynamic "secrets" {
    for_each = { access = "AWS_ACCESS_KEY_ID", secret = "AWS_SECRET_ACCESS_KEY" }
    content {
      id                   = yandex_lockbox_secret.credentials[each.key].id
      version_id           = yandex_lockbox_secret_version.credentials[each.key].id
      key                  = secrets.key
      environment_variable = secrets.value
    }
  }
  depends_on = [terraform_data.push, yandex_lockbox_secret_iam_binding.read]
}

resource "yandex_serverless_container_iam_binding" "public" {
  container_id = yandex_serverless_container.app["web"].id
  role         = "serverless.containers.invoker"
  members      = ["system:allUsers"]
}

resource "yandex_function_trigger" "timer" {
  name = "${var.prefix}-notes-timer"
  timer {
    cron_expression = "* * ? * * *"
  }
  container {
    id                 = yandex_serverless_container.app["worker"].id
    service_account_id = yandex_iam_service_account.sa["tick"].id
    path               = "/"
  }
}

output "url" { value = yandex_serverless_container.app["web"].url }
output "registry" { value = yandex_container_registry.notes.id }
