# Review outcome

Design prototype validation record, 12 December 2026. These checks describe the reference assets; they do not approve a final visual direction or establish production readiness.

Delivered: ten editable Figma screens, the interactive buyer/supplier prototype, an 18-card state gallery with 11 voice states, five editable Blender characters, a two-second gesture study, and implementation contracts.

Browser checks passed at 1440px desktop and 390px mobile: no page errors, broken images or horizontal overflow in the checked routes. Normal and reduced-motion robot previews were inspected. Screenshots and machine-readable results are in `review/`.

Nine interaction checks passed: agent details/Escape; explicit approval; invalidation while approval is open; a fresh Nila draft after rechecking; duplicate-draft prevention; CSV review before publication; retained batch scope through extraction and publication; domain switching; and distinct no-match, tool-error and reconnect states.

Review found and fixed two workflow defects: attaching a document reset its chosen scope, and a certificate field named `id` shadowed the form’s DOM property and prevented publication. Regression checks now pass.

Contract validation passed for 61 example events and 11 malformed-payload rejection cases. Blender checked all 49 timeline frames for stable placement, loop closure, camera margins and geometry budgets. Rendering used the local RTX 5050, with no GCP deployment.

Scope: design prototype and reference assets. The prototype keeps data in memory, publishes the first CSV row, and uses manual entry for user-uploaded certificates. Gemini voice, extraction/OCR, authentication, tenant enforcement, persistence and real supplier integrations remain implementation work. Browser checks cover representative workflows; they are not a full accessibility or production-security audit.

Run the local review server with `node design/review-server.cjs`. Review scripts require an installed `playwright-core` module and a compatible Chromium executable. Set `PLAYWRIGHT_MODULE` to its resolved module path if it is outside Node's module search path, and set `CHROMIUM_EXECUTABLE` to the installed browser executable. No dependencies or browsers are downloaded by these scripts.
