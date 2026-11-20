//! AArch64 estimate/refinement operations used by the native SIMD paths.
//! Midpoint quantization implements the architecture's estimate bins; these are
//! not the host CPU's reciprocal/square-root approximations. Default rounding,
//! finite game inputs, and unflushed subnormals are assumed pending FPCR traces.
//! Algorithm reference: ARM ARM estimate rules, cross-checked against QEMU's
//! target/arm/vfp_helper.c (stable-9.2). No emulator code is embedded here.
use glam::Vec3;

fn normalized(value: f32) -> (i32, u32) {
    let bits = value.to_bits() & 0x7fff_ffff;
    let exponent = (bits >> 23) as i32;
    let fraction = bits & 0x7f_ffff;
    if exponent != 0 {
        return (exponent, fraction);
    }
    let leading = 31 - fraction.leading_zeros();
    (
        leading as i32 - 22,
        (fraction << (23 - leading)) & 0x7f_ffff,
    )
}

fn compose(sign: u32, exponent: i32, estimate: u32) -> f32 {
    let magnitude = if exponent >= 255 {
        f32::INFINITY
    } else if exponent > 0 {
        f32::from_bits(((exponent as u32) << 23) | ((estimate & 255) << 15))
    } else {
        // The nine significant estimate bits make this exact except at
        // the normal/subnormal boundary, where the cast rounds to even.
        ((estimate as f64 / 256.0) * 2.0f64.powi(exponent - 127)) as f32
    };
    f32::from_bits(magnitude.to_bits() | sign)
}

pub(super) fn reciprocal_estimate(value: f32) -> f32 {
    if value.is_nan() {
        return value + value;
    }
    if value == 0.0 {
        return f32::INFINITY.copysign(value);
    }
    if value.is_infinite() {
        return 0.0f32.copysign(value);
    }
    let (exponent, fraction) = normalized(value);
    let bin = 256 + (fraction >> 15);
    let midpoint = (bin as f64 + 0.5) / 256.0;
    let estimate = (512.0 / midpoint).round() as u32;
    compose(value.to_bits() & 0x8000_0000, 253 - exponent, estimate)
}

pub(super) fn rsqrt_estimate(value: f32) -> f32 {
    if value.is_nan() {
        return value + value;
    }
    if value == 0.0 {
        return f32::INFINITY.copysign(value);
    }
    if value < 0.0 {
        return f32::NAN;
    }
    if value.is_infinite() {
        return 0.0;
    }
    let (exponent, fraction) = normalized(value);
    let midpoint = if exponent & 1 != 0 {
        ((128 + (fraction >> 16)) as f64 + 0.5) / 512.0
    } else {
        (((256 + (fraction >> 15)) & !1) as f64 + 1.0) / 512.0
    };
    let estimate = (256.0 / midpoint.sqrt()).round() as u32;
    compose(0, (380 - exponent) / 2, estimate)
}

fn reciprocal_step(a: f32, b: f32) -> f32 {
    if (a == 0.0 && b.is_infinite()) || (b == 0.0 && a.is_infinite()) {
        2.0
    } else {
        (-a).mul_add(b, 2.0)
    }
}
fn rsqrt_step(a: f32, b: f32) -> f32 {
    if (a == 0.0 && b.is_infinite()) || (b == 0.0 && a.is_infinite()) {
        1.5
    } else {
        (-a).mul_add(b, 3.0) * 0.5
    }
}

pub(super) fn reciprocal(value: f32) -> f32 {
    let estimate = reciprocal_estimate(value);
    let first = estimate * reciprocal_step(estimate, value);
    first * reciprocal_step(first, value)
}

pub(super) fn inverse_sqrt(value: f32) -> f32 {
    let estimate = rsqrt_estimate(value);
    let first = estimate * rsqrt_step(estimate, estimate * value);
    first * rsqrt_step(first, first * value)
}

pub(super) fn normalize(value: Vec3, length_squared: f32) -> Vec3 {
    let estimate = rsqrt_estimate(length_squared);
    let first = estimate * rsqrt_step(estimate, estimate * length_squared);
    let second = rsqrt_step(first, first * length_squared);
    if length_squared == 0.0 {
        Vec3::ZERO
    } else {
        (value * first) * second
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn estimate_bins_match_architectural_power_of_two_cases() {
        assert_eq!(0x3f7f8000, reciprocal_estimate(1.0).to_bits());
        assert_eq!(0x3f7f8000, rsqrt_estimate(1.0).to_bits());
        assert_eq!(0x3eff8000, rsqrt_estimate(4.0).to_bits());
        assert_eq!(0x3fff8000, rsqrt_estimate(0.25).to_bits());
        assert_eq!(0x3e7f8000, reciprocal_estimate(4.0).to_bits());
        assert_eq!(Vec3::ZERO, normalize(Vec3::ZERO, 0.0));
    }
}
