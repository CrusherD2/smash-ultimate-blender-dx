//! World-space preparation from main+0x3698850. These functions take resolved
//! bone matrices; unresolved Hash40 bindings are handled by the caller.
use glam::{Mat4, Vec3};

/// main+0x36988f4..0x3698944: add the three products first, then translation.
/// The decompiler reassociates this expression; follow the instructions.
pub fn point(world: Mat4, local: Vec3) -> Vec3 {
    ((world.x_axis.truncate() * local.x + world.y_axis.truncate() * local.y)
        + world.z_axis.truncate() * local.z)
        + world.w_axis.truncate()
}

pub fn scale(world: Mat4) -> f32 {
    let squares = world.x_axis * world.x_axis;
    ((squares.z + squares.x) + (squares.w + squares.y)).sqrt()
}

pub fn sphere(center: Vec3, radius: f32, world: Mat4) -> (Vec3, f32) {
    (point(world, center), scale(world) * radius)
}

pub fn capsule(
    start: Vec3,
    end: Vec3,
    start_radius: f32,
    end_radius: f32,
    start_world: Mat4,
    end_world: Mat4,
) -> (Vec3, Vec3, f32, f32) {
    (
        point(start_world, start),
        point(end_world, end),
        scale(start_world) * start_radius,
        scale(end_world) * end_radius,
    )
}

pub fn oval(
    start: Vec3,
    end: Vec3,
    radius: f32,
    start_world: Mat4,
    end_world: Mat4,
) -> (Vec3, Vec3, f32) {
    (
        point(start_world, start),
        point(end_world, end),
        scale(start_world) * radius,
    )
}

/// The PRC loader normalizes the local normal, then forms its point as n*d.
/// The runtime helper transforms and normalizes the normal with the bone basis
/// (not its inverse transpose), which matters for nonuniform scale.
pub fn plane(normal: Vec3, distance: f32, world: Mat4) -> (Vec3, Vec3) {
    let squared = normal * normal;
    let local = super::float::normalize(normal, (squared.z + squared.x) + (0.0 + squared.y));
    let transformed = (world.x_axis.truncate() * local.x + world.y_axis.truncate() * local.y)
        + world.z_axis.truncate() * local.z;
    let squared = transformed * transformed;
    (
        point(world, local * distance),
        super::float::normalize(transformed, (squared.z + squared.x) + (0.0 + squared.y)),
    )
}

/// Ellipsoid loader main+0x36bcf0c..50 converts degrees with 0x44716e0.
/// Helper 0x03d7950 mode 0 composes qZ * (qY * qX). Runtime preparation
/// preserves the raw axes and composes local center/rotation with the bone.
pub fn ellipsoid(
    center: Vec3,
    rotation_degrees: Vec3,
    axes: Vec3,
    world: Mat4,
) -> super::collision::Ellipsoid {
    let angles = rotation_degrees * f32::from_bits(0x3c8efa35);
    let rotation = glam::Quat::from_rotation_z(angles.z)
        * (glam::Quat::from_rotation_y(angles.y) * glam::Quat::from_rotation_x(angles.x));
    let basis = world * Mat4::from_rotation_translation(rotation, center);
    super::collision::Ellipsoid {
        axes,
        basis: glam::Mat3::from_cols(
            basis.x_axis.truncate(),
            basis.y_axis.truncate(),
            basis.z_axis.truncate(),
        ),
        inverse: basis.inverse(),
    }
}
