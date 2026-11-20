//! Pose and root-motion preparation in main+0x3692ddc..0x36932e8.
use glam::{Mat4, Vec3};

/// Shared translation applied before integration. `motion` and `root_delta`
/// are userdata +0x2f0 and +0xd20, in the game's world units. The chain flag
/// +0x80 bit 0 suppresses the root-delta contribution with a second addition.
pub fn translation(motion: Vec3, root_delta: Vec3, seconds: f32, timestep: f32) -> (Vec3, Vec3) {
    let displacement = motion * (seconds * 60.0);
    let squared = displacement * displacement;
    let distance = ((squared.z + squared.x) + (0.0 + squared.y)).sqrt() * 0.3;
    let mut response = 0.3;
    if timestep * 12.0 < distance {
        response = ((timestep * 12.0) / distance) * 0.3;
    }
    let cancellation = Vec3::ZERO - root_delta * 0.6;
    (displacement * (1.0 - response) - cancellation, cancellation)
}

/// Preserve the native FMLA order; collider binding uses a different order.
pub fn animated_point(world: Mat4, local: Vec3) -> Vec3 {
    let xy = world
        .y_axis
        .truncate()
        .mul_add(Vec3::splat(local.y), world.x_axis.truncate() * local.x);
    let xyz = world.z_axis.truncate().mul_add(Vec3::splat(local.z), xy);
    world.w_axis.truncate().mul_add(Vec3::ONE, xyz)
}

#[derive(Clone, Debug)]
pub struct PreparedBone {
    pub tip: Vec3,
    pub previous_tip: Vec3,
    /// Runtime +0x40, an animated X-axis vector at the previous stored length.
    pub goal: Vec3,
}

/// Positive-rate ordinary branch. Pose comes from the current animation while
/// tip, previous tip, and stored length come from persistent simulation state.
/// This does not perform initialization, teleport detection, or zero-rate scale
/// adjustment, which are separate native branches.
pub fn prepare_bone(
    tip: Vec3,
    previous_tip: Vec3,
    stored_length: f32,
    animated_world: Mat4,
    translation: Vec3,
    cancellation: Vec3,
    suppress_root_motion: bool,
) -> PreparedBone {
    let mut tip = tip + translation;
    let mut previous_tip = previous_tip + translation;
    if suppress_root_motion {
        tip += cancellation;
        previous_tip += cancellation;
    }
    // The two zero products are intentional: match the native FMLA sequence.
    let goal = animated_world.z_axis.truncate().mul_add(
        Vec3::ZERO,
        animated_world
            .y_axis
            .truncate()
            .mul_add(Vec3::ZERO, animated_world.x_axis.truncate() * stored_length),
    );
    PreparedBone {
        tip,
        previous_tip,
        goal,
    }
}
