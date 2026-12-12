# Application architecture story

Open [the interactive walkthrough](index.html) in a browser. It works offline and contains eleven chapters, a glossary and source links. Every stage includes a plain-language purpose, a **Backend** label and a **Google / GCP** label. Select any box for an explanation.

The story covers sign-in and permissions, supplier publication and certificates, voice/text requests, manager and specialist tasks, visible activity, stale data and approval, storage, optional MCP imports, deployment and operational limits. It distinguishes the existing application foundation from planned capabilities.

The stock-change example is a local teaching simulation. It does not connect to a database, call a model or perform a business action. The design does not expose private model reasoning.

- [Overview image](overview.png): a compact view of the three main journeys.
- [Printable architecture](architecture.pdf): all chapters, labels, glossary and source links.
- `build.py`: editable content and standard-library HTML builder.
- `template.html`: layout and interaction source.
- `architecture.json`: generated content for inspection or reuse.

To rebuild the HTML and JSON, run `python design/architecture/build.py` from the repository root. The PNG and PDF are browser exports and must be exported again after content changes. No application dependencies or cloud resources are changed by the builder.

Production implementation follows the [runtime contracts](../../contracts/README.md). The diagrams describe architecture and intended behavior; they do not claim all integrations are implemented or enabled.
