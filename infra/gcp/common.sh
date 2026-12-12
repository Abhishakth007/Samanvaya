#!/usr/bin/env bash
# Sourced by the entry points. Bash 4+ (Git Bash, WSL, Linux or Cloud Shell).
set -Eeuo pipefail
trap 'printf "ERROR: %s failed at line %s. Fix the reported error before retrying.\n" "${BASH_SOURCE[0]}" "$LINENO" >&2' ERR
# Prevent Git Bash from rewriting GCP resource paths passed to gcloud.exe.
export MSYS_NO_PATHCONV=1

die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }
note() { printf '\n==> %s\n' "$*"; }
need() { command -v "$1" >/dev/null 2>&1 || die "Install $1 and ensure it is on PATH."; }

load_config() {
  [[ $# == 0 ]] || die 'Configuration is via environment variables; see infra/gcp/config.example.sh.'
  : "${PROJECT_ID:?Set PROJECT_ID explicitly; see infra/gcp/config.example.sh}"
  : "${REGION:?Set REGION explicitly; recommended asia-south1}"
  : "${FIRESTORE_LOCATION:?Set FIRESTORE_LOCATION explicitly; this is a durable database location choice}"
  [[ "$PROJECT_ID" =~ ^[a-z][a-z0-9-]{4,28}[a-z0-9]$ ]] || die 'PROJECT_ID is not a valid project ID.'
  [[ "$REGION" =~ ^[a-z]+-[a-z]+[0-9]+$ ]] || die 'REGION must be a regional location such as asia-south1.'
  [[ "$FIRESTORE_LOCATION" =~ ^[a-z][a-z0-9-]+$ ]] || die 'Invalid FIRESTORE_LOCATION.'
  SERVICE=${SERVICE:-samanvaya}
  REPOSITORY=${REPOSITORY:-samanvaya}
  EVIDENCE_BUCKET=${EVIDENCE_BUCKET:-${PROJECT_ID}-evidence}
  BUILD_SOURCE_BUCKET=${BUILD_SOURCE_BUCKET:-${PROJECT_ID}-build-source}
  [[ "$SERVICE" =~ ^[a-z][a-z0-9-]{0,47}[a-z0-9]$ ]] || die 'Use a Cloud Run service name of 2-49 lowercase letters/digits/hyphens.'
  [[ "$REPOSITORY" =~ ^[a-z][a-z0-9-]*$ ]] || die 'Invalid Artifact Registry repository name.'
  local bucket
  for bucket in "$EVIDENCE_BUCKET" "$BUILD_SOURCE_BUCKET"; do
    [[ "$bucket" =~ ^[a-z0-9][a-z0-9-]{1,61}[a-z0-9]$ ]] || die 'Use bucket names of 3-63 lowercase letters/digits/hyphens, without gs://.'
  done
  [[ "$EVIDENCE_BUCKET" != "$BUILD_SOURCE_BUCKET" ]] || die 'Evidence and build source must use different buckets.'
  RUNTIME_SA="sam-runtime@${PROJECT_ID}.iam.gserviceaccount.com"
  BUILD_SA="sam-build@${PROJECT_ID}.iam.gserviceaccount.com"
  need gcloud
  need python3
  note "Project: $PROJECT_ID | Cloud Run/Build/Storage: $REGION | Firestore: $FIRESTORE_LOCATION"
}

check_billing() {
  local enabled
  enabled=$(gcloud billing projects describe "$PROJECT_ID" --format='value(billingEnabled)')
  enabled=${enabled//$'\r'/}
  [[ "${enabled,,}" == true ]] || die "Billing is not enabled for $PROJECT_ID. An owner must link billing before setup/deployment."
}

has_line() {
  local expected=$1 line
  while IFS= read -r line; do
    line=${line%$'\r'}
    line=${line#gs://}
    line=${line%/}
    [[ "$line" == "$expected" ]] && return 0
  done <<< "$2"
  return 1
}

build_substitutions() {
  printf '_REGION=%s,_REPOSITORY=%s,_SERVICE=%s,_EVIDENCE_BUCKET=%s' \
    "$REGION" "$REPOSITORY" "$SERVICE" "$EVIDENCE_BUCKET"
}
