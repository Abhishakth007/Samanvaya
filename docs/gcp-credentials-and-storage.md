# GCP credentials, storage and test setup

This guide describes the Google Cloud resources Samanvaya needs, which credentials belong in each environment, how to prepare synthetic test data and how to complete the deferred B3 Vertex AI smoke test.

## Short answer: PostgreSQL is not required

Samanvaya currently uses **Firestore in Native mode**, not PostgreSQL or Cloud SQL. Do not create a Cloud SQL instance for the current release.

| Need | Selected service | Why it exists |
| --- | --- | --- |
| Business records | Firestore Native `(default)` database | Workspace records, supplier revisions, requests, events, approvals and drafts |
| Supplier files | Private Cloud Storage evidence bucket | Original PDF, JPEG and PNG evidence bytes |
| Container images | Artifact Registry | Versioned deployable images and rollback artifacts |
| Build uploads | Separate private Cloud Storage source bucket | Manual Cloud Build source archives, isolated from supplier evidence |
| User sign-in | Identity Platform/Firebase Authentication | Browser identity; the product API still enforces workspace roles |
| Model calls | Vertex AI through the Google Gen AI SDK | Product wording, reviewed extraction and optional Live audio |
| Application runtime | Cloud Run | One React and FastAPI container |
| Operational logs | Cloud Logging | Request failures, timings and redacted operational events |
| Private application secrets | None required today | Add Secret Manager only when a real private secret is introduced |

Firestore is document-oriented and stores documents in collections rather than relational tables. This matches the current workspace-scoped record model. See Google's [Firestore data model](https://cloud.google.com/firestore/docs/data-model) and the repository's [architecture](architecture.md).

Cloud SQL is Google's managed relational database offering, but adding it now would create a second system of record, connection configuration, migrations, backup work and continuing instance cost without a current requirement. See the [Cloud SQL for PostgreSQL overview](https://docs.cloud.google.com/sql/docs/postgres/introduction).

## Resource and trust diagram

```mermaid
flowchart TB
    Human["Authorized developer or operator"]
    CLI["gcloud CLI login<br/>human operations"]
    ADC["Application Default Credentials<br/>local application calls"]
    Browser["Browser<br/>public Firebase configuration"]
    Auth["Identity Platform / Firebase Auth"]

    subgraph Run["Private Cloud Run service"]
        API["Product API"]
        Intelligence["Intelligence module"]
    end

    Runtime["sam-runtime service account"]
    Build["sam-build service account"]
    CloudBuild["Cloud Build"]
    Registry["Artifact Registry"]
    Firestore["Firestore Native"]
    Evidence["Private evidence bucket"]
    Vertex["Vertex AI"]
    Logs["Cloud Logging"]
    Source["Private build-source bucket"]

    Human --> CLI
    Human --> ADC
    Browser --> Auth
    Browser -->|"ID token"| API

    CLI -->|"reviewed setup and verification"| CloudBuild
    ADC -->|"local smoke tests"| Vertex

    CloudBuild -->|"runs as"| Build
    Build --> Source
    Build --> Registry
    Build -->|"deploys"| Run

    Run -->|"runs as"| Runtime
    API --> Firestore
    API --> Evidence
    Intelligence --> Vertex
    Run --> Logs
```

## Credentials: what is required and where it belongs

There are several credential types. They are not interchangeable.

### Human Google Cloud login

Use a named person's Google account for setup, deployment verification and operational commands:

```bash
gcloud auth login
gcloud auth list
gcloud projects describe "$PROJECT_ID" --format='value(projectId,projectNumber)'
```

This login belongs in the local Google Cloud CLI profile. Never share the account, export its credential database or commit it.

The human account needs only the permissions required for the operation. The one-time bootstrap operator needs billing visibility plus permission to enable APIs, create the documented resources and manage their IAM policies. An operator who only verifies Cloud Run needs service-level `roles/run.invoker`.

### Application Default Credentials for local code

The backend libraries and the B3 model smoke test use Application Default Credentials (ADC). Google recommends user credentials for local workstation development. Configure them separately from `gcloud auth login`:

```bash
gcloud auth application-default login
gcloud auth application-default set-quota-project "$PROJECT_ID"
```

Google stores the ADC file in the user's local Google Cloud configuration area. Do not copy it into this repository, `.local-only`, an environment variable, a container image or GitHub. See [local ADC setup](https://docs.cloud.google.com/docs/authentication/set-up-adc-local-dev-environment).

### Cloud Run runtime identity

Cloud Run uses the attached `sam-runtime` service account. The platform supplies short-lived credentials to the container, so no JSON key is required. The application libraries discover those credentials through ADC automatically. Google documents this as the Cloud Run [service identity](https://docs.cloud.google.com/run/docs/configuring/services/service-identity).

Required access:

| Scope | Runtime role |
| --- | --- |
| Project | `roles/datastore.user` |
| Project | `roles/aiplatform.user` |
| Evidence bucket only | `roles/storage.objectUser` |

The runtime identity must not receive Owner, Editor, broad Storage Admin or service-account key creation privileges.

### Cloud Build identity

Cloud Build runs as `sam-build`. It builds and pushes the image, deploys Cloud Run and attaches `sam-runtime` to the new revision.

| Scope | Build role |
| --- | --- |
| Project | `roles/run.developer` |
| Project | `roles/logging.logWriter` |
| Selected Artifact Registry repository | `roles/artifactregistry.writer` |
| Build-source bucket | `roles/storage.objectViewer` |
| `sam-runtime` service account only | `roles/iam.serviceAccountUser` |

The build identity cannot read the supplier evidence bucket through any role created by the bootstrap script. GitHub Actions contains no Google credential. The Cloud Build GitHub connection uses Google's managed connection and secret flow.

### Firebase browser configuration

`FIREBASE_WEB_API_KEY` and `FIREBASE_APP_ID` identify the Firebase web application. They are delivered to the browser by `/api/v1/config` and are not server credentials. They do not grant workspace access by themselves. Authentication, authorized domains, API restrictions and backend authorization still matter.

Use Firebase Authentication to enable the selected sign-in provider, such as email/password. See [Firebase Authentication for web](https://firebase.google.com/docs/auth/web/start).

### Secrets and service-account keys

Current Samanvaya code does not require a private API key for Vertex AI. It uses ADC. Do not create or download service-account JSON keys.

Secret Manager is enabled for future integrations but the runtime has no general Secret Manager role. If a future supplier connector introduces a private credential:

1. Create one secret for that integration.
2. Grant `sam-runtime` access to that secret only.
3. Mount or reference it through Cloud Run.
4. Never expose it through `/api/v1/config`, logs, build arguments or source control.

## Storage configuration

### Firestore Native database

The bootstrap script creates or verifies the `(default)` Firestore database with:

- Native mode;
- Standard edition;
- the explicitly selected `FIRESTORE_LOCATION`;
- deletion protection for a newly created database.

The Firestore location is a foundational choice. Changing a shell variable later does not move an existing database. Review residency and latency before the first creation.

Application records live under workspace-scoped paths such as:

```text
workspaces/{workspace_id}/memberships/{id}
workspaces/{workspace_id}/offers/{offer_id}
workspaces/{workspace_id}/files/{file_id}
workspaces/{workspace_id}/requests/{request_id}
workspaces/{workspace_id}/runs/{run_id}
workspaces/{workspace_id}/runs/{run_id}/events/{sequence}
workspaces/{workspace_id}/approvals/{approval_id}
workspaces/{workspace_id}/drafts/{draft_id}
```

The browser is denied direct Firestore access by `infra/firestore.rules`. The server SDK bypasses Firebase Security Rules and uses IAM, so backend workspace checks remain mandatory. Google describes this server-library behavior in its [Firestore security guidance](https://firebase.google.com/docs/firestore/security/insecure-rules).

Deploy the deny-client rules only as a separate, reviewed cloud action:

```bash
firebase deploy --project "$PROJECT_ID" --config infra/firebase.json --only firestore:rules
```

The Firebase console can also publish the reviewed rules. A checked-in rule file does not prove the cloud project is using it.

### Private evidence bucket

The evidence bucket stores original supplier files at paths shaped like:

```text
workspaces/{workspace_id}/files/{file_id}
```

The bucket must have:

- public access prevention;
- uniform bucket-level access;
- the selected project and region;
- `roles/storage.objectUser` granted only to `sam-runtime` for normal application access.

Uniform bucket-level access makes bucket IAM the access mechanism instead of per-object ACLs. See [Cloud Storage uniform bucket-level access](https://docs.cloud.google.com/storage/docs/using-uniform-bucket-level-access).

Do not put Cloud Build archives, credentials or public assets in the evidence bucket. File metadata, ownership, source revision and review state belong in Firestore; original bytes belong in Cloud Storage.

### Build-source bucket

The build-source bucket is separate from supplier evidence. Manual `gcloud builds submit` uploads source archives here. `sam-build` can read it, but the application runtime does not need it.

### Artifact Registry

Artifact Registry stores immutable container images tagged with the Cloud Build ID. Cloud Build receives repository-scoped writer access and Cloud Run pulls the deployed image through Google-managed runtime behavior. See [Artifact Registry Docker authentication](https://docs.cloud.google.com/artifact-registry/docs/docker/authentication).

Record the build ID, image digest and serving Cloud Run revision for releases and rollback. Do not use one mutable local tag as the release record.

### Local development storage

With `SAMANVAYA_LOCAL=1`, the backend uses in-memory records and file bytes. Restarting the process deletes them. This mode requires no Firestore, Storage or Google credentials.

Never enable `SAMANVAYA_LOCAL=1` in a hosted environment. The code also refuses local mode when Cloud Run supplies `K_SERVICE`, but deployment configuration should still leave the variable off.

## One-time GCP setup

These steps mutate cloud resources. Review the project, billing and locations before running them.

### 1. Prepare ignored configuration

From the repository root in Bash, Cloud Shell, WSL or Git Bash:

```bash
mkdir -p .local-only
cp infra/gcp/config.example.sh .local-only/cloud-config.sh
```

Edit `.local-only/cloud-config.sh`:

```bash
export PROJECT_ID=your-project-id
export REGION=asia-south1
export FIRESTORE_LOCATION=asia-south1
export SERVICE=samanvaya
export REPOSITORY=samanvaya
export EVIDENCE_BUCKET="${PROJECT_ID}-evidence"
export BUILD_SOURCE_BUCKET="${PROJECT_ID}-build-source"
```

`.local-only` is excluded by Git, Cloud Build uploads and the Docker build context. Keep project-specific operational notes there.

### 2. Verify identity, project and billing

```bash
source .local-only/cloud-config.sh
gcloud auth login
gcloud projects describe "$PROJECT_ID" --format='yaml(projectId,projectNumber,name)'
gcloud billing projects describe "$PROJECT_ID"
```

Stop if the project or billing account is not the intended target.

### 3. Create or verify the foundation

```bash
source .local-only/cloud-config.sh
bash infra/gcp/bootstrap.sh
```

The bootstrap enables the required APIs and creates or verifies Firestore, both private buckets, Artifact Registry, `sam-runtime`, `sam-build` and their scoped roles. It is designed to stop on project, location or database-mode mismatches rather than replacing resources.

It does not initialize Firebase Authentication, deploy Firestore rules, deploy application code, create budget alerts or select Gemini model IDs.

### 4. Configure Firebase Authentication

In the Firebase console:

1. Add Firebase to the existing GCP project. Do not create a second project.
2. Register a web application.
3. Enable the selected sign-in provider.
4. Add the exact local and deployed authorized domains.
5. Record the public web API key and app ID.
6. Publish the deny-client Firestore rules.

Set `FIREBASE_WEB_API_KEY` and `FIREBASE_APP_ID` in the Cloud Run environment. Keep private server credentials out of browser configuration.

### 5. Deploy and verify

After reviewing a clean commit:

```bash
source .local-only/cloud-config.sh
bash infra/gcp/deploy.sh
bash infra/gcp/verify.sh
```

The verifier uses the signed-in human's identity token to check `/health`, `/api/v1/ping` and `/`. A 403 normally means the operator lacks service-level Cloud Run Invoker access. Do not make the service public merely to bypass verification.

## Application environment variables

The current backend recognizes these values:

| Variable | Required when | Secret? |
| --- | --- | --- |
| `GOOGLE_CLOUD_PROJECT` | Any cloud data or model access | No |
| `FIRESTORE_DATABASE` | Cloud Firestore access; defaults to `(default)` | No |
| `EVIDENCE_BUCKET` | Cloud evidence upload/download | No |
| `FIREBASE_WEB_API_KEY` | Browser sign-in | Public browser configuration |
| `FIREBASE_APP_ID` | Browser sign-in | Public browser configuration |
| `TEXT_MODEL` | Text interpretation and document extraction | No, but select deliberately |
| `MODEL_LOCATION` | Text/document model calls | No |
| `LIVE_MODEL` | Gemini Live sessions | No |
| `LIVE_LOCATION` | Gemini Live sessions | No |
| `ALLOWED_ORIGINS` | Hosted WebSocket voice | No; exact comma-separated origins |
| `MAX_DAILY_TEXT` | Text usage control | No |
| `MAX_DAILY_EXTRACT` | Extraction usage control | No |
| `MAX_DAILY_VOICE` | Voice usage control | No |
| `MAX_DAILY_WRITE` | Product write control | No |
| `SAMANVAYA_LOCAL` | Isolated local preview only | No; must be off in cloud |

The deployment pipeline supplies the base project, Firestore and evidence variables. Model, Firebase and origin values remain separately configured service settings.

## Logging, usage and CI controls

The intelligence module writes redacted `model_operation` records through Python logging. Cloud Run captures these records in Cloud Logging. Each record contains only:

- operation type: `text`, `document` or `live`;
- outcome;
- duration in milliseconds;
- exception class for failures, never the exception message;
- aggregate token counts when the Google SDK returns usage metadata.

Prompts, buyer text, document contents, audio, transcripts, tokens, user IDs, workspace IDs and supplier records are not accepted by the logging function. Daily Firestore counters bound text, extraction, voice and write operations, but those controls are not billing caps.

GitHub Actions runs three credential-free jobs: web tests/build, all API tests and offline infrastructure safeguards. Paid model smoke tests and cloud deployment remain explicit operator actions and do not run in normal CI.

## Test-data plan

### Automated tests

Normal tests use synthetic records, in-memory storage and mocked model calls:

```bash
cd apps/api
uv sync --frozen
uv run --no-sync pytest
```

They require no GCP login and must remain safe for CI.

### Local product testing

Run with `SAMANVAYA_LOCAL=1`. Create invented suppliers and offers through the Supplier interface, then source a smaller quantity through the Buyer interface. Use names such as `Demo Supplier A`, synthetic file contents and non-personal email addresses reserved for testing.

### Cloud integration testing

Prefer a separate non-production project. If the same hackathon project must be used, create an isolated test workspace and use only synthetic records.

Every test supplier record should still include:

- workspace ownership;
- supplier identity;
- source revision;
- publication time;
- observation time when available;
- expiry when applicable;
- evidence links and uncertainty state.

Do not upload real supplier agreements, certificates, customer addresses, credentials or personal documents while authorization and retention procedures are still being validated.

## Deferred B3 Vertex AI smoke test

The B3 implementation and offline adapter tests are complete. The remaining check requires ADC, an enabled Vertex AI API, a model ID available to the intended project and a supported model location. Vertex AI supports ADC for authentication; see the [Vertex AI generative AI setup](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/start).

### Prepare credentials

```bash
gcloud auth application-default login
gcloud auth application-default set-quota-project "$PROJECT_ID"
```

### Set explicit configuration

PowerShell example:

```powershell
$env:GOOGLE_CLOUD_PROJECT = '<PROJECT_ID>'
$env:MODEL_LOCATION = '<SUPPORTED_MODEL_LOCATION>'
$env:TEXT_MODEL = '<VERIFIED_TEXT_MODEL_ID>'
```

Bash example:

```bash
export GOOGLE_CLOUD_PROJECT='<PROJECT_ID>'
export MODEL_LOCATION='<SUPPORTED_MODEL_LOCATION>'
export TEXT_MODEL='<VERIFIED_TEXT_MODEL_ID>'
```

Do not guess a production model ID from an old document. Select one shown as available to the actual project and verify it with the bounded call below.

### Run one synthetic call

From `apps/api`, this command sends one invented buyer sentence and prints only a success message:

```powershell
@'
import asyncio
from samanvaya.intelligence.adapters.gemini import VertexGemini

async def main():
    model = VertexGemini.configured()
    if model is None:
        raise SystemExit('Set GOOGLE_CLOUD_PROJECT, MODEL_LOCATION and TEXT_MODEL.')
    result = await model.generate(
        'Extract only the literal product phrase. Return no explanation.',
        'I need 25 recycled cardboard boxes with reinforced corners.',
        {'type': 'string'},
    )
    if not isinstance(result, str) or not result.strip():
        raise SystemExit('The model returned an invalid structured response.')
    print('Vertex text smoke test succeeded.')

asyncio.run(main())
'@ | uv run --no-sync python -
```

This call may incur a small charge. Run it only after confirming project billing and receiving explicit authorization.

Record the tested project, model ID, model location, time and result in `.local-only/model-smoke.md`. Do not record access tokens or ADC contents.

### Common failures

| Symptom | Check |
| --- | --- |
| ADC/default credential error | Run `gcloud auth application-default login`; confirm the active human account has project access. |
| Permission denied | Confirm Vertex AI API is enabled and the caller has the narrow model-use permission. |
| Model not found | Check the exact model ID and whether that model supports the selected location. |
| Quota or rate limit | Inspect project quota and retry deliberately; do not add unbounded retries. |
| Billing disabled | Stop and fix the intended project's billing; do not switch silently to another project. |
| Schema/response error | Keep the test input synthetic and inspect the adapter/tested model compatibility. |

## When PostgreSQL would become appropriate

Reconsider Cloud SQL for PostgreSQL only if a demonstrated requirement needs relational joins, SQL reporting, database-enforced relational constraints or an integration that requires PostgreSQL.

Before provisioning it:

1. Write a new architecture decision explaining why Firestore no longer satisfies the requirement.
2. Decide whether PostgreSQL replaces Firestore or owns a separate bounded dataset. Never allow both to become competing sources of truth.
3. Design tenant isolation, migrations, backups, restore tests and connection limits.
4. Choose region, availability and private connectivity intentionally.
5. Use Cloud Run's supported Cloud SQL connection method and a dedicated database identity.
6. Store any database password in Secret Manager, or use supported IAM database authentication. Never commit it.
7. Add migration and rollback checks before moving supplier data.
8. Review the continuing cost before creating the instance.

No current Samanvaya feature requires this work, so PostgreSQL remains out of scope.

## Required verification checklist

- [ ] Correct GCP project and billing confirmed.
- [ ] `.local-only/cloud-config.sh` reviewed.
- [ ] Required APIs enabled.
- [ ] Firestore Native location and deletion protection verified.
- [ ] Evidence and build-source buckets private and region-correct.
- [ ] `sam-runtime` and `sam-build` have only documented roles.
- [ ] No service-account keys downloaded.
- [ ] Firebase Authentication provider and authorized domains configured.
- [ ] Deny-client Firestore rules published.
- [ ] ADC configured only on the authorized workstation.
- [ ] Synthetic cloud test workspace prepared.
- [ ] B3 text-model smoke test explicitly authorized and completed.
- [ ] Successful `TEXT_MODEL` and `MODEL_LOCATION` recorded privately.
- [ ] Cloud Run `/health`, `/api/v1/ping` and page verified as an authorized invoker.
- [ ] Budget alerts and final-demo reserve reviewed.

## Sources

- [Set up ADC for local development](https://docs.cloud.google.com/docs/authentication/set-up-adc-local-dev-environment)
- [Configure Cloud Run service identity](https://docs.cloud.google.com/run/docs/configuring/services/service-identity)
- [Firestore server security and IAM behavior](https://firebase.google.com/docs/firestore/security/insecure-rules)
- [Cloud Storage uniform bucket-level access](https://docs.cloud.google.com/storage/docs/using-uniform-bucket-level-access)
- [Vertex AI generative AI setup](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/start)
- [Firebase Authentication for web](https://firebase.google.com/docs/auth/web/start)
- [Cloud SQL for PostgreSQL overview](https://docs.cloud.google.com/sql/docs/postgres/introduction)

External documentation has been summarized and rephrased. The repository scripts and configuration remain the executable source for this project's exact resource names, roles and deployment behavior.
