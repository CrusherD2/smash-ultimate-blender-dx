"""render_param.prc as an editable table.

Every leaf value becomes one row keyed by its path of hashes and list indices.
Export reloads the source file and writes the rows back into it, so structure,
field order and types always match the original; an unedited file is copied.
"""
from __future__ import annotations

import shutil
from pathlib import Path

import bpy
from bpy.props import BoolProperty, CollectionProperty, EnumProperty, FloatProperty, IntProperty, StringProperty
from bpy.types import Operator, PropertyGroup, UIList

# pyprc param type codes.
BOOL, I8, U8, I16, U16, I32, U32, FLOAT, HASH, STR, LIST, STRUCT = range(1, 13)
INT_TYPES = {I8, U8, I16, U16, I32, U32}
INT_MAX = 2 ** 31 - 1


def _pyprc():
    from ...dependencies import pyprc
    return pyprc


def _load_labels():
    """ParamLabels names for the table, without the download ensure_param_labels may do."""
    from ..core.param_labels import bundled_labels_path, labels_path, load_labels_file
    for path in (labels_path(), bundled_labels_path()):
        try:
            if Path(path).is_file():
                load_labels_file(path)
                return
        except Exception:
            continue


class SUB_PG_render_param_row(PropertyGroup):
    # ``name`` is the readable path shown and searched in the list.
    key: StringProperty(description="Hashes and list indices leading to this value")
    ptype: IntProperty()
    kind: EnumProperty(items=(
        ("BOOL", "Bool", ""), ("INT", "Int", ""), ("FLOAT", "Float", ""), ("TEXT", "Text", ""),
    ))
    bool_value: BoolProperty(name="Value")
    int_value: IntProperty(name="Value")
    float_value: FloatProperty(name="Value", precision=4)
    text_value: StringProperty(name="Value", description="Text, a hash label or 0x hash, or a large integer")
    original: StringProperty()

    def current(self) -> str:
        if self.kind == "BOOL":
            return str(bool(self.bool_value))
        if self.kind == "INT":
            return str(int(self.int_value))
        if self.kind == "FLOAT":
            return repr(round(float(self.float_value), 6))
        return self.text_value

    @property
    def changed(self) -> bool:
        return self.current() != self.original


def _walk(param, key, label):
    kind = param.type
    if kind == STRUCT:
        for hash_key, child in list(param):
            yield from _walk(child, key + [f"h{hash_key.value}"], label + [str(hash_key)])
    elif kind == LIST:
        for index, child in enumerate(list(param)):
            yield from _walk(child, key + [f"i{index}"], label[:-1] + [f"{label[-1] if label else ''}[{index}]"])
    else:
        yield "/".join(key), "/".join(label), kind, param.value


def load_render_params(context, path):
    """Fill the scene's table from ``path``. Returns the number of values."""
    _load_labels()
    root = _pyprc().param(str(path))
    scene = context.scene
    rows = scene.sub_stage_render_params
    rows.clear()
    for key, label, ptype, value in _walk(root, [], []):
        row = rows.add()
        row.name, row.key, row.ptype = label, key, ptype
        if ptype == BOOL:
            row.kind, row.bool_value = "BOOL", bool(value)
        elif ptype in INT_TYPES and -INT_MAX - 1 <= int(value) <= INT_MAX:
            row.kind, row.int_value = "INT", int(value)
        elif ptype == FLOAT:
            row.kind, row.float_value = "FLOAT", float(value)
        else:
            row.kind, row.text_value = "TEXT", str(value)
        row.original = row.current()
    scene.sub_stage_render_params_source = str(path)
    scene.sub_stage_render_params_index = 0
    return len(rows)


def render_params_changed(context) -> bool:
    return any(row.changed for row in context.scene.sub_stage_render_params)


def _child(param, segment):
    if segment.startswith("i"):
        return list(param)[int(segment[1:])]
    wanted = int(segment[1:])
    for hash_key, child in list(param):
        if hash_key.value == wanted:
            return child
    raise KeyError(segment)


def _text_value(row):
    text = row.text_value.strip()
    if row.ptype == HASH:
        pyprc = _pyprc()
        return pyprc.hash(int(text, 16)) if text.lower().startswith("0x") else pyprc.hash(text)
    if row.ptype in INT_TYPES:
        return int(text, 0)
    return text


def export_render_params(context, path):
    """Write the table to ``path``. Returns "copied" or "written"."""
    scene = context.scene
    source = scene.sub_stage_render_params_source
    if not source or not Path(source).is_file():
        raise ValueError("Import a render_param.prc first (its file is the template for export)")
    path = Path(path)
    if not render_params_changed(context):
        if Path(source).resolve() != path.resolve():
            shutil.copyfile(source, path)
        return "copied"
    root = _pyprc().param(source)
    for row in scene.sub_stage_render_params:
        if not row.changed:
            continue
        param = root
        for segment in row.key.split("/"):
            param = _child(param, segment)
        if row.kind == "BOOL":
            param.value = bool(row.bool_value)
        elif row.kind == "INT":
            param.value = int(row.int_value)
        elif row.kind == "FLOAT":
            param.value = float(row.float_value)
        else:
            param.value = _text_value(row)
    root.save(str(path))
    return "written"


class SUB_UL_render_params(UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        row = layout.split(factor=0.6, align=True)
        row.label(text=item.name, icon="DOT" if item.changed else "BLANK1", translate=False)
        value = {"BOOL": "bool_value", "INT": "int_value", "FLOAT": "float_value"}.get(item.kind, "text_value")
        row.prop(item, value, text="")


class SUB_OP_stage_render_params_load(Operator):
    bl_idname = "sub.stage_render_params_load"
    bl_label = "Load render_param.prc"
    bl_description = "Read a stage's render_param.prc into the editable table"
    bl_options = {"REGISTER", "UNDO"}

    filepath: StringProperty(subtype="FILE_PATH")
    filter_glob: StringProperty(default="*.prc", options={"HIDDEN"})

    def invoke(self, context, event):
        folder = context.scene.sub_scene_properties.stage_render_folder
        if folder:
            self.filepath = str(Path(folder) / "render_param.prc")
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        try:
            count = load_render_params(context, self.filepath)
        except Exception as error:
            self.report({"ERROR"}, f"Could not read {Path(self.filepath).name}: {error}")
            return {"CANCELLED"}
        self.report({"INFO"}, f"Loaded {count} render params")
        return {"FINISHED"}


class SUB_OP_stage_render_params_revert(Operator):
    bl_idname = "sub.stage_render_params_revert"
    bl_label = "Revert Render Params"
    bl_description = "Reload the render params from their file, dropping edits"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return bool(context.scene.sub_stage_render_params_source)

    def execute(self, context):
        load_render_params(context, context.scene.sub_stage_render_params_source)
        return {"FINISHED"}


classes = (
    SUB_PG_render_param_row,
    SUB_UL_render_params,
    SUB_OP_stage_render_params_load,
    SUB_OP_stage_render_params_revert,
)


def register_properties():
    bpy.types.Scene.sub_stage_render_params = CollectionProperty(type=SUB_PG_render_param_row)
    bpy.types.Scene.sub_stage_render_params_index = IntProperty(default=0)
    bpy.types.Scene.sub_stage_render_params_source = StringProperty(subtype="FILE_PATH")


def unregister_properties():
    for name in ("sub_stage_render_params", "sub_stage_render_params_index", "sub_stage_render_params_source"):
        if hasattr(bpy.types.Scene, name):
            delattr(bpy.types.Scene, name)
