#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "$0")/.."
config_file=${DEPLOY_ENV_FILE:-.env}
if [[ $# != 1 || ( $1 != --check && $1 != --deploy ) ]]; then
  printf 'Usage: %s --check | --deploy\n' "$0" >&2
  exit 2
fi
if [[ ! -f "$config_file" ]]; then
  printf 'Create %s from .env.example first.\n' "$config_file" >&2
  exit 2
fi

compose=(docker compose --env-file "$config_file" -p internship-hunter -f compose.yaml -f compose.oci.yaml)
"${compose[@]}" config --quiet
if [[ $1 == --check ]]; then
  printf 'OCI Compose configuration is valid.\n'
  exit 0
fi
"${compose[@]}" up -d --build --wait
"${compose[@]}" ps
