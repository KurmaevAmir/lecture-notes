terraform {
  required_version = ">= 1.5, < 2.0"
  required_providers {
    yandex = {
      source  = "yandex-cloud/yandex"
      version = "= 0.244.0"
    }
  }
}

variable "cloud_id" { type = string }
variable "folder_id" { type = string }
variable "prefix" {
  type    = string
  default = "vvot17"
  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{1,18}[a-z0-9]$", var.prefix))
    error_message = "Префикс из 3–20 символов, например vvot17."
  }
}

provider "yandex" {
  cloud_id  = var.cloud_id
  folder_id = var.folder_id
}

locals {
  roles = {
    setup  = ["ymq.admin"]
    web    = ["storage.editor", "ymq.writer", "container-registry.images.puller"]
    worker = ["storage.editor", "ymq.reader", "container-registry.images.puller", "ai.speechkit-stt.user", "ai.languageModels.user"]
    tick   = ["serverless.containers.invoker"]
  }
  grants = merge([for user, roles in local.roles : {
    for role in roles : "${user}-${role}" => { user = user, role = role }
  }]...)
  apps = toset(["web", "worker"])
}

resource "yandex_iam_service_account" "sa" {
  for_each = local.roles
  name     = "${var.prefix}-notes-${each.key}"
}

resource "yandex_resourcemanager_folder_iam_member" "access" {
  for_each  = local.grants
  folder_id = var.folder_id
  role      = each.value.role
  member    = "serviceAccount:${yandex_iam_service_account.sa[each.value.user].id}"
}

resource "yandex_iam_service_account_static_access_key" "key" {
  for_each           = toset(["web", "worker", "setup"])
  service_account_id = yandex_iam_service_account.sa[each.key].id
  description        = "${var.prefix}-notes-${each.key}"
  depends_on         = [yandex_resourcemanager_folder_iam_member.access]
}

resource "yandex_message_queue" "jobs" {
  name                       = "${var.prefix}-notes-jobs"
  access_key                 = sensitive(yandex_iam_service_account_static_access_key.key["setup"].access_key)
  secret_key                 = sensitive(yandex_iam_service_account_static_access_key.key["setup"].secret_key)
  visibility_timeout_seconds = 420
}

resource "yandex_storage_bucket" "files" {
  folder_id     = var.folder_id
  bucket        = "${var.prefix}-notes-${substr(sha256(var.folder_id), 0, 10)}"
  force_destroy = true
  anonymous_access_flags {
    read        = false
    list        = false
    config_read = false
  }
}

resource "yandex_lockbox_secret" "credentials" {
  for_each = local.apps
  name     = "${var.prefix}-notes-${each.key}"
}

resource "yandex_lockbox_secret_version" "credentials" {
  for_each  = local.apps
  secret_id = yandex_lockbox_secret.credentials[each.key].id
  entries {
    key        = "access"
    text_value = sensitive(yandex_iam_service_account_static_access_key.key[each.key].access_key)
  }
  entries {
    key        = "secret"
    text_value = sensitive(yandex_iam_service_account_static_access_key.key[each.key].secret_key)
  }
}

resource "yandex_lockbox_secret_iam_binding" "read" {
  for_each  = local.apps
  secret_id = yandex_lockbox_secret.credentials[each.key].id
  role      = "lockbox.payloadViewer"
  members   = ["serviceAccount:${yandex_iam_service_account.sa[each.key].id}"]
}

output "bucket" { value = yandex_storage_bucket.files.bucket }
