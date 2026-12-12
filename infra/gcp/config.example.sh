# Source this file from Bash after choosing ALL three values. No credentials here.
# Confirmed project number: 638456719574. Locations below are recommendations.
export PROJECT_ID=samanvaya-517504
export REGION=asia-south1
export FIRESTORE_LOCATION=asia-south1
# Optional resource names; defaults are shown.
export SERVICE=samanvaya
export REPOSITORY=samanvaya
export EVIDENCE_BUCKET="${PROJECT_ID}-evidence"
export BUILD_SOURCE_BUCKET="${PROJECT_ID}-build-source"
# Optional: owner grants only their currently signed-in user actAs on sam-build.
# export GRANT_CALLER_BUILD_ACTAS=1
