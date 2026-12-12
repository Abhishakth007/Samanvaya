# Samanvaya — Agent Atelier

12 December 2026. Design prototype; all supplier data and activity in previews are simulated.

Chosen direction: warm editorial workspace surrounding a soft mint agent diorama. Compared with a dark command center (dramatic but difficult for dense evidence) and a chat-only interface (simple but hides coordination), this direction gives the agents a visible home while keeping procurement information readable.

Cream canvas #F7F8F2, pine ink #173D35, teal action #176653, mint stage #DCEBE3, brass manager accent #DDBF70. The primary interactive prototype uses Georgia editorial headings with Segoe UI interface text; Figma’s alternate layout studies use Manrope. Target headings 28–36px, body 14–16px and secondary labels 12px. Border #D2DDD5. Cards 20px radius, controls 12px, spacing 8/12/16/24/32px. Status always combines text with color. Keyboard targets at least 44px; visible focus; motion pause and reduced-motion path.

## Character production brief

Purpose: locally rendered UI mascots. Smooth toy robots with oversized rounded helmets, inset dark faces and tiny bodies, following the user's latest robot references. The earlier fur project informs the soft lighting, while REFERENCE_ANALYSIS.md defines the final character direction. Five roles: manager, supplier, evidence, alternatives, documents. Manager height 1.7 units; specialists 1.4. Separate root transforms, front faces -Y, feet sit above floor-level origin. Warm broad key and cool soft fill, orthographic three-quarter view. Procedural materials; no external textures. Target under 35k evaluated triangles per bot. No physics/collision requirement for raster UI assets. Export editable .blend and transparent PNG character portraits; prototype motion uses CSS on portraits. See the Blender render report for the delivered motion study and its limits.

Blender MCP is unavailable in this session; use isolated background Blender through a reproducible bpy script. All outputs stay in this workspace. Never modify the reference project or an open artist scene. Use Cycles GPU if available, record fallback. No GCP compute required.

## Motion vocabulary

Planned: static ghost card. Starting: bot rises 8px once. Working: subtle breathing, tool label visible. Delegating: manager turns/raises hand; brief packet moves to recipient. Handoff: one directional pulse, labelled source/destination. Completed: one nod then rest. Needs information: amber card and open hand. Failed: still bot and retry action; no celebratory animation. Superseded: previous result visibly dimmed, no approved badge. Approval pending: agents rest and buyer button is prominent.

Production animations must consume actual backend events. The design prototype uses labelled deterministic demo events. Public task briefs and evidence summaries only; no hidden model reasoning. Pause visual motion must not pause backend work. Reduced motion replaces travel/bob with status/text changes and short opacity transitions. On small screens the stage becomes a compact agent rail above a chronological activity list.

## Required screen coverage

Buyer: workspace/sign-in, empty request, listening/text fallback, requirement correction, active team, tool/task detail, supplier comparison, evidence viewer, stale/partial/no-match, approval review, draft created, reconnect/error, history.
Supplier: workspace membership, catalogue, domain template selection, column mapping, file attach to company/product/batch, extraction queued/working/error/review, supplier-confirmed publication, stock update and resulting buyer recheck.
Administrator: required fields/units/evidence, template version, access scope, language and motion preferences. Prototype previews provide representative states and explicitly mark demo interactions; production authentication, uploads, model calls and external actions are not implemented.
