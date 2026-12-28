"""The importers' Data.arc folder: choosing a fighter, one of its parts, and a costume.

Model I/O lists the fighters, and the part is a dropdown below them. Animation I/O lists the
animations of one folder, so there the fighter is a dropdown too, and what's chosen is read from
the folder that is shown.
"""
# No postponed annotations here: Blender would evaluate the properties in the module of the class
# that inherits them.
from pathlib import Path

import bpy
from bpy.props import BoolProperty, EnumProperty, StringProperty
from bpy.types import Operator

from . import game_files
from .fighter_names import by_name, fighter_name
from .game_files import ArcError

LABEL = 'Data.arc'

# Blender doesn't keep the strings of an enum's items, so these have to stay alive.
_items: dict[tuple, list] = {}


def arc_folder(context=None) -> str:
    """The folder that stands for the ``data.arc`` in use, or ''."""
    path = game_files.active_arc(context)
    return str(game_files.arc_root(path)) if path else ''


def is_arc_folder(folder) -> bool:
    found = game_files.locate(folder)
    return found is not None and not found[1]


def _open():
    """The arc in use, or None if it can't be read. The preferences show why."""
    path = game_files.active_arc()
    try:
        return game_files.open_arc(path) if path else None
    except ArcError:
        return None


def internal_name_tip(name) -> str:
    return f'Internal name: {name}'


def _enum(names, fighters=False):
    key = (fighters, *names)
    if key not in _items:
        _items[key] = [(name, fighter_name(name), internal_name_tip(name)) if fighters else (name, name, '')
                       for name in key[1:]]
    return _items[key]


def _index(names, name):
    names = list(names)
    return names.index(name) if name in names else 0


def preferred(names, *wanted):
    """The first of ``wanted`` that is in ``names``, or else the first name."""
    return next((name for name in wanted if name in names), next(iter(names), ''))


# -- models ---------------------------------------------------------------------


def showing_fighters(ssp) -> bool:
    return bool(ssp.model_import_models) and is_arc_folder(ssp.model_import_folder_path)


def model_parts(ssp) -> dict[str, list[str]]:
    """The parts of the selected fighter with their costumes."""
    arc = _open()
    index = ssp.model_import_models_index
    if arc is None or not 0 <= index < len(ssp.model_import_models):
        return {}
    return arc.fighter_models().get(ssp.model_import_models[index].internal_name, {})


def model_part(ssp) -> str:
    return preferred(model_parts(ssp), ssp.arc_model_part_name, 'body')


def _set_model_part(self, value):
    from ..model.import_model import sync_arc_model, sync_auto_import_default_eyelid
    self.arc_model_part_name = list(model_parts(self))[value]
    sync_arc_model(self)
    sync_auto_import_default_eyelid(self)


class ArcModelPicker:
    """Properties for ``SubSceneProperties``."""
    arc_model_part_name: StringProperty(options={'HIDDEN'})
    arc_model_part: EnumProperty(
        name='Part',
        description="Which of the fighter's models to import: its body, or a weapon, projectile, or prop",
        items=lambda self, _context: _enum(model_parts(self)),
        get=lambda self: _index(model_parts(self), model_part(self)),
        set=_set_model_part,
    )


# -- animations -----------------------------------------------------------------


def animation_choice(folder) -> tuple[str, str, str] | None:
    """The (fighter, part, costume) whose animations are in ``folder``, if it's one of the arc's."""
    found = game_files.locate(folder)
    parts = found[1].split('/') if found is not None else ()
    if len(parts) == 5 and parts[0] == 'fighter' and parts[2] == 'motion':
        return parts[1], parts[3], parts[4]
    return None


def _animation_names(browser, level):
    """The choices of one dropdown: 0 for fighters, 1 for parts, 2 for costumes."""
    arc = _open()
    names = arc.fighter_animations() if arc is not None else {}
    if level == 0:
        return by_name(names)
    for name in (animation_choice(browser.animation_import_folder_path) or ('', '', ''))[:level]:
        names = names.get(name, {})
    return names


def show_animations(context, overlay, fighter, part='', costume='') -> str:
    """Show a fighter's animations in the importer, and return their folder. Raises ``ArcError``."""
    from ..anim import import_anim
    path = game_files.active_arc(context)
    fighters = game_files.open_arc(path).fighter_animations()
    fighter = preferred(fighters, fighter, 'mario')
    if not fighter:
        raise ArcError('This data.arc has no fighter animations')
    part = preferred(fighters[fighter], part, 'body')
    costume = preferred(fighters[fighter][part], costume, 'c00')
    folder = game_files.arc_root(path) / 'fighter' / fighter / 'motion' / part / costume
    game_files.fetch(folder)
    import_anim.switch_animation_folder(context, str(folder), overlay)
    # Only the one that is shown is kept in the folder list, where Data.arc stands for all of them.
    folders = import_anim.animation_browser(context, overlay).animation_import_folders
    for index in reversed(range(len(folders))):
        if animation_choice(folders[index].path) and Path(folders[index].path) != folder:
            folders.remove(index)
    return str(folder)


def _animation_property(level, name, description):
    def get(self):
        choice = animation_choice(self.animation_import_folder_path)
        return _index(_animation_names(self, level), choice[level]) if choice else 0

    def set_(self, value):
        chosen = list(animation_choice(self.animation_import_folder_path) or ('', '', ''))
        chosen[level] = list(_animation_names(self, level))[value]
        try:
            show_animations(bpy.context, self.bl_rna.identifier == 'DataOverlayBrowser', *chosen)
        except ArcError as error:
            print(f'Smash_ultimate_blender: {error}')

    return EnumProperty(name=name, description=description, get=get, set=set_,
                        items=lambda self, _context: _enum(_animation_names(self, level), fighters=level == 0))


class ArcAnimationPicker:
    """Properties for everything that lists animations."""
    arc_animation_fighter: _animation_property(0, 'Fighter', 'Fighter whose animations are listed')
    arc_animation_part: _animation_property(
        1, 'Part', "Whose animations to list: the fighter's body, or a weapon, projectile, or prop")
    arc_animation_costume: _animation_property(2, 'Costume', 'Costume slot whose animations are listed')


def animation_folder_label(folder) -> str:
    return LABEL if animation_choice(folder) else str(folder)


def draw_animations(layout, browser):
    """The dropdowns below the folder, while Data.arc is the folder."""
    if not animation_choice(browser.animation_import_folder_path) or _open() is None:
        return
    column = layout.column(align=True)
    column.prop(browser, 'arc_animation_fighter', text='')
    row = column.row(align=True)
    row.prop(browser, 'arc_animation_part', text='')
    row.prop(browser, 'arc_animation_costume', text='')


class SUB_OP_arc_animations(Operator):
    bl_idname = 'sub.arc_animations'
    bl_label = LABEL
    bl_description = "List the animations in the game's data.arc, starting with those of the active model's fighter"
    bl_options = {'UNDO'}

    overlay: BoolProperty(options={'HIDDEN'})

    @classmethod
    def poll(cls, context):
        return bool(game_files.active_arc(context))

    def execute(self, context):
        from ..anim import import_anim
        game_files.retry()
        armature = import_anim.active_import_armature(context)
        folder = (armature.get('sub_smash_model_folder', '') if armature is not None else '') or ''
        parts = [part.lower() for part in Path(folder).parts[-5:]]
        fighter, part, costume = (parts[1], parts[3], parts[4]) if len(parts) == 5 else ('', '', '')
        try:
            show_animations(context, self.overlay, fighter, part, costume)
        except ArcError as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}
        return {'FINISHED'}


def register():
    bpy.utils.register_class(SUB_OP_arc_animations)


def unregister():
    bpy.utils.unregister_class(SUB_OP_arc_animations)
    _items.clear()
