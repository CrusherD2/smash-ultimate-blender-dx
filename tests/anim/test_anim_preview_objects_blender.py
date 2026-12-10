"""End-to-end Blender test for auto-loading/hiding animation preview objects (items and throw victims)."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import importlib

import bpy
import numpy as np
from mathutils import Euler, Matrix, Vector

fixture = Path(__file__).resolve().parents[1] / "core" / "test_addon_registration_blender.py"
exec(compile(fixture.read_text().split("addon_utils.disable(MODULE")[0], str(fixture), "exec"))

preview_objs = importlib.import_module(MODULE + ".source.anim.anim_preview_objects")
anim = importlib.import_module(MODULE + ".source.anim.import_anim")
export = importlib.import_module(MODULE + ".source.anim.export_anim")
throw_preview = importlib.import_module(MODULE + ".source.anim.throw_preview")
addon_prefs = importlib.import_module(MODULE + ".source.core.addon_preferences")
ssbh_data_py = importlib.import_module(MODULE + ".dependencies.ssbh_data_py")


def _write_synthetic_model(folder: Path, bone_specs: list[tuple[str, Matrix, int | None]], mesh_name: str):
    """Write a minimal valid SSBU model folder (.numdlb, .numshb, .nusktb, .numatb)."""
    folder.mkdir(parents=True, exist_ok=True)

    skel = ssbh_data_py.skel_data.SkelData()
    for name, ssbh_mat, parent_idx in bone_specs:
        # ssbh_data_py stores row-major matrices (translation in last row).
        arr = np.array(ssbh_mat.transposed(), dtype=np.float32)
        skel.bones.append(ssbh_data_py.skel_data.BoneData(name, arr, parent_idx))
    skel.save(str(folder / "model.nusktb"))

    mesh = ssbh_data_py.mesh_data.MeshData()
    obj = ssbh_data_py.mesh_data.MeshObjectData(mesh_name, 0)
    obj.vertex_indices = np.array([0, 1, 2], dtype=np.uint32)
    pos = ssbh_data_py.mesh_data.AttributeData("Position0")
    pos.data = np.array(
        [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]],
        dtype=np.float32,
    )
    obj.positions = [pos]
    nrm = ssbh_data_py.mesh_data.AttributeData("Normal0")
    nrm.data = np.array(
        [[0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 1.0, 0.0]],
        dtype=np.float32,
    )
    obj.normals = [nrm]
    obj.parent_bone_name = bone_specs[0][0]
    mesh.objects = [obj]
    mesh.save(str(folder / "model.numshb"))

    matl = ssbh_data_py.matl_data.MatlData()
    matl.entries = [ssbh_data_py.matl_data.MatlEntryData("Mat0", "SFX_PBS_0100000008008269_opaque")]
    matl.save(str(folder / "model.numatb"))

    modl = ssbh_data_py.modl_data.ModlData()
    modl.model_name = "model"
    modl.skeleton_file_name = "model.nusktb"
    modl.material_file_names = ["model.numatb"]
    modl.mesh_file_name = "model.numshb"
    modl.entries = [ssbh_data_py.modl_data.ModlEntryData(mesh_name, 0, "Mat0")]
    modl.save(str(folder / "model.numdlb"))


def _make_fighter_armature(name: str):
    bpy.ops.object.armature_add()
    obj = bpy.context.object
    obj.name = name
    bpy.ops.object.mode_set(mode="EDIT")
    eb = obj.data.edit_bones
    eb[0].name = "Rot"
    eb[0].head, eb[0].tail = (0.0, 0.0, 0.0), (0.0, 1.0, 0.0)

    haver = eb.new("HaveR")
    haver.parent = eb[0]
    haver.head, haver.tail = (1.5, 0.5, 2.0), (1.5, 1.5, 2.0)

    throw = eb.new("Throw")
    throw.parent = eb[0]
    throw.head, throw.tail = (0.0, -1.0, 2.5), (0.0, 0.0, 2.5)
    bpy.ops.object.mode_set(mode="OBJECT")
    return obj


def _make_action(name: str):
    action = bpy.data.actions.new(name)
    return action


def _set_action(armature, action):
    if armature.animation_data is None:
        armature.animation_data_create()
    armature.animation_data.action = action


# 1. Pure motion-name classification checks (real hNN .nuanmb filenames + motion_list names)
assert preview_objs.item_for_motion("h06swing4bat.nuanmb") == "homerunbat"
assert preview_objs.item_for_motion("f02itembatswing4.nuanmb") == "homerunbat"
assert preview_objs.item_for_motion("item_bat_swing_4.001") == "homerunbat"
assert preview_objs.item_for_motion("f02itemclubswing4") == "club"
assert preview_objs.item_for_motion("item_sword_swing_dash") == "beamsword"
assert preview_objs.item_for_motion("item_lipstick_swing_1") == "ripstick"
assert preview_objs.item_for_motion("h04swing1.nuanmb") == "beamsword"
assert preview_objs.item_for_motion("h04swing4.nuanmb", swing_item="club") == "club"
assert preview_objs.item_for_motion("h04swing4charge.nuanmb") == "beamsword"
assert preview_objs.item_for_motion("h04swingdash.nuanmb") == "beamsword"
assert preview_objs.item_for_motion("h05itemhammerwait.nuanmb") == "hammer"
assert preview_objs.item_for_motion("h07itemscrew.nuanmb") is None
assert preview_objs.item_for_motion("h07screwfall") is None
assert preview_objs.item_for_motion("h08itemdragoonride.nuanmb") == "dragoonset"
assert preview_objs.item_for_motion("h08itemwarpstar.nuanmb") == "warpstar"
assert preview_objs.item_for_motion("h11itemshoot.nuanmb") == "raygun"
assert preview_objs.item_for_motion("h11itemshootairloop.nuanmb", shoot_item="fireflower") == "fireflower"
assert preview_objs.item_for_motion("h12itemscopefire.nuanmb") == "superscope"
assert preview_objs.item_for_motion("h13itemassist.nuanmb") == "assist"
assert preview_objs.item_for_motion("h14gekikarawait.nuanmb") is None
assert preview_objs.item_for_motion("h15itemgrasspull.nuanmb") == "grass"
assert preview_objs.item_for_motion("h16itemgenesisfire.nuanmb") == "genesisset"
assert preview_objs.item_for_motion("item_fflower_shoot_loop") == "fireflower"
assert preview_objs.item_for_motion("item_lgun_shoot_upper") == "raygun"
assert preview_objs.item_for_motion("item_revengeshooter_shoot_air") == "revengeshooter"
assert preview_objs.item_for_motion("item_magicpot_wait") == "magicpot"
assert preview_objs.item_for_motion("h00lighteat.nuanmb") == "maximtomato"
assert preview_objs.item_for_motion("h00lightget.nuanmb") == "pokeball"
assert preview_objs.item_for_motion("h01lightthrowf.nuanmb") == "pokeball"
assert preview_objs.item_for_motion("h02lightthrowairhi.nuanmb") == "pokeball"
assert preview_objs.item_plan_for_motion("h03heavythrowf.nuanmb") == (
    ("box", "carrierbox", "barrel", "powderbox"),
    "throw",
)
assert preview_objs.item_plan_for_motion("h08itemwarpstar.nuanmb") == (("warpstar",), "trans")
assert preview_objs.item_plan_for_motion("h08itemdragoonride.nuanmb") == (
    ("dragoonset", "dragoon"),
    "trans",
)
assert preview_objs.item_plan_for_motion("h08itemdragoonget.nuanmb") == (
    ("dragoonset", "dragoon"),
    "trans",
)
assert preview_objs.item_plan_for_motion("h16itemgenesisfire.nuanmb") == (
    ("genesisset", "genesis"),
    "haver",
)
assert preview_objs.item_for_motion("a00waititem.nuanmb") == "pokeball"
assert preview_objs.item_for_motion("a00itemhandgrip.nuanmb") == "beamsword"
assert preview_objs.item_for_motion("a00itemhandsmash.nuanmb") == "bumper"
assert preview_objs.item_for_motion("a00itemhandhave.nuanmb") == "bombhei"
assert preview_objs.item_for_motion("a00itemhandpickup.nuanmb") == "pokeball"
# Non-item moves must never false-match.
assert preview_objs.item_for_motion("a00attack11") is None
assert preview_objs.item_for_motion("c00shootdown.nuanmb") is None
assert preview_objs.item_for_motion("d00specialnshoot.nuanmb") is None
assert preview_objs.item_for_motion("g03slip.nuanmb") is None
assert preview_objs.item_for_motion("e01thrownzitabata.nuanmb") is None

assert preview_objs.victim_motion_for_action("a00throwf.nuanmb") == ("thrownf", True)
assert preview_objs.victim_motion_for_action("throw_hi") == ("thrownhi", True)
assert preview_objs.victim_motion_for_action("e00catch_wait") == ("capturewaithi", False)
assert preview_objs.victim_motion_for_action("e00catchdashpull") == ("capturepulledhi", False)
assert preview_objs.victim_motion_for_action("e01thrownf") is None
assert preview_objs.victim_motion_for_action("a00attack11") is None


context = bpy.context
scene = context.scene
ssp = scene.sub_scene_properties
assert "game_dump_folder" in addon_prefs.SUB_AddonPreferences.bl_rna.properties
fake_prefs = SimpleNamespace(
    game_dump_folder="",
    show_nuanmb_extension_on_import=False,
    show_rawanim_extension_on_import=True,
    toolbar_buttons=(),
)
original_get_prefs = addon_prefs.get_addon_preferences
addon_prefs.get_addon_preferences = lambda context=None: fake_prefs

fighter = _make_fighter_armature("Fighter")
fighter.location = (2.0, -1.0, 0.5)
# Pose HaveR with translation, rotation, AND non-unit bone scale (which must NOT stretch the held item!).
haver_pb = fighter.pose.bones["HaveR"]
haver_pb.rotation_mode = "QUATERNION"
haver_pb.location = (0.7, -0.4, 0.3)
haver_pb.rotation_quaternion = Euler((0.4, -0.6, 0.8), "XYZ").to_quaternion()
haver_pb.scale = (2.0, 2.0, 2.0)

throw_pb = fighter.pose.bones["Throw"]
throw_pb.location = (0.5, 0.25, 0.75)

# Keep fighter active in POSE mode to verify silent imports preserve user mode & active object!
context.view_layer.objects.active = fighter
fighter.select_set(True)
bpy.ops.object.mode_set(mode="POSE")

with TemporaryDirectory() as dump_root:
    dump = Path(dump_root)
    # Build bat with an offset Have grip bone in SSBU space.
    bat_have_ssbu = Matrix.Translation((0.0, 2.0, 0.5)) @ Matrix.Rotation(0.5, 4, "Z")
    _write_synthetic_model(
        dump / "item/homerunbat/model/body/c00",
        [("Root", Matrix.Identity(4), None), ("Have", bat_have_ssbu, 0)],
        "BatShape",
    )
    _write_synthetic_model(
        dump / "item/club/model/body/c00",
        [("Root", Matrix.Identity(4), None), ("Have", Matrix.Translation((0.0, 1.0, 0.0)), 0)],
        "ClubShape",
    )
    # Test non-body model subfolder fallback (e.g. model/normal/c00).
    _write_synthetic_model(
        dump / "item/superscope/model/normal/c00",
        [("Root", Matrix.Identity(4), None), ("Have", Matrix.Translation((0.0, 0.5, 0.0)), 0)],
        "ScopeShape",
    )
    _write_synthetic_model(
        dump / "item/box/model/body/c00",
        [("Root", Matrix.Identity(4), None), ("Have", Matrix.Translation((0.0, 0.5, 0.0)), 0)],
        "BoxShape",
    )
    _write_synthetic_model(
        dump / "fighter/mario/model/body/c00",
        [
            ("Trans", Matrix.Identity(4), None),
            ("Rot", Matrix.Translation((0.0, 1.0, 0.0)), 0),
            ("Hip", Matrix.Translation((0.0, 2.0, 0.0)), 1),
            ("Waist", Matrix.Translation((0.0, 1.5, 0.0)), 2),
            ("Neck", Matrix.Translation((0.0, 1.0, 0.0)), 3),
            ("Head", Matrix.Translation((0.0, 1.0, 0.0)), 3),
            ("ArmL", Matrix.Translation((1.0, 1.0, 0.0)), 3),
        ],
        "MarioShape",
    )

    # Write real .nuanmb clips for Mario's victim motions exercising ALL TransformFlags.
    mario_motion_dir = dump / "fighter/mario/motion/body/c00"
    mario_motion_dir.mkdir(parents=True, exist_ok=True)

    def _make_transform(t=(0.0, 0.0, 0.0), r=(0.0, 0.0, 0.0, 1.0), s=(1.0, 1.0, 1.0)):
        return ssbh_data_py.anim_data.Transform(list(s), list(r), list(t))

    def _add_bone_track(group, name, values, *, compensate_scale=False,
                        override_translation=False, override_rotation=False,
                        override_scale=False, override_compensate_scale=False):
        node = ssbh_data_py.anim_data.NodeData(name)
        track = ssbh_data_py.anim_data.TrackData("Transform")
        track.values = values
        track.compensate_scale = compensate_scale
        track.transform_flags = ssbh_data_py.anim_data.TransformFlags(
            override_translation=override_translation,
            override_rotation=override_rotation,
            override_scale=override_scale,
            override_compensate_scale=override_compensate_scale,
        )
        node.tracks.append(track)
        group.nodes.append(node)

    # e01capturewaithi: moves Hip.location away from rest so we verify switching to
    # override_translation thrownf resets Hip.location cleanly back to rest.
    cap_anim = ssbh_data_py.anim_data.AnimData()
    cap_anim.final_frame_index = 4.0
    cap_group = ssbh_data_py.anim_data.GroupData(ssbh_data_py.anim_data.GroupType.Transform)
    _add_bone_track(cap_group, "Hip", [_make_transform(t=(5.0, 3.0, -2.0))] * 5)
    cap_anim.groups.append(cap_group)
    cap_anim.save(str(mario_motion_dir / "e01capturewaithi.nuanmb"))

    # e01thrownf: tests every TransformFlag (including root override, zero-scale override,
    # compensate_scale vs override_compensate_scale).
    rot90_z = Euler((0.0, 0.0, 1.5707963), "XYZ").to_quaternion()
    rot90_xyzw = (rot90_z.x, rot90_z.y, rot90_z.z, rot90_z.w)
    thrown_anim = ssbh_data_py.anim_data.AnimData()
    thrown_anim.final_frame_index = 4.0
    thrown_group = ssbh_data_py.anim_data.GroupData(ssbh_data_py.anim_data.GroupType.Transform)
    _add_bone_track(
        thrown_group, "Trans",
        [_make_transform(t=(9.0, 9.0, 9.0), r=rot90_xyzw, s=(3.0, 3.0, 3.0))] * 5,
        override_translation=True, override_rotation=True, override_scale=True,
    )
    _add_bone_track(
        thrown_group, "Hip",
        [_make_transform(t=(8.0, 8.0, 8.0), r=rot90_xyzw, s=(1.0, 1.0, 1.0))] * 5,
        override_translation=True,
    )
    _add_bone_track(
        thrown_group, "Waist",
        [_make_transform(t=(0.0, 1.5, 0.0), s=(2.0, 2.0, 2.0))] * 5,
    )
    _add_bone_track(
        thrown_group, "Neck",
        [_make_transform(t=(0.0, 1.0, 0.0), s=(1.0, 1.0, 1.0))] * 5,
        compensate_scale=True, override_compensate_scale=False,
    )
    _add_bone_track(
        thrown_group, "Head",
        [_make_transform(t=(0.0, 1.0, 0.0), s=(1.0, 1.0, 1.0))] * 5,
        compensate_scale=True, override_compensate_scale=True,
    )
    _add_bone_track(
        thrown_group, "ArmL",
        [_make_transform(t=(1.0, 1.0, 0.0), r=rot90_xyzw, s=(0.0, 0.0, 0.0))] * 5,
        override_scale=True,
    )
    thrown_anim.groups.append(thrown_group)
    thrown_anim.save(str(mario_motion_dir / "e01thrownf.nuanmb"))

    # Keep fighter active in POSE mode.
    context.view_layer.objects.active = fighter
    fighter.select_set(True)
    bpy.ops.object.mode_set(mode="POSE")

    fake_prefs.game_dump_folder = str(dump)
    ssp.anim_preview_load_items = True
    ssp.anim_preview_load_throws = True
    ssp.anim_preview_victim_fighter = "mario"

    act_bat = _make_action("h06swing4bat")
    act_swing4 = _make_action("h04swing4")
    act_scope = _make_action("h12itemscopefire")
    act_heavy = _make_action("h03heavythrowf")
    act_club = _make_action("f02itemclubswing4")
    act_attack = _make_action("a00attack11")
    act_throwf = _make_action("a00throwf")
    act_catchwait = _make_action("e00catchwait")

    # Start on bat swing and enable feature.
    _set_action(fighter, act_bat)
    ssp.auto_load_anim_objects = True

    assert context.view_layer.objects.active == fighter
    assert fighter.mode == "POSE"

    bat_arma = preview_objs._find_cached_preview_armature(scene, "item", "homerunbat", fighter.name)
    assert bat_arma is not None, f"Bat not loaded; status={preview_objs.get_status_note()}"
    assert not bat_arma.hide_viewport and not bat_arma.hide_render
    bat_meshes = [o for o in bat_arma.children_recursive if o.type == "MESH"]
    assert bat_meshes and all(not m.hide_viewport and not m.hide_render for m in bat_meshes)

    # Verify exact grip alignment: bat's Have bone world pos/rot matches fighter's HaveR, with unit item scale!
    depsgraph = context.evaluated_depsgraph_get()
    eval_fighter = fighter.evaluated_get(depsgraph)
    eval_bat = bat_arma.evaluated_get(depsgraph)
    haver_world = eval_fighter.matrix_world @ eval_fighter.pose.bones["HaveR"].matrix
    bat_have_world = eval_bat.matrix_world @ eval_bat.pose.bones["Have"].matrix

    haver_loc, haver_rot, _ = haver_world.decompose()
    bat_have_loc, bat_have_rot, _ = bat_have_world.decompose()
    _, _, bat_obj_scale = eval_bat.matrix_world.decompose()

    assert (bat_have_loc - haver_loc).length < 1e-4, f"Grip loc mismatch: {bat_have_loc} vs {haver_loc}"
    assert abs(bat_have_rot.dot(haver_rot)) > 1.0 - 1e-4, f"Grip rot mismatch: {bat_have_rot} vs {haver_rot}"
    assert (bat_obj_scale - Vector((1.0, 1.0, 1.0))).length < 1e-4, f"Item stretched by hand scale: {bat_obj_scale}"

    # Switch to shared h04swing4 with Swing Item = club -> loads/shows club.
    ssp.anim_preview_swing_item = "club"
    _set_action(fighter, act_swing4)
    preview_objs.sync_scene(context)
    club_arma = preview_objs._find_cached_preview_armature(scene, "item", "club", fighter.name)
    assert club_arma is not None
    assert bat_arma.hide_viewport and bat_arma.hide_render
    assert all(m.hide_viewport and m.hide_render for m in bat_meshes)
    assert not club_arma.hide_viewport and not club_arma.hide_render

    # Switch to h12itemscopefire (whose model lives in model/normal/c00) -> loads/shows superscope.
    _set_action(fighter, act_scope)
    preview_objs.sync_scene(context)
    scope_arma = preview_objs._find_cached_preview_armature(scene, "item", "superscope", fighter.name)
    assert scope_arma is not None and not scope_arma.hide_viewport
    assert club_arma.hide_viewport

    # Switch to h03heavythrowf -> box loads and attaches to fighter's Throw bone (not HaveR).
    _set_action(fighter, act_heavy)
    preview_objs.sync_scene(context)
    box_arma = preview_objs._find_cached_preview_armature(scene, "item", "box", fighter.name)
    assert box_arma is not None and not box_arma.hide_viewport
    assert scope_arma.hide_viewport
    depsgraph = context.evaluated_depsgraph_get()
    eval_fighter = fighter.evaluated_get(depsgraph)
    eval_box = box_arma.evaluated_get(depsgraph)
    throw_world = eval_fighter.matrix_world @ eval_fighter.pose.bones["Throw"].matrix
    box_have_world = eval_box.matrix_world @ eval_box.pose.bones["Have"].matrix
    assert (box_have_world.translation - throw_world.translation).length < 1e-4

    # Switch to normal attack -> bat, club, scope, and box all hide.
    _set_action(fighter, act_attack)
    preview_objs.sync_scene(context)
    assert bat_arma.hide_viewport and club_arma.hide_viewport and scope_arma.hide_viewport and box_arma.hide_viewport

    # Return to bat swing -> cached bat unhides (same object, no duplicate!).
    _set_action(fighter, act_bat)
    preview_objs.sync_scene(context)
    assert not bat_arma.hide_viewport and club_arma.hide_viewport
    assert preview_objs._find_cached_preview_armature(scene, "item", "homerunbat", fighter.name) == bat_arma

    # Switch to throw_f -> bat hides, Mario victim loads, links Rot -> Throw, and animates!
    _set_action(fighter, act_throwf)
    preview_objs.sync_scene(context)
    assert bat_arma.hide_viewport
    victim_arma = preview_objs._find_cached_preview_armature(scene, "victim", "mario", fighter.name)
    assert victim_arma is not None, f"Victim not loaded; status={preview_objs.get_status_note()}"
    assert not victim_arma.hide_viewport and not victim_arma.hide_render
    assert victim_arma.sub_make_thrown and victim_arma.sub_thrown_attacker == fighter
    assert victim_arma.animation_data and victim_arma.animation_data.action is not None
    thrown_action = victim_arma.animation_data.action

    depsgraph = context.evaluated_depsgraph_get()
    eval_fighter = fighter.evaluated_get(depsgraph)
    eval_victim = victim_arma.evaluated_get(depsgraph)
    throw_world = eval_fighter.matrix_world @ eval_fighter.pose.bones["Throw"].matrix
    victim_rot_world = eval_victim.matrix_world @ eval_victim.pose.bones["Rot"].matrix
    assert (victim_rot_world.translation - throw_world.translation).length < 1e-4

    # Switch to catch_wait -> same Mario victim switches to capturewaithi action (which translates Hip).
    _set_action(fighter, act_catchwait)
    preview_objs.sync_scene(context)
    assert not victim_arma.hide_viewport
    catch_action = victim_arma.animation_data.action
    assert catch_action is not None and catch_action != thrown_action
    scene.frame_set(1)
    context.view_layer.update()
    assert victim_arma.pose.bones["Hip"].location.length > 0.5

    # Return to throw_f -> reuses cached thrown_action AND respects ALL TransformFlags!
    _set_action(fighter, act_throwf)
    preview_objs.sync_scene(context)
    assert victim_arma.animation_data.action == thrown_action
    scene.frame_set(1)
    context.view_layer.update()

    # 1. Root bone Trans had override_translation + override_rotation + override_scale -> stays at rest!
    trans_pb = victim_arma.pose.bones["Trans"]
    assert trans_pb.location.length < 1e-4, f"Root override_translation ignored: {trans_pb.location}"
    assert abs(trans_pb.rotation_quaternion.w) > 1.0 - 1e-4, f"Root override_rotation ignored: {trans_pb.rotation_quaternion}"
    assert (trans_pb.scale - Vector((1.0, 1.0, 1.0))).length < 1e-4, f"Root override_scale ignored: {trans_pb.scale}"

    # 2. Hip had override_translation -> must NOT retain stale location from capturewaithi!
    hip_pb = victim_arma.pose.bones["Hip"]
    assert hip_pb.location.length < 1e-4, f"Hip stale location not reset on override_translation: {hip_pb.location}"
    assert abs(hip_pb.rotation_quaternion.w) < 0.85, f"Hip animated rotation missing: {hip_pb.rotation_quaternion}"

    # 3. Neck (compensate_scale=True, override_compensate_scale=False) divides out Waist's 2x scale -> 0.5.
    neck_pb = victim_arma.pose.bones["Neck"]
    assert (neck_pb.scale - Vector((0.5, 0.5, 0.5))).length < 1e-4, f"compensate_scale broken: {neck_pb.scale}"

    # 4. Head (compensate_scale=True, override_compensate_scale=True) skips scale compensation -> 1.0!
    head_pb = victim_arma.pose.bones["Head"]
    assert (head_pb.scale - Vector((1.0, 1.0, 1.0))).length < 1e-4, f"override_compensate_scale ignored: {head_pb.scale}"

    # 5. ArmL (override_scale=True with raw scale=(0,0,0) and 90-deg rotation) keeps unit scale AND valid rotation!
    arml_pb = victim_arma.pose.bones["ArmL"]
    assert (arml_pb.scale - Vector((1.0, 1.0, 1.0))).length < 1e-4, f"ArmL override_scale broken: {arml_pb.scale}"
    assert abs(arml_pb.rotation_quaternion.w) < 0.85, f"ArmL rotation destroyed by overridden zero scale: {arml_pb.rotation_quaternion}"

    # Switch to normal attack -> Mario victim hides.
    _set_action(fighter, act_attack)
    preview_objs.sync_scene(context)
    assert victim_arma.hide_viewport and victim_arma.hide_render

    # Turning off the toggle hides any visible item immediately.
    _set_action(fighter, act_bat)
    preview_objs.sync_scene(context)
    assert not bat_arma.hide_viewport
    ssp.auto_load_anim_objects = False
    assert bat_arma.hide_viewport

    # Load Victim on Current Animation works on custom/non-throw animations even with auto-load OFF,
    # and must stay visible across subsequent sync_scene ticks until the animation changes.
    _set_action(fighter, act_attack)
    res = bpy.ops.sub.load_victim_on_current_anim()
    assert res == {"FINISHED"}, f"load_victim_on_current_anim failed: {preview_objs.get_status_note()}"
    assert not victim_arma.hide_viewport and not victim_arma.hide_render
    assert victim_arma.sub_make_thrown and victim_arma.sub_thrown_attacker == fighter
    preview_objs.sync_scene(context)
    assert not victim_arma.hide_viewport, "Manually loaded victim was hidden by sync_scene while auto-load was OFF!"
    _set_action(fighter, act_bat)
    preview_objs.sync_scene(context)
    assert victim_arma.hide_viewport, "Manually loaded victim did not hide after switching away from forced action!"

    # Re-load victim on act_attack with auto-load OFF, then confirm it stays pinned when auto-load turns ON
    # and hides when switching away.
    _set_action(fighter, act_attack)
    assert bpy.ops.sub.load_victim_on_current_anim() == {"FINISHED"}
    assert not victim_arma.hide_viewport
    ssp.auto_load_anim_objects = True
    preview_objs.sync_scene(context)
    assert not victim_arma.hide_viewport
    _set_action(fighter, act_bat)
    preview_objs.sync_scene(context)
    assert victim_arma.hide_viewport

    # Animation Layers / NLA: when the base action sits on an NLA track and active action is an upper layer
    # (e.g. "AnimLayer") or None, the held item must stay visible instead of hiding.
    track = fighter.animation_data.nla_tracks.new()
    track.strips.new("Base", 1, act_bat)
    fighter.animation_data.action = None
    preview_objs.sync_scene(context)
    assert not bat_arma.hide_viewport, "Held item hid when base action moved into NLA/Animation Layers!"
    act_layer = _make_action("AnimLayer")
    fighter.animation_data.action = act_layer
    preview_objs.sync_scene(context)
    assert not bat_arma.hide_viewport, "Held item hid when editing an upper Animation Layer!"
    fighter.animation_data.nla_tracks.remove(track)

    # Main fighter's animation folder takes precedence over the victim's dump folder (for grabs & throws).
    main_motion_dir = dump / "custom_main_motion"
    main_motion_dir.mkdir(parents=True, exist_ok=True)
    main_cap = ssbh_data_py.anim_data.AnimData()
    main_cap.final_frame_index = 4.0
    main_cap_group = ssbh_data_py.anim_data.GroupData(ssbh_data_py.anim_data.GroupType.Transform)
    _add_bone_track(main_cap_group, "Hip", [_make_transform(t=(1.0, 2.0, 3.0))] * 5)
    main_cap.groups.append(main_cap_group)
    main_cap_path = main_motion_dir / "e01capturewaithi.nuanmb"
    main_cap.save(str(main_cap_path))

    ssp.animation_import_folder_path = str(main_motion_dir)
    _set_action(fighter, act_catchwait)
    preview_objs.sync_scene(context)
    assert victim_arma.animation_data.action.get(preview_objs.PREVIEW_ACTION_SOURCE_KEY) == str(main_cap_path.resolve()), (
        "Victim did not prefer the main fighter's animation folder over the victim's dump folder!"
    )
    # Selecting/exporting the victim must resolve to the main armature's animation folder, not the victim's dump folder.
    assert Path(anim.anim_folder_for_armature(victim_arma)).resolve() == main_motion_dir.resolve()

    # Picking a specific victim animation from the main armature's folder overrides auto-matching.
    custom_victim_path = main_motion_dir / "c00specials_thrown.nuanmb"
    main_cap.save(str(custom_victim_path))
    listed = [p.name for p in preview_objs.list_attacker_anim_files(fighter, scene)]
    assert "c00specials_thrown.nuanmb" in listed and "e01capturewaithi.nuanmb" in listed
    bpy.ops.sub.pick_victim_anim(anim_file=str(custom_victim_path))
    assert victim_arma.animation_data.action.get(preview_objs.PREVIEW_ACTION_SOURCE_KEY) == str(custom_victim_path.resolve())
    bpy.ops.sub.clear_victim_anim()
    assert ssp.anim_preview_victim_anim == ""

    # Exporting a preview victim auto-enables the Thrown preset (THROWN_KEEP_BONES only, Include List,
    # Export Only Keep List) and restores the previous scene export settings afterwards.
    _set_action(fighter, act_throwf)
    preview_objs.sync_scene(context)
    old_active_for_export = context.view_layer.objects.active
    ssp.anim_override_use_exclude_list = True
    ssp.anim_export_keep_list_only = False
    ssp.anim_override_armature_name = fighter.name
    ssp.anim_override_bone_list.clear()
    for b in fighter.data.bones:
        item = ssp.anim_override_bone_list.add()
        item.name = b.name

    context.view_layer.objects.active = victim_arma
    assert export._apply_victim_thrown_preset(context)
    assert ssp.anim_override_use_exclude_list is False
    assert ssp.anim_export_keep_list_only is True
    assert [b.name for b in ssp.anim_override_bone_list] == ["ArmL", "Head", "Hip", "Neck", "Waist"]
    # Cancelling restores the previous non-victim export settings cleanly.
    assert export._restore_victim_thrown_preset(context)
    assert ssp.anim_override_use_exclude_list is True
    assert ssp.anim_export_keep_list_only is False
    assert ssp.anim_override_armature_name == fighter.name

    # Actual export on the preview victim auto-exports with the Thrown preset turned on
    # (excluding Trans/Rot and stripping translation) and restores scene settings afterwards.
    scene.sub_doctor.run_before_export = False
    victim_export_path = main_motion_dir / "exported_victim_thrownf.nuanmb"
    fake_export_op = SimpleNamespace(
        filepath=str(victim_export_path),
        include_transform_track=True,
        include_material_track=True,
        include_visibility_track=True,
        first_blender_frame=1,
        last_blender_frame=5,
        transform_compensate_scale=False,
        transform_override_translation=False,
        transform_override_rotation=False,
        transform_override_scale=False,
        transform_override_compensate_scale=False,
        report=lambda *args, **kwargs: None,
    )
    list(export.SUB_OP_anim_export.export_steps(fake_export_op, context))
    exported_data = ssbh_data_py.anim_data.read_anim(str(victim_export_path))
    exported_nodes = [
        n
        for g in exported_data.groups
        if g.group_type == ssbh_data_py.anim_data.GroupType.Transform
        for n in g.nodes
    ]
    assert {n.name for n in exported_nodes} == {"ArmL", "Head", "Hip", "Neck", "Waist"}
    assert all(n.tracks[0].transform_flags.override_translation for n in exported_nodes)
    assert all(list(v.translation) == [0.0, 0.0, 0.0] for n in exported_nodes for v in n.tracks[0].values)
    assert ssp.anim_override_use_exclude_list is True
    assert ssp.anim_export_keep_list_only is False
    assert ssp.anim_override_armature_name == fighter.name

    # Batch export on the preview victim also auto-exports with the Thrown preset turned on.
    ssp.action_export_list.clear()
    batch_item = ssp.action_export_list.add()
    batch_item.name = "batch_victim_thrownf"
    batch_item.action = victim_arma.animation_data.action
    batch_item.export = True
    fake_export_op.directory = str(main_motion_dir)
    fake_export_op.use_auto_range = False
    scene.frame_end = 5
    list(export.SUB_OP_batch_export_anim.export_steps(fake_export_op, context))
    batch_data = ssbh_data_py.anim_data.read_anim(str(main_motion_dir / "batch_victim_thrownf.nuanmb"))
    batch_nodes = [
        n
        for g in batch_data.groups
        if g.group_type == ssbh_data_py.anim_data.GroupType.Transform
        for n in g.nodes
    ]
    assert {n.name for n in batch_nodes} == {"ArmL", "Head", "Hip", "Neck", "Waist"}
    assert all(n.tracks[0].transform_flags.override_translation for n in batch_nodes)
    assert all(list(v.translation) == [0.0, 0.0, 0.0] for n in batch_nodes for v in n.tracks[0].values)
    assert ssp.anim_override_use_exclude_list is True
    assert ssp.anim_export_keep_list_only is False

    # Non-victim armature does NOT auto-enable the Thrown preset.
    context.view_layer.objects.active = fighter
    assert not export._apply_victim_thrown_preset(context)
    assert ssp.anim_export_keep_list_only is False
    context.view_layer.objects.active = old_active_for_export

    ssp.animation_import_folder_path = ""

    # Clear Preview Objects removes all managed objects, orphaned preview materials, and empty collection.
    preview_mats = {
        mat.name
        for obj in bpy.data.objects
        if preview_objs.is_preview_object(obj) and isinstance(obj.data, bpy.types.Mesh)
        for mat in obj.data.materials
        if mat is not None
    }
    bpy.ops.sub.clear_anim_preview_objects()
    assert not any(preview_objs.is_preview_object(o) for o in bpy.data.objects)
    assert bpy.data.collections.get(preview_objs.PREVIEW_COLLECTION_NAME) is None
    assert not any(name in bpy.data.materials for name in preview_mats)

# Regression test: solid_preview._changed must tolerate removed Material StructRNAs.
solid_preview = importlib.import_module(MODULE + ".source.model.material.solid_preview")
dead_mat = bpy.data.materials.new("TempDeadMat")
dead_mat.use_nodes = True
old_index = solid_preview._index
try:
    solid_preview._index = {"catalog": {12345: {"material": dead_mat, "meshes": []}}}
    bpy.data.materials.remove(dead_mat)
    solid_preview._changed(scene, SimpleNamespace(updates=()))
finally:
    solid_preview._index = old_index

addon_prefs.get_addon_preferences = original_get_prefs
print("ANIM PREVIEW OBJECTS TEST PASSED")
