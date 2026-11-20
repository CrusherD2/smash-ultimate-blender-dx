//! World-space branches of main+0x369d650, before caller-side contact handling.
//! Static translations only: native collision-call traces are still required.
use glam::{Mat3, Mat4, Vec3};

#[derive(Clone, Copy, Debug)]
pub struct Segment {
    pub start: Vec3,
    pub end: Vec3,
    pub start_radius: f32,
    pub end_radius: f32,
    pub scale: f32,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Contact {
    pub correction: Vec3,
    pub segment_t: f32,
}

// Match native NEON EXT/FADD/FADDP order with the fourth lane equal to zero.
fn dot(a: Vec3, b: Vec3) -> f32 {
    let p = a * b;
    (p.z + p.x) + (0.0 + p.y)
}

// Native comparisons also turn an unordered parameter into zero.
fn parameter(value: f32) -> f32 {
    let upper = if value > 1.0 { 1.0 } else { value };
    if value >= 0.0 { upper } else { 0.0 }
}

/// Case 0. The native helper deliberately declines a coincident-center contact
/// below squared distance 1e-6; it does not invent a fallback push direction.
pub fn sphere(segment: Segment, center: Vec3, radius: f32) -> Option<Contact> {
    let axis = segment.end - segment.start;
    let length2 = dot(axis, axis);
    let t = parameter(if length2 >= 0.001 {
        dot(axis, center - segment.start) / length2
    } else {
        0.0
    });
    let difference = (segment.start + axis * t) - center;
    let distance2 = dot(difference, difference);
    if distance2 < 1e-6 {
        return None;
    }
    let combined_radius = (segment.end_radius * segment.scale * t + radius)
        + segment.start_radius * segment.scale * (1.0 - t);
    if combined_radius * combined_radius <= distance2 {
        return None;
    }
    let distance = if distance2 >= 0.0 {
        distance2.sqrt()
    } else {
        0.0
    };
    let correction = (difference * (combined_radius - distance)) / distance;
    Some(Contact {
        correction,
        segment_t: t,
    })
}

/// Case 1. Radii at the two collider endpoints can differ. The two closest
/// parameters follow the native sequential clamp, not an iterative segment
/// distance routine that would change behavior near endpoints or parallel axes.
pub fn capsule(
    segment: Segment,
    start: Vec3,
    end: Vec3,
    start_radius: f32,
    end_radius: f32,
) -> Option<Contact> {
    let axis = segment.end - segment.start;
    let collider_axis = end - start;
    let offset = start - segment.start;
    let length2 = dot(axis, axis);
    let collider_length2 = dot(collider_axis, collider_axis);
    let mutual = dot(axis, collider_axis);
    let projection = dot(axis, offset);
    let other_projection = dot(collider_axis, offset);
    let collider_t = parameter(
        (projection * mutual - length2 * other_projection)
            / (collider_length2 * length2 - mutual * mutual),
    );
    let t = parameter((projection + collider_t * mutual) / length2);
    let difference = (segment.start + axis * t) - (start + collider_axis * collider_t);
    let distance2 = dot(difference, difference);
    if distance2 < 1e-6 {
        return None;
    }
    let root_radius = segment.start_radius * segment.scale;
    let combined_radius = ((end_radius - start_radius) * collider_t + start_radius)
        + root_radius
        + (segment.end_radius * segment.scale - root_radius) * t;
    if combined_radius * combined_radius <= distance2 {
        return None;
    }
    let distance = if distance2 >= 0.0 {
        distance2.sqrt()
    } else {
        0.0
    };
    Some(Contact {
        correction: (difference * (combined_radius - distance)) / distance,
        segment_t: t,
    })
}

/// Case 2. Input normal and plane point have already been transformed by the
/// native collider update. Do not normalize here: that changes the native input.
pub fn plane(segment: Segment, point: Vec3, normal: Vec3) -> Option<Contact> {
    let offset = dot(normal, point);
    let distance = dot(normal, segment.end) - segment.end_radius * segment.scale;
    (distance < offset).then(|| Contact {
        correction: normal * (offset - distance),
        segment_t: 1.0,
    })
}

/// Case 4. Native focal oval: a sum-of-distances constraint with a separately
/// computed push direction. Its line parameter has only a lower bound.
pub fn oval(segment: Segment, start: Vec3, end: Vec3, radius: f32) -> Option<Contact> {
    let focus_axis = end - start;
    let half_distance = dot(focus_axis, focus_axis).sqrt() * 0.5;
    let major = (radius * radius + half_distance * half_distance).sqrt();
    let axis = segment.end - segment.start;
    let offset = segment.start - start;
    let length2 = dot(axis, axis);
    let focus_length2 = dot(focus_axis, focus_axis);
    let mutual = dot(axis, focus_axis);
    let raw_t = (dot(offset, focus_axis) * mutual - focus_length2 * dot(axis, offset))
        / (length2 * focus_length2 - mutual * mutual);
    let t = if raw_t >= 0.0 { raw_t } else { 0.0 };
    let point = segment.start + axis * t;
    let first_distance = dot(point - start, point - start).sqrt();
    let distance_sum = first_distance + dot(point - end, point - end).sqrt();
    if distance_sum < 0.001 {
        return None;
    }
    let root = segment.start_radius * segment.scale;
    let expanded = ((major + major) + (segment.end_radius * segment.scale - root) * t) + root;
    if expanded <= distance_sum {
        return None;
    }
    let direction = point - (start + focus_axis * (first_distance / (major + major)));
    Some(Contact {
        correction: super::float::normalize(direction, dot(direction, direction))
            * (expanded - distance_sum),
        segment_t: t,
    })
}

#[derive(Clone, Copy, Debug)]
pub struct Ellipsoid {
    pub axes: Vec3,
    pub basis: Mat3,
    pub inverse: Mat4,
}

/// Case 5. Transform to native collider coordinates, expand each semi-axis by
/// the interpolated segment radius, and resolve the radial penetration there.
pub fn ellipsoid(segment: Segment, shape: Ellipsoid) -> Option<Contact> {
    let m = shape.inverse;
    let a = segment.start;
    let b = segment.end;
    // The native start and end expressions intentionally use different orders.
    let start = ((m.w_axis.truncate() + a.x * m.x_axis.truncate()) + a.y * m.y_axis.truncate())
        + a.z * m.z_axis.truncate();
    let end = ((m.w_axis.truncate() + m.z_axis.truncate() * b.z) + m.x_axis.truncate() * b.x)
        + m.y_axis.truncate() * b.y;
    let axis = end - start;
    let length2 = dot(axis, axis);
    if length2.sqrt() < 0.01 {
        return None;
    }
    let t = parameter(if length2 >= 0.001 {
        dot(axis, -start) / length2
    } else {
        0.0
    });
    // Unlike cases 0/1, native case 5 does not multiply this radius by scale.
    let radius = (segment.end_radius - segment.start_radius) * t + segment.start_radius;
    let axes = shape.axes + Vec3::splat(radius);
    let reciprocal = Vec3::new(
        super::float::reciprocal(axes.x),
        super::float::reciprocal(axes.y),
        super::float::reciprocal(axes.z),
    );
    let point = reciprocal * (start + axis * t);
    let distance2 = dot(point, point);
    if !(distance2 >= 1e-6 && distance2 < 1.0) {
        return None;
    }
    let distance = distance2.sqrt();
    let local = axes * ((point * (1.0 - distance)) / distance);
    let world = (shape.basis.x_axis * local.x + shape.basis.y_axis * local.y)
        + shape.basis.z_axis * local.z;
    Some(Contact {
        correction: world,
        segment_t: t,
    })
}

/// Connection target preparation at main+0x36944e0..0x36945a0. This only computes
/// the two cached targets; applying them to chain tips is a later native phase.
pub fn connection_targets(start: Vec3, end: Vec3, length: f32, scale: f32) -> (Vec3, Vec3) {
    let delta = end - start;
    let distance = dot(delta, delta).sqrt();
    let limit = scale * length;
    if distance <= limit {
        return (start, end);
    }
    let ratio = limit / distance;
    let middle = (end + start) * 0.5;
    let half_delta = (delta * ratio) * 0.5;
    (middle - half_delta, middle + half_delta)
}

#[cfg(test)]
mod tests {
    use super::*;
    fn segment(start: Vec3, end: Vec3) -> Segment {
        Segment {
            start,
            end,
            start_radius: 0.0,
            end_radius: 0.0,
            scale: 1.0,
        }
    }

    #[test]
    fn sphere_distinguishes_tangent_penetration_and_coincident_axis() {
        let line = segment(Vec3::new(-2.0, 0.5, 0.0), Vec3::new(2.0, 0.5, 0.0));
        let contact = sphere(line, Vec3::ZERO, 1.0).unwrap();
        assert_eq!(Vec3::new(0.0, 0.5, 0.0), contact.correction);
        assert_eq!(0.5, contact.segment_t);
        assert!(sphere(line, Vec3::new(0.0, -0.5, 0.0), 1.0).is_none());
        assert!(sphere(line, Vec3::new(0.0, 0.5, 0.0), 1.0).is_none());
    }

    #[test]
    fn capsule_perpendicular_axes_resolve_at_midpoints() {
        let line = segment(Vec3::new(-2.0, 0.5, 0.0), Vec3::new(2.0, 0.5, 0.0));
        let hit = capsule(
            line,
            Vec3::new(0.0, 0.0, -2.0),
            Vec3::new(0.0, 0.0, 2.0),
            1.0,
            1.0,
        )
        .unwrap();
        assert_eq!(Vec3::new(0.0, 0.5, 0.0), hit.correction);
        assert_eq!(0.5, hit.segment_t);
    }

    #[test]
    fn plane_uses_tip_radius_and_only_moves_penetrating_side() {
        let mut line = segment(Vec3::Y, Vec3::Y * 0.25);
        line.end_radius = 0.5;
        let hit = plane(line, Vec3::ZERO, Vec3::Y).unwrap();
        assert_eq!(Vec3::Y * 0.25, hit.correction);
        line.end = Vec3::Y * 0.5;
        assert!(plane(line, Vec3::ZERO, Vec3::Y).is_none());
    }

    #[test]
    fn connection_preserves_midpoint_and_does_not_expand_short_pairs() {
        assert_eq!(
            (Vec3::X, Vec3::X * 3.0),
            connection_targets(Vec3::ZERO, Vec3::X * 4.0, 2.0, 1.0)
        );
        assert_eq!(
            (Vec3::ZERO, Vec3::X),
            connection_targets(Vec3::ZERO, Vec3::X, 2.0, 1.0)
        );
        assert_eq!(
            (Vec3::ZERO, Vec3::ZERO),
            connection_targets(Vec3::ZERO, Vec3::ZERO, 0.0, 1.0)
        );
    }
}
