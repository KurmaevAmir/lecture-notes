#!/usr/bin/env bash
set -euo pipefail

: "${YC_TOKEN:?Set YC_TOKEN}"
image=${1:?Expected an image URL from Terraform}
if [[ ! $image =~ ^cr\.yandex/[a-z0-9]+/[a-z0-9._-]+:[a-z0-9._-]+$ ]]; then
  echo "Invalid image URL. Expected cr.yandex/REGISTRY/IMAGE:TAG" >&2
  exit 1
fi

# Сохраняем адрес Docker Desktop и доступ к Buildx при смене конфигурации.
host=$(docker context inspect --format '{{.Endpoints.docker.Host}}')
config=$(mktemp -d)
builder=""
cleanup() {
  if [[ -n "$builder" ]]; then
    docker buildx rm "$builder" || echo "Не удалось удалить сборщик $builder" >&2
  fi
  rm -rf "$config"
}
trap cleanup EXIT
plugins="${DOCKER_CONFIG:-$HOME/.docker}/cli-plugins"
if [[ -x "$plugins/docker-buildx" ]]; then
  mkdir "$config/cli-plugins"
  ln -s "$plugins/docker-buildx" "$config/cli-plugins/docker-buildx"
fi
unset DOCKER_CONTEXT
export DOCKER_HOST="$host" DOCKER_CONFIG="$config"

printf '%s' "$YC_TOKEN" | docker login cr.yandex -u iam --password-stdin
# Отдельный BuildKit не использует сведения о слоях из старых реестров.
builder=$(docker buildx create --driver docker-container)
docker buildx build --builder "$builder" \
  --platform linux/amd64 --provenance=false --sbom=false \
  --progress=plain --push -t "$image" ../app
