"""Viewport heatmap: each scored bone drawn as a line colored by seam score."""
import bpy

from .analysis import heat_color

LINE_WIDTH = 4.0

_handle = None
_scores = {}
_last_draw_count = 0


def is_enabled():
    return _handle is not None


def enable():
    global _handle
    if _handle is None:
        _handle = bpy.types.SpaceView3D.draw_handler_add(_draw, (), 'WINDOW', 'POST_VIEW')
    _redraw()


def disable():
    global _handle
    if _handle is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_handle, 'WINDOW')
        _handle = None
    _redraw()


def set_scores(arma_name, scores):
    _scores.clear()
    _scores[arma_name] = dict(scores)
    _redraw()


def clear():
    _scores.clear()
    _redraw()


def last_draw_count():
    return _last_draw_count


def _redraw():
    window_manager = getattr(bpy.context, 'window_manager', None)
    if window_manager is None:
        return
    for window in window_manager.windows:
        for area in window.screen.areas:
            if area.type == 'VIEW_3D':
                area.tag_redraw()


def _draw():
    global _last_draw_count
    import gpu
    from gpu_extras.batch import batch_for_shader

    coords, colors = [], []
    settings = getattr(bpy.context.scene, 'sub_loop_lab', None)
    if settings is not None and not settings.show_heatmap:
        _last_draw_count = 0
        return
    for arma_name, scores in _scores.items():
        arma = bpy.data.objects.get(arma_name)
        if arma is None or arma.type != 'ARMATURE':
            continue
        world = arma.matrix_world
        for pose_bone in arma.pose.bones:
            score = scores.get(pose_bone.name)
            if score is None:
                continue
            color = heat_color(score)
            coords += [tuple(world @ pose_bone.head), tuple(world @ pose_bone.tail)]
            colors += [color, color]
    _last_draw_count = len(coords) // 2
    if not coords:
        return
    region = bpy.context.region
    shader = gpu.shader.from_builtin('POLYLINE_SMOOTH_COLOR')
    shader.uniform_float('viewportSize', (region.width, region.height))
    shader.uniform_float('lineWidth', LINE_WIDTH)
    batch = batch_for_shader(shader, 'LINES', {'pos': coords, 'color': colors})
    gpu.state.depth_test_set('NONE')
    gpu.state.blend_set('ALPHA')
    batch.draw(shader)
    gpu.state.blend_set('NONE')
