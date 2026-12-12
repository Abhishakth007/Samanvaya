"""Package Cycles frames into five transparent 5 x 12 WebP sheets for BotMotion."""
from pathlib import Path
from PIL import Image

root = Path(__file__).resolve().parents[2]
out = root / 'apps/web/public/bots'
roles = ['manager', 'supplier', 'evidence', 'alternatives', 'documents']
sheets = [Image.new('RGBA', (1200, 2880)) for _ in roles]
for f in range(60):
    with Image.open(root / f'.cache/swarm/{f+1:02}.png') as strip:
        assert strip.size == (1600, 320)
        for i, sheet in enumerate(sheets):
            agent = strip.crop((320*i, 0, 320*(i+1), 320))
            l, t, r, b = agent.getchannel('A').point(lambda a: 255 if a > 12 else 0).getbbox()
            assert min(l, t, 320-r, 320-b) >= 2, (f, roles[i], l, t, r, b)
            tile = agent.resize((240,240), Image.Resampling.LANCZOS)
            sheet.paste(tile, (240*(f % 5), 240*(f//5)))
for name, sheet in zip(roles, sheets):
    path = out / (name+'-motion.webp')
    sheet.save(path, 'WEBP', quality=82, method=5)
    print(name, path.stat().st_size)
