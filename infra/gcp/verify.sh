#!/usr/bin/env bash
source "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)/common.sh"
load_config "$@"
need curl
url=$(gcloud run services describe "$SERVICE" --project="$PROJECT_ID" --region="$REGION" --format='value(status.url)')
url=${url//$'\r'/}
[[ "$url" == https://* ]] || die 'No HTTPS Cloud Run URL found. Check that deployment completed.'
revision=$(gcloud run services describe "$SERVICE" --project="$PROJECT_ID" --region="$REGION" --format='value(status.latestReadyRevisionName)')
revision=${revision//$'\r'/}
note "Checking private service: $url | latest ready revision: $revision"
# Do not enable shell tracing: the header contains a short-lived identity token.
token=$(gcloud auth print-identity-token)
token=${token//$'\r'/}
for route in /healthz /api/v1/ping /; do
  printf 'GET %s%s\n' "$url" "$route"
  curl --fail --silent --show-error --max-time 60 --output /dev/null \
    --header "Authorization: Bearer $token" "$url$route"
done
unset token
gcloud run services describe "$SERVICE" --project="$PROJECT_ID" --region="$REGION" --format='yaml(status.url,status.latestReadyRevisionName,status.traffic)'
note 'Health, API ping, and web root returned success. Record the revision/build ID in your release notes.'
