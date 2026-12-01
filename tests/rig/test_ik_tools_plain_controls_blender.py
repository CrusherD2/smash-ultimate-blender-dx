"""IK Tools always makes plain (octahedral, red) IK controls.

Even on an armature flagged as an Animation Rig (e.g. one that once had the
rig and still carries the flag), IK Tools must not apply rig widgets, a file
reload must not restyle them, and the IK/FK sync handler must not flag a
plain rig. Create Animation Rig / Add IK still convert them explicitly.
"""
from pathlib import Path
import importlib
import sys

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text().split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'helpers'))
import anim_layers_fixture as F

rig = importlib.import_module(MODULE + '.source.rig.create_animation_rig')
ik = importlib.import_module(MODULE + '.source.rig.ik.ik_channels')


def controls(obj):
    return [t for _, _, t, _ in ik.chains(obj)] + [p for _, _, _, p in ik.chains(obj)]


def plain(obj):
    return all(obj.pose.bones[n].custom_shape is None and obj.data.bones[n].color.palette == 'THEME01'
               and obj.data.bones[n].get(ik.PLAIN_CONTROL) for n in controls(obj))


# A fresh armature never becomes an Animation Rig through IK Tools.
fresh, _ = F.build_limb_armature('Fresh')
bpy.context.view_layer.objects.active = fresh
bpy.ops.object.mode_set(mode='POSE')
assert bpy.ops.sub.create_ik_bones('EXEC_DEFAULT', match_position=False) == {'FINISHED'}
rig._sync_ik_fk_visibility(bpy.context.scene)
assert not fresh.data.get(rig.ARMATURE_FLAG), 'IK Tools flagged the rig'
assert plain(fresh), [(n, fresh.pose.bones[n].custom_shape) for n in controls(fresh)]
bpy.ops.object.mode_set(mode='OBJECT')

# An armature still flagged as an Animation Rig gets plain controls too.
flagged, _ = F.build_limb_armature('Flagged')
flagged.data[rig.ARMATURE_FLAG] = True
bpy.context.view_layer.objects.active = flagged
bpy.ops.object.mode_set(mode='POSE')
assert bpy.ops.sub.create_arm_ik('EXEC_DEFAULT', match_position=False) == {'FINISHED'}
assert bpy.ops.sub.create_foot_ik('EXEC_DEFAULT', match_position=False) == {'FINISHED'}
assert plain(flagged), [(n, flagged.pose.bones[n].custom_shape) for n in controls(flagged)]
rig._pose_tool_load_post(None)  # what a file reload runs
assert plain(flagged), 'reload restyled plain IK Tools controls'

# The Animation Rig paths still convert them to rig widgets.
rig.finalize_ik_controls(flagged, bpy.context)
for n in controls(flagged):
    assert flagged.pose.bones[n].custom_shape is not None, n
    assert not flagged.data.bones[n].get(ik.PLAIN_CONTROL), n

# IK / FK section: IK|FK pairs with the current mode pressed, stretch controls.
extras = importlib.import_module(MODULE + '.source.rig.anim_rig_extras')
log = []
extras._draw_ik_fk_switch_rows(F.StubLayout(log), fresh)
modes = [(c[2]['text'], c[2]['depress']) for c in log
         if c[0] == 'operator' and c[1] and c[1][0] == 'sub.anim_rig_toggle_ik_fk']
assert modes == [('IK', True), ('FK', False)] * 3, modes
assert not any('Switch to' in str(c[2].get('text', '')) for c in log)
props = [(c[1][1], c[2].get('text')) for c in log if c[0] == 'prop' and len(c[1]) > 1]
assert ('sub_ik_progressive_scale_arms', 'Progressive Scale') in props, props
assert ('sub_ik_stretch_chain_legs', 'Chain') in props, props
assert ('sub_ik_arm_pull', 'Pull L') in props, props
print('ik tools plain controls: OK')
