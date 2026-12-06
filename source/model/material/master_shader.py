import bpy

from . import matl_params
from . import material_inputs
from ....dependencies import ssbh_data_py

from bpy.types import (
    Nodes, NodeLinks, NodeFrame, NodeGroupInput, ShaderNodeMath, ShaderNodeMixRGB,
    ShaderNodeSeparateColor, ShaderNodeCombineColor, ShaderNodeGamma, ShaderNodeVertexColor,
    ShaderNodeTree, NodeSocketColor, NodeSocketFloat, NodeTree, ShaderNodeInvert)

def get_master_shader_name():
    return 'Smash Ultimate Master Shader'

def add_color_input(node_group_node_tree: ShaderNodeTree, name: str, rgb_default_value: tuple[float, float, float]):
    input: NodeSocketColor = node_group_node_tree.inputs.new('NodeSocketColor', name)
    input.default_value = rgb_default_value + (1.0,) # This final alpha value is inaccessible, the true alpha value should be stored in a seperate socket

def add_float_input(node_group_node_tree: ShaderNodeTree, name: str, default_value: float):
    input: NodeSocketFloat = node_group_node_tree.inputs.new('NodeSocketFloat', name)
    input.default_value = default_value

def add_floats(node_tree: ShaderNodeTree):
    ParamId = ssbh_data_py.matl_data.ParamId
    custom_float_values = [
        ParamId.CustomFloat0.value,
        ParamId.CustomFloat1.value,
        ParamId.CustomFloat2.value,
        ParamId.CustomFloat3.value,
        ParamId.CustomFloat4.value,
        ParamId.CustomFloat5.value,
        ParamId.CustomFloat6.value,
        ParamId.CustomFloat7.value,
        ParamId.CustomFloat8.value,
        ParamId.CustomFloat9.value,
        ParamId.CustomFloat10.value,
        ParamId.CustomFloat11.value,
        ParamId.CustomFloat12.value,
        ParamId.CustomFloat13.value,
        ParamId.CustomFloat14.value,
        ParamId.CustomFloat15.value,
        ParamId.CustomFloat16.value,
        ParamId.CustomFloat17.value,
        ParamId.CustomFloat18.value,
        ParamId.CustomFloat19.value,
    ]
    for custom_float_value in custom_float_values:
        socket_name = matl_params.param_id_to_ui_name[custom_float_value] 
        input = node_tree.interface.new_socket(in_out='INPUT', socket_type='NodeSocketFloat', name=socket_name)
        input.default_value = 0.0

def create_inputs(node_tree, name_to_inputs):
    for _, inputs in name_to_inputs.items():
        for socket_type, name, default in inputs:
            input = node_tree.interface.new_socket(in_out='INPUT', socket_type=socket_type, name=name)
            input.default_value = default

def create_bool_inputs_4_0_hack(node_tree, name_to_inputs):
    """
    In 4.0 seems like NodeSocketBool no longer can be used.
    Will use NodeSocketFloat until its fixed
    """
    for _, inputs in name_to_inputs.items():
        for socket_type, name, default in inputs:
            input = node_tree.interface.new_socket(in_out='INPUT', socket_type="NodeSocketFloat", name=name)
            input.default_value = default

def create_vec4_inputs(node_tree: NodeTree):
    for socket_params in matl_params.vec4_param_name_to_socket_params.values():
        x_input = node_tree.interface.new_socket(in_out='INPUT', socket_type='NodeSocketFloat', name=socket_params.x_socket_name)
        y_input = node_tree.interface.new_socket(in_out='INPUT', socket_type='NodeSocketFloat', name=socket_params.y_socket_name)
        z_input = node_tree.interface.new_socket(in_out='INPUT', socket_type='NodeSocketFloat', name=socket_params.z_socket_name)
        w_input = node_tree.interface.new_socket(in_out='INPUT', socket_type='NodeSocketFloat', name=socket_params.w_socket_name)
        x_input.default_value = socket_params.default_value[0]
        y_input.default_value = socket_params.default_value[1]
        z_input.default_value = socket_params.default_value[2]
        w_input.default_value = socket_params.default_value[3]

def create_texture_input_sockets(node_group_node_tree: NodeTree):
    for socket_params in matl_params.texture_param_name_to_socket_params.values():
        rgb_socket = node_group_node_tree.interface.new_socket(in_out="INPUT", socket_type='NodeSocketColor', name=socket_params.rgb_socket_name)
        alpha_socket = node_group_node_tree.interface.new_socket(in_out="INPUT", socket_type='NodeSocketFloat', name=socket_params.alpha_socket_name)
        # The alpha value of a RGB 'Color' socket is innaccessible, so the actual alpha value needs to be stored in a separate socket.
        rgb_socket.default_value = socket_params.default_rgba[0:3] + (1.0,) # The comma is for tuple concatentation, otherwise `(1.0)` evaluates to a float and causes an exception
        alpha_socket.default_value = socket_params.default_rgba[3]

def hide_unlinked_outputs(node):
    outputs = node.outputs
    if hasattr(outputs, 'foreach_set'):
        outputs.foreach_set('hide', [not output.is_linked for output in outputs])
        return
    for output in outputs:
        if output.is_linked is False:
            output.hide = True

def create_master_shader():
    master_shader_name = get_master_shader_name()
    # Check if already exists and just skip if it does
    if bpy.data.node_groups.get(master_shader_name, None) is not None:
        return

    # Make the Node Group directly without attaching a dummy material or adding
    # hundreds of interface sockets before building internal nodes/links.
    # Blender updates every GroupInput socket on every nodes.new()/links.new(),
    # so building internal nodes first with a single GroupInput added last is ~20x faster.
    node_group_node_tree = bpy.data.node_groups.new(master_shader_name, 'ShaderNodeTree')
    inner_nodes = node_group_node_tree.nodes
    inner_links = node_group_node_tree.links

    # Principled Shader Node
    cycles_shader = inner_nodes.new('ShaderNodeBsdfPrincipled')
    cycles_shader.name = 'cycles_shader'
    cycles_shader.label = 'Cycles Principled'
    cycles_shader.inputs['Emission Strength'].default_value = 1.0

    # Diffuse Frame
    diffuse_main_frame: NodeFrame = inner_nodes.new('NodeFrame')
    diffuse_main_frame.name = 'diffuse_main_frame'
    diffuse_main_frame.label = 'Diffuse Color Stuff'
    diffuse_main_frame.use_custom_color = True
    diffuse_main_frame.color = (0.13, 0.13, 0.13)

    # Mix Col Textures Sub Frame
    mix_col_textures_frame: NodeFrame = inner_nodes.new('NodeFrame')
    mix_col_textures_frame.name = 'mix_col_textures_frame'
    mix_col_textures_frame.label = 'Mix Col Textures'

    color_set_5_scale: ShaderNodeMath = inner_nodes.new('ShaderNodeMath')
    color_set_5_scale.name = 'color_set_5_scale'
    color_set_5_scale.label = 'Color Set 5 Scale'
    color_set_5_scale.operation = 'MULTIPLY'
    color_set_5_scale.inputs[0].default_value = 3.0

    one_minus_color_set_5_alpha: ShaderNodeMath = inner_nodes.new('ShaderNodeMath')
    one_minus_color_set_5_alpha.name = 'one_minus_color_set_5_alpha'
    one_minus_color_set_5_alpha.label = '1 - colorSet5Alpha'
    one_minus_color_set_5_alpha.operation = 'SUBTRACT'
    one_minus_color_set_5_alpha.inputs[0].default_value = 1.0
    one_minus_color_set_5_alpha.use_clamp = True

    col_map_mix_factor: ShaderNodeMath = inner_nodes.new('ShaderNodeMath')
    col_map_mix_factor.name = 'col_map_mix_factor'
    col_map_mix_factor.label = 'Col Map Mix Factor'
    col_map_mix_factor.operation = 'SUBTRACT'
    col_map_mix_factor.use_clamp = True

    col_map_mix: ShaderNodeMixRGB = inner_nodes.new('ShaderNodeMixRGB')
    col_map_mix.name = 'col_map_mix'
    col_map_mix.label = 'Col Map Mix'
    col_map_mix.blend_type = 'MIX'

    # Apply Fake SSS SubFrame
    fake_sss_frame: NodeFrame = inner_nodes.new('NodeFrame')
    fake_sss_frame.name = 'fake_sss_frame'
    fake_sss_frame.label = 'Apply Fake SSS'

    separate_prm_r: ShaderNodeSeparateColor = inner_nodes.new('ShaderNodeSeparateColor')
    separate_prm_r.mode = 'RGB'
    separate_prm_r.name = 'separate_prm_r'
    separate_prm_r.label = 'Separate PRM R'

    fake_sss_factor: ShaderNodeMath = inner_nodes.new('ShaderNodeMath')
    fake_sss_factor.name = 'fake_sss_factor'
    fake_sss_factor.label = 'Fake SSS Factor'
    fake_sss_factor.operation = 'MULTIPLY'

    cv11_combine: ShaderNodeCombineColor = inner_nodes.new('ShaderNodeCombineColor')
    cv11_combine.mode = 'RGB'
    cv11_combine.name = 'cv11_combine'
    cv11_combine.label = 'CV 11 RGB from X,Y,Z'

    fake_sss_color_mix: ShaderNodeMixRGB = inner_nodes.new('ShaderNodeMixRGB')
    fake_sss_color_mix.name = 'fake_sss_color_mix'
    fake_sss_color_mix.label = 'Fake SSS Color Mix'
    fake_sss_color_mix.blend_type = 'MIX'

    # Apply CV 13 SubFrame
    cv13_frame: NodeFrame = inner_nodes.new('NodeFrame')
    cv13_frame.name = 'cv13_frame'
    cv13_frame.label = 'Apply CV13 (Diffuse Color Scale)'

    cv13_combine = inner_nodes.new('ShaderNodeCombineColor')
    cv13_combine.mode = 'RGB'
    cv13_combine.name = 'cv13_combine'
    cv13_combine.label = 'CV 13 Combine'

    cv13_multiply: ShaderNodeMixRGB = inner_nodes.new('ShaderNodeMixRGB')
    cv13_multiply.name = 'cv13_multiply'
    cv13_multiply.label = 'CV 13 Multiply'
    cv13_multiply.blend_type = 'MULTIPLY'
    cv13_multiply.inputs[0].default_value = 1.0

    # Baked Lighting SubFrame
    baked_lighting_frame: NodeFrame = inner_nodes.new('NodeFrame')
    baked_lighting_frame.name = 'baked_lighting_frame'
    baked_lighting_frame.label = "Apply Baked Lighting"

    baked_lighting_alpha_invert: ShaderNodeInvert = inner_nodes.new('ShaderNodeInvert')
    baked_lighting_alpha_invert.name = 'baked_lighting_alpha_invert'
    baked_lighting_alpha_invert.label = "Baked Lighting Alpha Invert"

    baked_lighting_texture_boost: ShaderNodeMixRGB = inner_nodes.new('ShaderNodeMixRGB')
    baked_lighting_texture_boost.name = 'baked_lighting_texture_boost'
    baked_lighting_texture_boost.label = 'Baked Lighting Texture Boost'
    baked_lighting_texture_boost.inputs[0].default_value = 1.0
    baked_lighting_texture_boost.inputs[2].default_value = (8.0, 8.0, 8.0, 8.0)

    baked_lighting_mix: ShaderNodeMixRGB = inner_nodes.new('ShaderNodeMixRGB')
    baked_lighting_mix.name = 'baked_lighting_mix'
    baked_lighting_mix.label = 'Baked Lighting Mix'

    # PRM Frame Time
    prm_frame = inner_nodes.new('NodeFrame')
    prm_frame.name = 'prm_frame'
    prm_frame.label = 'PRM Stuff'

    prm_compare_cv30_x = inner_nodes.new('ShaderNodeMath')
    prm_compare_cv30_x.name = 'prm_compare_cv30_x'
    prm_compare_cv30_x.label = 'Compare CV30 X'
    prm_compare_cv30_x.operation = 'COMPARE'
    prm_compare_cv30_x.inputs[0].default_value = 0
    prm_compare_cv30_x.inputs[2].default_value = 0.00001

    prm_metal_minimum = inner_nodes.new('ShaderNodeMath')
    prm_metal_minimum.name = 'prm_metal_minimum'
    prm_metal_minimum.label = 'PRM Metal Override'
    prm_metal_minimum.operation = 'MINIMUM'

    prm_separate_prm_rgb = inner_nodes.new('ShaderNodeSeparateColor')
    prm_separate_prm_rgb.mode = 'RGB'
    prm_separate_prm_rgb.name = 'prm_separate_prm_rgb'
    prm_separate_prm_rgb.label = 'Separate PRM RGB'

    prm_multiply_prm_alpha = inner_nodes.new('ShaderNodeMath')
    prm_multiply_prm_alpha.name = 'prm_multiply_prm_alpha'
    prm_multiply_prm_alpha.label = 'Specular Boost'
    prm_multiply_prm_alpha.operation = 'MULTIPLY'
    prm_multiply_prm_alpha.inputs[0].default_value = 2.5

    prm_custom_vector_47_rgb_override = inner_nodes.new('ShaderNodeMixRGB')
    prm_custom_vector_47_rgb_override.name = 'prm_custom_vector_47_rgb_override'
    prm_custom_vector_47_rgb_override.label = 'Custom Vector 47 RGB Overrider'
    prm_custom_vector_47_rgb_override.blend_type = 'MIX'

    prm_custom_vector_47_alpha_override = inner_nodes.new('ShaderNodeMixRGB')
    prm_custom_vector_47_alpha_override.name = 'prm_custom_vector_47_alpha_override'
    prm_custom_vector_47_alpha_override.label = 'Custom Vector 47 Alpha Overrider'
    prm_custom_vector_47_alpha_override.blend_type = 'MIX'

    # NOR Frame Time
    nor_frame = inner_nodes.new('NodeFrame')
    nor_frame.name = 'nor_frame'
    nor_frame.label = 'NOR Map Stuff'

    nor_separate_rgb = inner_nodes.new('ShaderNodeSeparateColor')
    nor_separate_rgb.mode = 'RGB'
    nor_separate_rgb.name = 'nor_separate_rgb'
    nor_separate_rgb.label = 'Separate NOR RGB'

    nor_combine_rgb = inner_nodes.new('ShaderNodeCombineColor')
    nor_combine_rgb.mode = 'RGB'
    nor_combine_rgb.name = 'nor_combine_rgb'
    nor_combine_rgb.label = 'Combine R + G'
    nor_combine_rgb.inputs['Blue'].default_value = 1.0

    nor_normal_map = inner_nodes.new('ShaderNodeNormalMap')
    nor_normal_map.name = 'nor_normal_map'
    nor_normal_map.label = 'Normal Map'

    # Alpha Frame Time
    alpha_frame = inner_nodes.new('NodeFrame')
    alpha_frame.name = 'alpha_frame'
    alpha_frame.label = 'Alpha stuff'

    alpha_maximum = inner_nodes.new('ShaderNodeMath')
    alpha_maximum.name = 'alpha_maximum'
    alpha_maximum.label = 'Max Alpha'
    alpha_maximum.operation = 'MAXIMUM'

    alpha_color_set1_scale = inner_nodes.new('ShaderNodeMath')
    alpha_color_set1_scale.name = 'alpha_color_set1_scale'
    alpha_color_set1_scale.label = 'colorSet1 Alpha Scale'
    alpha_color_set1_scale.operation = 'MULTIPLY'
    alpha_color_set1_scale.inputs[1].default_value = 2.0

    # Emission Frame Time
    emission_frame = inner_nodes.new('NodeFrame')
    emission_frame.name = 'emission_frame'
    emission_frame.label = 'Emission Stuff'

    emission_multiply = inner_nodes.new('ShaderNodeMixRGB')
    emission_multiply.name = 'emission_multiply'
    emission_multiply.label = 'CV3 Emission Multiplier'
    emission_multiply.blend_type = 'MULTIPLY'
    emission_multiply.inputs[0].default_value = 1.0

    emission_mix_rgb = inner_nodes.new('ShaderNodeMixRGB')
    emission_mix_rgb.name = 'emission_mix_rgb'
    emission_mix_rgb.label = 'Emission Layer Mixer'

    colorset1_albedo_frame = inner_nodes.new("NodeFrame")
    colorset1_albedo_frame.name = 'colorset1_albedo_frame'
    colorset1_albedo_frame.label = "Apply colorSet1 Albedo"

    cv47_combine = inner_nodes.new("ShaderNodeCombineXYZ")
    cv47_combine.name = "cv47_combine"
    cv47_combine.label = "Combine CV 47"

    colorset1_albedo: ShaderNodeMixRGB = inner_nodes.new("ShaderNodeMixRGB")
    colorset1_albedo.name = "colorset1_albedo"
    colorset1_albedo.label = "Apply Color Set 1"
    colorset1_albedo.inputs[0].default_value = 1.0
    colorset1_albedo.blend_type = 'MULTIPLY'

    color_set1_scale: ShaderNodeMixRGB = inner_nodes.new("ShaderNodeMixRGB")
    color_set1_scale.name = 'color_set1_scale'
    color_set1_scale.label = "Color Set 1 Scale"
    color_set1_scale.inputs[0].default_value = 1.0
    color_set1_scale.inputs[2].default_value = (2.0, 2.0, 2.0, 2.0)
    color_set1_scale.blend_type = 'MULTIPLY'

    cv3_combine = inner_nodes.new("ShaderNodeCombineXYZ")
    cv3_combine.name = "cv3_combine"
    cv3_combine.label = "CV 3 Combine"

    apply_color_set_1_alpha = inner_nodes.new("ShaderNodeMath")
    apply_color_set_1_alpha.name = "apply_color_set_1_alpha"
    apply_color_set_1_alpha.label = "Apply colorSet1 Alpha"
    apply_color_set_1_alpha.operation = 'MULTIPLY'
    apply_color_set_1_alpha.inputs[2].default_value = 0.5

    get_lowest_tex_alpha = inner_nodes.new("ShaderNodeMath")
    get_lowest_tex_alpha.name = 'get_lowest_tex_alpha'
    get_lowest_tex_alpha.label = "Get Lowest Texture Alpha"
    get_lowest_tex_alpha.operation = 'MINIMUM'
    get_lowest_tex_alpha.inputs[2].default_value = 0.5

    cycles_frame = inner_nodes.new("NodeFrame")
    cycles_frame.name = "cycles_frame"
    cycles_frame.label = "Cycles"

    eevee_frame = inner_nodes.new("NodeFrame")
    eevee_frame.name = "eevee_frame"
    eevee_frame.label = "EEVEE"

    unified_output = inner_nodes.new("NodeGroupOutput")
    unified_output.name = "unified_output"
    unified_output.label = "Unified Output"

    eevee_shader_to_rgb_frame = inner_nodes.new("NodeFrame")
    eevee_shader_to_rgb_frame.name = 'eevee_shader_to_rgb_frame'
    eevee_shader_to_rgb_frame.label = "EEVEE Post-PBR Stuff"

    eevee_apply_cv8 = inner_nodes.new("ShaderNodeMixRGB")
    eevee_apply_cv8.name = "eevee_apply_cv8"
    eevee_apply_cv8.label = "Apply CV 8"
    eevee_apply_cv8.inputs[0].default_value = 1.0
    eevee_apply_cv8.blend_type = 'MULTIPLY'

    shader_to_rgb = inner_nodes.new("ShaderNodeShaderToRGB")
    shader_to_rgb.name = 'shader_to_rgb'

    eevee_colorset1_scale: ShaderNodeMixRGB = inner_nodes.new("ShaderNodeMixRGB")
    eevee_colorset1_scale.name = "eevee_colorset1_scale"
    eevee_colorset1_scale.label = "Scale colorSet1"
    eevee_colorset1_scale.inputs[0].default_value = 1.0
    eevee_colorset1_scale.inputs[2].default_value = (2.0, 2.0, 2.0, 2.0)
    eevee_colorset1_scale.blend_type = 'MULTIPLY'

    eevee_apply_colorset1 = inner_nodes.new("ShaderNodeMixRGB")
    eevee_apply_colorset1.name = "eevee_apply_colorset1"
    eevee_apply_colorset1.label = "Apply colorset1"
    eevee_apply_colorset1.inputs[0].default_value = 1.0
    eevee_apply_colorset1.blend_type = 'MULTIPLY'

    eevee_add_shader = inner_nodes.new("ShaderNodeAddShader")
    eevee_add_shader.name = "eevee_add_shader"

    eevee_transparent_bsdf = inner_nodes.new("ShaderNodeBsdfTransparent")
    eevee_transparent_bsdf.name = "eevee_transparent_bsdf"
    eevee_transparent_bsdf.inputs[1].default_value = 0.0

    eevee_invert_alpha = inner_nodes.new("ShaderNodeInvert")
    eevee_invert_alpha.name = "eevee_invert_alpha"
    eevee_invert_alpha.label = "Invert Alpha"
    eevee_invert_alpha.inputs[0].default_value = 1.0

    eevee_combine_cv8 = inner_nodes.new("ShaderNodeCombineColor")
    eevee_combine_cv8.name = "eevee_combine_cv8"
    eevee_combine_cv8.label = "Combine CV 8"
    eevee_combine_cv8.mode = 'RGB'

    reroute_1 = inner_nodes.new("NodeReroute")
    reroute_1.name = "reroute_1"
    reroute_2 = inner_nodes.new("NodeReroute")
    reroute_2.name = "reroute_2"
    reroute_3 = inner_nodes.new("NodeReroute")
    reroute_3.name = "reroute_3"
    reroute_4 = inner_nodes.new("NodeReroute")
    reroute_4.name = "reroute_4"

    eevee_specular_shader = inner_nodes.new("ShaderNodeEeveeSpecular")
    eevee_specular_shader.name = "eevee_specular_shader"
    eevee_specular_shader.label = "EEVEE Specular Shader"

    eevee_base_color = inner_nodes.new("ShaderNodeMix")
    eevee_base_color.name = "eevee_base_color"
    eevee_base_color.label = "EEVEE Base Color"
    eevee_base_color.data_type = 'RGBA'
    eevee_base_color.blend_type = 'MIX'
    eevee_base_color.inputs['B'].default_value = (0, 0, 0, 1)

    eevee_specular = inner_nodes.new("ShaderNodeMix")
    eevee_specular.name = "eevee_specular"
    eevee_specular.label = "EEVEE Specular"
    eevee_specular.data_type = 'RGBA'
    eevee_specular.blend_type = 'MIX'

    smash_specular_factor = inner_nodes.new("ShaderNodeMath")
    smash_specular_factor.name = "smash_specular_factor"
    smash_specular_factor.label = "Ultimate Specular Factor"
    smash_specular_factor.operation = 'MULTIPLY'
    smash_specular_factor.inputs[1].default_value = 0.2

    alpha_to_transparency = inner_nodes.new("ShaderNodeMath")
    alpha_to_transparency.name = "alpha_to_transparency"
    alpha_to_transparency.label = "Alpha To Transparency"
    alpha_to_transparency.operation = "SUBTRACT"
    alpha_to_transparency.inputs[0].default_value = 1.0

    ao_clamp = inner_nodes.new("ShaderNodeMath")
    ao_clamp.name = 'ao_clamp'
    ao_clamp.label = 'AO Clamp'
    ao_clamp.operation = 'MAXIMUM'
    ao_clamp.inputs[1].default_value = 0.001

    # Set Parents
    mix_col_textures_frame.parent = diffuse_main_frame
    fake_sss_frame.parent = diffuse_main_frame
    cv13_frame.parent = diffuse_main_frame
    baked_lighting_frame.parent = diffuse_main_frame
    colorset1_albedo_frame.parent = cycles_frame
    cycles_shader.parent = cycles_frame
    color_set_5_scale.parent = mix_col_textures_frame
    one_minus_color_set_5_alpha.parent = mix_col_textures_frame
    col_map_mix_factor.parent = mix_col_textures_frame
    col_map_mix.parent = mix_col_textures_frame
    separate_prm_r.parent = fake_sss_frame
    fake_sss_factor.parent = fake_sss_frame
    cv11_combine.parent = fake_sss_frame
    fake_sss_color_mix.parent = fake_sss_frame
    cv13_combine.parent = cv13_frame
    cv13_multiply.parent = cv13_frame
    baked_lighting_alpha_invert.parent = baked_lighting_frame
    baked_lighting_texture_boost.parent = baked_lighting_frame
    baked_lighting_mix.parent = baked_lighting_frame
    prm_compare_cv30_x.parent = prm_frame
    prm_metal_minimum.parent = prm_frame
    prm_separate_prm_rgb.parent = prm_frame
    prm_multiply_prm_alpha.parent = prm_frame
    prm_custom_vector_47_rgb_override.parent = prm_frame
    prm_custom_vector_47_alpha_override.parent = prm_frame
    nor_separate_rgb.parent = nor_frame
    nor_combine_rgb.parent = nor_frame
    nor_normal_map.parent = nor_frame
    alpha_maximum.parent = alpha_frame
    alpha_color_set1_scale.parent = alpha_frame
    emission_multiply.parent = emission_frame
    emission_mix_rgb.parent = emission_frame
    cv47_combine.parent = prm_frame
    colorset1_albedo.parent = colorset1_albedo_frame
    color_set1_scale.parent = colorset1_albedo_frame
    cv3_combine.parent = emission_frame
    apply_color_set_1_alpha.parent = alpha_frame
    get_lowest_tex_alpha.parent = alpha_frame
    eevee_apply_cv8.parent = eevee_shader_to_rgb_frame
    shader_to_rgb.parent = eevee_shader_to_rgb_frame
    eevee_colorset1_scale.parent = eevee_shader_to_rgb_frame
    eevee_apply_colorset1.parent = eevee_shader_to_rgb_frame
    eevee_add_shader.parent = eevee_shader_to_rgb_frame
    eevee_transparent_bsdf.parent = eevee_shader_to_rgb_frame
    eevee_invert_alpha.parent = eevee_shader_to_rgb_frame
    eevee_combine_cv8.parent = eevee_shader_to_rgb_frame
    reroute_1.parent = eevee_shader_to_rgb_frame
    reroute_2.parent = eevee_shader_to_rgb_frame
    reroute_3.parent = eevee_shader_to_rgb_frame
    reroute_4.parent = eevee_shader_to_rgb_frame
    eevee_specular_shader.parent = eevee_frame
    eevee_base_color.parent = eevee_frame
    eevee_specular.parent = eevee_frame
    smash_specular_factor.parent = eevee_frame
    alpha_to_transparency.parent = eevee_frame
    ao_clamp.parent = eevee_frame

    # Set Locations
    diffuse_main_frame.location = (-112.2184066772461, 704.4589233398438)
    mix_col_textures_frame.location = (-53.89348602294922, -695.72216796875)
    fake_sss_frame.location = (-78.49345397949219, -637.7626953125)
    cv13_frame.location = (90.51840209960938, -731.274658203125)
    baked_lighting_frame.location = (20.81695556640625, 220.4208984375)
    prm_frame.location = (257.1662902832031, 203.76144409179688)
    nor_frame.location = (458.1097717285156, -497.4741516113281)
    alpha_frame.location = (357.1073913574219, -329.7359619140625)
    emission_frame.location = (769.1549682617188, 38.64401626586914)
    cycles_frame.location = (1005.4591064453125, 725.4411010742188)
    colorset1_albedo_frame.location = (36.4132080078125, 132.049560546875)
    eevee_frame.location = (1728.2259521484375, -601.0872802734375)
    eevee_shader_to_rgb_frame.location = (-30.0, -116.88106536865234)
    cycles_shader.location = (367.297607421875, -13.69659423828125)
    color_set_5_scale.location = (-1517.854736328125, 560.7460327148438)
    one_minus_color_set_5_alpha.location = (-1320.4451904296875, 560.7460327148438)
    col_map_mix_factor.location = (-1130.061767578125, 560.7460327148438)
    col_map_mix.location = (-933.9639892578125, 504.34521484375)
    separate_prm_r.location = (-946.679931640625, 982.4134521484375)
    fake_sss_factor.location = (-768.8907470703125, 982.4134521484375)
    cv11_combine.location = (-1121.6766357421875, 835.5263671875)
    fake_sss_color_mix.location = (-552.2467651367188, 851.7605590820312)
    cv13_combine.location = (-442.923095703125, 499.697021484375)
    cv13_multiply.location = (-273.11767578125, 635.7279052734375)
    baked_lighting_alpha_invert.location = (-27.44634246826172, 110.84942626953125)
    baked_lighting_texture_boost.location = (-22.445999145507812, -1.40313720703125)
    baked_lighting_mix.location = (230.72903442382812, -36.7052001953125)
    prm_compare_cv30_x.location = (-344.6485595703125, 28.68292236328125)
    prm_metal_minimum.location = (-88.19952392578125, 0.0)
    prm_separate_prm_rgb.location = (-344.6485595703125, -200.0)
    prm_multiply_prm_alpha.location = (-344.6485595703125, -350.0)
    prm_custom_vector_47_rgb_override.location = (-647.3397216796875, -122.52677917480469)
    prm_custom_vector_47_alpha_override.location = (-647.3397216796875, -300.0)
    nor_separate_rgb.location = (-900.0, -600.0)
    nor_combine_rgb.location = (-600.0, -600.0)
    nor_normal_map.location = (-300.0, -600.0)
    alpha_maximum.location = (-670.5067138671875, -400.0)
    alpha_color_set1_scale.location = (-426.2577209472656, -532.9165649414062)
    emission_multiply.location = (-674.25341796875, -481.72467041015625)
    emission_mix_rgb.location = (-943.756591796875, -407.9454650878906)
    cv47_combine.location = (-953.4609375, -300.67572021484375)
    colorset1_albedo.location = (78.42138671875, -6.87310791015625)
    color_set1_scale.location = (-149.411865234375, -161.25177001953125)
    cv3_combine.location = (-941.1038208007812, -586.0667724609375)
    apply_color_set_1_alpha.location = (-210.05528259277344, -400.0)
    get_lowest_tex_alpha.location = (-1028.6805419921875, -400.0)
    unified_output.location = (1900.4813232421875, 114.10406494140625)
    eevee_apply_cv8.location = (2578.93212890625, -370.62335205078125)
    shader_to_rgb.location = (1734.078369140625, -472.7522277832031)
    eevee_colorset1_scale.location = (2165.769775390625, -533.6234130859375)
    eevee_apply_colorset1.location = (2363.01953125, -374.69403076171875)
    eevee_add_shader.location = (2947.098876953125, -375.4335021972656)
    eevee_transparent_bsdf.location = (2783.951416015625, -529.043212890625)
    eevee_invert_alpha.location = (2630.9873046875, -612.8931884765625)
    eevee_combine_cv8.location = (2388.70947265625, -662.6732177734375)
    reroute_1.location = (1921.01904296875, -531.3726196289062)
    reroute_2.location = (1921.01904296875, -902.4708251953125)
    reroute_3.location = (2583.41357421875, -902.4708251953125)
    reroute_4.location = (2583.41357421875, -695.997314453125)
    eevee_specular_shader.location = (-336.16778564453125, 114.10406494140625)
    eevee_base_color.location = (-609.9298095703125, 518.8598022460938)
    eevee_specular.location = (-609.3526611328125, 281.890869140625)
    smash_specular_factor.location = (-929.4102172851562, 349.277587890625)
    alpha_to_transparency.location = (-990.0360107421875, -21.6279296875)
    ao_clamp.location = (-611.8629150390625, -157.5174560546875)

    # Wire ALL internal node-to-node links before creating interface sockets / GroupInput.
    inner_links.new(color_set_5_scale.outputs[0], one_minus_color_set_5_alpha.inputs[1])
    inner_links.new(one_minus_color_set_5_alpha.outputs[0], col_map_mix_factor.inputs[1])
    inner_links.new(col_map_mix_factor.outputs[0], col_map_mix.inputs[0])
    inner_links.new(cv11_combine.outputs[0], fake_sss_color_mix.inputs[2])
    inner_links.new(separate_prm_r.outputs[0], fake_sss_factor.inputs[0])
    inner_links.new(fake_sss_factor.outputs[0], fake_sss_color_mix.inputs[0])
    inner_links.new(col_map_mix.outputs[0], fake_sss_color_mix.inputs[1])
    inner_links.new(fake_sss_color_mix.outputs[0], cv13_multiply.inputs[1])
    inner_links.new(cv13_combine.outputs[0], cv13_multiply.inputs[2])
    inner_links.new(baked_lighting_alpha_invert.outputs[0], baked_lighting_mix.inputs[0])
    inner_links.new(cv13_multiply.outputs[0], baked_lighting_mix.inputs[1])
    inner_links.new(baked_lighting_texture_boost.outputs[0], baked_lighting_mix.inputs[2])
    inner_links.new(cv47_combine.outputs[0], prm_custom_vector_47_rgb_override.inputs[2])
    inner_links.new(prm_compare_cv30_x.outputs[0], prm_metal_minimum.inputs[0])
    inner_links.new(prm_separate_prm_rgb.outputs[0], prm_metal_minimum.inputs[1])
    inner_links.new(prm_custom_vector_47_rgb_override.outputs[0], prm_separate_prm_rgb.inputs[0])
    inner_links.new(prm_custom_vector_47_alpha_override.outputs[0], prm_multiply_prm_alpha.inputs[1])
    inner_links.new(color_set1_scale.outputs[0], colorset1_albedo.inputs[2])
    inner_links.new(baked_lighting_mix.outputs[0], colorset1_albedo.inputs[1])
    inner_links.new(prm_metal_minimum.outputs[0], cycles_shader.inputs['Metallic'])
    inner_links.new(colorset1_albedo.outputs[0], cycles_shader.inputs['Base Color'])
    inner_links.new(prm_separate_prm_rgb.outputs[1], cycles_shader.inputs['Roughness'])
    inner_links.new(cv3_combine.outputs[0], emission_multiply.inputs[2])
    inner_links.new(emission_mix_rgb.outputs[0], emission_multiply.inputs[1])
    inner_links.new(emission_multiply.outputs[0], cycles_shader.inputs['Emission Color'])
    inner_links.new(get_lowest_tex_alpha.outputs[0], alpha_maximum.inputs[0])
    inner_links.new(alpha_maximum.outputs[0], apply_color_set_1_alpha.inputs[0])
    inner_links.new(alpha_color_set1_scale.outputs[0], apply_color_set_1_alpha.inputs[1])
    inner_links.new(apply_color_set_1_alpha.outputs[0], cycles_shader.inputs['Alpha'])
    inner_links.new(nor_separate_rgb.outputs[0], nor_combine_rgb.inputs[0])
    inner_links.new(nor_separate_rgb.outputs[1], nor_combine_rgb.inputs[1])
    inner_links.new(nor_combine_rgb.outputs[0], nor_normal_map.inputs[1])
    inner_links.new(nor_normal_map.outputs[0], cycles_shader.inputs['Normal'])
    inner_links.new(eevee_apply_cv8.outputs[0], eevee_add_shader.inputs[0])
    inner_links.new(eevee_transparent_bsdf.outputs[0], eevee_add_shader.inputs[1])
    inner_links.new(eevee_invert_alpha.outputs[0], eevee_transparent_bsdf.inputs[0])
    inner_links.new(shader_to_rgb.outputs[0], eevee_apply_colorset1.inputs[1])
    inner_links.new(eevee_apply_colorset1.outputs[0], eevee_apply_cv8.inputs[1])
    inner_links.new(eevee_combine_cv8.outputs[0], eevee_apply_cv8.inputs[2])
    inner_links.new(shader_to_rgb.outputs[1], reroute_1.inputs[0])
    inner_links.new(reroute_1.outputs[0], reroute_2.inputs[0])
    inner_links.new(reroute_2.outputs[0], reroute_3.inputs[0])
    inner_links.new(reroute_3.outputs[0], reroute_4.inputs[0])
    inner_links.new(reroute_4.outputs[0], eevee_invert_alpha.inputs[1])
    inner_links.new(eevee_colorset1_scale.outputs[0], eevee_apply_colorset1.inputs[2])
    inner_links.new(prm_metal_minimum.outputs[0], eevee_base_color.inputs['Factor'])
    inner_links.new(baked_lighting_mix.outputs[0], eevee_base_color.inputs['A'])
    inner_links.new(eevee_base_color.outputs['Result'], eevee_specular_shader.inputs['Base Color'])
    inner_links.new(prm_metal_minimum.outputs[0], eevee_specular.inputs['Factor'])
    inner_links.new(smash_specular_factor.outputs[0], eevee_specular.inputs['A'])
    inner_links.new(baked_lighting_mix.outputs[0], eevee_specular.inputs['B'])
    inner_links.new(eevee_specular.outputs['Result'], eevee_specular_shader.inputs['Specular'])
    inner_links.new(prm_custom_vector_47_alpha_override.outputs[0], smash_specular_factor.inputs[0])
    inner_links.new(apply_color_set_1_alpha.outputs[0], alpha_to_transparency.inputs[1])
    inner_links.new(emission_multiply.outputs[0], eevee_specular_shader.inputs['Emissive Color'])
    inner_links.new(alpha_to_transparency.outputs[0], eevee_specular_shader.inputs['Transparency'])
    inner_links.new(prm_separate_prm_rgb.outputs['Green'], eevee_specular_shader.inputs['Roughness'])
    inner_links.new(prm_separate_prm_rgb.outputs['Blue'], ao_clamp.inputs[0])
    inner_links.new(nor_normal_map.outputs[0], eevee_specular_shader.inputs['Normal'])
    inner_links.new(eevee_specular_shader.outputs[0], shader_to_rgb.inputs[0])

    # Now declare interface outputs & inputs in exact canonical order.
    node_group_node_tree.interface.new_socket(in_out="OUTPUT", socket_type='NodeSocketShader', name='Cycles Output')
    node_group_node_tree.interface.new_socket(in_out="OUTPUT", socket_type='NodeSocketShader', name='EEVEE Output')

    def add_color_node(name):
        return node_group_node_tree.interface.new_socket(in_out="INPUT", socket_type='NodeSocketColor', name=name)

    def add_float_node(name):
        return node_group_node_tree.interface.new_socket(in_out="INPUT", socket_type='NodeSocketFloat', name=name)

    create_texture_input_sockets(node_group_node_tree)

    inp = add_color_node('colorSet1 RGB')
    inp.default_value = (0.5, 0.5, 0.5, 0.5)
    inp = add_float_node('colorSet1 Alpha')
    inp.default_value = 0.5

    inp = add_color_node('colorSet5 RGB')
    inp.default_value = (0.0, 0.0, 0.0, 1.0 / 3.0)
    inp = add_float_node('colorSet5 Alpha')
    inp.default_value = 1.0 / 3.0

    create_vec4_inputs(node_group_node_tree)
    add_floats(node_group_node_tree)
    create_bool_inputs_4_0_hack(node_group_node_tree, material_inputs.bool_param_to_inputs)

    inp = add_float_node('use_custom_vector_47')
    inp.default_value = 0.0

    # Wire outputs.
    inner_links.new(cycles_shader.outputs[0], unified_output.inputs[0])
    inner_links.new(eevee_add_shader.outputs[0], unified_output.inputs[1])

    # Single GroupInput node wired last to avoid O(N_inputs * N_nodes) update scans.
    group_input: NodeGroupInput = inner_nodes.new('NodeGroupInput')
    group_input.name = 'master_group_input'
    group_input.label = 'Master Group Input'
    group_input.location = (-2000.0, 0.0)
    gin = group_input.outputs

    inner_links.new(gin[0], col_map_mix.inputs[1])
    inner_links.new(gin[1], get_lowest_tex_alpha.inputs[0])
    inner_links.new(gin[2], col_map_mix.inputs[2])
    inner_links.new(gin[3], col_map_mix_factor.inputs[0])
    inner_links.new(gin[8], nor_separate_rgb.inputs[0])
    inner_links.new(gin[10], emission_mix_rgb.inputs[1])
    inner_links.new(gin[11], get_lowest_tex_alpha.inputs[1])
    inner_links.new(gin[12], separate_prm_r.inputs[0])
    inner_links.new(gin[12], prm_custom_vector_47_rgb_override.inputs[1])
    inner_links.new(gin[13], prm_custom_vector_47_alpha_override.inputs[1])
    inner_links.new(gin[18], baked_lighting_texture_boost.inputs[1])
    inner_links.new(gin[19], baked_lighting_alpha_invert.inputs[1])
    inner_links.new(gin[28], emission_mix_rgb.inputs[2])
    inner_links.new(gin[29], emission_mix_rgb.inputs[0])
    inner_links.new(gin[40], color_set1_scale.inputs[1])
    inner_links.new(gin[40], eevee_colorset1_scale.inputs[1])
    inner_links.new(gin[41], alpha_color_set1_scale.inputs[0])
    inner_links.new(gin[43], color_set_5_scale.inputs[1])
    inner_links.new(gin[44], alpha_maximum.inputs[1])
    inner_links.new(gin[56], cv3_combine.inputs[0])
    inner_links.new(gin[57], cv3_combine.inputs[1])
    inner_links.new(gin[58], cv3_combine.inputs[2])
    inner_links.new(gin[76], eevee_combine_cv8.inputs[0])
    inner_links.new(gin[77], eevee_combine_cv8.inputs[1])
    inner_links.new(gin[78], eevee_combine_cv8.inputs[2])
    inner_links.new(gin[88], cv11_combine.inputs[0])
    inner_links.new(gin[89], cv11_combine.inputs[1])
    inner_links.new(gin[90], cv11_combine.inputs[2])
    inner_links.new(gin[96], cv13_combine.inputs[0])
    inner_links.new(gin[97], cv13_combine.inputs[1])
    inner_links.new(gin[98], cv13_combine.inputs[2])
    inner_links.new(gin[164], fake_sss_factor.inputs[1])
    inner_links.new(gin[164], prm_compare_cv30_x.inputs[1])
    inner_links.new(gin[232], cv47_combine.inputs[0])
    inner_links.new(gin[233], cv47_combine.inputs[1])
    inner_links.new(gin[234], cv47_combine.inputs[2])
    inner_links.new(gin[235], prm_custom_vector_47_alpha_override.inputs[2])
    inner_links.new(gin[276], prm_custom_vector_47_rgb_override.inputs[0])
    inner_links.new(gin[276], prm_custom_vector_47_alpha_override.inputs[0])

    hide_unlinked_outputs(group_input)