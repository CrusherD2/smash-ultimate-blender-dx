# Live IK floor contact

Find **Live Floor Contact** inside **Ultimate → Animation Tools → IK Tools**.
The compact view shows enable, floor height, and Plant/Release per limb.
Expand **Advanced** for tuning, body assistance, markers, and removal.
Calibration exposes marker editing and mirroring directly.

Create the usual IK controls first. Contact is evaluated by Blender constraints
and drivers while posing, playing, and scrubbing. It does not bake poses, add
keys to the current action, or change the IK stretch switches.

## Calibrate a model

1. Choose **Set Up Floor Contact**. Correction pauses during calibration.
2. Pose the feet flat. Choose **Edit Markers** for that foot. Move its Heel and Toe markers onto the bottom of the mesh. These
   are contact samples, not an automatic mesh collision calculation.
3. Choose **Mirror** to copy those offsets across the armature's
   local X axis. Mirroring uses rest geometry, so an asymmetric current pose
   does not change the saved opposite-side offsets.
4. Choose **Finish Calibration**. This records the flat orientation, captures
   the initial plant references, hides the markers, and returns to Pose Mode.
5. Save or update an **Armature Collection Preset**, with **IK Floor
   Calibration** included. Use that panel's **Link to Model Folder** for the
   existing automatic import matching. Calibration loaded before IK creation
   is retained and installed when the IK controls are created.

Hands use Palm and Fingers markers. Their calibration loads with contact off;
feet load with contact on. Calibrate hands flat against the floor before using
their optional orientation alignment. Body height, plant locations, scene
floor height, and animation-specific planting choices are not model calibration.

Toe discovery is case-insensitive and follows descendants of `ToeL`/`ToeR`
regardless of Blender's **Connected** flag. The deepest descendant containing
`Toe` in its name becomes the grounded pivot. Thus `ToeL → BaseToeL` grounds
`BaseToeL`; a longer chain grounds its last toe bone. Earlier segments move
with the foot around that final joint. For equal-depth branches, a stable name
order chooses one pivot; this is not a solver that pins multiple separate toes.

## Pose and plant

- **Floor Height** is a world Z value belonging to the scene, initially zero.
- **Floor Offset** (per limb, under Advanced) is added to Floor Height for
  that limb only, so one foot can rest higher or lower while the shared floor
  still moves both together.
- **Floor** keeps calibrated points above the plane and allows horizontal
  movement. The original IK control can still be dragged below the plane; the
  separate contact target stops at the floor.
- **Contact Softness** sets the height of the gentle approach zone. Zero gives
  a hard boundary. Above the zone, the target is unchanged. Softness never
  permits the calibrated points to penetrate the floor.
- **Plant** captures this limb's current location and holds its contact
  against the floor. **Release** clears manual planting, toe pinning, and automatic planting to
  restore sliding and lifting. The **Planted**
  property can also be keyframed. Plant markers are editable/keyframeable
  objects; use **Show Contact Markers** to expose them.
- **Auto Plant at Marker** attaches near that limb's saved plant marker and
  releases on lift or distance. Contact Softness also eases the release. Each
  limb operates independently. This is spatial attachment to editable markers,
  not first-touch detection of footsteps throughout a walking action. It needs
  no history cache or preprocessing and gives the same result on arbitrary seeks.
- **Horizontal Resistance** adds optional attraction toward that plant marker
  near the floor. It defaults to zero and does not accumulate simulated friction.
- **Align to Floor** uses the orientation recorded during flat calibration,
  preserving heading. **Lock Planted Rotation** holds a manually planted
  limb's rotation. **Follow Heel / Toe Contact** uses the lower contact point as the
  pivot; otherwise, horizontal planting uses the midpoint. Your rotation drives
  the roll; the assistant does not generate foot animation.

## Pin in Place

**Pin in Place** (in **IK Tools**, below Live Floor Contact) is the simple,
exact way to plant a foot or hand. It does not need floor calibration.

1. In Pose Mode, select the IK control (for example `FootIKL`).
2. On the first contact frame, choose **Pin Here**. The limb's actual pose on
   that frame (the deform `FootL`, not just the control) is recorded.
3. On the last contact frame, choose **End Pin Here**. The foot holds that
   spot through that frame inclusive and returns to its animation on the next
   frame. Pinning on 13 and ending on 20 holds frame 13's foot for 13-20.

It works backward too, when the frame you want to hold is the *last* contact
frame: choose **Pin Here** on that frame (say 20), then go back to the first
contact frame (13) and choose **End Pin Here**. The foot holds frame 20's
spot for 13-20 and follows its animation up to 12. Here **Release Blend**
eases *into* the pin over the frames before 13 instead of out of it after.

To put the foot back on exactly the same spot later (the foot returns to the
same contact), go to the frame it lands again and choose **Resume Pin**
instead of Pin Here. It holds the latest earlier pin's recorded spot, not
that frame's pose, so the two contacts match exactly; End Pin Here works as
usual. To reuse a different earlier pin, set **From Pin Frame** in the Adjust
Last Operation panel to any frame of that pin (0 = the latest pin before the
current frame).

How it works: pins use hidden duplicate skeletons, the **IK Pin Ghost**
armatures (solve, Pre and Out) in the **IK Pins** collection. They are copies
of the armature data, so pinning never enters Edit Mode or adds bones to your
rig. Imported animations often move the knee and foot along the leg (the leg
stretches from frame to frame), so the solve works on the leg's segments: the
ghost thigh spans hip to animated knee and the ghost shin animated knee to
animated foot, at that frame's lengths, and an IK swings them until the foot
is on the snapshot. The shin may also stretch a little, so the foot always
reaches. Where the animation squashes the shin (the foot pulled up close to
the knee), the knee takes less of the shin's swing and the foot slides the
last bit instead, so the knee cannot spin between frames. The deform thigh
and knee then take only that swing on top of their
own animated pose, the deform foot copies its snapshot exactly
(`SUB Pin Out` constraints), and the IK control is held at its own snapshot
(`SUB Pin`). The ghosts are deleted with the last limb pin.

Because pinned frames keep the animation's own bone offsets and differ only
by that swing, exported pins play cleanly at subframes (slowdown, Witch
Time), where the game blends each bone between whole frames. Where a pin
releases while the animated foot is far from the planted spot, the foot
still snaps back in one frame; a Release Blend of a few frames smooths that
too.

Influence is keyed with constant interpolation, so the timing shows in the
Dope Sheet.

This bypasses the per-frame match corrections (`BL_SUB_IK_MATCH_*`) that
make a matched rig reproduce the imported animation. Those corrections belong
to each frame, so holding only the IK control would still let the foot
wander. Because the pin is live, you can keep posing or keying the body
inside a pinned range and the foot stays planted.

The snapshots are parented to the armature object: the foot stays put while
`Trans`, the hips or any other parent move, and it moves with the character if
you relocate the whole armature object. Bones that are not IK controls are
held directly at their snapshot.

- If the body moves too far for the leg to reach the pinned spot, End Pin
  Here lists the frames that miss. Shorten the pin or bring the body closer.
- **Release Blend** sets the number of frames used to ease from the pin back
  into the animation when you choose End Pin Here. With 0, the bone releases on the next frame.
  For a backward pin, it eases in from the animation before the End Pin Here frame instead.
- With no bones selected, End Pin Here ends every pin running on the current
  frame, and the X button clears them.
- **Re-pin Here** inside a pin starts a new snapshot from that frame.
  **End Pin Here** after a pin has ended extends that pin to the current frame,
  unless an open pin (one you have not ended yet) starts later: then that pin
  reaches back to the current frame. Before a pin with nothing earlier to
  extend, End Pin Here also reaches that pin back.
- The **X** button clears the pin covering the current frame. Each pinned bone
  is listed with its frame ranges. Its trash button removes all of that bone's
  pins and its part of the ghost skeleton.
- Use these buttons to edit pins rather than moving the `SUB Pin` influence
  keys in the Dope Sheet.
- Bake & Remove IK/FK bakes pinned results into the deform bones. Removing an
  IK limb also removes its pins.

## Foot roll and toe curl

To keep the toe still while lifting the heel, leave `FootIK` and `ToeIK` in
place and rotate `FootRollIK`. It moves the ankle around the toe joint while
the terminal toe keeps its position and orientation.
Use `ToeIK` when you want to rotate the toe itself instead.

Multi-joint feet also get `ToeBendIKL/R` at the first toe joint. Rotate it to
bend the foot/ankle relative to that joint while keeping the toe chain still.
For `FootL -> ToeL -> BaseToeL`, `FootRollIKL` lifts the heel around `BaseToeL`;
`ToeBendIKL` adds articulation between `FootL` and `ToeL`. The controls combine,
and zero toe bend keeps the existing heel lift. `ToeIKL` still rotates the
terminal toe itself. A foot with just one toe bone gets no extra bend control.

The bend control is rotation-only and belongs to the IK Bones collection.
Fresh IK and matching install it; matching keys its neutral pose along with an
internal toe-orientation seed. Bake & Remove preserves the resulting deform
bone poses and removes both generated bones.

This motion does not require floor contact or **Pin Toe**. Floor correction
can translate the whole foot; disable it when testing an exact stationary toe.
The ankle target must be reachable, or leg stretch must be enabled. With
stretch off, an unreachable ankle target can still cause toe drift.

Reapply fresh IK to existing rigs to use the updated heel lift. Creation and
matching correct the pivot space automatically, including when `FootIK` and
the FK foot have different rest orientations. Existing nonzero roll poses can
change when their pivot is corrected or moved to a terminal toe.

**Pin Toe** holds the calibrated sample horizontally. If a backward rock puts
the heel below the toe, floor correction rests the heel on the floor and lets
the toe lift instead of forcing the heel underground. Contact markers affect
floor correction, not the anatomical hinge location.

The current rig has one anatomical roll hinge. A full heel/ball/toe-tip roll
system would add distinct pivots, as described in Blender's
[Rigify leg documentation](https://docs.blender.org/manual/en/latest/addons/rigging/rigify/rig_types/limbs.html).

## Stretch and body height

The existing stretch switch remains authoritative. With stretch on, the
endpoint follows the protected target without a new reach cap. With stretch
off, the original IK solver preserves limb length, so an unreachable target can
leave a gap. Floor protection describes the contact target: it cannot guarantee
an unreachable limb's mesh will meet that target.

**Set Up Body Height Adjustment** offers optional downward world-Z correction
of `Trans` to help feet reach. **Adjust Body Height** toggles it without editing
root keys. It is disabled while leg stretch is enabled. It requires an
unparented `Trans`, legs descending from it with standard transform inheritance,
and independent foot controls. Custom constrained ancestor hierarchies are
rejected rather than creating a dependency cycle. It is reach assistance, not a
balance solver: impossible horizontal reach or conflicting leg requirements
can still need manual posing. Body movement is preserved by default.

## Reversibility and scope

Switch off **Floor Contact** to restore the original IK targets' transforms.
**Remove Floor Contact** restores the solver's original target references and
removes this armature's contact helpers. The existing IK removal workflow also
cleans up contact for the removed limbs. Saved external calibration presets
remain available.

Helpers live in the **IK Floor Contact** collection and start hidden. Use
**Show Contact Markers** to reveal their editable markers; excluding the helper collection from
evaluation disables the mechanism. Foot protection uses the two calibrated
points, not every mesh vertex, so extreme sideways rolls may need additional
manual clearance. There is no wall, ledge, or moving-weapon contact mode here.
An armature linked into multiple scenes retains the floor-height scene chosen
when its contact helpers were created.

Regression checks run with:

```powershell
& 'C:\Program Files\Blender Foundation\Blender 4.5\blender.exe' --background --factory-startup --python-exit-code 1 --python tests/rig/test_floor_contact_blender.py
```
