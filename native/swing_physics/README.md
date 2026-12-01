# Live Swing Physics native library

Platform-neutral native swing physics solver and pose presentation for Smash
Ultimate Blender Deluxe. See the accompanying [MIT license](LICENSE). The
solver runs independently of Blender's GPU backend and the Smash Viewport
plugin.

Run `cargo test --locked` and `cargo build --release --locked` from this directory.
Copy `target/release/sub_swing_physics.dll` on Windows,
`libsub_swing_physics.so` on Linux, or `libsub_swing_physics.dylib` on macOS into
`../bin`. The build workflow builds and packages all three, with a universal
binary on macOS.

The version 1 C ABI creates one session from JSON skeleton metadata and packed
Swing PRC and optional Swing Blend PRC bytes. Bone order is stable. Rest transforms
are parent-local. Animated inputs and returned poses are absolute game-space
transforms. All matrices are contiguous column-major float32 values. Sample modes
are refresh, fixed 1/60 s step, seek, rebind, and manual step. Pose interpolation
does not change simulation state. The diagnostic response reports warnings,
errors, and indices of directly solved bones and end markers. A separate query
provides the bound collision geometry for the read-only PRC overlay. See
[`src/lib.rs`](src/lib.rs) and the
[Blender wrapper](../../source/swing/swing_native.py) for the function signatures.

The preview uses the PRC's collision data and explicit preview wind. The
solver reports unsupported alternate modes and skips supported chains or
colliders whose referenced bones are missing.

The headless Blender lifecycle test is `tests/swing/test_live_swing_physics_blender.py`.
Set `SUB_SWING_TEST_FIGHTER` to a local fighter folder with a matching c00 model,
`a00wait1.nuanmb`, motion list, Swing PRC, and Swing Blend PRC to run
`tests/swing/test_live_swing_physics_corpus_blender.py`.
