"""Live native swing physics simulation on the evaluated Blender pose."""
from contextlib import contextmanager
import math
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

import bpy
from bpy.app.handlers import persistent
from bpy.props import BoolProperty, EnumProperty, FloatVectorProperty, StringProperty
from mathutils import Matrix

from . import live_overlay, swing_native
from .swing_motion import motion_source


_TAG = 'sub_live_swing_preview'
_CONSTRAINT = 'SUB Live Swing'
_STATES = {}
_busy = False
_sampling = False
_suspended = 0
_draw_handler = None
_CONFIG_FIELDS = ('swing_bone_chains', 'spheres', 'ovals', 'ellipsoids', 'capsules',
                  'planes', 'connections')


def _fields(group):
    """Read only exported data. UI selections and overlay object pointers are irrelevant."""
    values = []
    for prop in group.bl_rna.properties:
        name = prop.identifier
        if name == 'rna_type' or prop.type == 'POINTER' or name.startswith('active_'):
            continue
        value = getattr(group, name)
        if prop.type == 'COLLECTION':
            value = tuple(_fields(item) for item in value)
        elif getattr(prop, 'is_array', False):
            value = tuple(value)
        values.append(value)
    return tuple(values)


def _flatten(matrix):
    return [component for column in matrix.col for component in column]


def _skeleton(armature):
    from ..viewport import smash_viewport as vp
    # Use the same bone basis as Smash Viewport. The source file's inverse bind
    # correction is only for skinning meshes loaded from disk.
    bones = [bone for bone in armature.data.bones if not bone.name.startswith('BL_')]
    names = tuple(bone.name for bone in bones)
    indices = {name: index for index, name in enumerate(names)}
    rest = {bone.name: vp._Z_UP_TO_Y_UP @ bone.matrix_local @ vp._Y_MAJOR_TO_X_MAJOR for bone in bones}
    definition = []
    for bone in bones:
        parent = bone.parent
        while parent and parent.name not in indices:
            parent = parent.parent
        transform = rest[bone.name]
        if parent:
            transform = rest[parent.name].inverted() @ transform
        definition.append(dict(name=bone.name, parent_index=indices[parent.name] if parent else None,
                               transform=_flatten(transform)))
    return names, definition


def _configuration(armature):
    data = armature.data.sub_swing_data
    return tuple(tuple(_fields(row) for row in getattr(data, field)) for field in _CONFIG_FIELDS)


def _source_file(armature):
    if armature.sub_live_swing_source != 'FILE':
        return None
    path = armature.sub_live_swing_prc
    if not path:
        raise swing_native.SwingPhysicsError('Choose a Swing PRC to preview')
    return Path(bpy.path.abspath(path))


def _create_session(armature, definition, blend, path):
    if path is not None:
        return swing_native.Session(definition, path.read_bytes(), blend)
    from .operators import build_swing_prc
    with TemporaryDirectory(prefix='sub-live-swing-') as folder:
        path = Path(folder) / 'swing.prc'
        build_swing_prc(armature.data).save(str(path))
        return swing_native.Session(definition, path.read_bytes(), blend)


def _animated(context, armature, names):
    from ..viewport import smash_viewport as vp
    evaluated = armature.evaluated_get(context.evaluated_depsgraph_get())
    indices = {bone.name: i for i, bone in enumerate(evaluated.pose.bones)}
    matrices = vp.smash_bone_matrices(evaluated.pose, evaluated.matrix_world)
    return matrices[[indices[name] for name in names]]


def _collection(scene):
    collection = next((child for child in scene.collection.children if child.get(_TAG)), None)
    if collection is None:
        collection = bpy.data.collections.new('Live Swing Preview')
        collection[_TAG] = True
        scene.collection.children.link(collection)
    return collection


def _helper(collection, view_layer, name, bone):
    target = bpy.data.objects.new(name, None)
    target[_TAG] = bone
    target.hide_select = target.hide_render = True
    collection.objects.link(target)
    target.hide_set(True, view_layer=view_layer)
    return target


class _State:
    def __init__(self, scene, view_layer, armature):
        self.scene = scene
        self.view_layer = view_layer
        self.armature = armature
        self.session = None
        self.targets = {}
        self.root = None
        self.names = ()
        self.configuration = None
        self.blend = None
        self.animation = None
        self.previous = None
        self.fraction = 0.
        self.held_frame_time = None
        self.status = {}
        self.error = ''
        self.binding_error = ''
        self.attempted = None
        self.dirty = True
        self.animation_dirty = False
        self.last_check = float('-inf')
        self.overlay = None
        self.wire = []
        self.collider_names = ()
        self.hidden_colliders = set()
        self.path = None

    def detach(self):
        for constraint, target in self.targets.values():
            try:
                owner = next((bone for bone in self.armature.pose.bones
                              if bone.constraints.get(constraint.name) == constraint), None)
                if owner is not None:
                    owner.constraints.remove(constraint)
            except (ReferenceError, RuntimeError):
                pass
            try:
                bpy.data.objects.remove(target, do_unlink=True)
            except (ReferenceError, RuntimeError):
                pass
        self.targets.clear()
        if self.root is not None:
            try:
                bpy.data.objects.remove(self.root, do_unlink=True)
            except ReferenceError:
                pass
            self.root = None
        self.wire = []
        self.dirty = True
        _remove_empty_collections()

    def close(self):
        self.detach()
        if self.overlay is not None:
            layer, hidden = self.overlay
            try:
                layer.hide_viewport = hidden
            except ReferenceError:
                pass
        if self.session is not None:
            self.session.close()
            self.session = None

    def bind(self, context, names, definition, configuration, blend, path, motion, frame, duration):
        session = _create_session(self.armature, definition, blend, path)
        try:
            with _without_outputs(context, (self,)):
                pose = _animated(context, self.armature, names)
                session.sample(pose, frame, duration, motion)
        except Exception:
            session.close()
            raise
        if self.session is not None:
            self.session.close()
        self.session = session
        self.names = names
        self.configuration = configuration
        self.blend = blend
        if self.path != path:
            self.hidden_colliders.clear()
            self.collider_names = ()
            self.path = path
        self.previous = None
        self.status = {}
        self.dirty = True

    def sync_overlays(self, view_layer):
        if self.overlay is None:
            def find(layer):
                if layer.collection.sub_swing_collection_props.linked_object == self.armature:
                    return layer
                return next((result for child in layer.children if (result := find(child))), None)

            layer = find(view_layer.layer_collection)
            if layer is not None:
                self.overlay = layer, layer.hide_viewport
        if self.overlay is not None:
            try:
                hidden = (not self.armature.sub_live_swing_show_collisions
                          or self.path is not None)
                if self.overlay[0].hide_viewport != hidden:
                    self.overlay[0].hide_viewport = hidden
            except ReferenceError:
                self.overlay = None

    def apply(self, context, matrices):
        from ..viewport import smash_viewport as vp
        wanted = tuple(self.names[index] for index in self.status['overrides'])
        if wanted != tuple(self.targets):
            self.detach()
            if wanted:
                collection = _collection(self.scene)
                self.root = _helper(collection, context.view_layer, 'Live Swing Pose', '')
                for name in wanted:
                    target = _helper(collection, context.view_layer, 'Swing ' + name, name)
                    target.parent = self.root
                    constraint = self.armature.pose.bones[name].constraints.new('COPY_TRANSFORMS')
                    constraint.name = _CONSTRAINT
                    constraint.target = target
                    constraint.owner_space = constraint.target_space = 'WORLD'
                    constraint.remove_target_shear = False
                    self.targets[name] = (constraint, target)
        for index, (_, target) in zip(self.status['overrides'], self.targets.values()):
            matrix = Matrix(matrices[index].reshape((4, 4))).transposed()
            # Setting matrix_world decomposes it to LRS and loses shear. The
            # hidden identity parent lets us store the exact affine matrix.
            target.matrix_parent_inverse = vp._Y_UP_TO_Z_UP @ matrix @ vp._X_MAJOR_TO_Y_MAJOR
        if self.targets:
            context.view_layer.update()
            vp.invalidate_animation_state(redraw=True)


def _remove_empty_collections():
    for collection in tuple(getattr(bpy.data, 'collections', ())):
        if collection.get(_TAG) and not collection.objects:
            bpy.data.collections.remove(collection)


@contextmanager
def _without_outputs(context, states):
    previous = [(constraint, constraint.mute) for state in states
                for constraint, _ in state.targets.values()]
    for constraint, _ in previous:
        constraint.mute = True
    if previous:
        context.view_layer.update()
    try:
        yield
    finally:
        for constraint, muted in previous:
            try:
                constraint.mute = muted
            except ReferenceError:
                pass


@contextmanager
def suspend(armature=None):
    """Sample original animation during export without advancing the preview."""
    global _suspended
    _suspended += 1
    try:
        states = [state for state in _STATES.values() if state.targets
                  and (armature is None or state.armature == armature)]
        for state in states:
            state.detach()
        if states and bpy.context.view_layer is not None:
            bpy.context.view_layer.update()
        yield
    finally:
        _suspended -= 1


def _playback_range(scene):
    if scene.use_preview_range:
        return scene.frame_preview_start, scene.frame_preview_end
    return scene.frame_start, scene.frame_end


def _clock(scene, previous, target, playing, fraction, held_seconds=0.):
    """Return 60 Hz scene-frame samples, interpolation, and seek/reset state."""
    if previous is None:
        return [], 0., True
    delta = target - previous
    held = abs(delta) < 1e-8
    if held and not held_seconds:
        return [], fraction, False
    if not playing:
        return [], 0., True
    fps = scene.render.fps / scene.render.fps_base
    interval = fps / 60.
    start, end = _playback_range(scene)
    length = end - start + 1
    # Only a backwards jump across the playback range is a forward loop.
    jump = max(1, scene.frame_step)
    wrap = delta < 0 and previous >= end - jump + 1 and target <= start + jump - 1
    if wrap:
        delta += length
    ticks = held_seconds * 60. if held else delta / interval
    if ticks < 0 or ticks > 15:
        return [], 0., True
    total = fraction + ticks
    count = math.floor(total + 1e-7)
    fraction = max(0., total - count)
    if held:
        return [target] * count, fraction, False
    samples = [target - (fraction + i) * interval for i in range(count - 1, -1, -1)]
    if wrap:
        samples = [start + (sample - start) % length for sample in samples]
    return samples, fraction, False


def _set_frame(scene, frame):
    integer = math.floor(frame)
    scene.frame_set(integer, subframe=frame - integer)


def is_sampling():
    return _sampling


def _advance(context, state, *, playing=False, command=''):
    global _sampling
    armature = state.armature
    scene = context.scene
    frame = float(scene.frame_current) + float(scene.frame_subframe)
    now = monotonic()
    paused = armature.sub_live_swing_paused
    start, end = _playback_range(scene)
    # A one-frame loop plays without changing Blender's frame number.
    held_seconds = 0.
    if playing and not paused and start == end == frame:
        if state.held_frame_time is not None:
            held_seconds = now - state.held_frame_time
        state.held_frame_time = now
    else:
        state.held_frame_time = None
    same_frame = not command and not state.dirty and state.previous == frame and not held_seconds
    if same_frame and now - state.last_check < .25:
        return
    path = _source_file(armature)
    motion, blend, animation, clip_frame, duration = motion_source(scene, armature, path)
    if command == 'RESET' or state.session is None or blend != state.blend or now - state.last_check >= .25:
        state.last_check = now
        names, definition = _skeleton(armature)
        if path is None:
            settings = _configuration(armature)
        else:
            stat = path.stat()
            settings = (str(path), stat.st_mtime_ns, stat.st_size)
        config = (definition, settings)
        if state.session is None or config != state.configuration or blend != state.blend or command == 'RESET':
            attempt = (config, blend)
            if command == 'RESET' or state.attempted != attempt or state.session is None:
                state.attempted = attempt
                try:
                    state.bind(context, names, definition, config, blend, path, motion,
                               clip_frame(frame), duration)
                    state.binding_error = ''
                except (OSError, RuntimeError, ValueError) as error:
                    if state.session is None or state.configuration[0] != definition:
                        raise
                    state.binding_error = str(error)
            elif state.binding_error and state.configuration[0] != definition:
                raise swing_native.SwingPhysicsError(state.binding_error)
        elif state.binding_error:
            state.binding_error = ''

    state.sync_overlays(context.view_layer)
    if same_frame and not state.dirty and state.previous == frame and state.animation == animation:
        return

    frames, fraction, reset = _clock(scene, state.previous, frame, playing, state.fraction, held_seconds)
    if state.animation != animation or state.animation_dirty:
        frames, fraction, reset = [], 0., True
    if paused:
        frames = []
        if not reset:
            fraction = state.fraction
    state.animation = animation
    state.previous = frame
    state.fraction = fraction
    x, y, z = armature.sub_live_swing_wind
    # Blender is Z-up; Smash game space and the solver use Y-up axes.
    wind = (x, z, -y) if armature.sub_live_swing_wind_axes == 'BLENDER' else (x, y, z)

    def sample(at, animated, mode):
        state.session.sample(animated, clip_frame(at), duration, motion, mode, wind)

    with _without_outputs(context, (state,)):
        if frames:
            original = (scene.frame_current, scene.frame_subframe)
            _sampling = True
            try:
                for at in frames:
                    if abs(at - scene.frame_current - scene.frame_subframe) > 1e-7:
                        _set_frame(scene, at)
                    sample(at, _animated(context, armature, state.names), swing_native.STEP)
            finally:
                try:
                    if original != (scene.frame_current, scene.frame_subframe):
                        scene.frame_set(original[0], subframe=original[1])
                finally:
                    _sampling = False
        animated = _animated(context, armature, state.names)
        sample(frame, animated, swing_native.SEEK if reset else swing_native.REFRESH)
        if command == 'STEP':
            sample(frame, animated, swing_native.SINGLE_STEP)
        state.status = state.session.status()
        alpha = 1. if armature.sub_live_swing_whole_frames else fraction
        matrices = state.session.pose(animated, alpha, paused)
    state.apply(context, matrices)
    if state.path is not None and armature.sub_live_swing_show_collisions:
        colliders = state.session.colliders(matrices)
        state.collider_names = tuple(dict.fromkeys(row[0] for row in colliders))
        state.wire = live_overlay.vertices(row[1:] for row in colliders if row[0] not in state.hidden_colliders)
    else:
        state.wire = []
    state.dirty = False
    state.animation_dirty = False
    state.error = ''


def _state(context, armature):
    key = armature.as_pointer()
    state = _STATES.get(key)
    if state and (state.scene != context.scene or state.view_layer != context.view_layer):
        _STATES.pop(key).close()
    if key not in _STATES:
        _STATES[key] = _State(context.scene, context.view_layer, armature)
    return _STATES[key]


def _update(context, state, **options):
    try:
        _advance(context, state, **options)
    except (OSError, ValueError, RuntimeError, ReferenceError, KeyError) as error:
        state.error = str(error)
        state.detach()
        state.previous = None


def _playback_active(context):
    return bool(context.screen and context.screen.is_animation_playing)


def _timer():
    global _busy
    if _busy or _suspended or bpy.app.is_job_running('RENDER'):
        return .05
    context = bpy.context
    scene = context.scene
    if scene is None or context.view_layer is None:
        return .2
    enabled = {obj.as_pointer(): obj for obj in scene.objects
               if obj.type == 'ARMATURE' and obj.sub_live_swing_enabled
               and obj.mode != 'EDIT' and obj.data.pose_position != 'REST'
               and obj.name in context.view_layer.objects and obj.is_editable and obj.data.is_editable}
    _busy = True
    try:
        for key, state in list(_STATES.items()):
            if key not in enabled or state.scene != scene or state.view_layer != context.view_layer:
                _STATES.pop(key).close()
        playing = _playback_active(context)
        for armature in enabled.values():
            _update(context, _state(context, armature), playing=playing)
    finally:
        _busy = False
    return 1. / 60. if enabled else .2


@persistent
def _frame_changed(scene, _depsgraph=None):
    if _STATES and not _sampling and scene == bpy.context.scene:
        _timer()


def _clear():
    for state in tuple(_STATES.values()):
        state.close()
    _STATES.clear()


@persistent
def _save_pre(_):
    for state in _STATES.values():
        state.detach()
        if state.overlay is not None:
            layer, hidden = state.overlay
            try:
                layer.hide_viewport = hidden
            except ReferenceError:
                pass


@persistent
def _reload_pre(_):
    _clear()


@persistent
def _reload_post(_):
    # Undo and older in-memory Blender snapshots can reintroduce temporary IDs.
    for obj in tuple(bpy.data.objects):
        if obj.type == 'ARMATURE':
            for bone in obj.pose.bones:
                for constraint in list(bone.constraints):
                    if constraint.name.startswith(_CONSTRAINT) and getattr(constraint, 'target', None) is not None:
                        if constraint.target.get(_TAG) is not None:
                            bone.constraints.remove(constraint)
    for obj in tuple(bpy.data.objects):
        if obj.get(_TAG) is not None:
            bpy.data.objects.remove(obj, do_unlink=True)
    _remove_empty_collections()


def _enable_changed(armature, _context):
    if not armature.sub_live_swing_enabled:
        state = _STATES.pop(armature.as_pointer(), None)
        if state:
            state.close()


def _settings_changed(armature, _context):
    state = _STATES.get(armature.as_pointer())
    if state:
        state.dirty = True


@persistent
def _mark_dirty(_scene, depsgraph):
    if _busy or _suspended or not _STATES:
        return
    for update in depsgraph.updates:
        data = update.id.original
        if isinstance(data, bpy.types.Object):
            state = _STATES.get(data.as_pointer())
            if state:
                state.dirty = True
        elif isinstance(data, (bpy.types.Action, bpy.types.Armature)):
            for state in _STATES.values():
                try:
                    affects_pose = isinstance(data, bpy.types.Action) or state.armature.data == data
                except ReferenceError:
                    continue
                if affects_pose:
                    state.dirty = True
                    if isinstance(data, bpy.types.Action):
                        state.animation_dirty = True


def _draw_collisions():
    context = bpy.context
    if not context.space_data.overlay.show_overlays:
        return
    coordinates = []
    for state in _STATES.values():
        if state.scene != context.scene or not state.wire:
            continue
        try:
            if state.armature.visible_get(view_layer=context.view_layer, viewport=context.space_data):
                coordinates.extend(state.wire)
        except ReferenceError:
            continue
    if coordinates:
        live_overlay.draw(coordinates)


class SUB_OP_live_swing_command(bpy.types.Operator):
    bl_idname = 'sub.live_swing_command'
    bl_label = 'Live Swing Physics'
    bl_description = 'Reset the swing simulation or advance one 60 Hz step at the current pose'
    bl_options = {'INTERNAL'}

    command: EnumProperty(items=(('RESET', 'Reset', ''), ('STEP', 'Step 1/60', '')))

    @classmethod
    def poll(cls, context):
        obj = context.object
        return bool(obj and obj.type == 'ARMATURE' and obj.sub_live_swing_enabled
                    and obj.mode != 'EDIT' and obj.data.pose_position != 'REST')

    def execute(self, context):
        global _busy
        state = _state(context, context.object)
        _busy = True
        try:
            _update(context, state, command=self.command)
        finally:
            _busy = False
        if state.error or state.binding_error:
            self.report({'WARNING'}, state.error or state.binding_error)
            return {'CANCELLED'}
        return {'FINISHED'}


class SUB_OP_live_swing_collider_visibility(bpy.types.Operator):
    bl_idname = 'sub.live_swing_collider_visibility'
    bl_label = 'Toggle Swing Collider'
    bl_options = {'INTERNAL'}

    collider: StringProperty()

    def execute(self, context):
        armature = context.object
        state = _STATES.get(armature.as_pointer()) if armature else None
        if state is None or self.collider not in state.collider_names:
            return {'CANCELLED'}
        state.hidden_colliders.symmetric_difference_update((self.collider,))
        state.dirty = True
        return {'FINISHED'}


def draw(layout, context):
    armature = context.object
    box = layout.box()
    box.prop(armature, 'sub_live_swing_enabled')
    if not armature.sub_live_swing_enabled:
        return
    box.prop(armature, 'sub_live_swing_source')
    if armature.sub_live_swing_source == 'FILE':
        box.prop(armature, 'sub_live_swing_prc')
    row = box.row(align=True)
    row.prop(armature, 'sub_live_swing_paused', toggle=True)
    row.operator(SUB_OP_live_swing_command.bl_idname, text='Reset').command = 'RESET'
    row.operator(SUB_OP_live_swing_command.bl_idname, text='Step 1/60 s').command = 'STEP'
    box.prop(armature, 'sub_live_swing_wind_axes')
    box.prop(armature, 'sub_live_swing_wind')
    box.prop(armature, 'sub_live_swing_show_collisions')
    box.prop(armature, 'sub_live_swing_whole_frames')
    state = _STATES.get(armature.as_pointer())
    if state:
        if armature.sub_live_swing_show_collisions and state.collider_names and state.path is not None:
            expanded = armature.sub_live_swing_collider_list
            box.prop(armature, 'sub_live_swing_collider_list', icon='TRIA_DOWN' if expanded else 'TRIA_RIGHT',
                     emboss=False)
            if expanded:
                from ...dependencies import pyprc
                for name in state.collider_names:
                    icon = 'HIDE_ON' if name in state.hidden_colliders else 'HIDE_OFF'
                    label = str(pyprc.hash(int(name, 16))) or name
                    box.operator(SUB_OP_live_swing_collider_visibility.bl_idname, text=label,
                                 icon=icon, emboss=False).collider = name
        if state.error:
            box.label(text=state.error, icon='ERROR')
        elif state.binding_error:
            box.label(text='Using the previous swing source. ' + state.binding_error, icon='ERROR')
        for warning in state.status.get('warnings', ()):
            box.label(text=warning, icon='INFO')


_HANDLERS = (('save_pre', _save_pre), ('load_pre', _reload_pre), ('load_post', _reload_post),
             ('undo_pre', _reload_pre), ('undo_post', _reload_post),
             ('redo_pre', _reload_pre), ('redo_post', _reload_post),
             ('depsgraph_update_post', _mark_dirty), ('frame_change_post', _frame_changed))


def register():
    global _draw_handler
    bpy.utils.register_class(SUB_OP_live_swing_command)
    bpy.utils.register_class(SUB_OP_live_swing_collider_visibility)
    bpy.types.Object.sub_live_swing_enabled = BoolProperty(
        name='Live Swing Physics', description='Preview the armature’s swing simulation during playback',
        update=_enable_changed)
    bpy.types.Object.sub_live_swing_paused = BoolProperty(
        name='Pause Physics', description='Freeze swing dynamics while animation continues',
        update=_settings_changed)
    bpy.types.Object.sub_live_swing_wind = FloatVectorProperty(
        name='Wind', description='Preview wind force in the selected world axes',
        size=3, subtype='XYZ', update=_settings_changed)
    bpy.types.Object.sub_live_swing_wind_axes = EnumProperty(
        name='Wind Axes',
        items=(('BLENDER', 'Blender', 'Use Blender world axes with Z up'),
               ('GAME', 'Smash (Y-Up)', 'Enter wind XYZ values in Smash game-space axes with Y up')),
        default='BLENDER', update=_settings_changed)
    bpy.types.Object.sub_live_swing_show_collisions = BoolProperty(
        name='Show Collisions', description='Show the swing collision overlays during live preview',
        update=_settings_changed)
    bpy.types.Object.sub_live_swing_whole_frames = BoolProperty(
        name='Whole Frames', description='Display complete physics steps without interpolation',
        update=_settings_changed)
    bpy.types.Object.sub_live_swing_source = EnumProperty(
        name='Source', items=(('RIG', 'Editable Swing Data', 'Preview the armature’s swing settings'),
                              ('FILE', 'Swing PRC File', 'Preview a Swing PRC without changing the armature’s swing settings')),
        update=_settings_changed)
    bpy.types.Object.sub_live_swing_prc = StringProperty(
        name='Swing PRC', subtype='FILE_PATH', update=_settings_changed)
    bpy.types.Object.sub_live_swing_collider_list = BoolProperty(name='Collision Shapes')
    for name, handler in _HANDLERS:
        getattr(bpy.app.handlers, name).append(handler)
    bpy.app.timers.register(_timer, first_interval=.2, persistent=True)
    if not bpy.app.background:
        _draw_handler = bpy.types.SpaceView3D.draw_handler_add(_draw_collisions, (), 'WINDOW', 'POST_VIEW')


def unregister():
    global _draw_handler
    if _draw_handler is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_draw_handler, 'WINDOW')
        _draw_handler = None
    if bpy.app.timers.is_registered(_timer):
        bpy.app.timers.unregister(_timer)
    _clear()
    for name, handler in _HANDLERS:
        handlers = getattr(bpy.app.handlers, name)
        if handler in handlers:
            handlers.remove(handler)
    for name in ('sub_live_swing_collider_list', 'sub_live_swing_prc', 'sub_live_swing_source', 'sub_live_swing_whole_frames',
                 'sub_live_swing_show_collisions', 'sub_live_swing_wind_axes', 'sub_live_swing_wind',
                 'sub_live_swing_paused', 'sub_live_swing_enabled'):
        if hasattr(bpy.types.Object, name):
            delattr(bpy.types.Object, name)
    if SUB_OP_live_swing_command.is_registered:
        bpy.utils.unregister_class(SUB_OP_live_swing_command)
    if SUB_OP_live_swing_collider_visibility.is_registered:
        bpy.utils.unregister_class(SUB_OP_live_swing_collider_visibility)
