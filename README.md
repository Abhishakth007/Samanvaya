# Samanvaya

**Start here:** [the two-developer build guide](docs/guides/00-start-here.md).

We are building one application with separate buyer and supplier workspaces. Google provides the hosting, sign-in, database, file storage and AI models. We build the supplier-specific rules and connect those services.

| Read next | Why |
| --- | --- |
| [1. Set up Google Cloud](docs/guides/01-cloud-setup.md) | Get the shared server foundation working |
| [2. Your work: frontend + product backend](docs/guides/02-developer-a-web.md) | Your folders and small build tasks |
| [3. Teammate: AI/voice backend + deployment](docs/guides/03-developer-b-backend.md) | Their folders and small build tasks |
| [4. Join the work and deploy](docs/guides/04-integration-and-github.md) | Local development, branches, integration and releases |
| [5. What the database stores](docs/guides/05-data-and-google-services.md) | Simple records and Google service responsibilities |
| [Current setup status](docs/guides/SETUP_STATUS.md) | What actually ran and what is still pending |

The executable starter is in `apps/`. It proves frontend → backend connectivity and provides a deployment target. It does **not** yet implement sign-in, supplier records, agents or voice.

The earlier `design/` prototype is retained as historical work. Its visual direction was rejected; do not treat it as the approved product design. UI redesign is second priority.

The guides and [contracts](contracts/README.md) are the current implementation starting point. [Product direction](SAMANVAYA_PRODUCT_DIRECTION.md) remains authoritative for supplier truth, domain independence and buyer approval.
