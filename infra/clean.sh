#!/usr/bin/env bash
set -euo pipefail
: "${1:?Dedicated registry ID required}"
ids=$(yc container image list --registry-id "$1" --format json |
  python3 -c 'import json,sys
for image in json.load(sys.stdin) or []:
    print(image["id"])')
for id in $ids; do
  yc container image delete "$id"
done
