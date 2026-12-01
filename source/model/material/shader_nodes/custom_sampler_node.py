import bpy
from bpy.types import ShaderNodeCustomGroup

wrap_types = (
    ('Repeat', "Repeat", "The texture just keeps repeating"),
    ('ClampToEdge', "Clamp To Edge", "Out-of-bounds UVs just get clamped to the edge"),
    ('MirroredRepeat', "Mirrored Repeat", "Repeats, but mirrored"),
    ('ClampToBorder', "Clamp To Border", "Out-of-bounds UVs just get clamped to one pixel before the edge"),
)
min_filter_types = (
    ('Nearest', 'Nearest', 'Nearest'),
    ('LinearMipmapLinear', 'LinearMipmapLinear', 'LinearMipmapLinear'),
    ('LinearMipmapLinear2', 'LinearMipmapLinear2', 'LinearMipmapLinear2'),
)
mag_filter_types = (
    ('Nearest', 'Nearest', 'Nearest'),
    ('Linear', 'Linear', 'Linear'),
    ('Linear2', 'Linear2', 'Linear2'),
)
max_anisotropy_levels = (
    ('One', '1x', '1x'),
    ('Two', '2x', '2x'),
    ('Four', '4x', '4x'),
    ('Eight', '8x', '8x'),
    ('Sixteen', '16x', '16x'),
)

class CustomNodeUltimateBase:
    @classmethod
    def poll(cls, ntree):
        return ntree.bl_idname == 'ShaderNodeTree'

def _wrap_mode_key(wrap: str) -> str:
    if wrap == 'Repeat':
        return 'Repeat'
    if wrap == 'MirroredRepeat':
        return 'MirroredRepeat'
    return 'Clamp'


def _configure_wrap_math(math_node, mode: str) -> None:
    if mode == 'Repeat':
        math_node.operation = 'MULTIPLY'
        math_node.use_clamp = False
        math_node.inputs[1].default_value = 1.0
    elif mode == 'MirroredRepeat':
        math_node.operation = 'PINGPONG'
        math_node.use_clamp = False
        math_node.inputs[1].default_value = 1.0
    else:
        math_node.operation = 'MULTIPLY'
        math_node.use_clamp = True
        math_node.inputs[1].default_value = 1.0


def _get_or_create_sampler_tree(bl_idname: str, wrap_s: str, wrap_t: str):
    """Return a shared immutable ShaderNodeTree for the given (wrap_s, wrap_t) behavior."""
    mode_s = _wrap_mode_key(wrap_s)
    mode_t = _wrap_mode_key(wrap_t)
    tree_name = f'.{bl_idname}_{mode_s}_{mode_t}'
    existing = bpy.data.node_groups.get(tree_name)
    if existing is not None and existing.bl_idname == 'ShaderNodeTree':
        return existing

    tree = bpy.data.node_groups.new(tree_name, 'ShaderNodeTree')
    interface = tree.interface
    interface.new_socket(in_out='INPUT', socket_type='NodeSocketVector', name='UV Input')
    interface.new_socket(in_out='OUTPUT', socket_type='NodeSocketVector', name='UV Output')

    inner_nodes = tree.nodes
    inner_links = tree.links

    internal_input = inner_nodes.new('NodeGroupInput')
    internal_output = inner_nodes.new('NodeGroupOutput')

    separate_xyz = inner_nodes.new('ShaderNodeSeparateXYZ')
    separate_xyz.name = 'separate_xyz'
    separate_xyz.label = 'separate_xyz'

    combine_xyz = inner_nodes.new('ShaderNodeCombineXYZ')
    combine_xyz.name = 'combine_xyz'
    combine_xyz.label = 'combine_xyz'

    math_x = inner_nodes.new('ShaderNodeMath')
    math_x.name = 'math_x'
    math_x.label = 'math_x'
    _configure_wrap_math(math_x, mode_s)

    math_y = inner_nodes.new('ShaderNodeMath')
    math_y.name = 'math_y'
    math_y.label = 'math_y'
    _configure_wrap_math(math_y, mode_t)

    inner_links.new(separate_xyz.inputs[0], internal_input.outputs[0])
    inner_links.new(math_x.inputs[0], separate_xyz.outputs['X'])
    inner_links.new(math_y.inputs[0], separate_xyz.outputs['Y'])
    inner_links.new(combine_xyz.inputs['X'], math_x.outputs[0])
    inner_links.new(combine_xyz.inputs['Y'], math_y.outputs[0])
    inner_links.new(combine_xyz.inputs['Z'], separate_xyz.outputs['Z'])
    inner_links.new(internal_output.inputs[0], combine_xyz.outputs[0])
    return tree


class SUB_CSN_ultimate_sampler(ShaderNodeCustomGroup, CustomNodeUltimateBase):
    '''A custom node to implement Smash Ultimate Samplers'''
    bl_idname = 'SUB_CSN_ultimate_sampler'
    bl_label = "Ultimate Sampler"

    def update_internal_nodes(self, context):
        tree = _get_or_create_sampler_tree(self.bl_idname, self.wrap_s, self.wrap_t)
        if self.node_tree != tree:
            self.node_tree = tree


    wrap_s: bpy.props.EnumProperty(
        name="S",
        description="Wrap S",
        items=wrap_types,
        default='Repeat',
        update=update_internal_nodes,
    )
    wrap_t: bpy.props.EnumProperty(
        name="T",
        description="Wrap T",
        items=wrap_types,
        default='Repeat',
        update=update_internal_nodes,
    )
    wrap_r: bpy.props.EnumProperty(
        name="R",
        description="Wrap R",
        items=wrap_types,
        default='Repeat',
    )
    
    min_filter: bpy.props.EnumProperty(
        name='Min',
        description='Min Filter',
        items=min_filter_types,
        default='Nearest',
    )
    
    mag_filter: bpy.props.EnumProperty(
        name='Mag',
        description='Mag Filter',
        items=mag_filter_types,
        default='Nearest',
    )
    
    anisotropic_filtering: bpy.props.BoolProperty(
        name='Anisotropic Filtering',
        description='Anisotropic Filtering',
        default=False,
    )
    
    border_color: bpy.props.FloatVectorProperty(
        name='Border Color',
        description='Border Color',
        subtype='COLOR',
        size=4,
        default=(1.0,1.0,1.0,1.0),
        soft_max=1.0,
        soft_min=0.0,
    )

    lod_bias: bpy.props.FloatProperty(
        name='LOD Bias',
        description='LOD Bias',
        default=0.0,
    )
    
    max_anisotropy: bpy.props.EnumProperty(
        name='Max Anisotropy',
        description='Max Anisotropy',
        items=max_anisotropy_levels,
        default='One',
    )

    def init(self, context):
        self.node_tree = _get_or_create_sampler_tree(self.bl_idname, self.wrap_s, self.wrap_t)

    # Additional buttons displayed on the node.
    def draw_buttons(self, context, layout):
        layout.label(text='Wrap Settings')
        row = layout.row()
        row.prop(self, 'wrap_s')
        row.prop(self, 'wrap_t')
        row.prop(self, 'wrap_r')
        layout.label(text='Filter Settings')
        row = layout.row()
        row.prop(self, 'min_filter')
        row.prop(self, 'mag_filter')
        row.prop(self, 'anisotropic_filtering')
        layout.prop(self, 'border_color')
        layout.prop(self, 'lod_bias')
        layout.prop(self, 'max_anisotropy')