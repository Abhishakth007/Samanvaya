"""Rebuild with Blender 5.2, Cycles and local OPTIX.

blender --background --python create_bots.py [-- --preview]
No downloads, external textures, CPU render fallback, or writes outside assets/.
"""
import argparse
import json
import math
import sys
import time
from pathlib import Path

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

OUT = Path(__file__).resolve().parents[1] / 'assets'
parser = argparse.ArgumentParser()
parser.add_argument('--preview', action='store_true')
args = parser.parse_args(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else [])
OUT.mkdir(parents=True, exist_ok=True)
START = time.monotonic()
bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete(use_global=False)
scene = bpy.context.scene
scene.unit_settings.system = 'METRIC'
scene.render.engine = 'CYCLES'
prefs = bpy.context.preferences.addons['cycles'].preferences
prefs.compute_device_type = 'OPTIX'
prefs.get_devices()
devices = []
for device in prefs.devices:
    device.use = device.type == 'OPTIX'
    if device.use:
        devices.append(device.name)
if not devices:
    raise RuntimeError('Local OPTIX GPU required; refusing CPU render fallback.')
scene.cycles.device = 'GPU'
scene.cycles.samples = 32
scene.cycles.use_denoising = True
scene.cycles.max_bounces = 6
scene.render.use_persistent_data = True
scene.render.film_transparent = True
scene.render.image_settings.file_format = 'PNG'
scene.render.image_settings.color_mode = 'RGBA'
scene.render.resolution_percentage = 100
scene.render.fps = 24
scene.frame_start = 1
scene.frame_end = 48  # 49 is the matching endpoint; never export it twice.
scene.view_settings.view_transform = 'AgX'
scene.world.color = (.22, .25, .24)
collection = bpy.data.collections.new('COL_AgentAtelier')
scene.collection.children.link(collection)
studio = bpy.data.collections.new('COL_Studio')
scene.collection.children.link(studio)


def move_col(obj, target=collection):
    for old in list(obj.users_collection):
        old.objects.unlink(obj)
    target.objects.link(obj)


def material(name, color, rough=.42, metallic=0):
    mat = bpy.data.materials.new('MAT_' + name)
    mat.diffuse_color = (*color, 1)
    mat.use_nodes = True
    shader = mat.node_tree.nodes.get('Principled BSDF')
    shader.inputs['Base Color'].default_value = (*color, 1)
    shader.inputs['Roughness'].default_value = rough
    shader.inputs['Metallic'].default_value = metallic
    return mat


def control(name, loc=(0, 0, 0), parent=None):
    obj = bpy.data.objects.new(name, None)
    collection.objects.link(obj)
    obj.empty_display_type = 'SPHERE'
    obj.empty_display_size = .065
    obj.parent = parent
    obj.location = loc
    return obj


def adopt(obj, parent):
    """Retain character-space geometry around the new mechanical pivot."""
    bpy.context.view_layer.update()
    world = obj.matrix_world.copy()
    obj.parent = parent
    obj.matrix_world = world
    return obj


def ell(name, loc, scale, mat, parent):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=20, ring_count=12, location=loc)
    obj = bpy.context.object
    obj.name = 'SM_' + name
    obj.scale = scale
    obj.data.materials.append(mat)
    for face in obj.data.polygons:
        face.use_smooth = True
    move_col(obj)
    return adopt(obj, parent)


def rounded(name, loc, scale, mat, parent, radius=.55):
    """Bevel in unit space, THEN scale, preserving thin-screen face corners.

    Applying a screen's shallow scale before bevel clamps the face radius to
    its thickness: the cause of the old square visor and blocky helmet rim.
    """
    bpy.ops.mesh.primitive_cube_add(size=2, location=loc)
    obj = bpy.context.object
    obj.name = 'SM_' + name
    bevel = obj.modifiers.new('Rounded toy shell (unit-space radius)', 'BEVEL')
    bevel.width = radius
    bevel.segments = 8
    obj.modifiers.new('Soft weighted normals', 'WEIGHTED_NORMAL')
    obj.scale = scale
    obj.data.materials.append(mat)
    for face in obj.data.polygons:
        face.use_smooth = True
    move_col(obj)
    return adopt(obj, parent)


def animate(obj, path, index, keys, degrees=False):
    for frame, value in keys:
        getattr(obj, path)[index] = math.radians(value) if degrees else value
        obj.keyframe_insert(data_path=path, index=index, frame=frame, group=obj.name)


def rotation(obj, index, values):
    animate(obj, 'rotation_euler', index,
            zip((1, 9, 17, 25, 33, 41, 49), values), degrees=True)


ink = material('Visor', (.018, .045, .042), .23)
white = material('EyeLight', (.78, 1, .9), .30)
gold = material('Brass', (.72, .48, .16), .32, .55)
ceramic = material('CeramicRim', (.82, .84, .79), .40)
pine = material('ManagerCollar', (.025, .19, .13), .43)
colors = {'manager': (.82, .80, .67), 'supplier': (.27, .64, .45),
          'evidence': (.30, .53, .76), 'alternatives': (.81, .39, .26),
          'documents': (.54, .41, .71)}
gestures = {
    'manager': 'Calm open-hand delegation, deliberate nod; brass senior trim.',
    'supplier': 'Enthusiastic shoulder-and-elbow wave with a friendly head tilt.',
    'evidence': 'Small inspection nod and measured acknowledging hand.',
    'alternatives': 'Alternating open hands to present two possibilities.',
    'documents': 'Two hands gently present an imaginary document, then settle.',
}
roots, groups, controls = {}, {}, {}
for idx, (name, color) in enumerate(colors.items()):
    root = control('ROOT_' + name)
    root['role'] = name
    root['motion'] = gestures[name]
    root['editing'] = 'Placement only. Animate CTRL children; feet stay planted.'
    body = control('CTRL_' + name + '_body', (0, 0, .55), root)
    head_z = 1.15 if name == 'manager' else .99
    neck = control('CTRL_' + name + '_neck', (0, 0, head_z - .85), body)
    shell = material(name, color)
    ell(name + '_body', (0, .015, .55), (.37, .29, .36), shell, body)
    rounded(name + '_helmet', (0, -.01, head_z), (.55, .36, .40), shell, neck, .62)
    rounded(name + '_rim', (0, -.337, head_z + .005), (.485, .105, .335),
            ceramic if name == 'manager' else shell, neck, .60)
    rounded(name + '_visor', (0, -.427, head_z + .005), (.415, .045, .275), ink, neck, .54)
    for side in (-1, 1):
        suffix = 'L' if side < 0 else 'R'
        rounded(name + '_eye_' + suffix, (side * .145, -.478, head_z + .045),
                (.048, .011, .071), white, neck, .35)
        rounded(name + '_ear_' + suffix, (side * .55, .01, head_z),
                (.075, .17, .18), gold if name == 'manager' else shell, neck, .65)
        ell(name + '_foot_' + suffix, (side * .205, -.07, .12),
            (.175, .245, .12), shell, root)
        shoulder = control('CTRL_' + name + '_shoulder_' + suffix,
                           (side * .42, 0, .13), body)
        elbow = control('CTRL_' + name + '_elbow_' + suffix, (0, 0, -.20), shoulder)
        ell(name + '_joint_' + suffix, (side * .42, 0, .68),
            (.095, .105, .095), gold if name == 'manager' else ink, shoulder)
        ell(name + '_sleeve_' + suffix, (side * .42, 0, .57),
            (.115, .12, .155), shell, shoulder)
        ell(name + '_mitten_' + suffix, (side * .42, -.018, .38),
            (.128, .13, .15), shell, elbow)
        ell(name + '_thumb_' + suffix, (side * .33, -.075, .405),
            (.055, .065, .072), shell, elbow)
        controls[(name, 'shoulder_' + suffix)] = shoulder
        controls[(name, 'elbow_' + suffix)] = elbow
    # One continuous smile avoids the old bead-like mouth.
    curve = bpy.data.curves.new(name + '_smile', 'CURVE')
    curve.dimensions = '3D'
    curve.bevel_depth = .009
    curve.bevel_resolution = 2
    spline = curve.splines.new('POLY')
    spline.points.add(12)
    for i, point in enumerate(spline.points):
        t = (i - 6) / 6
        point.co = (t * .067, -.478, head_z - .091 + .028 * t * t, 1)
    smile = bpy.data.objects.new('SM_' + name + '_smile', curve)
    collection.objects.link(smile)
    smile.data.materials.append(white)
    adopt(smile, neck)
    ell(name + '_antenna', (0, .015, head_z + .42), (.025, .025, .095),
        gold if name == 'manager' else shell, neck)
    ell(name + '_antenna_tip', (0, .015, head_z + .52), (.057, .057, .057),
        gold if name == 'manager' else shell, neck)
    if name == 'manager':
        ell('ManagerCollar', (0, 0, .765), (.405, .31, .07), pine, body)
        rounded('ManagerBib', (0, -.263, .645), (.20, .035, .115), pine, body, .4)
        for x in (-.105, 0, .105):
            ell('SeniorPip', (x, -.305, .645), (.024, .015, .024), gold, body)
        for side in (-1, 1):
            brow = rounded('ManagerBrow', (side * .145, -.477, head_z + .166),
                           (.072, .010, .013), gold, neck, .65)
            brow.rotation_euler.y = side * math.radians(-7)
    else:
        rounded(name + '_badge', (0, -.28, .56), (.075, .023, .048), white, body, .6)
    roots[name] = root
    groups[name] = [obj for obj in root.children_recursive if obj.type in {'MESH', 'CURVE'}]
    controls[(name, 'body')] = body
    controls[(name, 'neck')] = neck

# STATIC roots own lineup positions. Motion never writes their X/Y/Z channels.
for idx, (name, root) in enumerate(roots.items()):
    root.location.x = (idx - 2) * 1.8
    root.scale = (1, 1, 1) if name == 'manager' else (.89, .89, .89)
    body, neck = controls[(name, 'body')], controls[(name, 'neck')]
    animate(body, 'location', 2, [(1, .55), (13, .558), (25, .55), (37, .555), (49, .55)])
    tilt = {'manager': 3, 'supplier': -7, 'evidence': 2,
            'alternatives': 6, 'documents': -3}[name]
    rotation(neck, 1, [0, tilt / 2, tilt, 0, -tilt / 2, 0, 0])
    rotation(neck, 0, [0, 0, 6 if name in ('manager', 'evidence') else -3, 0, 3, 0, 0])
    left, right = controls[(name, 'shoulder_L')], controls[(name, 'shoulder_R')]
    left_elbow, right_elbow = controls[(name, 'elbow_L')], controls[(name, 'elbow_R')]
    left_values = [12, 16, 20, 15, 12, 12, 12]
    right_values = [-15, -28, -35, -25, -18, -15, -15]
    elbow_values = [-8, -15, -25, -12, -8, -8, -8]
    if name == 'manager':
        right_values = [-30, -42, -62, -64, -48, -30, -30]
        elbow_values = [-15, -22, -32, -20, -15, -15, -15]
    elif name == 'supplier':
        right_values = [-18, -65, -95, -105, -95, -55, -18]
        elbow_values = [-8, -20, -32, -5, -32, -18, -8]
    elif name == 'alternatives':
        left_values = [18, 48, 62, 32, 18, 18, 18]
        right_values = [-18, -18, -25, -45, -62, -40, -18]
    elif name == 'documents':
        left_values = [18, 25, 34, 34, 25, 18, 18]
        right_values = [-v for v in left_values]
        rotation(left_elbow, 0, [-10, -25, -45, -45, -25, -10, -10])
        rotation(right_elbow, 0, [-10, -25, -45, -45, -25, -10, -10])
    rotation(left, 1, left_values)
    rotation(right, 1, right_values)
    rotation(right_elbow, 1, elbow_values)

# Blender 5.x layered actions: set interpolation and looping on every channel bag.
for action in bpy.data.actions:
    for layer in action.layers:
        for strip in layer.strips:
            for bag in strip.channelbags:
                for fcurve in bag.fcurves:
                    for key in fcurve.keyframe_points:
                        key.interpolation = 'BEZIER'
                        key.handle_left_type = key.handle_right_type = 'AUTO_CLAMPED'
                    fcurve.modifiers.new('CYCLES')


def track(obj, target):
    obj.rotation_euler = (Vector(target) - obj.location).to_track_quat('-Z', 'Y').to_euler()


bpy.ops.object.camera_add(location=(2.5, -8, 2.4))
portrait_camera = bpy.context.object
portrait_camera.name = 'CAM_Portrait'
portrait_camera.data.type = 'ORTHO'
portrait_camera.data.ortho_scale = 2.14
track(portrait_camera, (0, 0, .85))
move_col(portrait_camera, studio)
bpy.ops.object.camera_add(location=(1.5, -16, 4.0))
team_camera = bpy.context.object
team_camera.name = 'CAM_Team'
team_camera.data.type = 'ORTHO'
team_camera.data.ortho_scale = 9.3
track(team_camera, (0, 0, .80))
move_col(team_camera, studio)
for name, loc, power, size in [('Key', (-3, -4, 6), 600, 5),
                               ('Fill', (4, -2, 3), 280, 4),
                               ('Rim', (0, 3, 4), 650, 3)]:
    bpy.ops.object.light_add(type='AREA', location=loc)
    light = bpy.context.object
    light.name = 'LGT_' + name
    light.data.energy, light.data.size, light.data.shape = power, size, 'DISK'
    track(light, (0, 0, 1))
    move_col(light, studio)


def team_setup():
    scene.camera = team_camera
    scene.render.resolution_x, scene.render.resolution_y = 1600, 600
    for objects in groups.values():
        for obj in objects:
            obj.hide_render = False


def validate():
    """Catch collapse, misplaced pivots, unclosed loops, clipping and excess tris."""
    team_setup()
    report = {'gpu': True, 'devices': devices, 'backend': 'OPTIX',
              'blender': bpy.app.version_string, 'render': 'Cycles',
              'characters': {}, 'animation': {'frames': [1, 48], 'fps': 24,
                  'matching_endpoint': 49, 'preview_frames': 24, 'preview_fps': 12,
                  'duration_seconds': 2, 'root_placement': 'static; never keyframed'}}
    scene.frame_set(1)
    deps = bpy.context.evaluated_depsgraph_get()
    for name, objects in groups.items():
        tris = 0
        for obj in objects:
            evaluated = obj.evaluated_get(deps)
            mesh = evaluated.to_mesh()
            mesh.calc_loop_triangles()
            tris += len(mesh.loop_triangles)
            evaluated.to_mesh_clear()
        assert tris < 35000, (name, tris)
        assert roots[name].animation_data is None, name + ': animated placement root'
        assert abs(controls[(name, 'shoulder_R')].location.z - .13) < 1e-6
        report['characters'][name] = {'triangles': tris, 'render_objects': len(objects),
                                    'gesture': gestures[name], 'root_x': roots[name].location.x}
    transforms = []
    for frame in (1, 49):
        scene.frame_set(frame)
        transforms.append({obj.name: obj.matrix_world.copy() for objects in groups.values() for obj in objects})
    seam = max(abs(transforms[0][name][r][c] - transforms[1][name][r][c])
               for name in transforms[0] for r in range(4) for c in range(4))
    assert seam < 1e-5, ('loop seam', seam)
    margin = 1.0
    minimum_separation = 100
    for frame in range(1, 50):
        scene.frame_set(frame)
        deps = bpy.context.evaluated_depsgraph_get()
        bounds = []
        for idx, (name, root) in enumerate(roots.items()):
            assert abs(root.location.x - (idx - 2) * 1.8) < 1e-5, (frame, name)
            xs = []
            for obj in groups[name]:
                evaluated = obj.evaluated_get(deps)
                for corner in evaluated.bound_box:
                    world = evaluated.matrix_world @ Vector(corner)
                    xs.append(world.x)
                    point = world_to_camera_view(scene, scene.camera, world)
                    margin = min(margin, point.x, 1 - point.x, point.y, 1 - point.y)
            bounds.append((min(xs), max(xs)))
        minimum_separation = min(minimum_separation, *(bounds[i+1][0] - bounds[i][1] for i in range(4)))
    assert margin > .02, ('camera clipping', margin)
    assert minimum_separation > .02, ('lineup overlap', minimum_separation)
    report['validation'] = {'checked_frames': 49, 'static_root_x_pass': True,
                            'loop_matrix_max_error': seam, 'camera_margin_fraction': margin,
                            'minimum_world_x_gap': minimum_separation, 'triangle_budget_pass': True}
    scene.frame_set(1)
    return report


def render(path, frame=1):
    scene.frame_set(frame)
    scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)


report = validate()
if args.preview:
    scene.cycles.samples = 12
    scene.render.resolution_x, scene.render.resolution_y = 960, 360
    for frame in (1, 25):
        render(OUT / ('preview-%02d.png' % frame), frame)
    (OUT / 'preview-validation.json').write_text(json.dumps(report, indent=2))
else:
    for name, root in roots.items():
        for role, objects in groups.items():
            for obj in objects:
                obj.hide_render = role != name
        saved_x = root.location.x
        root.location.x = 0
        scene.camera = portrait_camera
        scene.render.resolution_x = scene.render.resolution_y = 512
        portrait_camera.data.ortho_scale = 2.14 if name == 'manager' else 1.83
        track(portrait_camera, (0, 0, .85 if name == 'manager' else .71))
        render(OUT / (name + '.png'))
        root.location.x = saved_x
    team_setup()
    render(OUT / 'team.png')
    scene['README'] = ('Static ROOT_* placements; CTRL_* rigid-part pivots. '
                       '48 frames at 24fps; 49 is matching endpoint. '
                       'Illustrative motion, not backend state. Reduced motion: team.png. '
                       'See design/blender/RENDER_REPORT.md.')
    for frame, label in [(1, 'Rest / loop start'), (9, 'Anticipate'), (17, 'Delegate / wave'),
                          (25, 'Gesture peak'), (33, 'Acknowledge'), (41, 'Settle')]:
        scene.timeline_markers.new(label, frame=frame)
    bpy.ops.object.select_all(action='DESELECT')
    roots['manager'].select_set(True)
    bpy.context.view_layer.objects.active = roots['manager']
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == 'VIEW_3D':
                area.spaces.active.region_3d.view_perspective = 'CAMERA'
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT / 'samanvaya-bots.blend'))
    frames_dir = OUT / 'motion-frames'
    frames_dir.mkdir(exist_ok=True)
    scene.cycles.samples = 16
    scene.render.resolution_x, scene.render.resolution_y = 960, 360
    for frame in range(1, 49, 2):
        render(frames_dir / ('team-%03d.png' % frame), frame)
    report['render_seconds'] = round(time.monotonic() - START, 2)
    report['samples'] = {'portraits_and_team': 32, 'motion': 16}
    (OUT / 'render-report.json').write_text(json.dumps(report, indent=2))
print('SAMANVAYA_RENDER_COMPLETE', json.dumps(report))
