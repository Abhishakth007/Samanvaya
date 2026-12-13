# Samanvaya server foundation

The deployment pipeline uses GitHub Actions for credential-free checks and a Google Cloud Build second-generation GitHub trigger for deployment. Cloud Build repeats both app tests inside the Docker build, pushes one image, and deploys to Cloud Run using a dedicated build identity. This workflow does not require Google credentials in GitHub Actions.

Require review and the `web` and `api` CI jobs before merging deployment changes. Repository branch protection is configured separately from workflow files. Coordinate changes to shared API contracts. Review infrastructure changes because the Cloud Build identity can deploy application code.

The image serves Vite's built files from `/app/web` through FastAPI (`WEB_DIST_DIR=/app/web`), plus `/health` and `/api/v1/ping`. Configure the runtime before admitting users. The application verifies email and workspace access, checks supplier records and requires explicit approval for drafts.

## Runtime configuration

Use the variable names in apps/api/.env.example. Configure the Identity Platform email/password provider, authorized domains and a Firebase browser API key for that project. The public browser configuration is delivered through GET /api/v1/config. Keep all private credentials out of environment examples. Deploy the supplied Firestore rules and keep the evidence bucket private.

Configure TEXT_MODEL and MODEL_LOCATION for extraction and product wording. Set LIVE_MODEL, LIVE_LOCATION and ALLOWED_ORIGINS for voice. List the exact browser origins, separated by commas. Model processing location is independent of Firestore location. Cloud Build updates the base variables and preserves these separately configured service settings. SAMANVAYA_LOCAL must remain off outside isolated development.

Live requires TEXT_MODEL and MODEL_LOCATION for independent checks on tool calls and replies. Set LIVE_MODEL to `gemini-3.8-live` in a supported region for incremental native voice. Samanvaya checks each transcript prefix before sending the corresponding speech in order. After an approved tool call, restricted continuations can use a small commerce vocabulary and the returned numeric values. Other output uses the model check. A later rejection can stop the rest of a spoken turn. Other Live models buffer the full reply. Fixed safety messages use transcript-verified PCM clips recorded in the same Aoede voice. The application doesn't call Cloud Text-to-Speech or the browser synthesizer. Clients can request `audio_output: false` for text and `activity: true` for live agent events.

The daily usage controls are shared by the project and reset at UTC midnight. The defaults permit 100 sourcing runs, 30 extractions and 1,000 counted writes. There is no daily limit on opening Gemini Live sessions. A conversation runs for up to four minutes and legacy dictation for up to two. A search started during a conversation counts as a sourcing run. These thresholds do not cap total billing. Monitor Live, scope checks and speech synthesis separately.

## Configuration and prerequisites

Configuration examples contain placeholders. Supply the target project ID, selected locations and resource names before running the scripts. Account-specific setup records, billing information and release identifiers belong in private operational records. These scripts do not inspect promotional credit balances or guarantee free operation.

Use Bash 4+ in Cloud Shell, WSL/Linux, or Git Bash with `gcloud`, Python 3 (`python3`), and `curl` on PATH. Windows PowerShell users can launch Git Bash and run the commands below. Install/sign into Google Cloud CLI as your own user with `gcloud auth login`; do not create/download account keys. Local application development needs Node **24.19.0**, Python **3.12** (matching the app's `.python-version`; locally tested with 3.12.13), and uv **0.11.21**. Docker Desktop's Linux engine is needed only for local container checks, not for Cloud Build submission.

From the repository root, copy the example to an ignored local file, replace its placeholders and review the chosen locations before sourcing it:

```bash
mkdir -p .local-only
cp infra/gcp/config.example.sh .local-only/cloud-config.sh
# Edit .local-only/cloud-config.sh with the target project and locations.
source .local-only/cloud-config.sh
```

All entry points require explicit environment values for `PROJECT_ID`, `REGION`, and `FIRESTORE_LOCATION`; they do not use your active gcloud project or silently select a database location. The example explicitly chooses **`asia-south1` (Mumbai)** for all resources, a recommended starting point for an India-based team. Confirm data residency and latency requirements before creating Firestore. `FIRESTORE_LOCATION` is independent of the compute region and must match an existing default database. Changing the variable does not migrate data; the bootstrap fails on a mismatch or a non-Native database.

Optional names default to `SERVICE=samanvaya`, `REPOSITORY=samanvaya`, `EVIDENCE_BUCKET=${PROJECT_ID}-evidence`, and `BUILD_SOURCE_BUCKET=${PROJECT_ID}-build-source`. Bucket names are globally unique; choose alternatives explicitly if a name is already occupied. The selected existing buckets must belong to this project and region.

## Local development and checks

Commit `apps/web/package-lock.json` and `apps/api/uv.lock` with dependency changes. CI and Docker use locked installs; they do not regenerate dependency resolution.

```bash
# Terminal 1: API
cd apps/api
uv sync --locked --python 3.12 --group dev
uv run --no-sync pytest
uv run --no-sync uvicorn samanvaya.main:app --reload --host 127.0.0.1 --port 8080

# Terminal 2, from the repository root: web
cd apps/web
npm ci
npm test
npm run build
npm run dev
```

To test the exact combined image, from the root:

```bash
docker build --platform linux/amd64 -t samanvaya:local .
docker run --rm -p 127.0.0.1:8080:8080 samanvaya:local
# In another terminal:
curl --fail http://127.0.0.1:8080/health
curl --fail http://127.0.0.1:8080/api/v1/ping
curl --fail http://127.0.0.1:8080/
```

The final image depends on the web test/build and API test stages, so BuildKit cannot skip the tests. It runs as UID/GID 10001 and contains the production Python environment plus static web output, without uv, Node or test dependencies. Durable data belongs in Firestore/evidence storage, never the container filesystem. The API accesses both using its attached runtime identity.

## One-time owner bootstrap

The project owner performs setup with billing visibility and permissions to enable APIs, create resources and manage their IAM policies. This script checks `billingEnabled` **before its first cloud mutation**. It never links a billing account or changes projects. API activation or IAM propagation can take a few minutes; fix any reported failure and rerun.

```bash
source .local-only/cloud-config.sh
bash infra/gcp/bootstrap.sh
```

Bootstrap enables Cloud Run, Cloud Build, Artifact Registry, Firestore, Storage, Vertex AI, Firebase, Identity Toolkit, Firebase Rules, Logging, Secret Manager and required IAM/Service Usage/Resource Manager APIs. It creates the Native `(default)` Firestore database with delete protection, a regional Docker repository, two buckets and two service accounts. Existing databases keep their current delete-protection setting; inspect and enable it separately if needed. Existing resources are reused and checked; role bindings are idempotent. It does not remove unrelated existing IAM grants, turn an existing public service private, initialize Firebase Authentication, deploy rules, deploy an application, or delete evidence.

Both buckets enforce uniform bucket-level access and public access prevention. No lifecycle deletion/TTL policy is installed. Keep build sources separate from supplier evidence. The build account cannot read the evidence bucket through any role granted here.

| Identity | Project roles | Resource-scoped roles |
| --- | --- | --- |
| `sam-runtime` | `roles/datastore.user`, `roles/aiplatform.user` | `roles/storage.objectUser` on the evidence bucket only |
| `sam-build` | `roles/run.developer`, `roles/logging.logWriter` | `roles/artifactregistry.writer` on the selected repository; `roles/storage.objectViewer` on the build-source bucket; `roles/iam.serviceAccountUser` on `sam-runtime` only |

The normal Google-managed service agents retain their platform roles; do not confuse those with the two user-managed accounts. No Editor/Owner, storage-wide role, Secret Manager accessor, or service-account key is granted to either account. Later secret access should be granted per secret only when implemented functionality needs it.

An owner generally already has permission to submit builds as `sam-build`. If a separate explicit binding is needed for that same owner/user, rerun with `GRANT_CALLER_BUILD_ACTAS=1`; this grants only the current signed-in human `roles/iam.serviceAccountUser` on **sam-build**, never on all accounts. It does not grant roles to additional operators. A non-owner who needs manual submission additionally needs build creation (for example `roles/cloudbuild.builds.editor` on the project), source upload (`roles/storage.objectCreator` on the source bucket), applicable service usage/billing-read permissions, and log viewing. Have the owner scope these individually instead of assigning Editor/Owner. Developers who only push reviewed GitHub changes need no GCP deployment credentials.

## First manual deployment

Review the root `.gcloudignore` and `.dockerignore` before submission. The former controls uploaded sources; the latter controls Docker context. Never put credentials in the repository or build arguments. This command submits the current local tree, including uncommitted files not ignored; use a reviewed, clean commit for a recorded release.

```bash
source .local-only/cloud-config.sh
bash infra/gcp/deploy.sh
```

The helper submits from the repository root with explicit `--project`, regional build location, `--config infra/cloudbuild.yaml`, `--service-account projects/PROJECT/serviceAccounts/sam-build@PROJECT.iam.gserviceaccount.com`, and `--gcs-source-staging-dir gs://BUCKET/source`. Cloud Build logs go to Cloud Logging (`CLOUD_LOGGING_ONLY`), not a default logs bucket. A failed test/build prevents the push and deploy steps. Images are tagged with unique `BUILD_ID`; that ID is also a Cloud Run revision label. Keep the build ID, source commit (or note local/uncommitted source), image digest, previous serving revision and new serving revision in release notes.

Initial limits are 0 minimum / 2 maximum instances (service and revision), 1 CPU, 512 MiB, concurrency 8, request timeout 300 seconds, and request-based CPU allocation. Deployment deliberately contains **no public/IAM modification flags**: a new service is private, and existing invoker policy stays as it was. Use a new service name if a pre-existing service has unknown public access. The account has `run.developer`, not permission to make services public.

These limits and billing alerts are **not hard spending caps**. Revisions can overlap during deployment, and Cloud Build, Artifact Registry, Firestore, storage and Vertex AI have independent costs. Set a project billing budget/alerts and review credit expiry in the Billing console before use. No cleanup policy removes rollback images automatically. If you later add retention, protect required rollback images and decide supplier-evidence retention separately; do not automatically delete evidence.

## Team access, verification and rollback

After first deployment, the owner grants each authorized operator `roles/run.invoker` on this service only. Replace the example email; repeat for additional operators:

```bash
gcloud run services add-iam-policy-binding "$SERVICE" \
  --project="$PROJECT_ID" --region="$REGION" \
  --member='user:OPERATOR_EMAIL' --role=roles/run.invoker
bash infra/gcp/verify.sh
```

`verify.sh` obtains a short-lived identity token from the signed-in user and makes authenticated `curl` calls to `/health`, `/api/v1/ping`, and `/`. It prints the latest ready revision and actual traffic allocation. A 403 usually means the user lacks invocation permission; do not solve it by making the service public. Do not use shell tracing when handling tokens. For an interactive browser session, an authorized operator can run `gcloud run services proxy "$SERVICE" --project="$PROJECT_ID" --region="$REGION" --port=8080` and visit `http://localhost:8080` (the CLI may prompt to install its proxy component).

Cloud Run can intercept reserved paths such as `/healthz` before the request reaches the container. An HTML Google 404 on that path does not prove the whole service is unreachable. Check the existing `/api/v1/ping` route to distinguish this from general routing or authentication failure. The starter now uses `/health`. [Google's reserved-path guidance](https://docs.cloud.google.com/run/docs/known-issues#reserved-url-paths).

Before every subsequent deployment, record the currently serving revision, not merely the latest created revision:

```bash
gcloud run services describe "$SERVICE" --project="$PROJECT_ID" --region="$REGION" \
  --format='yaml(status.traffic,status.latestReadyRevisionName)'
gcloud run revisions list --service="$SERVICE" --project="$PROJECT_ID" --region="$REGION"
```

To roll back, select a known-good ready revision from that record:

```bash
PREVIOUS_REVISION='REPLACE_WITH_RECORDED_READY_REVISION'
gcloud run services update-traffic "$SERVICE" --project="$PROJECT_ID" --region="$REGION" \
  --to-revisions="${PREVIOUS_REVISION}=100"
bash infra/gcp/verify.sh
```

An operator performing rollback needs traffic-update permission. Traffic rollback does not undo Firestore writes or schema changes. It also pins traffic to that revision; after repairing and deploying a new build, explicitly promote it with `gcloud run services update-traffic "$SERVICE" --project="$PROJECT_ID" --region="$REGION" --to-latest`, then verify again. Coordinate deployments between operators to avoid overlapping releases.

Only after real Firebase token validation, tenant authorization and business-route access controls exist should the team consider public invocation. Making Cloud Run public is a separate, deliberate owner action in the Cloud Run console; this pipeline never changes that IAM policy. Enabling Identity Toolkit alone does not implement authentication.

## GitHub to Cloud Build (second generation)

1. Push both lockfiles, the Dockerfile, CI and `infra/` to the team's GitHub repository. Protect `main` against direct pushes and require review plus the `web` and `api` checks. GitHub Actions runs on PRs and pushes without Google credentials or OIDC permission.
2. As the project owner, use Cloud Build **Repositories → 2nd gen** in the selected `REGION`. Create a GitHub connection, complete the human OAuth/GitHub App installation flow and link just the intended repository. Use the Cloud Build console's generated connection steps for its Google-managed service agent and connection-secret access. Do not copy GitHub tokens into YAML or grant those secrets to `sam-build`/`sam-runtime`.
3. Copy the linked repository's full resource name and run the helper:

```bash
source .local-only/cloud-config.sh
export GITHUB_REPOSITORY_RESOURCE='projects/PROJECT_ID/locations/REGION/connections/CONNECTION/repositories/REPOSITORY'
bash infra/gcp/create-trigger.sh
```

The trigger is `sam-main`, only matches pushes to `^main$`, and specifies `sam-build` explicitly. Pull requests never deploy. The helper refuses to overwrite an existing trigger: inspect it with `gcloud builds triggers describe sam-main --project="$PROJECT_ID" --region="$REGION"`. GitHub check completion does not directly gate the Cloud Build trigger; branch protection gates merges, and the Docker build independently gates deployment with both tests. Every push to main triggers a build, so documentation-only changes also build. The build-source bucket is used for manual submissions; linked-repository builds use Cloud Build's repository source retrieval.

## Firestore client rules (not deployed by bootstrap)

`infra/firestore.rules` denies every browser/mobile read and write, including signed-in clients. `infra/firebase.json` targets `(default)`. Before loading real supplier data, the owner must add Firebase to the existing GCP project in the Firebase console (not create another project), then publish the rules in the Firestore **Rules** tab, or deploy with an installed, reviewed Firebase CLI:

```bash
# From repository root. This is a separate intentional cloud mutation.
firebase deploy --project "$PROJECT_ID" --config infra/firebase.json --only firestore:rules
```

Confirm the deployed rule text and release in the console; files in Git do not prove deployment. API enablement alone is not Firebase project initialization. Server SDKs use IAM and **bypass these client rules**: application-level authorization must enforce tenant boundaries for `sam-runtime`. This foundation does not claim tenant isolation is already implemented, and no real supplier evidence should be loaded yet.

## Validation and pinned inputs

```bash
for script in infra/gcp/*.sh; do bash -n "$script"; done
python3 -m unittest discover -s infra/tests -v
```

The local infrastructure tests use a fake `gcloud`; they make no cloud requests. They exercise billing rejection, first setup, reruns, resource mismatch rejection, scoped grants, explicit build identity and trigger arguments. YAML/JSON parsing and a real `docker build` should also be performed when the corresponding tools are available.

Image indexes were verified using `docker buildx imagetools inspect` on 2026-12-12. Docker pins Node 24.19.0, the official Python 3.12 slim Bookworm index (reporting Python 3.12.16), and uv 0.11.21 by digest. Both Cloud Build step images are digest-pinned, including Google Cloud CLI 550.0.0. CI action SHAs were resolved from official repositories with `git ls-remote` for checkout v4.3.1, setup-node v4.4.0 and setup-uv v6.8.0. Updates require intentional review/re-verification; digest pinning does not apply security updates automatically.

References: [user-managed build identities](https://docs.cloud.google.com/build/docs/securing-builds/configure-user-specified-service-accounts), [regional build submission](https://docs.cloud.google.com/sdk/gcloud/reference/builds/submit), [second-generation GitHub triggers](https://docs.cloud.google.com/sdk/gcloud/reference/builds/triggers/create/github), [Cloud Run deployment flags](https://docs.cloud.google.com/sdk/gcloud/reference/run/deploy), [Firestore database creation](https://docs.cloud.google.com/sdk/gcloud/reference/firestore/databases/create), and [uv container integration](https://docs.astral.sh/uv/guides/integration/docker/).
