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
| Cloud Run URL | Not deployed/verified yet |
| Firebase Auth / rules | Not configured/deployed yet |
| Model access | No real-project Gemini/Live smoke test yet; model IDs not selected |
| GitHub | Origin is `ApexIQ/Samanvaya`; initial push pending |
| Automatic deployment | GitHub connection and Cloud Build trigger not created |
| Product features | Supplier records, permissions, agents, extraction, approvals and voice are planned, not implemented |
| UI | Previous design retained as historical work; redesign is second priority |

Next cloud step: deploy the private starter and record the verified revision here. Then connect GitHub for future deployments. Docker Desktop's daemon is unavailable locally; the actual container build will run in Cloud Build.
