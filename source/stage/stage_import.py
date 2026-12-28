"""Import a whole stage at once: models, the clips they play, lighting and textures.

Every model gets its own collection inside "Stage <name>". Models of an area that isn't
shown are only hidden, so changing the Look is quick and loses no edits.
"""
from __future__ import annotations

import os
import time
from pathlib import Path

import bpy
from bpy.props import BoolProperty, EnumProperty, StringProperty
from bpy.types import Operator

from ..core import game_files
from ..core.data_arc import has_files
from ..core.progress import BatchOperator, Progress
from . import cubemap, light_nuanmb, render_folder, render_param, shpcanim, stage_files, stage_names
from .viewport_look import GRID_OFF_KEY, SHPC_ROLE_KEY, SHPC_ROLES, shpc_role

STAGE_KEY = "sub_stage_root"
MODEL_KEY = "sub_stage_model_name"
GAME_FPS = 60
# The stage file that a light set or ambient grid was made from. Its source changes with an export.
FILE_KEY = "sub_stage_file"

_form_cache = ("", None)
_look_items = [("0", "Default", "", 0)]
_applying = False
_game_dump = ("", 0.0, (None, 0))  # setting, when to look again, (folder, changed)
_game_stages = (None, [("NONE", "Choose a Stage", "", 0)])
_last_custom_folder = ""

FORM_ITEMS = (
    ("normal", "Normal", "The stage with its platforms and hazards"),
    ("battle", "Battlefield / Omega", "The battle folder"),
)


# -- looks --------------------------------------------------------------------

def imported_form(ssp):
    """The files of the imported stage, or None when there is none or it was moved."""
    global _form_cache
    root = ssp.stage_root
    if _form_cache[0] != root:
        form = None
        if root:
            try:
                form = stage_files.find_form(root)
            except (OSError, ValueError):
                pass
        _form_cache = (root, form)
    return _form_cache[1]


def look_items(ssp):
    # Blender doesn't keep the strings of a dynamic enum alive, so they stay in the module.
    global _look_items
    form = imported_form(ssp)
    looks = form.looks if form is not None else []
    items = [(str(index), stage_files.look_label(form, look), "", index) for index, look in enumerate(looks)] \
        or [("0", "Default", "", 0)]
    if items != _look_items:
        _look_items = items
    return _look_items


def current_look(ssp):
    form = imported_form(ssp)
    if form is None or not form.looks:
        return ""
    index = int(ssp.stage_look or 0)
    return form.looks[index] if 0 <= index < len(form.looks) else form.looks[0]


def on_look_changed(ssp, context):
    if _applying:
        return
    form = imported_form(ssp)
    if form is not None:
        apply_look(context, form, current_look(ssp))


def _same_path(a, b):
    return os.path.normcase(os.path.normpath(str(a or ""))) == os.path.normcase(os.path.normpath(str(b or "")))


def _inside(path, folder):
    if not path or not folder:
        return False
    path, folder = (os.path.normcase(os.path.normpath(str(p))) for p in (path, folder))
    return path == folder or path.startswith(folder + os.sep)


def _stage_file(data):
    return data.get(FILE_KEY) or data.get("sub_stage_light_source") or data.get("sub_shpc_source")


def stage_collections(scene):
    return [child for child in scene.collection.children if child.get(STAGE_KEY)]


def _layer_collection(layer, collection):
    if layer.collection == collection:
        return layer
    for child in layer.children:
        found = _layer_collection(child, collection)
        if found is not None:
            return found
    return None


def _set_collection_shown(context, collection, shown):
    """The eye in the outliner, plus renders."""
    collection.hide_render = not shown
    layer = _layer_collection(context.view_layer.layer_collection, collection)
    if layer is not None:
        layer.hide_viewport = not shown


def show_models(context, form, look, first=False):
    """Show the models of a look. ``first`` also hides the ones that start hidden; later that is up to the user."""
    models = {model.name: model for model in form.models}
    for parent in stage_collections(context.scene):
        if not _same_path(parent[STAGE_KEY], form.root):
            continue
        for child in parent.children:
            model = models.get(child.get(MODEL_KEY))
            if model is None or (model.starts_hidden and not first):
                continue
            _set_collection_shown(context, child, form.model_shown(model, look))


def _stage_grids(scene, root):
    return [obj for obj in scene.objects if obj.type == "EMPTY" and obj.get(shpcanim.ROOT_MARKER)
            and _inside(_stage_file(obj), root)]


def _hide_grid(context, root):
    for collection in root.users_collection:
        _set_collection_shown(context, collection, False)


def _remove_grid(root):
    texts = [root.get(key) for key in (shpcanim.DATA_MARKER, shpcanim.BYTES_MARKER)]
    collections = [c for c in root.users_collection if c.name.startswith(shpcanim.COLLECTION_NAME)]
    for obj in (*root.children, root):
        mesh = obj.data
        bpy.data.objects.remove(obj, do_unlink=True)
        if mesh is not None and mesh.users == 0:
            bpy.data.meshes.remove(mesh)
    for name in texts:
        text = bpy.data.texts.get(name or "")
        if text is not None:
            bpy.data.texts.remove(text)
    for collection in collections:
        if not collection.all_objects:
            bpy.data.collections.remove(collection)


def _show_grids(context, form, look):
    """Swap the ambient light. Edited grids are kept for when their look comes back."""
    scene = context.scene
    wanted = {role: form.file_for(role, look) for role in SHPC_ROLES}
    for root in _stage_grids(scene, form.root):
        role = shpc_role(root)
        if wanted.get(role) is not None and _same_path(_stage_file(root), wanted[role]):
            if GRID_OFF_KEY in root:
                del root[GRID_OFF_KEY]
            wanted.pop(role)
        elif shpcanim.shpc_changed(root):
            root[GRID_OFF_KEY] = True
        else:
            _remove_grid(root)
    active, frame_end = context.view_layer.objects.active, scene.frame_end
    for role, path in wanted.items():
        if path is None:
            continue
        root, _shan = shpcanim.import_shpcanim(context, str(path))
        root[SHPC_ROLE_KEY] = role
        root[FILE_KEY] = str(path)
        root.select_set(False)
        _hide_grid(context, root)
    context.view_layer.objects.active = active
    scene.frame_end = frame_end


def apply_look(context, form, look):
    """Show another area, season or time of day of the imported stage."""
    ssp = context.scene.sub_scene_properties
    show_models(context, form, look)
    light = form.file_for("light", look)
    for collection in light_nuanmb.light_set_collections():
        if light is not None and _same_path(_stage_file(collection), light):
            light_nuanmb.set_active_light_set(context, collection)
            break
    _show_grids(context, form, look)
    cube = form.file_for("cubemap", look)
    # A cube map or parameters from somewhere else were picked by the user, so they stay.
    if cube is not None and not _same_path(cube, ssp.stage_cubemap_path) \
            and (not ssp.stage_cubemap_path or _inside(ssp.stage_cubemap_path, form.root)):
        cubemap.load_cubemap(context, cube)
    params, source = form.file_for("params", look), context.scene.sub_stage_render_params_source
    if params is not None and not _same_path(params, source) \
            and (not source or _inside(source, form.root)) and not render_param.render_params_changed(context):
        render_param.load_render_params(context, params)
    ssp.stage_param_path = str(form.file_for("stprm", look) or "")


# -- clips --------------------------------------------------------------------

def _loop_action(action, start, frames):
    """Make a clip repeat, as stage clips do: one more key that equals the first."""
    from ..anim.fcurve_compat import get_all_action_fcurves
    from ..viewport.smash_viewport import CLIP_DIGEST_KEY, LOOP_FRAMES_KEY, material_curves_digest
    from ..viewport.smash_vp_stage_play import CLIP_WHOLE_KEY, clip_digest
    action[LOOP_FRAMES_KEY] = int(frames)
    for curve in get_all_action_fcurves(action):
        keys = curve.keyframe_points
        if len(keys) < 2:
            continue
        first = keys[0].co[1]
        interpolation = keys[-1].interpolation
        keys.add(1)
        key = keys[-1]
        key.co = (start + frames, first)
        key.handle_left, key.handle_right = key.co, key.co
        key.interpolation = interpolation
        if curve.modifiers:
            continue
        curve.modifiers.new("CYCLES")
    action[CLIP_DIGEST_KEY] = material_curves_digest(action)
    action[CLIP_WHOLE_KEY] = clip_digest(action)


def _import_clip(context, armature, path):
    """Play ``path`` on a stage model. Returns its length in frames."""
    from ..anim.import_anim import import_model_anim
    scene = context.scene
    before = (scene.frame_start, scene.frame_end)
    try:
        import_model_anim(context, str(path), True, True, True, 1, armature_object=armature)
        frames = max(1, scene.frame_end - scene.frame_start + 1)
    finally:
        scene.frame_start, scene.frame_end = before
    actions = [getattr(owner.animation_data, "action", None) for owner in (armature, armature.data)]
    for action in {action for action in actions if action is not None}:
        _loop_action(action, 1, frames)
    return frames


# -- import -------------------------------------------------------------------

def _title(form):
    form_name = f" ({form.form_name})" if form.form_name else ""
    return f"Stage {form.stage_name}{form_name}"


def _import_model(context, model, parent):
    from ..model.import_model import import_model_folder_silent
    from ..viewport.smash_viewport import STAGE_MODEL_KEY
    collection = bpy.data.collections.new(model.name)
    collection[MODEL_KEY] = model.name
    parent.children.link(collection)
    armature, _meshes = import_model_folder_silent(
        context, model.folder, target_collection=collection, armature_name=model.name,
        skeleton_required=False)
    if armature is None:
        if not collection.all_objects:
            bpy.data.collections.remove(collection)
        raise ValueError("a model file is missing or can't be read")
    armature[STAGE_MODEL_KEY] = True
    return armature


def _exclude_models(context, parent, exclude):
    layer = _layer_collection(context.view_layer.layer_collection, parent)
    for child in layer.children if layer is not None else ():
        child.exclude = exclude


def _view_spaces(context):
    for window in context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == "VIEW_3D":
                yield area.spaces.active


def _stage_radius(armatures):
    from mathutils import Vector
    radius = 0.0
    for armature in armatures:
        for obj in armature.children:
            if obj.type == "MESH":
                for corner in obj.bound_box:
                    radius = max(radius, (obj.matrix_world @ Vector(corner)).length)
    return radius


def _fit_views(context, armatures, frame_stage):
    """Stages are far larger than Blender's default view distance."""
    from mathutils import Euler
    reach = min(max(_stage_radius(armatures) * 2.5, 20000.0), 1000000.0)
    for space in _view_spaces(context):
        space.clip_end = max(space.clip_end, reach)
        # Too close a start leaves no depth precision, and distant surfaces flicker.
        space.clip_start = max(space.clip_start, 1.0)
        view = space.region_3d
        if frame_stage and view is not None and view.view_perspective != "CAMERA":
            view.view_perspective = "PERSP"
            view.view_location = (0.0, 0.0, 20.0)
            view.view_distance = 230.0
            view.view_rotation = Euler((1.48, 0.0, 0.0)).to_quaternion()


def import_steps(context, folder, form_name="normal", motion=True, lighting=True, replace=True, modal=False):
    """Generator that imports a stage. Returns (StageForm, model count, problems), or None if stopped."""
    from ..viewport.smash_viewport import hold_model_loading
    if not (yield from _extract_steps(context, folder, form_name, modal)):
        return None
    with hold_model_loading():
        return (yield from _import_steps(context, folder, form_name, motion, lighting, replace, modal))


def _extract_steps(context, folder, form_name, modal):
    """Extract the stage first when it comes from a data.arc. False if stopped."""
    missing = [path for path in game_files.folders_below(Path(folder) / form_name)
               if not has_files(path)]
    if missing:
        with Progress(context, total=len(missing), label="Extracting from data.arc", modal=modal,
                      cancellable=True) as progress:
            for index, path in enumerate(missing):
                if not (yield from progress.before_item(index, path.name)):
                    return False
                game_files.fetch(path)
    return True


def _import_steps(context, folder, form_name, motion, lighting, replace, modal):
    global _applying, _form_cache
    form = stage_files.find_form(folder, form_name)
    if not form.models and not form.has_lighting:
        raise ValueError(f"{form.root} has no models and no lighting files.")
    scene = context.scene
    ssp = scene.sub_scene_properties
    if context.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    replaced = replace and bool(stage_collections(scene) or ssp.stage_root)
    if replaced:
        remove_stage(context)
    frame_stage = not any(obj.type in {"MESH", "ARMATURE"} and obj.visible_get() for obj in scene.objects)
    selected, active = list(context.selected_objects), context.view_layer.objects.active
    frame_range = (scene.frame_start, scene.frame_end)

    look = form.looks[0] if form.looks else ""
    problems, armatures, longest = [], [], 0
    parent = bpy.data.collections.new(_title(form))
    parent[STAGE_KEY] = str(form.root)
    scene.collection.children.link(parent)
    # Lighting is quick next to the models, it counts as one of them.
    lit = lighting and form.has_lighting
    stopped = False
    with Progress(context, total=1, label=f"Importing {form.stage_name}", modal=modal, cancellable=True) as progress:
        units = max(1, len(form.models) + lit)
        for index, model in enumerate(form.models):
            progress.update(index / units, model.name)
            yield None
            if progress.cancel_requested:
                stopped = True
                break
            try:
                armature = _import_model(context, model, parent)
            except Exception as error:
                problems.append(f"{model.name}: {error}")
                continue
            armatures.append(armature)
            if motion and model.motion is not None:
                yield None
                try:
                    longest = max(longest, _import_clip(context, armature, model.motion))
                except Exception as error:
                    problems.append(f"{model.motion.name}: {error}")
            # Every mode change of the next models updates the whole scene, so keep it small.
            _exclude_models(context, parent, True)
        _exclude_models(context, parent, False)
        if lit and not stopped:
            progress.update(len(form.models) / units, "Lighting")
            yield None
            from ..core.progress import within
            old_sets = set(light_nuanmb.light_set_collections())
            with within(len(form.models) / units, 1.0):
                try:
                    report = yield from render_folder._import_steps(context, form.root / "render", modal, look)
                    problems += render_folder._summary(report)[1]
                except Exception as error:
                    problems.append(f"Lighting: {error}")
            stopped = progress.cancel_requested
            for collection in light_nuanmb.light_set_collections():
                if collection not in old_sets:
                    collection[light_nuanmb.SET_OWN_RANGE_KEY] = True
                    collection[FILE_KEY] = _stage_file(collection)
                    longest = max(longest, int(collection.get(light_nuanmb.SET_FRAMES_KEY, 1)))
            for root in _stage_grids(scene, form.root):
                root[FILE_KEY] = _stage_file(root)
                _hide_grid(context, root)

    ssp.stage_root = str(form.root)
    before_rate = (scene.render.fps, scene.render.fps_base)
    if longest > 1 and before_rate == (24, 1.0):
        scene.render.fps = GAME_FPS  # Blender's default would play the stage in slow motion.
    _form_cache = (ssp.stage_root, form)  # The files can have changed since the last import.
    scene.frame_start, scene.frame_end = (1, longest) if longest > 1 else frame_range
    if stopped:
        remove_stage(context)
        _restore_selection(context, selected, active)
        scene.frame_start, scene.frame_end = frame_range
        scene.render.fps, scene.render.fps_base = before_rate
        if replaced:
            # The stage that was here before is gone, so this has to be a step to undo.
            bpy.ops.ed.undo_push(message="Remove Stage")
        return None
    _applying = True
    try:
        if form.looks:
            ssp.stage_look = "0"
    finally:
        _applying = False
    context.view_layer.update()
    _fit_views(context, armatures, frame_stage)
    for armature in armatures:
        armature.hide_set(True)
    show_models(context, form, look, first=True)
    _restore_selection(context, selected, active)
    return form, len(armatures), problems


def _restore_selection(context, selected, active):
    layer = context.view_layer
    layer.update()  # Its object list still has gaps where a stage was removed.
    names = {obj.name for obj in layer.objects if obj is not None}
    for obj in list(context.selected_objects):
        obj.select_set(False)
    try:
        for obj in selected:
            if obj.name in names:
                obj.select_set(True)
        layer.objects.active = active if active is not None and active.name in names else None
    except ReferenceError:  # Removed together with the previous stage.
        layer.objects.active = None


def remove_stage(context):
    """Remove the imported stages: models, clips, light sets, ambient grids and textures."""
    from ..viewport.smash_viewport import pause_fast_playback
    pause_fast_playback(context)
    scene = context.scene
    ssp = scene.sub_scene_properties
    roots = {str(c[STAGE_KEY]) for c in stage_collections(scene)} | ({ssp.stage_root} if ssp.stage_root else set())
    for collection in light_nuanmb.light_set_collections():
        if any(_inside(_stage_file(collection), root) for root in roots):
            light_nuanmb.remove_light_set(context, collection)
    for root in roots:
        for grid in _stage_grids(scene, root):
            _remove_grid(grid)
    trash = []
    for parent in stage_collections(scene):
        # Only what the import made: anything else in there moves out instead of being lost.
        for obj in list(parent.all_objects):
            stage_model = _stage_armature(obj)
            if stage_model is None:
                if scene.collection.objects.get(obj.name) != obj:
                    scene.collection.objects.link(obj)
                continue
            trash += _object_data(obj)
        objects = [obj for obj in parent.all_objects if _stage_armature(obj) is not None]
        bpy.data.batch_remove(objects)
        bpy.data.batch_remove([*parent.children_recursive, parent])
    _remove_unused(trash)

    if any(_inside(ssp.stage_cubemap_path, root) for root in roots):
        cubemap.clear_cubemap(context)
    if any(_inside(ssp.stage_lut_path, root) for root in roots):
        cubemap.set_color_lut(context, "")
    if any(_inside(scene.sub_stage_render_params_source, root) for root in roots):
        scene.sub_stage_render_params.clear()
        scene.sub_stage_render_params_source = ""
    if any(_inside(ssp.stage_render_folder, root) for root in roots):
        ssp.stage_render_folder = ""
    if any(_inside(ssp.smash_vp_light_path, root) for root in roots) or not light_nuanmb.light_set_collections():
        ssp.smash_vp_light_path = ""
    ssp.stage_param_path = ""
    ssp.stage_root = ""


def _stage_armature(obj):
    from ..viewport.smash_viewport import STAGE_MODEL_KEY
    while obj is not None:
        if obj.get(STAGE_MODEL_KEY):
            return obj
        obj = obj.parent
    return None


def _object_data(obj):
    data = [obj.data] if obj.data is not None else []
    for owner in (obj, obj.data):
        action = getattr(getattr(owner, "animation_data", None), "action", None)
        if action is not None:
            data.append(action)
    if obj.type == "MESH":
        data += [material for material in obj.data.materials if material is not None]
    return data


def _remove_unused(blocks):
    """Remove the meshes, armatures, actions, materials and images that nothing uses anymore."""
    seen, images = {}, {}
    for block in blocks:
        seen[block.as_pointer()] = block
        tree = getattr(block, "node_tree", None)
        for node in tree.nodes if tree is not None else ():
            image = getattr(node, "image", None)
            if image is not None:
                images[image.as_pointer()] = image
    actions = {pointer for pointer, block in seen.items() if isinstance(block, bpy.types.Action)}
    # Owners first, what they use loses its last user by that.
    bpy.data.batch_remove([b for p, b in seen.items() if p not in actions
                           and not isinstance(b, bpy.types.Material) and b.users == 0])
    bpy.data.batch_remove([b for p, b in seen.items() if p in actions and b.users - b.use_fake_user <= 0])
    bpy.data.batch_remove([b for b in seen.values() if _alive(b) and isinstance(b, bpy.types.Material) and b.users == 0])
    bpy.data.batch_remove([image for image in images.values() if image.users == 0])


def _alive(block):
    try:
        return bool(block.name)
    except ReferenceError:
        return False


# -- game dump ----------------------------------------------------------------

def game_stages_dir(context):
    """The stage folder of the game files that are set in the add-on preferences.

    Those of a data.arc are only on the disk once they are imported.
    """
    return _read_game_dump(context)[0]


def _read_game_dump(context):
    """The stage folder and when it changed. Every redraw asks, so the disk is read once a second."""
    global _game_dump
    from ..anim.anim_preview_objects import resolve_dump_roots
    dump = game_files.game_dump_path(context)
    root = game_files.arc_root(dump)
    if root is not None:
        return (root / "stage", 0) if _arc_stages(root) else (None, 0)
    now = time.monotonic()
    if dump != _game_dump[0] or now >= _game_dump[1]:
        folder = stage_files.game_stages_dir(resolve_dump_roots(dump))
        try:
            found = (folder, folder.stat().st_mtime_ns) if folder is not None else (None, 0)
        except OSError:
            found = (None, 0)
        _game_dump = (dump, now + 1.0, found)
    return _game_dump[2]


def _arc_stages(root, form=None):
    """The stages of the data.arc that is extracted to ``root``, or those with models for ``form``."""
    try:
        arc = game_files.open_arc(game_files.locate(root)[0])
    except game_files.ArcError:
        return []  # The setting shows why.
    stages = arc.folders["stage"].folders if "stage" in arc.folders else []
    return [name for name in stages if form is None or f"stage/{name}/{form}/model" in arc.folders]


def game_stage_items(ssp, context):
    """The stages of the dropdown. Listed again only when the dump or the form is another one."""
    # Kept in the module, like the looks.
    global _game_stages
    folder, changed = _read_game_dump(context)
    key = (folder, changed, ssp.stage_form)
    if key != _game_stages[0]:
        if folder is not None and game_files.locate(folder) is not None:
            names = _arc_stages(folder.parent, ssp.stage_form)
        else:
            names = stage_files.game_stages(folder, ssp.stage_form)
        names = sorted(names, key=stage_names.sort_key)
        _game_stages = (key, [("NONE", "Choose a Stage", "", 0)] + [
            (name, stage_names.stage_label(name), f"stage/{name}", index) for index, name in enumerate(names, 1)])
    return _game_stages[1]


# The name is what gets saved: the place in the list changes with the dump and the form.
def get_game_stage(ssp):
    items = game_stage_items(ssp, bpy.context)
    return next((item[3] for item in items if item[0] == ssp.stage_game_name), 0)


def set_game_stage(ssp, index):
    items = game_stage_items(ssp, bpy.context)
    ssp.stage_game_name = items[index][0] if 0 < index < len(items) else ""


# -- operators ----------------------------------------------------------------

class SUB_OP_import_stage(BatchOperator, Operator):
    bl_idname = "sub.import_stage"
    bl_label = "Import Stage"
    bl_description = (
        "Import a whole stage folder: every model with its motion, the lights, ambient light, "
        "reflections, color grading and render params")
    bl_options = {"REGISTER", "UNDO"}

    directory: StringProperty(subtype="DIR_PATH")
    filter_folder: BoolProperty(default=True, options={"HIDDEN"})
    form: EnumProperty(
        name="Form",
        description="Which form to import when the folder has both",
        items=FORM_ITEMS,
        default="normal",
    )
    motion: BoolProperty(name="Motion", description="Play the clip that every model has by default", default=True)
    lighting: BoolProperty(
        name="Lighting", description="Load the render folder: lights, ambient light, reflections, render params",
        default=True)
    replace: BoolProperty(
        name="Replace Current Stage", description="Remove the stage that was imported before", default=True)
    browse: BoolProperty(default=True, options={"HIDDEN", "SKIP_SAVE"})

    def invoke(self, context, event):
        global _last_custom_folder
        if not self.browse:
            return self.execute(context)
        root = context.scene.sub_scene_properties.stage_root
        if root and os.path.isdir(root) and not _inside(root, game_stages_dir(context)):
            _last_custom_folder = root
        # Not the folder of the last game stage, which Blender remembers here.
        self.directory = os.path.join(_last_custom_folder, "") if os.path.isdir(_last_custom_folder) else ""
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def draw(self, context):
        layout = self.layout
        layout.prop(self, "form")
        layout.prop(self, "motion")
        layout.prop(self, "lighting")
        if stage_collections(context.scene):
            layout.prop(self, "replace")
        layout.label(text="Pick the folder of one stage.", icon="INFO")

    def batch_steps(self, context):
        try:
            result = yield from import_steps(
                context, self.directory, self.form, self.motion, self.lighting, self.replace,
                getattr(self, "_batch_timer", None) is not None)
        except Exception as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        if result is None:
            self.report({"INFO"}, "Stage import stopped")
            return {"CANCELLED"}
        form, count, problems = result
        for problem in problems[:10]:
            self.report({"WARNING"}, problem)
        looks = f", {len(form.looks)} looks" if form.looks else ""
        self.report({"INFO"}, f"Imported {stage_names.stage_label(form.stage_name)}: {count} models{looks}")
        return {"FINISHED"}


class SUB_OP_remove_stage(Operator):
    bl_idname = "sub.remove_stage"
    bl_label = "Remove Stage"
    bl_description = "Remove the imported stage with its models, lights and textures. Your other objects stay"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return bool(stage_collections(context.scene) or context.scene.sub_scene_properties.stage_root)

    def execute(self, context):
        if context.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
        remove_stage(context)
        return {"FINISHED"}


classes = (SUB_OP_import_stage, SUB_OP_remove_stage)
