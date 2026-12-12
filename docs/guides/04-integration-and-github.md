# Two developers, one working application

Imagine you are building the shop and your teammate is building its helpful assistant. Agree on the doorway between them first. Then both can work without repeatedly editing the same files.

Our doorway is [the shared contract](../../contracts/README.md). You own the product backend. Your teammate supplies an intelligence module that you import into it. Both run in the same Python server.

## 1. Start locally

Use Node 24, Python 3.12 and uv. Open two terminals from the repository folder.

**Terminal one — backend:**

```powershell
cd apps/api
uv sync --frozen
uv run uvicorn samanvaya.main:app --reload --host 127.0.0.1 --port 8080
```

**Terminal two — frontend:**

```powershell
cd apps/web
npm ci
npm run dev
```

Visit `http://127.0.0.1:5173`. The web development server forwards API requests to port 8080. The starter should show a successful backend connection. It has no working product login yet.

## 2. Give each change its own branch

After the initial repository push, each person clones the repository onto their own computer. Start each small task from the latest `main`:

```bash
git switch main
git pull --ff-only
git switch -c dev-a/supplier-form
```

Your teammate might use `dev-b/sourcing-agent`. Different branches protect unfinished work; different owned folders reduce merge conflicts. Before committing, run `git status` and check exactly what you are adding. Never commit `.env` files or downloaded credentials.

Push the branch, open a pull request and have the other person review it. Use GitHub branch protection to require a review and the `web` and `api` checks before merging. Those protections need a repository administrator to enable them; this guide does not claim they are already enabled.

## 3. Connect one small piece at a time

| Handoff | You provide | Teammate provides |
| --- | --- | --- |
| Supplier search | Authorized `ToolGateway` reading published offers | `AgentService` returning a proposal |
| Live progress | Store and stream allowed public events | Real assignment, tool and result events |
| Documents | Private file access and supplier review screen | Explicit extraction tool returning a draft |
| Voice | Verified user/session context and audio UI | Live model session and bounded tool execution |

Both can start with small fake implementations. A fake is a clearly labelled development/test substitute, not a claim that an actual agent or supplier was contacted. Replace it at each handoff and run the same scenario together.

Only you normally edit `main.py`, which joins the modules. Only your teammate normally edits the Python dependencies and lockfile. Both review changes to `contracts/`. This is how we avoid conflict clutter.

## 4. Use one acceptance story

1. A supplier publishes 6,000 available units with a certificate reference.
2. A buyer requests 5,000. The agent finds that published offer and shows its source.
3. The supplier changes availability to 3,000.
4. The old recommendation becomes stale. Confirming its old approval must fail.
5. The manager asks the alternatives specialist for another eligible offer. The UI shows that real work.
6. The buyer reviews the fresh proposal and explicitly confirms one saved draft.

Repeat the confirmation request: there must still be one draft. Try a user from another workspace: they must not see these records. A saved draft does not place an order or contact a supplier.

Run this story with text before adding live voice and animated bots.

## 5. Check before merging

In `apps/web`, run `npm test` and `npm run build`. In `apps/api`, run `uv run pytest`. CI repeats those checks. The intelligence tests use fake model adapters; routine tests should not spend credits.

Changed a field or event? Update the contract, both sides and the relevant test in the same reviewed change. Do not fix a mismatch by making the frontend guess between several incompatible formats.

## 6. Deploy from GitHub

Our chosen path is **GitHub for source and checks → Google Cloud Build for deployment → Cloud Run for hosting**. GitHub Actions does not need Google credentials.

First get the manual deployment in [the cloud guide](01-cloud-setup.md) working. Then the project/repository owner connects `Abhishakth007/Samanvaya` in Cloud Build's **Repositories → 2nd gen**, in Mumbai. Complete Google's GitHub App authorization using the personal GitHub account **Abhishakth007**, choose **Only select repositories**, and select **Samanvaya**. The connection `samanvaya-github` is already prepared; finish its pending authorization instead of creating a duplicate. This human account-linking step is separate from writing a workflow file. [Google's connection guide](https://docs.cloud.google.com/build/docs/automating-builds/github/connect-repo-github).

Copy the linked repository resource name, then in Bash from the project folder run:

```bash
source infra/gcp/config.example.sh
export GITHUB_REPOSITORY_RESOURCE='PASTE_THE_FULL_LINKED_REPOSITORY_RESOURCE_NAME'
bash infra/gcp/create-trigger.sh
```

After that, a push to `main` starts Cloud Build. Cloud Build repeats tests, builds the image and deploys. Branch protection governs merging; Cloud Build's own tests govern deployment. Pull requests do not deploy. The initial configuration also builds on documentation-only pushes.

Keep the previous serving revision and the new build ID with each release. If a release breaks, send traffic back to the previous revision using [the rollback instructions](../../infra/README.md#team-access-verification-and-rollback). Rolling back code does not undo database writes.

## Your daily rhythm

Agree on one visible result in the morning. Work in your owned folders. Integrate one small handoff before the day ends. Tell each other what actually works and which check still fails. The goal is a continuously working application, not two large unfinished halves.
