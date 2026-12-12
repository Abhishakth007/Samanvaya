# Give Samanvaya a home on Google Cloud

Think of Cloud Run as a rented kitchen. We give Google one packaged application. Google starts it when somebody visits and can stop it when nobody needs it. We do not need to maintain a virtual machine.

Our project is **`samanvaya-517504`**. You confirmed that its billing account has the hackathon credit. We are using **Mumbai (`asia-south1`)** for the app, files and database. The Gemini model may need a different supported location; test that separately before choosing its model ID.

Read [setup status](SETUP_STATUS.md) first. A script existing in GitHub does not mean it has already run.

## 1. What we are setting up

| Google service | Its simple job |
| --- | --- |
| Cloud Run | Run our frontend and Python backend together |
| Cloud Build | Test, package and deploy our code |
| Artifact Registry | Keep the packaged versions so we can roll back |
| Firestore | Store supplier records, requests and approvals |
| Cloud Storage | Keep private certificates and other uploaded files |
| Firebase Authentication | Sign users in; we still check their business permissions |
| Vertex AI | Give the backend access to Gemini |
| Cloud Logging | Show failures and request timings |

The setup creates two service accounts: `sam-build` deploys the app; `sam-runtime` runs it. These are identities for software, not new human logins. Neither needs a downloaded key.

## 2. Open a terminal that knows Google Cloud

The easiest shared option is **Cloud Shell** in the [Google Cloud console](https://console.cloud.google.com/home/dashboard?project=samanvaya-517504). It already has `gcloud`, Bash and Python. Copy/clone this repository into it first. For a private repository, sign in through GitHub's normal authorization flow; never paste an access token into a command or repository URL.

You can also use the [Google Cloud CLI locally](https://docs.cloud.google.com/sdk/docs/install). On Windows, our `.sh` scripts run in **Git Bash**, not directly in PowerShell. Sign in as yourself:

```bash
gcloud auth login
gcloud projects describe samanvaya-517504 --format='value(projectId,projectNumber)'
```

Expect `samanvaya-517504` and `638456719574`. Stop if a different project appears. Both developers should use their own Google login with access to the same project; sharing one project does not require sharing a password.

## 3. Create the foundation once

From the repository's top folder, read `infra/gcp/config.example.sh`. It contains names and locations, not secrets. Then run:

```bash
source infra/gcp/config.example.sh
bash infra/gcp/bootstrap.sh
```

The script checks billing, enables the services and creates the database, two private buckets, image repository and software identities. It can be run again: it checks existing resources rather than replacing them.

**Firestore's location cannot be changed later.** Mumbai is the selected starting location. An existing database in another location makes the script stop; changing the setting would not move its data. [Google's location guide](https://docs.cloud.google.com/firestore/native/docs/locations).

Successful bootstrap is not a working product yet. It gives us the empty kitchen.

## 4. Deploy the starter

```bash
source infra/gcp/config.example.sh
bash infra/gcp/deploy.sh
bash infra/gcp/verify.sh
```

Cloud Build runs both test suites, builds one image and deploys it. A failed test stops deployment. Verification checks the page, `/healthz` and `/api/v1/ping`. [How Cloud Build deploys Cloud Run](https://docs.cloud.google.com/build/docs/deploying-builds/deploy-cloud-run).

The first server is **private to permitted team members**. A normal unauthenticated browser visit may show 403; that does not mean the app is broken. The owner can grant a teammate the service-level `Cloud Run Invoker` role. For browser access, an authorized developer runs:

```bash
gcloud run services proxy samanvaya --project=samanvaya-517504 --region=asia-south1 --port=8080
```

Then open `http://localhost:8080`. The CLI may first offer to install its proxy component. Do not make the starter public just to avoid signing in. We make a separate public-demo decision after the product's login and permission checks work.

## 5. Finish Firebase before adding business data

In the [Firebase console](https://console.firebase.google.com/), add Firebase to **the existing** `samanvaya-517504` project. Do not create another project. Register a web app, enable the chosen sign-in provider, and put its public web configuration in the frontend's local `.env.local` file.

Publish the deny-client rules from `infra/firestore.rules`. They mean browsers talk through our product API, not directly to the database. The server uses IAM and bypasses those rules, so Developer A must still enforce workspace and supplier permissions. [Firestore server authorization](https://docs.cloud.google.com/firestore/native/docs/security/iam).

Local backend code will later need your own application credentials:

```bash
gcloud auth application-default login
gcloud auth application-default set-quota-project samanvaya-517504
```

These are different from CLI sign-in. They stay on your computer. The starter needs neither because it does not call Google services yet. Cloud Run uses `sam-runtime` automatically.

## 6. Keep the credit for the demo

Start with zero minimum instances and at most two instances. The deployment sets those values. Keep model sessions short, test most code with fake model responses, and stop idle voice sessions. Cloud Build, stored images, files and model calls have their own costs.

In Billing, check the credit's expiry and eligible services. Create a project budget with alerts at useful milestones, for example $20, $50 and $80. **Alerts are reminders, not a spending stop.** The chosen alerts-only budget does not enforce a hard cap. [Budget behavior](https://docs.cloud.google.com/billing/docs/how-to/budgets).

Next: [join both developers' work and connect GitHub](04-integration-and-github.md). Exact IAM roles, rollback commands and troubleshooting live in [the technical infrastructure reference](../../infra/README.md).
