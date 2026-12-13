#!/usr/bin/env bash
set -euo pipefail
: "${YC_TOKEN:?Set YC_TOKEN}"
docker buildx build --platform linux/amd64 --provenance=false --sbom=false --load -t "$1" ../app
config=$(mktemp -d)
trap 'rm -rf "$config"' EXIT
printf '%s' "$YC_TOKEN" | docker --config "$config" login cr.yandex -u iam --password-stdin
docker --config "$config" push "$1"
