"""Layered (NLA) animations export the evaluated stack, with analytic expectations.

No Animation Layers needed: its layers are plain NLA tracks, built directly here.
Base: Root x = f/10, Arm z-rot = f deg, Tail y-scale = 1 + f/100,
CustomVector31.x = f/10, EyeL visible while f < 8.
"""
from pathlib import Path
import importlib
import math
import sys
import tempfile

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text().split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'helpers'))
import anim_layers_fixture as F

export = importlib.import_module(MODULE + '.source.anim.export_anim')
smash_transform = export.get_smash_transform
scene = bpy.context.scene
TOL = 1e-4
DEG_TOL = 0.5


def to_nla(id_data, name='base'):
    anim = id_data.animation_data
    action = anim.action
    anim.action = None
    track = anim.nla_tracks.new()
    track.name = name
    track.strips.new(name, 1, action)
    anim.use_nla = True
    return track


def add_layer(id_data, name, blend, key):
    """New track above the others holding an action keyed by key(id_data)."""
    anim = id_data.animation_data
    action = bpy.data.actions.new(name)
    anim.action = action
    key(id_data)
    anim.action = None
    track = anim.nla_tracks.new()
    track.name = name
    strip = track.strips.new(name, 1, action)
    strip.blend_type = blend
    return track


def export_and_read(arma, folder, name):
    path = Path(folder) / f'{name}.nuanmb'
    report = F.reporter()
    export.export_model_anim_fast(bpy.context, report, arma, str(path), True, True, True, 1, 10)
    return F.read_anim(path)


def root_x(anim):
    return [v.translation[0] for v in F.node_values(anim, 'Transform', 'Root')]


def arm_deg(anim):
    """Arm's animated z-rotation (degrees) recovered from the exported rotation.

    The exporter writes get_smash_transform(rest_rel @ basis); rest_rel comes
    from the armature data and the axis conversion is undone the same way, so
    the recovered angle is the combined animated rotation."""
    from mathutils import Matrix, Quaternion
    bone = arma.data.bones['Arm']
    rest = bone.parent.matrix_local.inverted() @ bone.matrix_local
    out = []
    for v in F.node_values(anim, 'Transform', 'Arm'):
        x, y, z, w = v.rotation
        exported = Quaternion((w, x, y, z))
        best = None
        for degrees in range(-180, 181):
            basis = Quaternion((0, 0, 1), math.radians(degrees)).to_matrix().to_4x4()
            q = smash_transform(rest @ basis).to_quaternion()
            if best is None or abs(q.dot(exported)) > best[0]:
                best = (abs(q.dot(exported)), degrees)
        out.append(best[1])
    return out


def close(values, expected, label, tol=TOL):
    assert len(values) == len(expected), (label, len(values), len(expected))
    for frame, (a, b) in enumerate(zip(values, expected), start=1):
        assert abs(a - b) < tol, (label, frame, a, b)


frames = list(F.FRAMES)
with tempfile.TemporaryDirectory() as folder:
    arma, base, sap = F.build_armature()
    to_nla(arma)
    # Plain NLA base only: still the base motion.
    anim = export_and_read(arma, folder, 'base_only')
    close(root_x(anim), [f / 10 for f in frames], 'base only root')

    # Add layer: Root x += 1.
    offset = add_layer(arma, 'offset', 'ADD', lambda a: F.key_bones(a, lambda f: 1.0, None, None))
    anim = export_and_read(arma, folder, 'add')
    close(root_x(anim), [f / 10 + 1 for f in frames], 'add root')
    close(arm_deg(anim), frames, 'add leaves arm', DEG_TOL)

    # Combine layer: Arm +10 deg (quaternion multiply).
    combine = add_layer(arma, 'combine', 'COMBINE', lambda a: F.key_bones(a, None, lambda f: 10, None))
    anim = export_and_read(arma, folder, 'combine')
    close(arm_deg(anim), [f + 10 for f in frames], 'combine arm', DEG_TOL)

    # Muted layer drops out; solo keeps only that track.
    offset.mute = True
    anim = export_and_read(arma, folder, 'muted')
    close(root_x(anim), [f / 10 for f in frames], 'muted root')
    offset.mute = False
    offset.is_solo = True
    anim = export_and_read(arma, folder, 'solo')
    close(root_x(anim), [1.0 for f in frames], 'solo root')
    close(arm_deg(anim), [0.0 for f in frames], 'solo arm', DEG_TOL)
    offset.is_solo = False

    # Animated influence 0 -> 1 over frames 1..10.
    strip = offset.strips[0]
    strip.use_animated_influence = True
    for frame, value in ((1, 0.0), (10, 1.0)):
        strip.influence = value
        strip.keyframe_insert('influence', frame=frame)
    for kp in strip.fcurves[0].keyframe_points:
        kp.interpolation = 'LINEAR'
    anim = export_and_read(arma, folder, 'influence')
    close(root_x(anim), [f / 10 + (f - 1) / 9 for f in frames], 'influence root')
    strip.use_animated_influence = False
    strip.influence = 1.0

    # Tweaking the base layer: layers above it still export.
    anim_data = arma.animation_data
    anim_data.nla_tracks.active = anim_data.nla_tracks['base']
    for t in anim_data.nla_tracks:
        t.select = t.name == 'base'
        t.strips[0].select = t.name == 'base'
    anim_data.use_tweak_mode = True
    assert anim_data.action == base
    anim = export_and_read(arma, folder, 'tweak')
    close(root_x(anim), [f / 10 + 1 for f in frames], 'tweak root')
    close(arm_deg(anim), [f + 10 for f in frames], 'tweak arm', DEG_TOL)
    assert anim_data.use_tweak_mode and anim_data.action == base, 'tweak mode restored'

    # Material/visibility layered on the armature data.
    anim_data.use_tweak_mode = False
    to_nla(arma.data, 'sap base')
    add_layer(arma.data, 'sap add', 'ADD', lambda a: F.key_sap(arma, None, lambda f: 0.5))
    vis_track = add_layer(arma.data, 'sap vis', 'REPLACE', lambda a: F.key_sap(arma, lambda f: f % 2 == 0, None))
    anim = export_and_read(arma, folder, 'sap')
    vectors = F.node_values(anim, 'Material', 'EyeL', 'CustomVector31')
    close([v[0] for v in vectors], [f / 10 + 0.5 for f in frames], 'material add')
    vis = F.node_values(anim, 'Visibility', 'EyeL', 'Visibility')
    assert list(vis) == [f % 2 == 0 for f in frames], list(vis)
    vis_track.mute = True
    anim = export_and_read(arma, folder, 'sap_vis_muted')
    vis = F.node_values(anim, 'Visibility', 'EyeL', 'Visibility')
    assert list(vis) == [f < 8 for f in frames], list(vis)

    # 3.5: scene state after export equals state before, also when export fails.
    anim_data.nla_tracks.active = anim_data.nla_tracks['offset']
    for t in anim_data.nla_tracks:
        t.select = t.name == 'offset'
        t.strips[0].select = t.name == 'offset'
    anim_data.use_tweak_mode = True
    scene.frame_set(3, subframe=0.5)

    def state():
        return (anim_data.use_tweak_mode, anim_data.action, anim_data.use_nla,
                [(t.name, t.mute, t.is_solo, t.strips[0].action, t.strips[0].blend_type, t.strips[0].influence)
                 for t in anim_data.nla_tracks],
                arma.data.animation_data.action, arma.data.animation_data.use_nla,
                [(t.name, t.mute) for t in arma.data.animation_data.nla_tracks],
                scene.frame_current, scene.frame_subframe, set(bpy.data.actions.keys()))

    before = state()
    export_and_read(arma, folder, 'restore')
    assert state() == before, (state(), before)
    original_save = export.save_ssbh_anim_data
    export.save_ssbh_anim_data = lambda *a, **k: (_ for _ in ()).throw(RuntimeError('boom'))
    try:
        export.export_model_anim_fast(bpy.context, F.reporter(), arma, str(Path(folder) / 'x.nuanmb'), True, True, True, 1, 10)
        raise AssertionError('export should have failed')
    except RuntimeError:
        pass
    finally:
        export.save_ssbh_anim_data = original_save
    assert state() == before, (state(), before)

    # 3.4: layered camera -- base move x = f/10, Add shake x += 0.25, lens layered +5.
    cam = F.build_camera()
    cam.data.sensor_fit = 'VERTICAL'
    to_nla(cam)
    to_nla(cam.data)
    def key_x(c):
        for f in frames:
            c.location.x = 0.25
            c.keyframe_insert('location', frame=f)
    add_layer(cam, 'shake', 'ADD', key_x)
    def key_lens(d):
        for f in frames:
            d.lens = 5
            d.keyframe_insert('lens', frame=f)
    add_layer(cam.data, 'zoom', 'ADD', key_lens)
    path = Path(folder) / 'cam.nuanmb'
    export.export_camera_anim(bpy.context, F.reporter(), cam, str(path), 1, 10)
    cam_anim = F.read_anim(path)
    xs = [v.translation[0] for v in F.node_values(cam_anim, 'Transform', 'gya_camera')]
    close(xs, [f / 10 + 0.25 for f in frames], 'camera shake x')
    fovs = F.node_values(cam_anim, 'Camera', 'gya_cameraShape', 'FieldOfView')
    probe = cam.data.copy()
    probe.animation_data_clear()
    expected = []
    for f in frames:
        probe.lens = 30 + f + 5
        expected.append(probe.angle_y)
    close(list(fovs), expected, 'camera lens layered', 1e-3)
    assert cam.animation_data.action is None and cam.animation_data.use_nla

# Object-level keys on an upper layer are reported, not silently dropped.
arma.animation_data.use_tweak_mode = False
obj_layer = add_layer(arma, 'object keys', 'ADD', lambda a: [a.keyframe_insert('location', frame=f) for f in (1, 10)])
report = F.reporter()
with tempfile.TemporaryDirectory() as folder:
    export.export_model_anim_fast(bpy.context, report, arma, str(Path(folder) / 'o.nuanmb'), True, False, False, 1, 10)
assert any('Object Mode' in message for _, message in report.messages), report.messages
obj_layer.mute = True

# 3.1: when the stack path is taken.
compat = importlib.import_module(MODULE + '.source.anim.layers.anim_layers_compat')
plain = bpy.data.objects.new('plain', None)
scene.collection.objects.link(plain)
assert not compat.needs_stack_eval(plain), 'no animation data'
plain.animation_data_create().action = bpy.data.actions.new('solo_action')
assert not compat.needs_stack_eval(plain), 'single action'
track = plain.animation_data.nla_tracks.new()
track.strips.new('s', 1, bpy.data.actions.new('strip_action'))
assert compat.needs_stack_eval(plain), 'one unmuted track'
track.mute = True
assert not compat.needs_stack_eval(plain), 'only muted tracks'
track.mute = False
plain.animation_data.use_nla = False
assert not compat.needs_stack_eval(plain), 'NLA disabled'
plain.animation_data.use_nla = True
plain.animation_data.nla_tracks.new().strips.new('t', 1, bpy.data.actions.new('strip_2'))
assert compat.needs_stack_eval(plain), 'two tracks'
print('anim layers stack export: OK')
