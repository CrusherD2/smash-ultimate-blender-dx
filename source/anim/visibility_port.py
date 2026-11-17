"""Copy explicitly mapped visibility tracks between matching game animations."""

from pathlib import Path
from shutil import copyfileobj
from tempfile import TemporaryDirectory

import bpy
from bpy.props import BoolProperty, EnumProperty, StringProperty

from ...dependencies import ssbh_data_py
from .visibility_tracks import is_excluded_visibility_name, merge_imported_visibility_nodes


def _animation_files(folder):
    files = {}
    for path in sorted(folder.iterdir()):
        if not path.is_file() or path.suffix.casefold() != '.nuanmb':
            continue
        key = path.name.casefold()
        if key in files:
            raise ValueError(f'{folder} contains ambiguous filenames {files[key].name} and {path.name}.')
        files[key] = path
    return files


def _read_animation(path):
    try:
        return ssbh_data_py.anim_data.read_anim(str(path))
    except Exception as exc:
        raise ValueError(f'Could not read {path}. {exc}') from exc


def _visibility_group(animation):
    groups = [group for group in animation.groups if group.group_type.name == 'Visibility']
    if len(groups) > 1:
        raise ValueError('Multiple visibility groups are ambiguous.')
    return groups[0] if groups else None


def _visibility_track(node):
    tracks = node.tracks
    if not tracks:
        return None
    if len(tracks) == 1 and tracks[0].name == 'Visibility':
        return tracks[0]
    raise ValueError(f'{node.name} has an unsupported visibility track layout.')


def read_visibility_pairings(path):
    pairs = {}
    destinations = set()
    for number, line in enumerate(path.read_text(encoding='utf-8-sig').splitlines(), 1):
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        source, separator, destination = (part.strip() for part in line.partition('|'))
        if not separator or not source or '|' in destination:
            raise ValueError(f'Line {number} must use the format Source Name | Destination Name.')
        if not destination:
            continue
        source_key, destination_key = source.casefold(), destination.casefold()
        if source_key in pairs or destination_key in destinations:
            raise ValueError(f'Line {number} repeats a source or destination track name.')
        if is_excluded_visibility_name(source) or is_excluded_visibility_name(destination):
            raise ValueError(f'Line {number} maps a Gamemodel placeholder.')
        pairs[source_key] = destination
        destinations.add(destination_key)
    if not pairs:
        raise ValueError('Fill in at least one destination name in the pairing file.')
    return pairs


def write_visibility_pairing_template(folder, path):
    names = {}
    for file in _animation_files(folder).values():
        group = _visibility_group(_read_animation(file))
        for node in group.nodes if group is not None else ():
            if not is_excluded_visibility_name(node.name) and _visibility_track(node) is not None:
                names.setdefault(node.name.casefold(), node.name)
    if not names:
        raise ValueError('No visibility tracks found in the source folder.')
    if any('|' in name or '\n' in name or '\r' in name or name.startswith('#') for name in names.values()):
        raise ValueError('A source track name cannot be represented in the pairing file.')
    with path.open('x', encoding='utf-8') as output:
        output.write('# Fill in the destination names for the tracks to port.\n')
        output.write('# Source Name | Destination Name\n')
        for name in sorted(names.values(), key=str.casefold):
            output.write(f'{name} |\n')
    return len(names)


def _copy_visibility(source, target, pairings, adjust_length):
    source_group = _visibility_group(source)
    if source_group is None:
        return [], 'source has no visibility group'
    source_nodes = [node for node in source_group.nodes if node.name.casefold() in pairings]
    if not source_nodes:
        return [], 'source has no mapped tracks'
    source_frames = int(source.final_frame_index) + 1
    target_frames = int(target.final_frame_index) + 1
    if source_frames < 1 or target_frames < 1:
        raise ValueError('Animation has no frames.')
    if source_frames != target_frames and not adjust_length:
        return [], f'duration differs ({source_frames} and {target_frames} frames)'
    for node in source_nodes:
        track = _visibility_track(node)
        if track is not None and len(track.values) > source_frames:
            raise ValueError(f'{node.name} has more samples than source frames.')
    updates = merge_imported_visibility_nodes(None, source_nodes)
    if not updates:
        return [], 'mapped source tracks have no samples'

    api = ssbh_data_py.anim_data
    target_group = _visibility_group(target)
    if target_group is None:
        target_group = api.GroupData(api.GroupType.Visibility)
        target.groups.append(target_group)
    target_names = {}
    for node in target_group.nodes:
        target_names.setdefault(node.name.casefold(), []).append(node)
    modified = []
    for name, values in updates:
        destination = pairings[name.casefold()]
        matches = target_names.get(destination.casefold(), [])
        if len(matches) > 1:
            raise ValueError(f'Multiple destination nodes match {destination}.')
        if matches:
            node = matches[0]
        else:
            node = api.NodeData(destination)
            target_group.nodes.append(node)
        track = _visibility_track(node)
        if track is None:
            track = api.TrackData('Visibility')
            node.tracks.append(track)
        values = values[:target_frames]
        if 1 < len(values) < target_frames:
            values.extend([values[-1]] * (target_frames - len(values)))
        track.values = values
        modified.append(node.name)
    return modified, None


def port_visibility_folder(source, target, pairings, *, output=None, adjust_length=False):
    """Preview changed files, or save copies into an explicit output directory."""
    sources, targets = _animation_files(source), _animation_files(target)
    if output is not None and output.resolve() in {source.resolve(), target.resolve()}:
        raise ValueError('Choose an output folder different from both input folders.')
    matched = sources.keys() & targets.keys()
    if not matched:
        raise ValueError('The source and destination have no matching .nuanmb filenames.')

    modified = {}
    skipped = {}
    with TemporaryDirectory(prefix='sub_vis_port_') as staging:
        for key in sorted(matched):
            destination = targets[key]
            try:
                animation = _read_animation(destination)
                names, reason = _copy_visibility(
                    _read_animation(sources[key]), animation, pairings, adjust_length,
                )
            except (OverflowError, ValueError) as exc:
                skipped[destination.name] = str(exc)
                continue
            if reason is not None:
                skipped[destination.name] = reason
                continue
            if output is not None:
                if (output / destination.name).exists():
                    raise FileExistsError(f'Output already contains {destination.name}.')
                try:
                    animation.save(str(Path(staging) / destination.name))
                except Exception as exc:
                    raise ValueError(f'Could not save {destination.name}. {exc}') from exc
            modified[destination.name] = names

        if output is not None and modified:
            output.mkdir(parents=True, exist_ok=True)
            created = []
            try:
                for filename in modified:
                    path = output / filename
                    with (Path(staging) / filename).open('rb') as source_file, path.open('xb') as output_file:
                        created.append(path)
                        copyfileobj(source_file, output_file)
            except OSError:
                for path in created:
                    path.unlink(missing_ok=True)
                raise
    return modified, skipped, len(sources.keys() - matched), len(targets.keys() - matched)


class SUB_OP_port_visibility_animation(bpy.types.Operator):
    bl_idname = 'sub.port_visibility_animation'
    bl_label = 'Port Visibility Animation'
    bl_description = 'Copy selected visibility tracks between matching .nuanmb files'

    operation: EnumProperty(name='Operation', default='PREVIEW', items=(
        ('TEMPLATE', 'Create Pairing Template', 'List source visibility names in an editable text file'),
        ('PREVIEW', 'Preview', 'Report the matching files and tracks'),
        ('PORT', 'Write Ported Copies', 'Write changed animations to a separate output folder'),
    ))
    source_folder: StringProperty(name='Source Folder', subtype='DIR_PATH')
    target_folder: StringProperty(name='Destination Folder', subtype='DIR_PATH')
    pairing_file: StringProperty(name='Pairing File', subtype='FILE_PATH')
    output_folder: StringProperty(name='Output Folder', subtype='DIR_PATH')
    adjust_length: BoolProperty(
        name='Hold or Trim to Destination Length',
        description='Hold the last value for longer animations and trim samples for shorter animations',
        default=False,
    )

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self, width=470)

    def draw(self, context):
        self.layout.prop(self, 'operation')
        self.layout.prop(self, 'source_folder')
        if self.operation != 'TEMPLATE':
            self.layout.prop(self, 'target_folder')
        self.layout.prop(self, 'pairing_file')
        if self.operation == 'PORT':
            self.layout.prop(self, 'output_folder')
        if self.operation != 'TEMPLATE':
            self.layout.prop(self, 'adjust_length')

    def execute(self, context):
        def path(value, label):
            if not value.strip():
                raise ValueError(f'Choose {label}.')
            return Path(bpy.path.abspath(value)).resolve()

        try:
            source = path(self.source_folder, 'the source folder')
            pairing_file = path(self.pairing_file, 'a pairing file')
            if self.operation == 'TEMPLATE':
                count = write_visibility_pairing_template(source, pairing_file)
                self.report({'INFO'}, f'Wrote {count} names to {pairing_file.name}.')
                return {'FINISHED'}
            target = path(self.target_folder, 'the destination folder')
            output = path(self.output_folder, 'a separate output folder') if self.operation == 'PORT' else None
            changed, skipped, unmatched_source, unmatched_target = port_visibility_folder(
                source, target, read_visibility_pairings(pairing_file), output=output,
                adjust_length=self.adjust_length,
            )
        except (OSError, ValueError) as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}

        for filename, names in changed.items():
            print(f'VIS port {filename}: {", ".join(names)}')
        for filename, reason in skipped.items():
            print(f'VIS port skipped {filename}: {reason}')
        verb = 'Wrote' if output is not None else 'Would write'
        message = (
            f'{verb} {len(changed)} files with {sum(map(len, changed.values()))} mapped tracks. '
            f'{len(skipped)} pairs skipped, {unmatched_source} source and {unmatched_target} destination '
            f'files unmatched. File details are in the console.'
        )
        self.report({'WARNING'} if skipped or not changed else {'INFO'}, message)
        return {'FINISHED'}
