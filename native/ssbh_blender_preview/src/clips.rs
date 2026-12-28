//! Stage models that play their own clip, so Blender doesn't have to evaluate them.
use std::path::Path;
use std::sync::Arc;

use glam::Mat4;
use ssbh_data::anim_data::{AnimData, GroupType, TrackValues};
use ssbh_wgpu::animation::{animate_skel, track_drives_mesh, visibility_at, AnimationTransforms};

use crate::Preview;

pub struct ModelClip {
    anim: Arc<AnimData>,
    /// Where the armature object is, in the game's axes.
    root: Mat4,
    pose: Box<AnimationTransforms>,
    /// (mesh, group, node) of every visibility track.
    visibility: Vec<(usize, usize, usize)>,
}

/// The clip with the bone names that an extra model was loaded with.
fn prefix_bones(anim: Arc<AnimData>, prefix: &str) -> Arc<AnimData> {
    if prefix.is_empty() {
        return anim;
    }
    let mut anim = (*anim).clone();
    // Its materials play from the shared copy.
    anim.groups.retain(|group| group.group_type != GroupType::Material);
    for group in &mut anim.groups {
        if group.group_type == GroupType::Transform {
            for node in &mut group.nodes {
                node.name.insert_str(0, prefix);
            }
        }
    }
    Arc::new(anim)
}

/// Whether two bone matrices are the same apart from rounding. Stages reach far from the
/// origin, where positions have fewer decimals.
fn same_pose(a: &Mat4, b: &Mat4) -> bool {
    let (a, b) = (a.to_cols_array(), b.to_cols_array());
    let reach = a[12].abs().max(a[13].abs()).max(a[14].abs());
    let size = a[..12].iter().fold(1.0f32, |m, v| m.max(v.abs()));
    a.iter().zip(&b).enumerate().all(|(i, (a, b))| {
        let limit = if i < 12 { 2e-3 * size } else { 0.02 + 2e-4 * reach };
        (a - b).abs() <= limit
    })
}

impl Preview {
    /// Let a model play `path` from now on. False, and nothing changes, when the clip doesn't
    /// give the pose that Blender set for this frame: something else moves the model too.
    pub fn start_model_clip(
        &mut self,
        index: usize,
        path: &str,
        bone_prefix: &str,
        root: Mat4,
        frame: f32,
    ) -> Result<bool, String> {
        let anim = match self.anim_files.get(path) {
            Some(anim) => anim.clone().ok_or("The clip can't be read")?,
            None => crate::read_material_anim(Path::new(path)).map(Arc::new)?,
        };
        let anim = prefix_bones(anim, bone_prefix);
        let (Some(skel), Some(render_model)) = (
            self.models.get(index).and_then(|m| m.find_skel()),
            self.render_models.get_mut(index),
        ) else {
            return Ok(false);
        };
        let mut pose = Box::new(AnimationTransforms::from_skel(skel));
        let hlpb = self.models[index].find_hlpb();
        animate_skel(&mut pose, skel, std::iter::once(&*anim), hlpb, frame);
        let count = self.model_caches[index].rest_inv.len();
        let mut same = true;
        render_model.apply_world_transforms_fast(
            &self.queue,
            &self.model_caches[index].rest_inv,
            |worlds| {
                same = (0..count).all(|i| same_pose(&worlds[i], &(root * pose.world_transforms[i])));
                false
            },
        );
        if !same {
            return Ok(false);
        }
        let mut visibility = Vec::new();
        for (g, group) in anim.groups.iter().enumerate() {
            if group.group_type != GroupType::Visibility {
                continue;
            }
            for (n, node) in group.nodes.iter().enumerate() {
                for (m, mesh) in render_model.meshes.iter().enumerate() {
                    if track_drives_mesh(&node.name, &mesh.name) {
                        visibility.push((m, g, n));
                    }
                }
            }
        }
        self.clips.insert(index, ModelClip { anim, root, pose, visibility });
        Ok(true)
    }

    pub fn set_clip_frame(&mut self, index: usize, frame: f32) {
        let (Some(clip), Some(model), Some(render_model)) = (
            self.clips.get_mut(&index),
            self.models.get(index),
            self.render_models.get_mut(index),
        ) else {
            return;
        };
        let cache = &self.model_caches[index];
        if !render_model.is_visible {
            return;
        }
        let mut appeared = false;
        for &(mesh, group, node) in &clip.visibility {
            if !cache.follows_clip.get(mesh).copied().unwrap_or(false) {
                continue;
            }
            let track = clip.anim.groups[group].nodes[node].tracks.first();
            if let Some(TrackValues::Boolean(values)) = track.map(|t| &t.values) {
                if !values.is_empty() {
                    let visible = visibility_at(values, frame);
                    let mesh = &mut render_model.meshes[mesh];
                    appeared |= visible && !mesh.is_visible;
                    mesh.is_visible = visible;
                }
            }
        }
        if appeared {
            render_model.mark_skinning_dirty();
        }
        let Some(skel) = model.find_skel() else {
            return;
        };
        let anims = std::iter::once(&*clip.anim);
        animate_skel(&mut clip.pose, skel, anims, model.find_hlpb(), frame);
        let (pose, root) = (&clip.pose.world_transforms, clip.root);
        render_model.apply_world_transforms_fast(&self.queue, &cache.rest_inv, |worlds| {
            let mut changed = false;
            for (world, pose) in worlds.iter_mut().zip(pose).take(cache.rest_inv.len()) {
                let new = root * *pose;
                changed |= *world != new;
                *world = new;
            }
            changed
        });
    }
}

#[cfg(test)]
mod tests {
    use super::same_pose;
    use glam::{Mat4, Vec3};

    #[test]
    fn allows_rounding_but_not_movement() {
        let far = Mat4::from_translation(Vec3::new(5000.0, 0.0, -300.0));
        assert!(same_pose(&far, &Mat4::from_translation(Vec3::new(5000.5, 0.01, -300.0))));
        assert!(!same_pose(&far, &Mat4::from_translation(Vec3::new(5003.0, 0.0, -300.0))));
        assert!(!same_pose(&Mat4::IDENTITY, &Mat4::from_translation(Vec3::new(0.1, 0.0, 0.0))));
        assert!(!same_pose(&Mat4::IDENTITY, &Mat4::from_rotation_y(0.01)));
    }
}
