#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "$0")/.."
umask 077
config_file=${DEPLOY_ENV_FILE:-.env}
case ${1:-} in
  --check|--deploy|--update|--rollback-images) ;;
  *) echo 'Usage: deploy-oci.sh --check | --deploy | --update | --rollback-images' >&2; exit 2 ;;
esac
compose=(docker compose --env-file "$config_file" -p internship-hunter -f compose.yaml -f compose.oci.yaml)
if [[ ${OFFHOST_BACKUP_ENABLED:-false} == true ]]; then compose+=(-f compose.backup.yaml); fi
"${compose[@]}" config --quiet
if [[ $1 == --check ]]; then echo 'OCI Compose configuration is valid.'; exit 0; fi
mkdir -p .deploy-state
exec 9>.deploy-state/update.lock
flock -n 9 || { echo 'An update is in progress.' >&2; exit 1; }
if [[ $1 == --rollback-images ]]; then
  [[ -s .deploy-state/previous.yaml ]] || { echo 'No previous local release recorded.' >&2; exit 1; }
  "${compose[@]}" -f .deploy-state/previous.yaml stop -t 120 web backend worker
  "${compose[@]}" -f .deploy-state/previous.yaml up -d --no-build --no-deps --wait backend worker web
  echo 'Previous images running against the existing additive schema. Inspect job health and reconcile interrupted submissions.'
  exit 0
fi
existing=$("${compose[@]}" ps --all -q db)
if [[ -n "$existing" ]]; then
  # Inspect the current images before building the replacement. A stopped service requires operator review.
  release=$(date -u +%Y%m%d%H%M%S)
  echo 'services:' > .deploy-state/previous.tmp
  for service in backend worker web; do
    container=$("${compose[@]}" ps -q "$service")
    image=$(docker inspect --format '{{.Image}}' "$container")
    tag="internship-release-$service:$release"
    docker image tag "$image" "$tag"
    printf '  %s:\n    image: %s\n' "$service" "$tag" >> .deploy-state/previous.tmp
  done
  mv .deploy-state/previous.tmp .deploy-state/previous.yaml
elif [[ $1 == --update ]]; then
  echo 'No existing deployment under project internship-hunter. Verify the project and volumes before installing.' >&2; exit 1
fi
"${compose[@]}" build
"${compose[@]}" run --rm --no-deps -T backend python -m app.config_check
if [[ -n "$existing" ]]; then
  "${compose[@]}" run --rm --no-deps -T worker python -c 'import os,re,sys; sys.exit(0 if re.fullmatch(r"age1[023456789acdefghjklmnpqrstuvwxyz]{58,80}",os.getenv("BACKUP_AGE_RECIPIENT","")) else "Configure BACKUP_AGE_RECIPIENT before updating")'
  "${compose[@]}" stop -t 120 web backend worker
  # Final quiesced snapshot includes work committed while the release images were building.
  "${compose[@]}" run --rm --no-deps -T worker python -m app.backup create
fi
"${compose[@]}" up -d --no-build --wait
"${compose[@]}" exec -T backend alembic current
git rev-parse HEAD > .deploy-state/revision
"${compose[@]}" ps
