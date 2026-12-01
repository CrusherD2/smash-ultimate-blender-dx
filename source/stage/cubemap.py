"""Stage reflection cube map and color grading LUT.

The cube map is previewed in EEVEE as the world (converted to an equirect
image) and handed to Smash Viewport unchanged, where it replaces
`#replace_cubemap` exactly as SSBH Editor's Stage Lighting window does. The LUT
is preview-only (Smash Viewport). Neither is edited here: folder export copies
the chosen cube map file through.
"""
from __future__ import annotations

import math
import os
from pathlib import Path
from tempfile import TemporaryDirectory

import bpy
from bpy.props import StringProperty
from bpy.types import Operator
from bpy_extras.io_utils import ImportHelper

WORLD_NAME = "Ultimate Stage Reflection"
IMAGE_NAME = "Ultimate Stage Reflection"
PREVIOUS_WORLD_KEY = "sub_stage_previous_world"


def decode_cubemap_faces(path):
    """(6, size, size, 4) float faces, rows top-down, in +X -X +Y -Y +Z -Z order."""
    import numpy
    from ..model.material.texture.convert_nutexb_to_png import convert_nutexb_to_png

    with TemporaryDirectory(prefix="sub-cubemap-") as folder:
        png = Path(folder) / "cube.png"
        convert_nutexb_to_png(Path(path), png)
        image = bpy.data.images.load(str(png))
        try:
            width, height = image.size
            pixels = numpy.empty(width * height * 4, dtype=numpy.float32)
            image.pixels.foreach_get(pixels)
        finally:
            bpy.data.images.remove(image)
    if width == 0 or height != width * 6:
        raise ValueError(f"{Path(path).name} is not a cube map ({width}x{height})")
    # Blender rows are bottom-up; the decoder stacks faces top to bottom.
    return pixels.reshape(height, width, 4)[::-1].reshape(6, width, width, 4)


def cube_to_equirect(faces, width):
    """Blender equirect pixels (rows bottom-up) for Smash (Y-up) cube ``faces``."""
    import numpy

    size = faces.shape[1]
    height = width // 2
    u = (numpy.arange(width) + 0.5) / width
    v = (numpy.arange(height) + 0.5) / height
    # Blender's equirect (Cycles/EEVEE): u = 0.5 - atan2(y, x) / 2pi, v = 0.5 + asin(z) / pi,
    # so the image center looks down +X.
    lon = (0.5 - u) * 2.0 * math.pi
    lat = (v - 0.5) * math.pi
    lon, lat = numpy.meshgrid(lon, lat)
    r = numpy.cos(lat)
    bx, by, bz = r * numpy.cos(lon), r * numpy.sin(lon), numpy.sin(lat)
    # Blender Z-up to Smash Y-up (inverse of the addon's +90 degrees about X).
    x, y, z = bx, bz, -by

    ax, ay, az = numpy.abs(x), numpy.abs(y), numpy.abs(z)
    face = numpy.where((ax >= ay) & (ax >= az), numpy.where(x > 0, 0, 1),
                       numpy.where(ay >= az, numpy.where(y > 0, 2, 3), numpy.where(z > 0, 4, 5)))
    ma = numpy.choose(face, [ax, ax, ay, ay, az, az])
    # Standard cube map face axes (sc, tc); t grows downwards in the face image.
    sc = numpy.choose(face, [-z, z, x, x, x, -x])
    tc = numpy.choose(face, [-y, -y, z, -z, -y, -y])
    s = numpy.clip(((sc / ma + 1.0) * 0.5 * size).astype(int), 0, size - 1)
    t = numpy.clip(((tc / ma + 1.0) * 0.5 * size).astype(int), 0, size - 1)
    return faces[face, t, s]


def build_reflection_image(path):
    faces = decode_cubemap_faces(path)
    width = max(256, faces.shape[1] * 4)
    equirect = cube_to_equirect(faces, width)
    image = bpy.data.images.get(IMAGE_NAME)
    if image is not None and tuple(image.size) != (width, width // 2):
        bpy.data.images.remove(image)
        image = None
    if image is None:
        image = bpy.data.images.new(IMAGE_NAME, width, width // 2, alpha=False)
    image.pixels.foreach_set(equirect.astype("float32").ravel())
    image.update()
    image.pack()
    return image


def _reflection_world():
    world = bpy.data.worlds.get(WORLD_NAME)
    if world is None:
        world = bpy.data.worlds.new(WORLD_NAME)
    world.use_nodes = True
    nodes, links = world.node_tree.nodes, world.node_tree.links
    env = next((n for n in nodes if n.type == "TEX_ENVIRONMENT"), None) or nodes.new("ShaderNodeTexEnvironment")
    background = next((n for n in nodes if n.type == "BACKGROUND"), None) or nodes.new("ShaderNodeBackground")
    output = next((n for n in nodes if n.type == "OUTPUT_WORLD"), None) or nodes.new("ShaderNodeOutputWorld")
    env.image = bpy.data.images.get(IMAGE_NAME)
    env.location = (-300, 0)
    output.location = (300, 0)
    if not background.inputs[0].is_linked:
        links.new(env.outputs[0], background.inputs[0])
    if not output.inputs[0].is_linked:
        links.new(background.outputs[0], output.inputs[0])
    return world


def apply_cubemap_world(context):
    """Use the reflection as the world while the toggle is on; restore the previous world when off."""
    scene = context.scene
    ssp = getattr(scene, "sub_scene_properties", None)
    use = bool(ssp is not None and ssp.stage_cubemap_use_world and ssp.stage_cubemap_path
               and bpy.data.images.get(IMAGE_NAME) is not None)
    current = scene.world
    if use:
        if current is None or current.name != WORLD_NAME:
            scene[PREVIOUS_WORLD_KEY] = current.name if current is not None else ""
        scene.world = _reflection_world()
    elif current is not None and current.name == WORLD_NAME:
        previous = bpy.data.worlds.get(scene.get(PREVIOUS_WORLD_KEY, "") or "")
        scene.world = previous


def _refresh_smash_viewport():
    try:
        from ..viewport.smash_viewport import refresh_stage_textures
        refresh_stage_textures()
    except Exception:
        pass


def load_cubemap(context, path):
    build_reflection_image(path)
    context.scene.sub_scene_properties.stage_cubemap_path = str(path)
    apply_cubemap_world(context)
    _refresh_smash_viewport()


def clear_cubemap(context):
    context.scene.sub_scene_properties.stage_cubemap_path = ""
    apply_cubemap_world(context)
    image = bpy.data.images.get(IMAGE_NAME)
    if image is not None and image.users == 0:
        bpy.data.images.remove(image)
    _refresh_smash_viewport()


def set_color_lut(context, path):
    context.scene.sub_scene_properties.stage_lut_path = str(path or "")
    _refresh_smash_viewport()


class _NutexbPicker(ImportHelper):
    filename_ext = ".nutexb"
    filter_glob: StringProperty(default="*.nutexb", options={"HIDDEN"})

    def _start_in(self, context, attr, default_name):
        ssp = context.scene.sub_scene_properties
        current = getattr(ssp, attr, "")
        folder = os.path.dirname(current) if current else ssp.stage_render_folder
        if folder:
            self.filepath = os.path.join(folder, os.path.basename(current) or default_name)


class SUB_OP_stage_cubemap_load(Operator, _NutexbPicker):
    bl_idname = "sub.stage_cubemap_load"
    bl_label = "Replace with .nutexb"
    bl_description = "Use a reflection_cubemap.nutexb for the preview and folder export"
    bl_options = {"REGISTER", "UNDO"}

    def invoke(self, context, event):
        self._start_in(context, "stage_cubemap_path", "reflection_cubemap.nutexb")
        return ImportHelper.invoke(self, context, event)

    def execute(self, context):
        try:
            load_cubemap(context, self.filepath)
        except Exception as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        self.report({"INFO"}, f"Reflection cube map: {Path(self.filepath).name}")
        return {"FINISHED"}


class SUB_OP_stage_cubemap_clear(Operator):
    bl_idname = "sub.stage_cubemap_clear"
    bl_label = "Clear Cube Map"
    bl_description = "Stop using the stage reflection cube map (folder export will skip it)"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        clear_cubemap(context)
        return {"FINISHED"}


class SUB_OP_stage_lut_load(Operator, _NutexbPicker):
    bl_idname = "sub.stage_lut_load"
    bl_label = "Load LUT"
    bl_description = "Preview a color_grading_lut.nutexb in Smash Viewport (never exported)"
    bl_options = {"REGISTER", "UNDO"}

    def invoke(self, context, event):
        self._start_in(context, "stage_lut_path", "color_grading_lut.nutexb")
        return ImportHelper.invoke(self, context, event)

    def execute(self, context):
        set_color_lut(context, self.filepath)
        return {"FINISHED"}


class SUB_OP_stage_lut_clear(Operator):
    bl_idname = "sub.stage_lut_clear"
    bl_label = "Clear LUT"
    bl_description = "Go back to Smash Viewport's neutral color grading"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        set_color_lut(context, "")
        return {"FINISHED"}


classes = (
    SUB_OP_stage_cubemap_load,
    SUB_OP_stage_cubemap_clear,
    SUB_OP_stage_lut_load,
    SUB_OP_stage_lut_clear,
)
