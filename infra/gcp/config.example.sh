# Source this file from Bash after choosing ALL three values. No credentials here.
# Replace the project placeholder and select appropriate resource locations.
export PROJECT_ID=your-project-id
export REGION=asia-south1
export FIRESTORE_LOCATION=asia-south1
# Optional resource names; defaults are shown.
export SERVICE=samanvaya
export REPOSITORY=samanvaya
export EVIDENCE_BUCKET="${PROJECT_ID}-evidence"
export BUILD_SOURCE_BUCKET="${PROJECT_ID}-build-source"
# Optional: owner grants only their currently signed-in user actAs on sam-build.
# export GRANT_CALLER_BUILD_ACTAS=1
