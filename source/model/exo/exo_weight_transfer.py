import bpy
from bpy.types import Operator
from bpy.props import BoolProperty, FloatProperty

from .weight_snapshot import snapshot_weights

class SUB_OP_transfer_exo_weights(Operator):
    bl_idname = "sub.transfer_exo_weights"
    bl_label = "Transfer Exo Weights"
    bl_description = "Transfer weights from Exo helper bones to their controlling Smash bones. Automatically processes meshes parented to the active armature."
    bl_options = {'REGISTER', 'UNDO'}
    
    delete_original_groups: BoolProperty(
        name="Delete Original Groups",
        description="Delete the original Exo bone vertex groups after transfer",
        default=False
    )
    
    mix_mode: BoolProperty(
        name="Mix Mode",
        description="Mix weights with existing weights instead of replacing them",
        default=False
    )
    
    mix_factor: FloatProperty(
        name="Mix Factor",
        description="Amount of mixing with existing weights (1.0 = full source weight)",
        default=1.0,
        min=0.0,
        max=1.0
    )
    
    @classmethod
    def poll(cls, context):
        # Require the cleanup step on this armature, not a mesh selection.
        return (context.active_object and 
                context.active_object.type == 'ARMATURE' and 
                hasattr(context.active_object.data, "sub_helper_bone_data") and
                context.active_object.data.get('sub_unexo_step', 0) >= 1)
    
    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)
    
    def draw(self, context):
        layout = self.layout
        layout.prop(self, "delete_original_groups")
        layout.prop(self, "mix_mode")
        if self.mix_mode:
            layout.prop(self, "mix_factor", slider=True)
    
    def execute(self, context):
        armature = context.active_object
        if not self.poll(context):
            return {'CANCELLED'}
        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        helper_bone_data = armature.data.sub_helper_bone_data
        
        # Get exo bone mapping from helper bone data
        exo_bone_mapping = {}
        
        # Process orient constraints - they connect Exo bones to controlling bones
        for constraint in helper_bone_data.orient_constraints:
            # Check if this is an Exo bone constraint
            if "H_Exo_" in constraint.target_bone_name:
                exo_bone_mapping[constraint.target_bone_name] = constraint.source_bone_name
        
        # Process parented meshes without changing the selection.
        processed_meshes = 0
        transferred_groups = 0
        
        for obj in sorted(armature.children_recursive, key=lambda obj: obj.name):
            if obj.type != 'MESH':
                continue
            parent = obj.parent
            while parent and parent.type != 'ARMATURE':
                parent = parent.parent
            if parent != armature:
                continue
            if obj.data.users > 1 and any(name in obj.vertex_groups for name in exo_bone_mapping):
                obj.data = obj.data.copy()
                
            processed_meshes += 1
            
            source_weights = snapshot_weights(obj, (
                name for name, target in exo_bone_mapping.items()
                if target in armature.data.bones and "H_Exo_" not in target))

            # Get vertex groups
            for exo_bone_name, controlling_bone_name in exo_bone_mapping.items():
                # Skip if exo bone has no vertex group
                if (exo_bone_name not in obj.vertex_groups or
                        controlling_bone_name not in armature.data.bones or
                        "H_Exo_" in controlling_bone_name):
                    continue
                    
                # Create controlling bone group if it doesn't exist
                controlling_group = None
                if controlling_bone_name in obj.vertex_groups:
                    controlling_group = obj.vertex_groups[controlling_bone_name]
                else:
                    controlling_group = obj.vertex_groups.new(name=controlling_bone_name)
                
                # Get exo bone vertex group
                exo_group = obj.vertex_groups[exo_bone_name]
                for vertex_index, exo_weight in source_weights[exo_bone_name]:
                    if self.mix_mode:
                        try:
                            existing_weight = controlling_group.weight(vertex_index)
                        except RuntimeError:
                            existing_weight = 0
                        mixed_weight = existing_weight * (1 - self.mix_factor) + exo_weight * self.mix_factor
                        controlling_group.add([vertex_index], mixed_weight, 'REPLACE')
                    else:
                        controlling_group.add([vertex_index], exo_weight, 'REPLACE')

                transferred_groups += 1
                
                # Delete exo bone group if requested
                if self.delete_original_groups:
                    obj.vertex_groups.remove(exo_group)
        
        # Report results
        if processed_meshes == 0:
            self.report({'WARNING'}, "No meshes parented to the active armature")
            return {'CANCELLED'}
        elif transferred_groups == 0:
            self.report({'WARNING'}, "No Exo bone weights found to transfer")
            return {'CANCELLED'}
        else:
            armature.data['sub_unexo_step'] = 2
            self.report({'INFO'}, f"Transferred weights from {transferred_groups} Exo bone groups across {processed_meshes} meshes")
            return {'FINISHED'}

def register():
    bpy.utils.register_class(SUB_OP_transfer_exo_weights)

def unregister():
    bpy.utils.unregister_class(SUB_OP_transfer_exo_weights)

if __name__ == "__main__":
    register() 