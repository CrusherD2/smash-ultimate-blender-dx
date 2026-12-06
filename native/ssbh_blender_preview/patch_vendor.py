"""Apply the viewport's small renderer extensions to the pinned vendor copy."""
from pathlib import Path


def patch(root, file, old, new):
    path = root / file
    text = path.read_text(encoding="utf-8")
    if new in text:
        return
    if text.count(old) != 1:
        raise RuntimeError(f"Unexpected vendor source: {path}")
    path.write_text(text.replace(old, new), encoding="utf-8")


def main():
    root = Path(__file__).resolve().parent.parent / "vendor/ssbh_wgpu/ssbh_wgpu/src"
    patch(root, "shader/skinning.wgsl", "parent_index: vec4<i32>\n", "parent_index: vec4<i32>,\n    object_transform: mat4x4<f32>,\n    normal_transform: mat4x4<f32>,\n")
    legacy_transform = """    position = (mesh_object_info.object_transform * vec4(position, 1.0)).xyz;
    normal = (mesh_object_info.normal_transform * vec4(normal, 0.0)).xyz;
    tangent = (mesh_object_info.object_transform * vec4(tangent, 0.0)).xyz;
    var out: VertexInput0;"""
    if legacy_transform in (root / "shader/skinning.wgsl").read_text(encoding="utf-8"):
        patch(root, "shader/skinning.wgsl", legacy_transform, "    var out: VertexInput0;")
    # Blender moves an object's rest geometry and then lets the armature deform it,
    # so the object transform goes before parenting/skinning, not after.
    patch(root, "shader/skinning.wgsl", """    var position = vertex.position0.xyz;
    var normal = vertex.normal0.xyz;
    var tangent = vertex.tangent0.xyz;
""", """    let rest_position = (mesh_object_info.object_transform * vec4(vertex.position0.xyz, 1.0)).xyz;
    let rest_normal = (mesh_object_info.normal_transform * vec4(vertex.normal0.xyz, 0.0)).xyz;
    let rest_tangent = (mesh_object_info.object_transform * vec4(vertex.tangent0.xyz, 0.0)).xyz;
    var position = rest_position;
    var normal = rest_normal;
    var tangent = rest_tangent;
""")
    patch(root, "shader/skinning.wgsl", "(transforms.transforms[bone_index] * vec4(vertex.position0.xyz, 1.0)",
          "(transforms.transforms[bone_index] * vec4(rest_position, 1.0)")
    patch(root, "shader/skinning.wgsl", "(transforms.transforms_inv_transpose[bone_index] * vec4(vertex.normal0.xyz, 0.0)",
          "(transforms.transforms_inv_transpose[bone_index] * vec4(rest_normal, 0.0)")
    patch(root, "shader/skinning.wgsl", "(transforms.transforms_inv_transpose[bone_index] * vec4(vertex.tangent0.xyz, 0.0)",
          "(transforms.transforms_inv_transpose[bone_index] * vec4(rest_tangent, 0.0)")
    patch(root, "model.rs", "    mesh_object_info_bind_group: crate::shader::skinning::bind_groups::BindGroup2,", """    mesh_object_info_bind_group: crate::shader::skinning::bind_groups::BindGroup2,
    mesh_object_info_buffer: wgpu::Buffer,
    parent_index: i32,""")
    legacy_doc = "/// Apply Blender object movement after skeletal deformation."
    if legacy_doc in (root / "model.rs").read_text(encoding="utf-8"):
        patch(root, "model.rs", legacy_doc, "/// Move the mesh like Blender: in armature rest space, before deformation.")
    patch(root, "model.rs", "struct BoneRenderData {", """impl RenderMesh {
    /// Move the mesh like Blender: in armature rest space, before deformation.
    pub fn set_object_transform(&self, queue: &wgpu::Queue, transform: glam::Mat4) {
        queue.write_buffer(&self.mesh_object_info_buffer, 0, bytemuck::bytes_of(
            &crate::shader::skinning::MeshObjectInfo {
                parent_index: glam::IVec4::new(self.parent_index, -1, -1, -1),
                object_transform: transform,
                normal_transform: transform.inverse().transpose(),
            }
        ));
    }
}

struct BoneRenderData {""")
    patch(root, "model/mesh_creation.rs", "                parent_index: glam::IVec4::new(parent_index, -1, -1, -1),", """                parent_index: glam::IVec4::new(parent_index, -1, -1, -1),
                object_transform: glam::Mat4::IDENTITY,
                normal_transform: glam::Mat4::IDENTITY,""")
    patch(root, "model/mesh_creation.rs", "            wgpu::BufferUsages::UNIFORM,\n        );\n\n        let mesh_object_info_bind_group", "            wgpu::BufferUsages::UNIFORM | wgpu::BufferUsages::COPY_DST,\n        );\n\n        let mesh_object_info_bind_group")
    patch(root, "model/mesh_creation.rs", "            mesh_object_info_bind_group,", "            mesh_object_info_bind_group,\n            mesh_object_info_buffer,\n            parent_index,")
    patch(root, "model.rs", "    /// Creates the data for rendering the collisions in `swing_prc`.", """    /// Fast path for Smash Viewport: reuse precomputed inverse rest matrices and
    /// skip debug skeleton joint uploads (Blender draws the skeleton).
    pub fn apply_world_transforms_fast(
        &mut self,
        queue: &wgpu::Queue,
        rest_inv: &[glam::Mat4],
        mutate: impl FnOnce(&mut [glam::Mat4; crate::animation::MAX_BONE_COUNT]),
    ) {
        mutate(&mut self.animation_transforms.world_transforms);
        let count = rest_inv.len().min(crate::animation::MAX_BONE_COUNT);
        for i in 0..count {
            let anim_transform = self.animation_transforms.world_transforms[i] * rest_inv[i];
            self.animation_transforms
                .animated_world_transforms
                .transforms[i] = anim_transform;
            self.animation_transforms
                .animated_world_transforms
                .transforms_inv_transpose[i] = anim_transform.inverse().transpose();
        }
        queue.write_data(
            &self.transforms.skinning_transforms,
            &[self.animation_transforms.animated_world_transforms],
        );
        queue.write_data(
            &self.transforms.world_transforms,
            &self.animation_transforms.world_transforms,
        );
    }

    /// Creates the data for rendering the collisions in `swing_prc`.""")
    patch(root, "model.rs", "    for mesh in meshes\n        .iter()\n        .filter(|m| m.material_label.contains(\"RENORMAL\"))", "    for mesh in meshes\n        .iter()\n        .filter(|m| m.is_visible && m.material_label.contains(\"RENORMAL\"))")
    patch(root, "model.rs", "    // Assume the pipeline is already set.\n    for mesh in meshes {", "    // Assume the pipeline is already set.\n    for mesh in meshes.iter().filter(|m| m.is_visible) {")
    patch(root, "renderer.rs", "        for model in render_models {\n            crate::model::dispatch_skinning(", "        for model in render_models.filter(|m| m.is_visible) {\n            crate::model::dispatch_skinning(")
    patch(root, "renderer.rs", "        for model in render_models {\n            crate::model::dispatch_renormal(", "        for model in render_models.filter(|m| m.is_visible) {\n            crate::model::dispatch_renormal(")
    patch(root, "uniforms.rs", "    let lighting_settings = program", """    // Opaque draw calls cover the framebuffer even when animated material alpha is zero.
    let mut shader_settings = shader_settings;
    shader_settings.w = material.shader_label.ends_with("_opaque") as u32;

    let lighting_settings = program""")
    patch(root, "shader/model.wgsl", "    return vec4(outColor, outAlpha);", """    // Preserve coverage for the viewport compositor and transparent captures.
    if per_material.shader_settings.w == 1u {
        outAlpha = 1.0;
    }
    return vec4(outColor, outAlpha);""")


if __name__ == "__main__":
    main()
