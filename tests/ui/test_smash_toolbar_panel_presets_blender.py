from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

fixture = Path(__file__).with_name('test_smash_toolbar_blender.py')
exec(compile(fixture.read_text(), str(fixture), 'exec'))
presets = importlib.import_module(MODULE + '.source.ui.panel_presets')
presets.ensure_default_presets(bpy.context.scene, force_builtins=True)
menu = Layout()
toolbar.draw_button_context(SimpleNamespace(layout=menu), SimpleNamespace(
    button_operator=None, button_prop=SimpleNamespace(identifier='sub_panel_presets_index'),
    button_pointer=scene, scene=scene))
assert menu.labels == ['Add Panel Presets to Smash Toolbar'], menu.labels
assert bpy.ops.sub.toolbar_add(idname='sub.toolbar_panel_presets', props='{}') == {'FINISHED'}
index = len(buttons) - 1
assert buttons[index].label == 'Panel Presets'
bar = Layout()
toolbar.draw_panel_presets(bar, bpy.context)
assert 'template_list' in bar.calls
assert ('', 'DOWNARROW_HLT') in bar.buttons
with patch.object(presets.SUB_PT_panel_presets, 'draw') as draw:
    panel = SimpleNamespace(layout=Layout())
    toolbar.SUB_PT_toolbar_panel_presets.draw(panel, bpy.context)
    draw.assert_called_once_with(panel, bpy.context)
scene.sub_panel_presets_index = 1
assert presets._active_preset(scene) == scene.sub_panel_presets[1]
menu = Layout()
toolbar.draw_button_context(SimpleNamespace(layout=menu), SimpleNamespace(
    button_operator=None, button_prop=SimpleNamespace(identifier='sub_panel_presets_index'),
    button_pointer=scene, scene=scene, space_data=SimpleNamespace(tree_type=toolbar.TREE_ID)))
assert 'Remove from Smash Toolbar' in menu.labels, menu.labels
assert bpy.ops.sub.toolbar_edit(index=index, action='REMOVE') == {'FINISHED'}
print('SMASH TOOLBAR PANEL PRESETS PASSED')

# Old numeric preset settings must remain removable, even alongside the new list.
assert bpy.ops.sub.toolbar_add_setting(owner='SCENE', base='', name='sub_panel_presets_index') == {'FINISHED'}
legacy_index = len(buttons) - 1


class RemovalLayout(Layout):
    def __init__(self):
        super().__init__()
        self.removals = []

    def operator(self, idname, **kwargs):
        result = super().operator(idname, **kwargs)
        self.removals.append((kwargs.get('text'), result))
        return result


for with_list in (False, True):
    if with_list:
        assert bpy.ops.sub.toolbar_add(idname='sub.toolbar_panel_presets', props='{}') == {'FINISHED'}
    menu = RemovalLayout()
    toolbar.draw_button_context(SimpleNamespace(layout=menu), SimpleNamespace(
        button_operator=None, button_prop=scene.bl_rna.properties['sub_panel_presets_index'],
        button_pointer=scene, scene=scene, space_data=SimpleNamespace(tree_type=toolbar.TREE_ID)))
    remove = next(op for text, op in menu.removals if text == 'Remove from Smash Toolbar')
    assert (remove.index, remove.action) == (legacy_index, 'REMOVE')
    assert 'Add Panel Presets to Smash Toolbar' not in menu.labels
    if with_list:
        list_remove = next(op for text, op in menu.removals
                           if text == 'Remove Panel Presets List from Smash Toolbar')
        assert list_remove.index == len(buttons) - 1
assert bpy.ops.sub.toolbar_edit(index=legacy_index, action='REMOVE') == {'FINISHED'}
assert any(entry.idname == 'sub.toolbar_panel_presets' for entry in buttons)
assert toolbar._setting_index(buttons, ('SCENE', '', 'sub_panel_presets_index')) == -1
print('LEGACY PANEL PRESET TOOLBAR REMOVAL PASSED')
