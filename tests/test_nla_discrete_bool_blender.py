"""Pin how Blender's NLA blends boolean channels.

Blender does NOT treat bools as discrete in the NLA: it blends them as numbers
and truncates. Add/Subtract strips never change a bool, and a Replace strip at
partial influence lets False win. Companion visibility layers therefore use a
Replace strip whose influence is snapped to 0 or 1 (see data_layers.py).

blender --background --factory-startup --python-exit-code 1 --python tests/test_nla_discrete_bool_blender.py
"""
import bpy


class Probe(bpy.types.PropertyGroup):
    flag: bpy.props.BoolProperty()
    amount: bpy.props.FloatProperty()


bpy.utils.register_class(Probe)
bpy.types.Object.nla_probe = bpy.props.PointerProperty(type=Probe)

obj = bpy.data.objects.new('probe', None)
bpy.context.scene.collection.objects.link(obj)
anim = obj.animation_data_create()


def action(name, flag, amount):
    act = bpy.data.actions.new(name)
    obj.animation_data.action = act
    obj.nla_probe.flag = flag
    obj.nla_probe.amount = amount
    obj.keyframe_insert('nla_probe.flag', frame=1)
    obj.keyframe_insert('nla_probe.amount', frame=1)
    obj.animation_data.action = None
    return act


base = action('base', True, 1.0)
upper = action('upper', False, 10.0)
for name, act in (('base', base), ('upper', upper)):
    track = anim.nla_tracks.new()
    track.name = name
    track.strips.new(name, 1, act)
upper_strip = anim.nla_tracks['upper'].strips[0]
upper_strip.use_animated_influence = True
anim.use_nla = True

results = {}
for blend in ('REPLACE', 'ADD', 'SUBTRACT', 'MULTIPLY', 'COMBINE'):
    upper_strip.blend_type = blend
    for influence in (0.0, 0.4, 0.5, 0.6, 1.0):
        upper_strip.influence = influence
        upper_strip.keyframe_insert('influence', frame=1)
        bpy.context.scene.frame_set(1)
        results[(blend, influence)] = (obj.nla_probe.flag, obj.nla_probe.amount)

for key, value in sorted(results.items()):
    print('NLA_BOOL', bpy.app.version_string, key, value)

# Add/Subtract never change a bool: True + 0 and True - 0 stay True.
for blend in ('ADD', 'SUBTRACT', 'COMBINE'):
    for influence in (0.4, 0.6, 1.0):
        assert results[(blend, influence)][0] is True, (blend, influence, results[(blend, influence)])
# Replace is a numeric lerp then truncation: an upper False wins at any influence > 0.
assert results[('REPLACE', 0.0)][0] is True
for influence in (0.4, 0.6, 1.0):
    assert results[('REPLACE', influence)][0] is False, (influence, results[('REPLACE', influence)])

# The snapped Replace strip used for visibility layers overrides only at full influence.
upper_strip.blend_type = 'REPLACE'
obj.nla_probe.flag = True
for influence, expected in ((0.0, True), (1.0, False)):
    upper_strip.influence = influence
    upper_strip.keyframe_insert('influence', frame=1)
    bpy.context.scene.frame_set(1)
    assert obj.nla_probe.flag is expected, (influence, obj.nla_probe.flag)
# Float channels do blend, so Add really is additive for material values.
assert abs(results[('ADD', 1.0)][1] - 11.0) < 1e-5, results[('ADD', 1.0)]
print('NLA bool blending pinned: OK')
