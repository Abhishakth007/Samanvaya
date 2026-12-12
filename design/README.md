# Samanvaya — see the team at work

> Design references: these layouts, prototypes and character studies explore product behavior. They are not the final visual direction or an implemented application. Use the [product architecture](../docs/architecture.md) and [runtime contracts](../contracts/README.md) for implementation.

Start with the [interactive prototype](prototype/index.html), or open the [editable Figma screens](https://www.figma.com/design/rzJoasx0imx3yRVHywno7X?node-id=4-203).

Imagine a buyer asking for 5,000 cotton tote bags. Sama, the senior bot, listens and gives clear jobs to the supplier and evidence bots. The buyer sees those assignments, the tools being used, and the reports coming back. Each recommendation has a source they can open.

Then a supplier changes stock from 6,000 to 3,000. The old answer becomes outdated. Sama sends the alternatives bot to find another option. The buyer reviews the difference and explicitly approves a new draft request. Nothing is purchased or sent automatically.

On the supplier side, a business chooses its profile, maps its catalogue columns and attaches certificates to the right company, product or batch. The document bot wakes only when extraction is requested. Its suggestions are reviewed before publication. A readable certificate is not automatically an authentic one.

## What to open

| File | What it gives you |
| --- | --- |
| [Architecture story](architecture/index.html) | Plain-language application flow with backend and Google/GCP labels at every stage |
| [Interactive UI](prototype/index.html) | Click through simulated buyer and supplier journeys in your browser |
| [Figma file and screen list](FIGMA.md) | Editable desktop/mobile layouts, components, tokens and navigation |
| [Blender scene](assets/samanvaya-bots.blend) | Five locally built robot characters and a motion study |
| [Animated robot preview](assets/team-motion.webp) | A short locally rendered loop of the team’s different gestures |
| [Motion player](assets/animation-preview.html) | Play, pause, scrub, and see the reduced-motion fallback |
| [Character references](REFERENCE_ANALYSIS.md) | Shape, material and lighting references for the robot family |
| [Screen coverage](SCREEN_COVERAGE.md) | Where each function belongs, including failures and recovery |
| [UI state gallery](state-gallery.html) | Visible designs for sign-in, access, voice, upload, expiry and recovery states |
| [UI implementation contract](UI_SPEC.md) | Details for the team building the real application |
| [Prototype event schema](events.schema.json) | Design-only fixtures; production events follow `contracts/event.schema.json` |
| [Review results](REVIEW.md) | What was checked, fixed and remains to be implemented |

The screens and animations are design assets. The prototype uses simulated data; it does not connect to Gemini, GCP, authentication or real supplier systems. Production agents will drive these same visible states through approved public events. The activity feed shows task instructions, tool activity and results—not private model reasoning.

Prototype limits: state resets on reload; CSV publishing handles its first row; uploaded certificates use manual field entry. Sample documents demonstrate the extraction journey. The state gallery supplies visible designs for the additional access, voice and recovery cases.

The local GPU produces the character assets once. The application serves lightweight images or animation assets; it does not need a cloud GPU for every buyer session.

Use the interactive prototype to explore workflows. Figma supplies editable layout studies; the prototype gives the agent stage more room and places comparison cards beneath it. Broader design features may be deferred; reference screens do not establish release scope.

For a local preview server, run `node design/review-server.cjs` from the repository root, then open `http://127.0.0.1:8765`. The prototype also opens directly from its HTML file.

## Share the design pack

Run `./design/package.ps1` from a Git checkout in PowerShell 7. The script creates `Samanvaya_Design_Pack.zip` at the repository root. It verifies the contents before replacing the previous archive.

Extract the entire archive and open `design/prototype/index.html` or `design/architecture/index.html`. The pack includes the current working copies of tracked design files plus three product references for offline reading. Further links outside the pack and the PDF’s repository links open on GitHub.

![Interactive buyer workspace](review/buyer-desktop.png)
