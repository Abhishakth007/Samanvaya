#!/usr/bin/env bash
# Human first connects a GitHub repository using a Cloud Build 2nd-gen connection.
source "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)/common.sh"
load_config "$@"
check_billing
: "${GITHUB_REPOSITORY_RESOURCE:?Set the full projects/PROJECT/locations/REGION/connections/CONNECTION/repositories/REPO resource from Cloud Build}"
[[ "$GITHUB_REPOSITORY_RESOURCE" == "projects/$PROJECT_ID/locations/$REGION/connections/"*"/repositories/"* ]] || die 'Repository must belong to the selected project and build region.'
TRIGGER_NAME=${TRIGGER_NAME:-sam-main}
[[ "$TRIGGER_NAME" =~ ^[a-z][a-z0-9-]+$ ]] || die 'Invalid TRIGGER_NAME.'
triggers=$(gcloud builds triggers list --project="$PROJECT_ID" --region="$REGION" --format='value(name)')
if has_line "$TRIGGER_NAME" "$triggers"; then
  die "Trigger $TRIGGER_NAME already exists. Review it with gcloud builds triggers describe; this helper will not overwrite it."
fi
note 'Creating a main-branch push trigger; no pull-request deployment and no GitHub cloud keys'
gcloud builds triggers create github --project="$PROJECT_ID" --region="$REGION" \
  --name="$TRIGGER_NAME" --repository="$GITHUB_REPOSITORY_RESOURCE" \
  --branch-pattern='^main$' --build-config=infra/cloudbuild.yaml \
  --service-account="projects/$PROJECT_ID/serviceAccounts/$BUILD_SA" \
  --substitutions="$(build_substitutions)" \
  --description='Protected main: test both apps, build one image, deploy private Samanvaya'
note 'Trigger created. Protect main and require CI / web and CI / api before merging.'
