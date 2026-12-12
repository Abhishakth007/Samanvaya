"""Read back the delivered .blend; no rendering or scene modifications saved."""
import json
from pathlib import Path
import bpy

out = Path(__file__).resolve().parents[1] / 'assets'
bpy.ops.wm.open_mainfile(filepath=str(out / 'samanvaya-bots.blend'))
scene = bpy.context.scene
names = ('manager', 'supplier', 'evidence', 'alternatives', 'documents')
positions, hands, feet = {}, {}, {}
for frame in range(1, 50):
    scene.frame_set(frame)
    positions[frame] = [list(bpy.data.objects['ROOT_' + name].location) for name in names]
    hands[frame] = [list(bpy.data.objects['SM_' + name + '_mitten_R'].matrix_world.translation) for name in names]
    feet[frame] = [list(bpy.data.objects['SM_' + name + '_foot_R'].matrix_world.translation) for name in names]
assert all(positions[frame] == positions[1] for frame in positions)
assert all(feet[frame] == feet[1] for frame in feet)
assert hands[1] == hands[49]
travel = {}
for idx, name in enumerate(names):
    travel[name] = max(sum((hands[frame][idx][axis] - hands[1][idx][axis]) ** 2
                          for axis in range(3)) ** .5 for frame in hands)
    assert travel[name] > .10, (name, travel[name])
    assert bpy.data.objects['ROOT_' + name].animation_data is None
assert scene.frame_end == 48 and scene.render.fps == 24
assert scene.cycles.device == 'GPU'
assert not any(obj.hide_render for obj in bpy.data.objects if obj.type in ('MESH', 'CURVE'))
result = {'saved_blend_reopened': True, 'root_positions_fixed_all_49_frames': True,
          'feet_planted_all_49_frames': True, 'matching_hand_endpoint': True,
          'right_hand_travel_units': travel, 'render_device': scene.cycles.device,
          'external_image_dependencies': [image.filepath for image in bpy.data.images if image.source == 'FILE']}
(out / 'saved-scene-validation.json').write_text(json.dumps(result, indent=2))
print('SAVED_SCENE_VALIDATION', json.dumps(result))
