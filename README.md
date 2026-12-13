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

## Buying and selling

Each account starts with a private workspace. **Publishing a new offer keeps it in that workspace.** Existing products stay private too, unless a supplier explicitly lists them on the global marketplace. Verified buyers can find listed offers from their own workspace without exchanging IDs or joining another company’s workspace.

### Find offers as a buyer

1. Sign in with a verified account and open **Buyer**. Catalogue previews and full searches automatically combine **Workspace** offers with other suppliers’ **Global marketplace** listings. Your own supply and duplicate results are excluded.
2. Select **Browse offers** to filter by product, supplier or profile. Choose **All**, **Workspace** or **Global** to narrow the list, then **Use in request** to start from an offer. You can also ask the **Sourcing Manager** by voice or text, or select **Use request form**.
3. Give the product, quantity, unit, destination and deadline. Add any budget or evidence requirements. Follow the sourcing team’s activity and compare eligible offers. You can change the quantity in the same conversation.
4. Check the supplier, price, dates and unresolved questions. Marketplace listings provide no supporting documents. **Review offer** opens a review. Only **Approve and create draft RFQ** saves an unsent request for quotation. Nothing is sent, reserved or ordered.

### List or hide a product as a supplier

1. In **Supplier → Add product**, describe the product by voice or text, or fill in the form. Check the stock, unit price, currency, lead time and dates. Select **Review draft**, then **Publish offer**.
2. To reach verified buyers outside your workspace, open **Supplier → Products** and choose **List on marketplace** for the published product. Skip this step to keep it **Workspace only**. Each product has its own setting.
3. Check the preview before choosing **Confirm listing**. Signed-in, verified marketplace buyers see only the supplier name, product name, profile, stock and unit, price and currency, lead time and dates. Product attributes, documents and contact details stay private. Keep sensitive information out of visible names and units.
4. The listing stays active through later published edits, including stock and price changes. Choose **Hide from marketplace → Confirm hiding** to withdraw it from marketplace searches. The product stays published in your workspace.

### Import stock from your inventory system

If the operator has connected your inventory system, **Supplier → Add multiple** shows **Import from inventory**. It reads the products your inventory key allows and adds them as unsaved rows. Each row shows the stock on hand at the time of the read. Add a price to each row, then review and publish it as usual. Products already in your list or catalogue are skipped, so you can import again safely. Stock in the source does not account for open orders or reservations.

The operator sets `INVENTORY_MCP_URL`, `INVENTORY_MCP_KEY` (from Secret Manager), `INVENTORY_MCP_WORKSPACE`, `INVENTORY_MCP_SUPPLIER` and optionally `INVENTORY_MCP_NAME`. Give Samanvaya a key that can read only the products you want to offer. See [contracts](contracts/README.md#inventory-import-over-mcp).

### Share a private workspace only if needed

Use membership when a partner needs access to a private catalogue. Marketplace discovery requires no invitation.

1. The person joining signs in separately, opens **Workspace** and sends **Your user ID** to the owner.
2. In **Workspace → Manage access**, the owner enters that user ID. A supplier inviting a buyer chooses **Buyer**. A buyer inviting a supplier chooses **Supplier** and assigns a unique supplier ID. The owner uses `primary` (`demo` in local preview). Reusing a supplier ID can grant access to existing records.
3. Select **Add or update member** and send **Current workspace ID** to the member. They paste it into **Switch workspace** and select **Open workspace**. Check the workspace name before publishing or searching. **Return to my workspace** restores the personal workspace.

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

Open `http://127.0.0.1:5173`. Vite proxies API and WebSocket requests to port 8080. For PowerShell, set `$env:SAMANVAYA_LOCAL='1'` before running the server command. The loopback preview uses disposable in-memory records and a test identity. Keep it bound to 127.0.0.1. Cloud Run disables that shortcut. Switching tabs retains the same identity, so a product you list will be excluded from your own buyer results. Use separate buyer and supplier identities to test marketplace discovery. Model integrations require separate configuration.

## Validation

Run `npm test` and `npm run build` in `apps/web`. Run `uv run pytest` in `apps/api`. Infrastructure checks use a fake Google CLI and are documented in [infra](infra/README.md).

Dependencies are pinned in the application manifests and lockfiles. The optional repositories described in [vendor integrations](VENDOR_INTEGRATIONS.md) are references, not required application dependencies.
