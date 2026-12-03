import bpy
from mathutils import Vector
from bpy.props import FloatVectorProperty
from bpy.types import Operator
from ...anim.anim_data import SUB_PG_mat_track_property

from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from ...anim.anim_data import SUB_PG_sub_anim_data, SUB_PG_mat_track, SUB_PG_mat_track_property
    from ...core.blender_property_extensions import SubSceneProperties


class SUB_OP_eye_material_custom_vector_31_modal(Operator):
    """Edit EyeL or EyeR CustomVector31 using mouse movement"""
    bl_idname = "sub.eye_material_custom_vector_31_modal"
    bl_label = "Eye Material Custom Vector 31 Modal Operator"
    bl_options = {'REGISTER', 'UNDO'}

    offset: FloatVectorProperty(
        name="Offset",
        size=3,
    )

    @classmethod
    def poll(cls, context):
        obj = context.object
        if obj is None or obj.type != 'ARMATURE':
            return False
        from .eye_rig import has_eye_look_controls
        if has_eye_look_controls(obj):
            # Live preview shows the bones, and Bake overwrites CustomVector31,
            # so edits made here would be invisible and then lost.
            cls.poll_message_set("Eye Look control bones drive CustomVector31 here; "
                                 "move BL_EyeLook / BL_EyeLookL / BL_EyeLookR instead")
            return False
        return True

    def execute(self, context):
        return {'FINISHED'}

    def modal(self, context, event):
        ssp: SubSceneProperties = context.scene.sub_scene_properties
        if event.type == 'MOUSEMOVE':
            offset_x = (self.temp_mouse[0] - event.mouse_x) * 0.002
            offset_y = (self.temp_mouse[1] - event.mouse_y) * 0.002
            if self.target_eye in {'LEFT', 'BOTH'}:
                if self.cv31_l:
                    self.cv31_l.custom_vector[2] = self.temp_cv31_l[2] - offset_x
                    self.cv31_l.custom_vector[3] = self.temp_cv31_l[3] - offset_y
            if self.target_eye in {'RIGHT', 'BOTH'}:
                if self.cv31_r:
                    self.cv31_r.custom_vector[2] = self.temp_cv31_r[2] + offset_x
                    self.cv31_r.custom_vector[3] = self.temp_cv31_r[3] - offset_y
        elif event.type == 'LEFTMOUSE':
            ssp.cv31_modal_last_mode = self.target_eye
            if ssp.cv31_modal_use_auto_keyframe:
                insert_cv31_keyframes(context.object, self.cv31_l, self.cv31_r)
            if context.area:
                context.area.header_text_set(None)
            return {'FINISHED'}
        elif event.type in {'RIGHTMOUSE', 'ESC'}:
            if self.cv31_l:
                self.cv31_l.custom_vector[2] = self._initial_cv31_l[2]
                self.cv31_l.custom_vector[3] = self._initial_cv31_l[3]
            if self.cv31_r:
                self.cv31_r.custom_vector[2] = self._initial_cv31_r[2]
                self.cv31_r.custom_vector[3] = self._initial_cv31_r[3]
            if context.area:
                context.area.header_text_set(None)
            return {'CANCELLED'}
        elif event.type == 'R':
            self.target_eye = 'RIGHT'
        elif event.type == 'L':
            self.target_eye = 'LEFT'
        elif event.type == 'B':
            self.target_eye = 'BOTH'
        elif event.type == 'A' and event.value == 'PRESS':
            ssp.cv31_modal_use_auto_keyframe = not ssp.cv31_modal_use_auto_keyframe
        elif event.type == 'U' and event.value == 'PRESS':
            ssp.cv31_modal_reset_on_mode_switch = not ssp.cv31_modal_reset_on_mode_switch

        if event.type in {'R', 'L', 'B'}:
            self.temp_mouse = Vector((event.mouse_x, event.mouse_y, 0.0))
            if ssp.cv31_modal_reset_on_mode_switch:
                if self.cv31_l:
                    self.cv31_l.custom_vector[2] = self._initial_cv31_l[2]
                    self.cv31_l.custom_vector[3] = self._initial_cv31_l[3]
                if self.cv31_r:
                    self.cv31_r.custom_vector[2] = self._initial_cv31_r[2]
                    self.cv31_r.custom_vector[3] = self._initial_cv31_r[3]
            else:
                if self.cv31_l:
                    self.temp_cv31_l[2] = self.cv31_l.custom_vector[2]
                    self.temp_cv31_l[3] = self.cv31_l.custom_vector[3]
                if self.cv31_r:
                    self.temp_cv31_r[2] = self.cv31_r.custom_vector[2]
                    self.temp_cv31_r[3] = self.cv31_r.custom_vector[3]

        text = f'Current Eye Mode: {self.target_eye} (R=Right L=Left B=Both),'
        text += f' Auto Keyframing: {ssp.cv31_modal_use_auto_keyframe} (A),'
        text += f' Reset On Mode Switch: {ssp.cv31_modal_reset_on_mode_switch} (U)'
        if context.area:
            context.area.header_text_set(text)
        return {'RUNNING_MODAL'}

    def invoke(self, context, event):
        self.cv31_l = None
        self.cv31_r = None

        if context.space_data is not None and context.space_data.type == 'VIEW_3D':
            v3d = context.space_data
            rv3d = v3d.region_3d

            self._initial_mouse = Vector((event.mouse_x, event.mouse_y, 0.0))
            self.temp_mouse = self._initial_mouse.copy()
            self._initial_location = rv3d.view_location.copy() if rv3d is not None else Vector((0.0, 0.0, 0.0))
            ssp: SubSceneProperties = context.scene.sub_scene_properties
            self.target_eye = ssp.cv31_modal_last_mode

            sap: SUB_PG_sub_anim_data = context.object.data.sub_anim_properties
            eye_l = sap.mat_tracks.get('EyeL')
            if eye_l:
                cv31_l: SUB_PG_mat_track_property = eye_l.properties.get('CustomVector31')
                if cv31_l:
                    self._initial_cv31_l = [cv31_l.custom_vector[0], cv31_l.custom_vector[1], cv31_l.custom_vector[2], cv31_l.custom_vector[3]]
                    self.temp_cv31_l = [cv31_l.custom_vector[0], cv31_l.custom_vector[1], cv31_l.custom_vector[2], cv31_l.custom_vector[3]]
                    self.cv31_l = cv31_l
            eye_r = sap.mat_tracks.get('EyeR')
            if eye_r:
                cv31_r: SUB_PG_mat_track_property = eye_r.properties.get('CustomVector31')
                if cv31_r:
                    self._initial_cv31_r = [cv31_r.custom_vector[0], cv31_r.custom_vector[1], cv31_r.custom_vector[2], cv31_r.custom_vector[3]]
                    self.temp_cv31_r = [cv31_r.custom_vector[0], cv31_r.custom_vector[1], cv31_r.custom_vector[2], cv31_r.custom_vector[3]]
                    self.cv31_r = cv31_r
            if self.cv31_l is None and self.cv31_r is None:
                self.report({'WARNING'}, "Must load or create an animation first with `EyeL` or `EyeR` material tracks with the CustomVector31 property!")
                return {'CANCELLED'}
            context.window_manager.modal_handler_add(self)
            return {'RUNNING_MODAL'}
        else:
            self.report({'WARNING'}, "Active space must be a View3d")
            return {'CANCELLED'}


def insert_cv31_keyframes(arma: bpy.types.Object, cv31_l: SUB_PG_mat_track_property, cv31_r: SUB_PG_mat_track_property):
    if arma.data.animation_data is None or arma.data.animation_data.action is None:
        return
    try:
        from ...core.blender_compat import ensure_action_slot
        ensure_action_slot(arma.data.animation_data.action, arma.data)
    except Exception:
        pass
    sap: SUB_PG_sub_anim_data = arma.data.sub_anim_properties
    if cv31_l:
        mat_track: SUB_PG_mat_track = sap.mat_tracks.get('EyeL')
        mat_track_index = sap.mat_tracks.find('EyeL')
        prop_index = mat_track.properties.find('CustomVector31')
        arma.data.keyframe_insert(
            data_path=f'sub_anim_properties.mat_tracks[{mat_track_index}].properties[{prop_index}].custom_vector',
            group=f'Material ({mat_track.name})',
        )
    if cv31_r:
        mat_track: SUB_PG_mat_track = sap.mat_tracks.get('EyeR')
        mat_track_index = sap.mat_tracks.find('EyeR')
        prop_index = mat_track.properties.find('CustomVector31')
        arma.data.keyframe_insert(
            data_path=f'sub_anim_properties.mat_tracks[{mat_track_index}].properties[{prop_index}].custom_vector',
            group=f'Material ({mat_track.name})',
        )
    try:
        from ...anim.fcurve_compat import style_visibility_action
        style_visibility_action(arma.data.animation_data.action)
    except Exception:
        pass
