# Samanvaya

Samanvaya is a supplier-grounded procurement assistant. Buyers describe a requirement, inspect the supporting supplier information, follow agent activity and review a proposed sourcing decision. Suppliers maintain the information behind those recommendations.

The application is designed for multiple business domains through versioned field templates, explicit units and evidence requirements. Supplier records retain ownership, source references, freshness and uncertainty. Purchase commitments and substitutions require explicit buyer approval.

## Project status

The React and FastAPI application supports verified email accounts, private workspaces, role assignments, catalogue publication, CSV review, evidence uploads and reviewed extraction. Buyers and suppliers can speak or type to a manager. Buyers can follow specialist tasks, compare offers and explicitly approve an unsent request for quotation. Changed source records invalidate pending reviews.

The production configuration uses Google Cloud Identity Platform with the Firebase SDK, Firestore and Cloud Storage. Gemini on Vertex AI supports request interpretation, document extraction and optional Live audio. Python coordinates specialist tasks and validates quantities and prices. The first release ends at a saved draft. Orders, external sending, automatic spreadsheet sync and independent certificate verification are outside this release.

| Available endpoint | Purpose |
| --- | --- |
| `GET /health` | Application health |
| `GET /api/v1/ping` | Frontend/backend contract check |
| `GET /api/v1/me` | Returns the authenticated workspace and roles |

## Working with a trading partner

Think of a workspace as a private room with one shared catalogue. Switching tabs changes what you do in that room. It keeps your identity, so your own stock is excluded from buyer searches.

1. The person joining signs in separately, opens **Workspace** and shares **Your user ID** with the owner.
2. The owner opens **Workspace → Manage access**, enters that user ID and chooses a role. Choose **Buyer** if the owner sells the stock. Choose **Supplier** if the owner wants to buy, and give the supplier a unique supplier ID. People with the same supplier ID can manage the same inventory.
3. The owner saves access and shares **Current workspace ID**. The new member enters it under **Switch workspace** and chooses **Open workspace**. Check the name before publishing or searching.
4. Under **Supplier → Add product**, choose **Start voice** or type what is available. Answer follow-up questions, correct the fields, review and publish. A draft stays private until publication.
5. The other person opens **Buyer**, asks who has the product, then gives a quantity, destination and date. Try changing the quantity in the same conversation. Check the supplier, price and outstanding questions before opening a review.

## Architecture

One web application provides buyer, supplier and administration areas. A single Python service hosts the built interface and product API. Cloud Build deploys the image to Cloud Run. The application uses the Google Gen AI SDK directly.

See [architecture](docs/architecture.md), [API and event contracts](contracts/README.md), [deployment](infra/README.md), and [security](SECURITY.md).

The [design references](design/README.md) include HTML prototypes, Figma layouts, Blender scenes and animation assets. They illustrate planned workflows with simulated data and are separate from the application implementation.

## Local development

Use Node 24, Python 3.12 and uv. Open two terminals from the repository root.

Backend:

```bash
cd apps/api
uv sync --frozen
SAMANVAYA_LOCAL=1 uv run uvicorn samanvaya.main:app --reload --host 127.0.0.1 --port 8080
```

Frontend:

```bash
cd apps/web
npm ci
npm run dev
```

Open `http://127.0.0.1:5173`. Vite proxies API and WebSocket requests to port 8080. For PowerShell, set `$env:SAMANVAYA_LOCAL='1'` before running the server command. The loopback preview uses disposable in-memory records and a test identity. Keep it bound to 127.0.0.1. Cloud Run disables that shortcut. To try the flow locally, publish a product in Supplier, then request a smaller quantity of the same product in Buyer. Model integrations require separate configuration.

## Validation

Run `npm test` and `npm run build` in `apps/web`. Run `uv run pytest` in `apps/api`. Infrastructure checks use a fake Google CLI and are documented in [infra](infra/README.md).

Dependencies are pinned in the application manifests and lockfiles. The optional repositories described in [vendor integrations](VENDOR_INTEGRATIONS.md) are references, not required application dependencies.
