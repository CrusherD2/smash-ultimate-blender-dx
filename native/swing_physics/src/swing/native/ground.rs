//! Terrain-line response, main+0x369e140. The game supplies up to eight
//! per-bone records; stage geometry acquisition is outside this numerical kernel.
use glam::{Quat, Vec2, Vec3};

#[derive(Clone, Debug)]
pub struct GroundLine {
    pub start: Vec2,
    pub end: Vec2,
    pub normal: Vec3,
    pub rotation: Quat,
    pub enabled: bool,
}

#[derive(Clone, Debug)]
pub struct GroundState {
    pub tip: Vec3,
    pub previous_tip: Vec3,
    pub redirect_wind: bool,
    /// Native helper scratch result, retained by the out-of-range branch.
    pub penetration: f32,
}

pub fn project_ground(
    state: &mut GroundState,
    lines: &[GroundLine],
    tip_radius: f32,
    scale: f32,
    skip: bool,
) {
    if skip {
        return;
    }
    for line in lines
        .iter()
        .filter(|line| line.enabled && line.normal.y > 0.0)
    {
        let denominator = if line.normal.y <= 0.5 {
            0.5
        } else {
            line.normal.y
        };
        let offset = Vec2::new(0.0, -3.5 / denominator);
        let start = line.start + offset;
        let end = line.end + offset;
        let axis = end - start;
        let length2 = axis.x * axis.x + axis.y * axis.y;
        if length2 == 0.0 {
            state.redirect_wind = false;
            continue;
        }
        let local = (line.rotation.conjugate() * state.tip).truncate();
        let from_start = local - start;
        let t = (axis.x * from_start.x + axis.y * from_start.y) / length2;
        let radius = tip_radius * scale + 3.5;
        let mut normal = line.normal.truncate();
        if t < 0.0 || t > 1.0 {
            let delta = local - if t < 0.0 { start } else { end };
            let distance2 = delta.x * delta.x + delta.y * delta.y;
            if radius * radius < distance2 {
                // Native result 3 still sets redirect and updates previous X/Z.
                normal = Vec2::ZERO;
            } else {
                let distance = distance2.sqrt();
                normal = delta * (1.0 / distance);
                state.penetration = radius - distance;
            }
        } else {
            let shifted = start + normal * radius;
            let remaining = local - shifted;
            let allowed = 0.0 <= normal.x * remaining.x + normal.y * remaining.y;
            let corrected = if allowed { local } else { shifted + axis * t };
            let delta = corrected - local;
            let squared = delta.x * delta.x + delta.y * delta.y;
            state.penetration = super::float::normalize(Vec3::splat(squared), squared).x;
            if allowed {
                state.redirect_wind = false;
                continue;
            }
        }
        let correction = line.rotation * normal.extend(0.0);
        state.tip += correction * state.penetration;
        if (line.rotation * line.normal).y > 0.0 {
            state.previous_tip.x = state.tip.x;
            state.previous_tip.z = state.tip.z;
        }
        // This is an assignment per processed record, not an OR of contacts.
        state.redirect_wind = true;
    }
}
