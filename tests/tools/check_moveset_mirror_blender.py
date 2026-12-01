"""Mirror a real moveset animation and report how far each bone class lands
from the correct mirror.

Not part of the suite: it reads a mod folder outside the repo.

SUB_MIRROR_MODEL=<fighter>/model/body/cXX  SUB_MIRROR_ANIM=<...>.nuanmb \
    python tests/run_blender_test.py --blender <blender> tests/check_moveset_mirror_blender.py

The model folder is copied first, so the mod itself is never touched. Swing
bones the animation leaves unkeyed get synthetic keys so they are exercised.
Every mirrored bone must mirror the mesh deformation across the rest
symmetry plane, Trans included.
"""
from pathlib import Path
import os
import shutil
import tempfile

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text(encoding='utf-8').split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))
from mathutils import Matrix, Quaternion

model = importlib.import_module(MODULE + '.source.model.import_model')
anim = importlib.import_module(MODULE + '.source.anim.import_anim')
mirror = importlib.import_module(MODULE + '.source.anim.tools.mirror_animation')
flip = importlib.import_module(MODULE + '.source.anim.tools.anim_flip')

source = Path(os.environ['SUB_MIRROR_MODEL'])
animation = Path(os.environ['SUB_MIRROR_ANIM'])


class Reporter:
    def report(self, levels, message):
        print(levels, message, flush=True)


work = Path(tempfile.mkdtemp(prefix='sub_mirror_model_'))
shutil.copytree(source, work / 'model')
for obj in list(bpy.data.objects):
    bpy.data.objects.remove(obj, do_unlink=True)
props = bpy.context.scene.sub_scene_properties
props.model_import_folder_path = str(work / 'model')
model._assign_model_file_names(props, [p.name for p in (work / 'model').iterdir()])
assert model.import_model(Reporter(), bpy.context) == {'FINISHED'}
obj = next(o for o in bpy.context.scene.objects if o.type == 'ARMATURE')
bpy.context.view_layer.objects.active = obj
obj.select_set(True)
anim.import_animation_file(bpy.context, Reporter(), obj, str(animation), True, True, True, 1)
bpy.ops.object.mode_set(mode='POSE')
action = obj.animation_data.action
start, end = (int(round(v)) for v in action.frame_range)
frames = sorted({start, (start + end) // 3, 2 * (start + end) // 3, end})

animated = mirror._action_bone_names(action)
swing = [b for b in obj.pose.bones if b.name.startswith('S_')]
keyed_swing = [b.name for b in swing if b.name in animated]
for index, bone in enumerate(b for b in swing if b.name not in animated):
    bone.rotation_mode = 'QUATERNION'
    for k, frame in enumerate(frames):
        bone.rotation_quaternion = Quaternion((1, .05 * (index % 5) - .1, .04 * k + .02, .03 * (index % 3))).normalized()
        flip.keyframe_pose_bones([bone], frame)
animated = mirror._action_bone_names(action)

custom = set(flip.find_custom_mirror_bones(obj))
excluded = flip.collect_excluded_bone_names(obj, include_fingers=True)
custom_mirror = importlib.import_module(MODULE + '.source.anim.tools.mirror_custom_bones')
mirror_map = custom_mirror.control_mirror_map(obj, action)
print('FLIP PRC', custom_mirror.flip_prc_path(obj, action))
pairs = [(n, t) for n, t in mirror_map.items()
         if (n in animated or t in animated) and n not in excluded - custom]
X = Matrix.Diagonal((-1, 1, 1, 1))
# Off-centre bones with no counterpart are mirrored in place (they keep their
# side); a mesh-mirror check cannot apply to them.
in_place = sorted(n for n, t in mirror_map.items()
                  if n == t and n in custom and n in animated
                  and ((X.to_3x3() @ obj.data.bones[n].head_local) - obj.data.bones[n].head_local).length
                  > max(1e-3, 0.02 * obj.data.bones[n].length))
pairs = [(n, t) for n, t in pairs if n not in in_place]
unpaired = sorted(n for n in custom if mirror_map.get(n, n) == n and n[-1:] in 'LR' and n in animated)

before = {}
for frame in frames:
    bpy.context.scene.frame_set(frame)
    before[frame] = {p.name: p.matrix.copy() for p in obj.pose.bones}
assert mirror.apply_mirror_to_action(bpy.context, obj, action, 'Y', include_fingers=True)

worst, bad = {}, []
for frame in frames:
    bpy.context.scene.frame_set(frame)
    for src, dst in pairs:
        kind = ('swing' if src.startswith('S_') else 'extra') if src in custom else 'body'
        expected = (X @ before[frame][src] @ obj.data.bones[src].matrix_local.inverted()
                    @ X @ obj.data.bones[dst].matrix_local)
        got = obj.pose.bones[dst].matrix
        error = max((got.translation - expected.translation).length,
                    max(abs(got[r][c] - expected[r][c]) for r in range(3) for c in range(3)))
        worst[kind] = max(worst.get(kind, (0, None)), (error, (frame, src, dst)))
        if error > 1e-3:
            bad.append((round(error, 4), frame, src, dst))
print('MODEL', source)
print('ANIM', animation.name, 'frames', frames)
print('SWING', len(swing), 'keyed by the animation', len(keyed_swing))
print('EXTRA', sorted(n for n in custom if not n.startswith('S_'))[:60])
print('UNPAIRED L/R-looking extras', unpaired)
print('IN PLACE (no counterpart)', len(in_place), in_place[:12])
print('PAIRED BY POSITION', sorted((n, t) for n, t in mirror_map.items()
                                  if n < t and flip.create_mirror_map(obj.pose.bones.keys()).get(n, n) == n))
print('WORST', worst)
for row in sorted(bad, reverse=True)[:25]:
    print('BAD', row)
print('MOVESET MIRROR CHECK DONE')
