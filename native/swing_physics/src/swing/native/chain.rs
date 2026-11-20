//! Ordered chain-length constraints, main+0x3693c48..0x3693eb4.
use glam::Vec3;

#[derive(Clone, Debug)]
pub struct BonePosition {
    pub root: Vec3,
    pub tip: Vec3,
    /// Runtime +0xb0 (local tail X), before world scale.
    pub rest_length: f32,
}

fn limit(point: Vec3, anchor: Vec3, length: f32) -> Vec3 {
    let delta = point - anchor;
    let squared = delta * delta;
    let distance2 = (squared.z + squared.x) + (0.0 + squared.y);
    if length * length < distance2 {
        anchor + delta * (length / distance2.sqrt())
    } else {
        point
    }
}

/// One backward pass, then a root clamp and one forward pass. This deliberately
/// does not iterate to convergence or expand segments shorter than rest length.
/// The snapshots are runtime +0xde0 and +0xdf0, used by later native phases.
pub fn project_lengths(bones: &mut [BonePosition], scale: f32) -> (Vec<Vec3>, Vec<Vec3>) {
    for child in (1..bones.len()).rev() {
        let parent = child - 1;
        bones[parent].tip = limit(
            bones[parent].tip,
            bones[child].tip,
            bones[child].rest_length * scale,
        );
        bones[child].root = bones[parent].tip;
    }
    let backward = bones.iter().map(|b| b.tip).collect();
    if let Some(root) = bones.first_mut() {
        root.tip = limit(root.tip, root.root, root.rest_length * scale);
    }
    for child in 1..bones.len() {
        let anchor = bones[child - 1].tip;
        bones[child].tip = limit(bones[child].tip, anchor, bones[child].rest_length * scale);
        bones[child].root = anchor;
    }
    let forward = bones.iter().map(|b| b.tip).collect();
    (backward, forward)
}
