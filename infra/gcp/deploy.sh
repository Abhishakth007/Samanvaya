#!/usr/bin/env bash
source "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)/common.sh"
load_config "$@"
check_billing
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
cd "$root"
for file in apps/web/package-lock.json apps/api/uv.lock Dockerfile infra/cloudbuild.yaml .gcloudignore; do
  [[ -f "$file" ]] || die "Missing $file. Generate and commit the app lockfiles before deploying."
done
note 'Submitting the current working directory; both test suites must pass before push/deploy'
gcloud builds submit . --project="$PROJECT_ID" --region="$REGION" \
  --config=infra/cloudbuild.yaml \
  --service-account="projects/$PROJECT_ID/serviceAccounts/$BUILD_SA" \
  --gcs-source-staging-dir="gs://$BUILD_SOURCE_BUCKET/source" \
  --substitutions="$(build_substitutions)"
note 'Build completed. Run bash infra/gcp/verify.sh as an authorized Cloud Run invoker.'
printf 'Record the build ID and revision before the next deploy; rollback instructions are in infra/README.md.\n'
