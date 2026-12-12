# What is actually ready?

Last checked: **12 December 2026**. This page distinguishes prepared files from completed cloud actions.

| Item | Status |
| --- | --- |
| Project | `samanvaya-517504`, number `638456719574` |
| Credit | User confirmed $100 hackathon credit is attached; balance/expiry not independently checked |
| Firestore | Created `(default)`, Native / Standard, Mumbai; deletion protection enabled |
| Region | Mumbai, `asia-south1`, selected for the foundation |
| Ownership | A: frontend + product backend; B: intelligence + cloud |
| Starter | React/TypeScript + FastAPI; health/ping work; product login deliberately unimplemented |
| Local checks | Frontend: 3 tests and production build passed. API: 4 tests passed on Python 3.12.13 |
| Cloud scripts | Bootstrap completed successfully; 11 offline infrastructure tests passed |
| Storage / build repository | Private `samanvaya-517504-evidence` and `samanvaya-517504-build-source` buckets; `samanvaya` Docker repository created |
| Software identities | `sam-runtime` and `sam-build` created with the roles documented in `infra/README.md`; no keys downloaded |
| Google CLI | Installed in ignored local tools directory; user sign-in completed |
| Cloud Run | Build `72c5cf5d-9a60-42d5-81d7-e678f1d3f5e0` succeeded; revision `samanvaya-00001-l6f` is Ready with 100% traffic. Both app test suites passed inside Cloud Build |
| Endpoint verification | Unresolved: the Google-issued URLs returned a Google routing-level 404 from both the local computer and a Cloud Build probe. Do not call the deployed app usable until health/API/page checks pass |
| Firebase Auth / rules | Not configured/deployed yet |
| Model access | No real-project Gemini/Live smoke test yet; model IDs not selected |
| GitHub | User selected `Abhishakth007/Samanvaya` as the new repository. The earlier initial commit was already pushed to `ApexIQ/Samanvaya`; that copy has not been deleted |
| Automatic deployment | Connection `samanvaya-github` exists in Mumbai, awaiting GitHub OAuth/installation. No linked repository or deployment trigger yet |
| Product features | Supplier records, permissions, agents, extraction, approvals and voice are planned, not implemented |
| UI | Previous design retained as historical work; redesign is second priority |

Next cloud steps: finish GitHub authorization for the personal repository, link it and create the main-branch trigger; resolve and verify Cloud Run endpoint access. Docker Desktop's daemon is unavailable locally; the container build passed in Cloud Build.

The connection setup used a custom role with only `secretmanager.secrets.create` and `secretmanager.secrets.setIamPolicy`, granted to Google's managed Cloud Build service agent with a 20-minute expiry. The broader Secret Manager Admin grant was rejected and never applied. Remove the temporary custom-role binding after connection setup; neither application identity received it. Do not store OAuth credentials in this repository.

OAuth then reported a missing `secretmanager.versions.add` permission. A separate expiring `secretVersionAdder` binding was added for the managed service agent, restricted to regional secrets whose names begin `projects/638456719574/locations/asia-south1/secrets/samanvaya-github-github-oauthtoken-`. Authorization must be retried; success is not yet verified. Remove this temporary binding after setup too.
