"""Package the 24 local GPU renders. Dependency: Pillow==13.0.0.

Run: python design/blender/package_motion.py
No image generation or re-rendering: encodes rendered frames and a contact sheet.
"""
import json
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, __version__

OUT = Path(__file__).resolve().parents[1] / 'assets'
paths = [OUT / 'motion-frames' / f'team-{frame:03d}.png' for frame in range(1, 49, 2)]
frames = [Image.open(path).convert('RGBA') for path in paths]
assert len(frames) == 24 and all(frame.size == (960, 360) for frame in frames)
durations = [83, 84, 83] * 8  # Exactly 2,000ms, with no duplicated endpoint.
webp = OUT / 'team-motion.webp'
frames[0].save(webp, save_all=True, append_images=frames[1:], duration=durations,
               loop=0, quality=86, method=4, minimize_size=False, allow_mixed=False)
atlas = Image.new('RGBA', (3840, 2160))
for idx, frame in enumerate(frames):
    atlas.paste(frame, ((idx % 4) * 960, (idx // 4) * 360))
atlas.save(OUT / 'team-motion-sprite.png', optimize=True)
(OUT / 'team-motion-sprite.json').write_text(json.dumps({
    'image': 'team-motion-sprite.png', 'poster': 'team.png', 'columns': 4, 'rows': 6,
    'frame_width': 960, 'frame_height': 360, 'fps': 12, 'duration_ms': 2000,
    'source_blender_fps': 24, 'source_blender_frames': list(range(1, 49, 2)),
    'frames': [{'x': (i % 4) * 960, 'y': (i // 4) * 360, 'width': 960,
                'height': 360, 'duration_ms': duration} for i, duration in enumerate(durations)],
    'integration': 'Use animation-preview.html for pause/reduced-motion behavior. '
                   'Raw WebP loops without controls; use team.png for reduced motion.'
}, indent=2))

# Four readable, labeled frames demonstrate gesture changes without autoplay.
sheet = Image.new('RGB', (960, 4 * 316), '#DCEBE3')
draw = ImageDraw.Draw(sheet)
for row, idx in enumerate((0, 8, 12, 20)):
    tile = frames[idx].resize((800, 300), Image.Resampling.LANCZOS)
    sheet.paste(tile, (80, row * 316 + 16), tile)
    draw.text((24, row * 316 + 12), f'FRAME {idx * 2 + 1:02d} / {idx / 12:.2f}s', fill='#173D35')
sheet.save(OUT / 'motion-contact-sheet.jpg', quality=91, optimize=True)

decoded = Image.open(webp)
assert decoded.n_frames == 24
total = 0
for idx in range(decoded.n_frames):
    decoded.seek(idx)
    decoded.load()
    total += decoded.info['duration']
assert total == 2000
diffs = []
for left, right in zip(frames, frames[1:]):
    diffs.append(ImageChops.difference(left, right).convert('RGB').getbbox() is not None)
assert all(diffs), 'Repeated/stuck animation frame'
portraits = {}
for name in ('manager', 'supplier', 'evidence', 'alternatives', 'documents', 'team'):
    with Image.open(OUT / (name + '.png')) as portrait:
        assert portrait.mode == 'RGBA'
        assert portrait.getextrema()[3] == (0, 255)
        box = portrait.getchannel('A').getbbox()
        assert box[0] > 0 and box[1] > 0 and box[2] < portrait.width and box[3] < portrait.height
        portraits[name] = {'size': list(portrait.size), 'alpha_bounds': box, 'unclipped': True}
report = json.loads((OUT / 'render-report.json').read_text())
report['packaging'] = {'pillow': __version__, 'webp_frames': decoded.n_frames,
                       'webp_duration_ms': total, 'all_adjacent_frames_differ': all(diffs),
                       'portraits': portraits,
                       'bytes': {name: (OUT / name).stat().st_size for name in (
                           'team-motion.webp', 'team-motion-sprite.png',
                           'samanvaya-bots.blend', 'motion-contact-sheet.jpg')}}
(OUT / 'render-report.json').write_text(json.dumps(report, indent=2))
print(json.dumps(report['packaging'], indent=2))
