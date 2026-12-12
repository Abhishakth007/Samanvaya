#!/usr/bin/env bash
# One-time owner setup; safe to rerun. Does not deploy a service or security rules.
source "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)/common.sh"
load_config "$@"

note 'Checking billing before making any cloud changes'
check_billing
PROJECT_NUMBER=$(gcloud projects describe "$PROJECT_ID" --format='value(projectNumber)')
PROJECT_NUMBER=${PROJECT_NUMBER//$'\r'/}
[[ "$PROJECT_NUMBER" =~ ^[0-9]+$ ]] || die 'Could not resolve project number.'
note "Verified project number: $PROJECT_NUMBER. Enabling required APIs"
gcloud services enable --project="$PROJECT_ID" \
  serviceusage.googleapis.com iam.googleapis.com cloudresourcemanager.googleapis.com \
  run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com \
  firestore.googleapis.com storage.googleapis.com aiplatform.googleapis.com \
  firebase.googleapis.com identitytoolkit.googleapis.com firebaserules.googleapis.com \
  logging.googleapis.com secretmanager.googleapis.com

note 'Checking the default Firestore database and its fixed location'
databases=$(gcloud firestore databases list --project="$PROJECT_ID" --format='value(name)')
if ! has_line "projects/$PROJECT_ID/databases/(default)" "$databases" && \
   ! has_line "projects/$PROJECT_NUMBER/databases/(default)" "$databases"; then
  gcloud firestore databases create --project="$PROJECT_ID" --database='(default)' \
    --location="$FIRESTORE_LOCATION" --type=firestore-native --edition=standard --delete-protection
fi
gcloud firestore databases describe --project="$PROJECT_ID" --database='(default)' --format=json |
  python3 -c 'import json,sys; d=json.load(sys.stdin); expected=sys.argv[1]
if d.get("locationId") != expected or d.get("type") != "FIRESTORE_NATIVE":
    sys.exit("ERROR: Existing default Firestore must be Native in " + expected + "; found " + str(d.get("type")) + " in " + str(d.get("locationId")) + ". No migration or replacement was attempted.")
print("Firestore location/type verified.")' "$FIRESTORE_LOCATION"

note 'Creating or checking the regional Docker repository'
repositories=$(gcloud artifacts repositories list --project="$PROJECT_ID" --location="$REGION" --format='value(name)')
if ! has_line "projects/$PROJECT_ID/locations/$REGION/repositories/$REPOSITORY" "$repositories" && \
   ! has_line "projects/$PROJECT_NUMBER/locations/$REGION/repositories/$REPOSITORY" "$repositories"; then
  gcloud artifacts repositories create "$REPOSITORY" --project="$PROJECT_ID" \
    --location="$REGION" --repository-format=docker --description='Samanvaya tested deployment images'
fi
format=$(gcloud artifacts repositories describe "$REPOSITORY" --project="$PROJECT_ID" --location="$REGION" --format='value(format)')
format=${format//$'\r'/}
[[ "$format" == DOCKER ]] || die 'The selected Artifact Registry repository is not Docker format.'

note 'Creating separate private evidence and source buckets'
buckets=$(gcloud storage buckets list --project="$PROJECT_ID" --format='value(name)')
for bucket in "$EVIDENCE_BUCKET" "$BUILD_SOURCE_BUCKET"; do
  if ! has_line "$bucket" "$buckets"; then
    gcloud storage buckets create "gs://$bucket" --project="$PROJECT_ID" --location="$REGION" \
      --uniform-bucket-level-access --public-access-prevention
  fi
  # Verify ownership/location before changing existing bucket settings or IAM.
  gcloud storage buckets describe "gs://$bucket" --project="$PROJECT_ID" --raw --format=json |
    python3 -c 'import json,sys; d=json.load(sys.stdin)
if str(d.get("projectNumber")) != sys.argv[1] or d.get("location", "").lower() != sys.argv[2]:
    sys.exit("ERROR: Bucket belongs to a different project or location; no bucket changes attempted.")' "$PROJECT_NUMBER" "$REGION"
  gcloud storage buckets update "gs://$bucket" --project="$PROJECT_ID" \
    --uniform-bucket-level-access --public-access-prevention
done

note 'Creating separate runtime and build identities (no keys)'
accounts=$(gcloud iam service-accounts list --project="$PROJECT_ID" --format='value(email)')
for name in sam-runtime sam-build; do
  if ! has_line "$name@$PROJECT_ID.iam.gserviceaccount.com" "$accounts"; then
    gcloud iam service-accounts create "$name" --project="$PROJECT_ID" --display-name="$name"
  fi
done

project_role() {
  gcloud projects add-iam-policy-binding "$PROJECT_ID" --member="serviceAccount:$1" \
    --role="$2" --condition=None --quiet >/dev/null
}
note 'Granting only the documented project and resource-scoped roles'
project_role "$RUNTIME_SA" roles/datastore.user
project_role "$RUNTIME_SA" roles/aiplatform.user
gcloud storage buckets add-iam-policy-binding "gs://$EVIDENCE_BUCKET" --project="$PROJECT_ID" \
  --member="serviceAccount:$RUNTIME_SA" --role=roles/storage.objectUser >/dev/null
project_role "$BUILD_SA" roles/run.developer
project_role "$BUILD_SA" roles/logging.logWriter
gcloud artifacts repositories add-iam-policy-binding "$REPOSITORY" --project="$PROJECT_ID" --location="$REGION" \
  --member="serviceAccount:$BUILD_SA" --role=roles/artifactregistry.writer >/dev/null
gcloud storage buckets add-iam-policy-binding "gs://$BUILD_SOURCE_BUCKET" --project="$PROJECT_ID" \
  --member="serviceAccount:$BUILD_SA" --role=roles/storage.objectViewer >/dev/null
gcloud iam service-accounts add-iam-policy-binding "$RUNTIME_SA" --project="$PROJECT_ID" \
  --member="serviceAccount:$BUILD_SA" --role=roles/iam.serviceAccountUser --condition=None >/dev/null

if [[ "${GRANT_CALLER_BUILD_ACTAS:-0}" == 1 ]]; then
  caller=$(gcloud auth list --filter=status:ACTIVE --format='value(account)')
  caller=${caller//$'\r'/}
  [[ "$caller" == *@* && "$caller" != *gserviceaccount.com && "$caller" != *$'\n'* ]] || die 'Use one signed-in human account for the optional caller actAs grant.'
  gcloud iam service-accounts add-iam-policy-binding "$BUILD_SA" --project="$PROJECT_ID" \
    --member="user:$caller" --role=roles/iam.serviceAccountUser --condition=None >/dev/null
fi
note 'Bootstrap complete. Firebase/Auth setup and deny-client rules are NOT deployed by this script.'
printf 'Next: review infra/README.md, then run bash infra/gcp/deploy.sh. IAM may take a few minutes to propagate.\n'
