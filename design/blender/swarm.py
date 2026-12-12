"""Blender 5.2. Build the three gesture loops from the original mechanical rigs.
blender -b --python-exit-code 1 -P design/blender/swarm.py [-- preview]
"""
from math import radians, pi
from pathlib import Path
import sys
import bpy
from mathutils import Vector

root = Path(__file__).resolve().parents[2]
out = root / '.cache/swarm'
out.mkdir(parents=True, exist_ok=True)
bpy.ops.wm.open_mainfile(filepath=str(root / 'design/assets/samanvaya-bots.blend'))
scene = bpy.context.scene
gpu = bpy.context.preferences.addons['cycles'].preferences
gpu.compute_device_type = 'OPTIX'
gpu.get_devices()
for device in gpu.devices:
    device.use = device.type == 'OPTIX'
devices = [d.name for d in gpu.devices if d.use]
assert devices
print('OPTIX', devices, flush=True)
scene.cycles.device = 'GPU'
scene.cycles.samples = 20
scene.cycles.use_denoising = True
scene.render.use_persistent_data = True
scene.render.resolution_x, scene.render.resolution_y = 1600, 320
scene.render.resolution_percentage = 100
scene.render.fps = 20
scene.frame_start, scene.frame_end = 1, 60
scene.timeline_markers.clear()
scene.view_settings.exposure = -.15
scene.view_settings.look = 'AgX - Medium High Contrast'
objects = bpy.data.objects
for obj in objects:
    obj.animation_data_clear()
    obj.hide_render = False
    if obj.name.startswith('CTRL_'):
        obj.rotation_euler = (0, 0, 0)

def aim(obj, point=(0,0,.81)):
    obj.rotation_euler = (Vector(point) - obj.location).to_track_quat('-Z','Y').to_euler()

scene.camera = cam = objects['CAM_Team']
cam.location = (0,-18,4.3)
cam.data.ortho_scale = 10.2
aim(cam)
for name, pos, power, tint in [
    ('Key',(-3,-5,7),950,(1,.88,.74)), ('Fill',(4,-4,3),480,(.64,.85,1)),
    ('Rim',(0,3,4),1550,(.32,1,.88))
]:
    light = objects['LGT_'+name]
    light.location = pos
    light.data.energy = power
    light.data.color = tint
    light.data.size = 7
    aim(light)
scene.world.color = (.09,.13,.16)

def luminous(mat, color, strength):
    shader = mat.node_tree.nodes.get('Principled BSDF')
    shader.inputs['Emission Color'].default_value = (*color,1)
    shader.inputs['Emission Strength'].default_value = strength
    return mat

lit = luminous(bpy.data.materials['MAT_EyeLight'],(.65,1,.97),2.2)
trim = bpy.data.materials['MAT_Brass']
dark = bpy.data.materials['MAT_Visor']
cyan = bpy.data.materials.new('Glass edge')
cyan.use_nodes = True
luminous(cyan,(.04,.98,.78),2.8)
cyan.node_tree.nodes.get('Principled BSDF').inputs['Base Color'].default_value = (.01,.36,.31,1)

def block(name, parent, xyz, dims, mat):
    bpy.ops.mesh.primitive_cube_add(size=2)
    obj = bpy.context.object
    obj.name = name
    obj.parent = parent
    obj.location = xyz
    obj.scale = dims
    obj.data.materials.append(mat)
    bevel = obj.modifiers.new('Roundover','BEVEL')
    bevel.width, bevel.segments = .24, 4
    return obj

def keys(obj, attr, index, values, start, degree=False):
    for at, val in zip([0,3,7,11,15,18,20],values):
        getattr(obj,attr)[index] = radians(val) if degree else val
        obj.keyframe_insert(data_path=attr,index=index,frame=start+at)

roles = ['manager','supplier','evidence','alternatives','documents']
for i, name in enumerate(roles):
    base = objects['ROOT_'+name]
    base.location = ((i-2)*2.04,0,0)
    base.scale = (.97,)*3 if not i else (1,)*3
    base.rotation_euler.z = radians([0,14,0,-14,7][i])
    for side in [-1,1]:
        block('Ankle',base,(.165*side,0,.226),(.081,.089,.107),dark)
    body, neck, left, right, el, er = [objects['CTRL_'+name+'_'+joint]
        for joint in ('body','neck','shoulder_L','shoulder_R','elbow_L','elbow_R')]
    # A tangible object for each working character, held in front of the body.
    tool = bpy.data.objects.new('TOOL_'+name,None)
    scene.collection.objects.link(tool)
    tool.parent = body
    tool.location = (0,-.54,.01)
    if name == 'evidence':
        tool.location.x = .36
        bpy.ops.mesh.primitive_torus_add(major_radius=.177,minor_radius=.032,major_segments=40,minor_segments=10)
        lens = bpy.context.object
        lens.parent = tool
        lens.location = (0,0,.32)
        lens.rotation_euler.x = pi/2
        lens.data.materials.append(trim)
        block('Grip', tool, (0,0,0), (.043,.044,.15), dark)
        block('Rivet', tool, (0,0,.10), (.048,.049,.025), cyan)
    else:
        width = [.31,.26,0,.36,.21][i]
        height = [.17,.18,0,.16,.23][i]
        block('Frame',tool,(0,0,0),(width,.04,height),trim if not i else dark)
        block('Screen',tool,(0,-.042,0),(width-.025,.013,height-.024),dark)
        for row in range(3):
            size = width*[.52,.7,.39][row]
            block('Readout',tool,(-width+.075+size,-.061,(1-row)*.064),
                  (size,.008,.014),cyan if row==0 else lit)
    for n, start in enumerate((1,21,41)):
        # Anticipation, extension, secondary settle, return to the common rest pose.
        reach = [0,-.06,1,.86,.93,.32,0]
        yaw = [0,-9,13,19,7,2,0]
        if n == 1:
            reach = [0,.32,.96,1,.92,.38,0]
            yaw = [0,-3,-9,8,11,4,0]
        if n == 2:
            yaw = [0,3,-16,-15,-8,0,0] if i==3 else [0,-4,14,16,8,0,0]
        def turn(obj, axis, degrees, offset=0):
            keys(obj,'rotation_euler',axis,[offset+degrees*r for r in reach],start,True)
        turn(body,0,6 if n==1 else -3)
        keys(body,'location',2,[.55,.514,.569,.552,.563,.548,.55],start)
        keys(neck,'rotation_euler',2,yaw,start,True)
        turn(neck,1,[3,-8,5,-5,6][i] * (-1 if n==2 else 1))
        keys(neck,'rotation_euler',0,([0,3,13,9,14,6,0] if n==1 else [0,10,-6,3,-4,2,0]),start,True)
        for side, shoulder, elbow in [(1,left,el),(-1,right,er)]:
            amplitude = 76 if not i else 45
            if n==2:
                amplitude = 88 if side==(1 if i==3 else -1) else 3
            if n==1:
                amplitude = -17
            turn(shoulder,1,side*amplitude,side*13)
            turn(shoulder,0,-68 if n==1 else -16)
            turn(elbow,1,side*(25 if n!=1 else -26),side*6)
            turn(elbow,0,-28 if n==1 else -12)
        for k in range(3):
            keys(tool,'scale',k,[0,.18,1,1,1,.35,0] if n==1 else [0]*7,start)
        turn(tool,1,-12 if i==2 else 4)
        for side in ('L','R'):
            eye = objects['SM_'+name+'_eye_'+side]
            keys(eye,'scale',2,[.071,.071,.071,.071,.071,.071,.071],start)
            for at,scale in [(1,.07),(2,.009),(3,.07)]:
                eye.scale.z = scale
                eye.keyframe_insert(data_path='scale',index=2,frame=start+at)

for marker, frame in [('Dispatch',1),('Tool',21),('Report',41)]:
    scene.timeline_markers.new(marker, frame=frame)
scene.frame_set(1)
scene.render.filepath = '//swarm/'
bpy.context.preferences.filepaths.save_version = 0
bpy.ops.wm.save_as_mainfile(filepath=str(out / 'swarm.blend'),compress=True)
preview = 'preview' in sys.argv
for f in ([1,8,31,48] if preview else range(1,61)):
    scene.frame_set(f)
    scene.render.filepath = str(out / f'{f:02}.png')
    bpy.ops.render.render(write_still=True)
    print('Frame',f,flush=True)
