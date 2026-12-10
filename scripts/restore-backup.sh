#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "$0")/.."
if [[ $# != 3 || ! -f $1 || ! -f $2 ]]; then
  printf 'Usage: %s path/to/backup.dump.age path/to/age.key new_database\n' "$0" >&2
  exit 2
fi
archive=$(realpath -- "$1")
identity=$(realpath -- "$2")
docker compose --env-file "${DEPLOY_ENV_FILE:-.env}" -p "${DEPLOY_PROJECT:-internship-hunter}" run --rm -T --no-deps   --user "$(id -u):$(id -g)"   --volume "$archive:/tmp/restore.dump.age:ro" --volume "$identity:/tmp/restore.key:ro"   migrate python -m app.backup restore /tmp/restore.dump.age /tmp/restore.key "$3"
