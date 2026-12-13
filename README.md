# Генератор конспектов лекций

Работает на двух сервисах: FastAPI и Uvicorn. У веб-приложения есть swagger ui 
по пути /docs. 

## Архитектура

Данные архитектуры описаны в [ARCHITECTURE.md](ARCHITECTURE.md).

## Развертывание

### Требования

- Terraform 1.5+
- настроенные yc, Docker, Bash
- Python3
- Права на создание ресурсов, назначения ролей, работу с ключами и публикацию 
образом

---

```bash
export TF_VAR_cloud_id="$(yc config get cloud-id)"
export TF_VAR_folder_id="$(yc config get folder-id)"
export TF_VAR_prefix=vvot17  -- при необходимости изменить префикс
export YC_TOKEN="$(yc iam create-token)"
cd infra
terraform init
terraform validate
terraform plan -out=deploy.tfplan
terraform apply deploy.tfplan
terraform output -raw url
```

Terraform собирает образ linux/amd64 локально, публикует его и создает 
инфраструктуру.

Для удаления необходимо выполнить `terraform destroy` в каталоге infra.

## Проверки

```bash
docker build -t notes-test app
docker run --rm -e PYTHONPATH=/srv -v "$PWD/tests:/tests:ro" notes-test python -m unittest discover -s /tests -v
```

## Инфраструктура

Используются Yandex Serverless Containers, триггер-таймер, Container Registry, 
Message Queue, Object Storage, IAM, Resource Manager, Lockbox, SpeechKit, 
AI Studio.

Внешний источник API Яндекс диска.

