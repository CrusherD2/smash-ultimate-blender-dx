//! Caller-side contact and connection ordering in main+0x3694350..0x3694ab4.
use super::collision::{self, Contact, Ellipsoid, Segment};
use glam::Vec3;

#[derive(Clone, Copy, Debug)]
pub enum Shape {
    Inactive,
    Sphere {
        center: Vec3,
        radius: f32,
    },
    Capsule {
        start: Vec3,
        end: Vec3,
        start_radius: f32,
        end_radius: f32,
    },
    Plane {
        point: Vec3,
        normal: Vec3,
    },
    Oval {
        start: Vec3,
        end: Vec3,
        radius: f32,
    },
    Ellipsoid(Ellipsoid),
}

impl Shape {
    pub fn query(self, segment: Segment) -> Option<Contact> {
        match self {
            Self::Inactive => None,
            Self::Sphere { center, radius } => collision::sphere(segment, center, radius),
            Self::Capsule {
                start,
                end,
                start_radius,
                end_radius,
            } => collision::capsule(segment, start, end, start_radius, end_radius),
            Self::Plane { point, normal } => collision::plane(segment, point, normal),
            Self::Oval { start, end, radius } => collision::oval(segment, start, end, radius),
            Self::Ellipsoid(shape) => collision::ellipsoid(segment, shape),
        }
    }
}

#[derive(Clone, Debug)]
pub struct Collider {
    /// Runtime two-word collider membership mask, not a PRC list index.
    pub mask: u128,
    pub shape: Shape,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Endpoint {
    pub connection: usize,
    pub end: usize,
}

#[derive(Clone, Debug)]
pub struct Body {
    pub root: Vec3,
    pub tip: Vec3,
    pub parent: Option<usize>,
    pub root_radius: f32,
    pub tip_radius: f32,
    pub scale: f32,
    pub flags: u32,
    pub mask: u128,
    pub contact: bool,
    pub links: [Option<Endpoint>; 2],
    /// +0xe00, last collision-phase position.
    pub collision_tip: Vec3,
    /// +0xe10; written only for a pair of connection targets.
    pub connection_tip: Vec3,
}

#[derive(Clone, Debug)]
pub struct Connection {
    pub start: usize,
    pub end: usize,
    pub root_radius: f32,
    pub tip_radius: f32,
    pub length: f32,
    pub mask: u128,
    pub targets: [Vec3; 2],
}

/// Resolved body/connection indices must be checked when constructing the model.
/// Contact flags are cleared during force seeding, not between these passes.
pub fn collide_bones(bodies: &mut [Body], selected: &[usize], colliders: &[Collider]) {
    for &index in selected {
        if bodies[index].flags & 8 != 0 {
            continue;
        }
        for collider in colliders {
            if bodies[index].mask & collider.mask == 0 {
                continue;
            }
            let body = &bodies[index];
            let start = body.parent.map(|i| bodies[i].tip).unwrap_or(body.root);
            let segment = Segment {
                start,
                end: body.tip,
                start_radius: body.root_radius,
                end_radius: body.tip_radius,
                scale: body.scale,
            };
            if let Some(contact) = collider.shape.query(segment) {
                bodies[index].tip += contact.correction;
                bodies[index].contact = true;
            }
        }
        bodies[index].collision_tip = bodies[index].tip;
    }
}

/// This visits ALL connections for each native chain group. Consequently it can
/// move bodies whose integration has not happened yet in the current update.
/// Each hit moves both actual endpoints before querying the next collider.
pub fn collide_connections(
    bodies: &mut [Body],
    connections: &[Connection],
    colliders: &[Collider],
    model_scale: f32,
) {
    for connection in connections {
        if bodies[connection.start].flags & bodies[connection.end].flags & 32 != 0
            || !(0.001 < connection.root_radius)
        {
            continue;
        }
        for collider in colliders {
            if connection.mask & collider.mask == 0 || matches!(collider.shape, Shape::Plane { .. })
            {
                continue;
            }
            let segment = Segment {
                start: bodies[connection.start].tip,
                end: bodies[connection.end].tip,
                start_radius: connection.root_radius,
                end_radius: connection.tip_radius,
                scale: model_scale,
            };
            if let Some(contact) = collider.shape.query(segment) {
                let start_weight = 1.0 - contact.segment_t;
                bodies[connection.start].tip += contact.correction * start_weight;
                bodies[connection.end].tip += contact.correction * contact.segment_t;
                bodies[connection.start].contact = true;
                bodies[connection.end].contact = true;
            }
        }
    }
}

/// Cache every connection target before assigning any of them to the current
/// group's bones. Sequential immediate assignment changes cloth behavior.
pub fn cache_connection_targets(bodies: &[Body], connections: &mut [Connection], model_scale: f32) {
    for connection in connections {
        let (start, end) = collision::connection_targets(
            bodies[connection.start].tip,
            bodies[connection.end].tip,
            connection.length,
            model_scale,
        );
        connection.targets = [start, end];
    }
}

pub fn apply_connection_targets(
    bodies: &mut [Body],
    selected: &[usize],
    connections: &[Connection],
) {
    for &index in selected {
        let body = &mut bodies[index];
        if body.flags & 16 != 0 {
            continue;
        }
        let Some(first) = body.links[0] else {
            continue;
        };
        let first = connections[first.connection].targets[first.end];
        if let Some(second) = body.links[1] {
            let second = connections[second.connection].targets[second.end];
            body.tip = (first + second) * 0.5;
            body.connection_tip = body.tip;
        } else {
            body.tip = first;
        }
    }
}

/// Per-bone environment planes +0x1d0 and +0x300 run AFTER connection targets.
/// They use the segment tip radius +0xd4, independently of terrain's +0x120.
pub fn collide_environment(body: &mut Body, planes: &[Shape; 2]) {
    for plane in planes {
        if let Shape::Plane { point, normal } = *plane {
            if let Some(contact) = collision::plane(
                Segment {
                    start: body.root,
                    end: body.tip,
                    start_radius: body.root_radius,
                    end_radius: body.tip_radius,
                    scale: body.scale,
                },
                point,
                normal,
            ) {
                body.tip += contact.correction;
                body.contact = true;
            }
        }
    }
    body.collision_tip = body.tip;
}
