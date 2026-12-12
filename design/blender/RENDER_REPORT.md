# Samanvaya agent animation

The application uses [swarm.blend](../assets/swarm.blend) for the manager,
supplier, evidence, alternatives and documents gestures. The three one-second
sequences start at frames 1, 21 and 41. The scene uses 20 fps, Cycles, 20 samples
and a 1600 × 320 transparent strip. All five actors share a camera and lighting.

To rebuild from the original lineup, use Blender 5.2 with an OptiX device
and Python with the dependencies in `requirements.txt`. From the repository root run

```sh
blender -b --python-exit-code 1 -P design/blender/swarm.py
python design/blender/pack_swarm.py
```

The builder saves a new editable scene and 60 strips under `.cache/swarm/`.
Review the output before replacing the versioned scene. The packer checks every
cell for clipped silhouettes and writes five WebP sheets under `apps/web/public/bots/`.
Each sheet has five columns of 240 px tiles and twelve rows. The browser
draws the selected pose on a canvas. It can pause motion, step through
recorded events and use static poses for reduced motion.

The sign-in sample replays a local search. Authenticated sourcing runs use
workspace events. Document extraction has a separate trigger in Supplier.

## Original robot gesture study

12 December 2026. Changes confined to `design/blender/` and `design/assets/`.

Delivered an editable mechanical rig and a two-second gesture study. The lineup
collapse is fixed: `ROOT_*` objects have **no animation**, while `CTRL_*` children
own body, neck, shoulder and elbow motion. Feet remain attached to the placement
roots. Frame 49 matches frame 1; the playback range is 1–48 at 24 fps. Each action
uses eased keys and a Cycles modifier. No physics, cloud rendering or external
textures are required.

| Deliverable (relative to `design/`) | Details |
| --- | --- |
| `assets/samanvaya-bots.blend` | 235 KB; editable meshes, bevels, materials, named pivots, cameras, lights, timeline markers |
| `assets/team-motion.webp` | 435 KB; transparent, 960×360, 24 frames at 12 fps, exactly 2 seconds, looping |
| `assets/team-motion-sprite.png` + `.json` | 3.21 MB atlas; 4×6 cells, 960×360 per cell, row-major metadata |
| `assets/animation-preview.html` | Local viewer; play/pause, scrubbing, single play then rest, live reduced-motion preference |
| `assets/motion-contact-sheet.jpg` | 94 KB; frames 1, 17, 25 and 41 on mint background |
| `assets/manager.png`, `supplier.png`, `evidence.png`, `alternatives.png`, `documents.png` | Existing filenames retained; 512×512 transparent PNGs |
| `assets/team.png` | Existing filename retained; 1600×600 transparent static fallback |

**Appearance changes from the portraits already uploaded to Figma:** same five
role colors, friendly rectangular-eye faces, antennae and rounded-helmet family.
The helmet/visor corners are now genuinely rounded instead of thickness-clamped
bevels. Smiles are continuous curves; hands have mittens/thumbs and articulated
shoulder/elbow pivots. The manager is visibly taller, with readable teal collar
and bib, three senior pips, brass ear/shoulder trim and visible brows. Portrait
framing was adjusted to roughly 77–81% height occupancy. Team spacing increased
for gestures and the camera is more frontal. These are revised portraits, not
pixel-identical replacements. **Figma uploads were not changed.** The previous
scene remains in Blender's `assets/samanvaya-bots.blend1` backup.

**Rendered validation:** Blender **5.2.2 LTS**, Cycles **OPTIX**, **NVIDIA GeForce
RTX 5050 Laptop GPU** only. Six stills at 32 samples plus 24 motion frames at 16
samples took **42.86 seconds** in the builder. Two preliminary review frames were
also rendered. Manager: **17,392 evaluated triangles**; specialists: **13,688
each**, all below the 35k budget. Inspected the prior renders, the two preview
poses, revised manager/supplier portraits and four-pose team contact sheet.

Automated checks passed across all 49 frames: root placement is fixed, minimum
world-X separation is 0.294 units, conservative camera margin is 3.76%, and loop
endpoint world-matrix error is zero. A separate Blender process reopened the
saved file and confirmed fixed feet, visible geometry, matching endpoints,
GPU settings, no external images and actual right-hand travel of 0.102–0.372
units. All six PNGs have transparency and unclipped alpha bounds. WebP decode
confirmed 24 changing frames and 2,000 ms duration. See `assets/render-report.json`
and `assets/saved-scene-validation.json` for measurements.

**Accessibility and limitations:** the viewer defaults to one play, offers pause
and frame scrubbing, pauses when hidden and shows a static pose under reduced
motion. Its eight JavaScript logic checks passed (`assets/preview-logic-validation.json`).
Normal and reduced-motion browser previews were captured and inspected using
screenshots through a local loopback preview server: `design/review/motion-normal.png`
and `design/review/motion-reduced.png`. Both paths passed with no page errors;
the frozen gesture uses frame 12 and reduced motion uses static frame 0. Raw animated WebP
does not provide preference detection or pause controls; use the viewer or sprite
integration, and `team.png` when motion is reduced. Visual review used the local
reference analysis and existing renders. This is a rigid-part gesture study, not a skinned
armature, full action library or backend-driven product behavior. Animation is
sampled at 12 fps for the small preview; the editable timeline runs at 24 fps.

Rebuild from the repository root (installed tools; no network required):

```powershell
& 'C:/Program Files/Blender Foundation/Blender 5.2/blender.exe' --background --python-exit-code 1 --python design/blender/create_bots.py
python design/blender/package_motion.py
& 'C:/Program Files/Blender Foundation/Blender 5.2/blender.exe' --background --python-exit-code 1 --python design/blender/validate_saved.py
node design/blender/check_preview.cjs
```

Pillow is pinned to `13.0.0` in `requirements.txt`. Add `-- --preview` to the
builder for just two 12-sample review frames. The builder stops if OPTIX is
unavailable. Viewer harness: `?t=1` freezes the gesture peak; `?t=1&reduce=1`
forces the static reduced-motion path. Edit placement with `ROOT_*`, gestures
with `CTRL_*`, and select `CAM_Portrait` or `CAM_Team` for review.
