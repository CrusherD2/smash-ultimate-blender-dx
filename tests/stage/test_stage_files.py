"""Pure Python tests for how a stage folder is read.

python -m pytest tests/stage/test_stage_files.py
"""
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('stage_files', ROOT / 'source' / 'stage' / 'stage_files.py')
stage_files = importlib.util.module_from_spec(spec)
sys.modules['stage_files'] = stage_files  # dataclasses look their module up
spec.loader.exec_module(stage_files)
spec = importlib.util.spec_from_file_location('stage_names', ROOT / 'source' / 'stage' / 'stage_names.py')
stage_names = importlib.util.module_from_spec(spec)
spec.loader.exec_module(stage_names)


class StageFilesTest(unittest.TestCase):
    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.base = Path(self._temp.name)

    def stage(self, *files, models=(), name='castle', form='normal'):
        root = self.base / name / form
        for model in models:
            files += (f'model/{model}/model.numdlb', f'model/{model}/model.numshb')
        for file in files:
            path = root / file
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        return root

    def shown(self, form, look):
        return {model.name for model in form.models if form.model_shown(model, look)}

    def test_plain_stage_has_no_looks(self):
        root = self.stage('render/light/light00.nuanmb', 'render/chara.shpcanim', 'render/stage.shpcanim',
                          'render/reflection_cubemap.nutexb', 'render/render_param.prc',
                          'lut/color_grading_lut.nutexb', models=['ground_set'])
        form = stage_files.find_form(root.parent)
        self.assertEqual((form.root, form.stage_name, form.form_name, form.looks), (root, 'castle', 'normal', []))
        self.assertEqual(form.file_for('chara', '').name, 'chara.shpcanim')
        self.assertEqual(form.lut.name, 'color_grading_lut.nutexb')
        self.assertTrue(form.has_lighting)
        self.assertEqual(self.shown(form, ''), {'ground_set'})

    def test_areas_pick_their_models_and_files(self):
        root = self.stage('render/chara_s00.shpcanim', 'render/chara_s01.shpcanim',
                          'render/reflection_cubemap_00.nutexb', 'render/reflection_cubemap_01.nutexb',
                          'render/render_param.prc', 'render/render_param_1.prc',
                          models=['stc_s00_wall', 'stc_s01_wall', 'stc_common'])
        form = stage_files.find_form(root)
        self.assertEqual(form.looks, [0, 1])
        self.assertEqual([stage_files.look_label(form, look) for look in form.looks], ['Area 1', 'Area 2'])
        self.assertEqual(self.shown(form, 0), {'stc_s00_wall', 'stc_common'})
        self.assertEqual(self.shown(form, 1), {'stc_s01_wall', 'stc_common'})
        self.assertEqual(form.file_for('chara', 1).name, 'chara_s01.shpcanim')
        self.assertEqual(form.file_for('params', 0).name, 'render_param.prc')
        self.assertEqual(form.file_for('params', 1).name, 'render_param_1.prc')

    def test_named_looks_pick_models_by_name(self):
        root = self.stage('render/reflection_cubemap_01plains.nutexb', 'render/reflection_cubemap_02desert.nutexb',
                          models=['far_plains_set', 'far_desert_set', 'floor_set'])
        form = stage_files.find_form(root)
        self.assertEqual(self.shown(form, '01plains'), {'far_plains_set', 'floor_set'})
        self.assertEqual(self.shown(form, '02desert'), {'far_desert_set', 'floor_set'})

    def test_models_for_transitions_start_hidden(self):
        form = stage_files.find_form(self.stage(models=['transition_temporary', 'ink_00', 'link_set', 'pink_set']))
        self.assertEqual(self.shown(form, ''), {'link_set', 'pink_set'})

    def test_model_plays_its_own_clip(self):
        root = self.stage('motion/a_set/a_set_00.nuanmb', 'motion/a_set/a_set_01.nuanmb', 'model/b_set/model.nuanmb',
                          'motion/c_set/open.nuanmb', models=['a_set', 'b_set', 'c_set'])
        clips = {model.name: model.motion and model.motion.name for model in stage_files.find_form(root).models}
        self.assertEqual(clips, {'a_set': 'a_set_00.nuanmb', 'b_set': 'model.nuanmb', 'c_set': None})

    def test_form_choice(self):
        normal, battle = (self.stage(models=['a'], form=form) for form in ('normal', 'battle'))
        self.assertEqual(stage_files.find_form(normal.parent, 'battle').root, battle)
        self.assertEqual(stage_files.find_form(normal.parent, 'normal').root, normal)
        # A form that was picked itself wins over the option, and so does a folder in it.
        self.assertEqual(stage_files.find_form(battle, 'normal').root, battle)
        self.assertEqual(stage_files.find_form(battle / 'model' / 'a', 'normal').root, battle)

    def test_mod_with_one_stage(self):
        root = self.stage(models=['a'], name='mod/stage/training')
        (self.base / 'mod/fighter/mario/model/body/c00').mkdir(parents=True)
        self.assertEqual(stage_files.find_form(self.base / 'mod').root, root)

    def test_errors_say_what_to_pick(self):
        with self.assertRaisesRegex(ValueError, 'Folder not found'):
            stage_files.find_form(self.base / 'missing')
        with self.assertRaisesRegex(ValueError, 'No stage in'):
            stage_files.find_form(self.base)
        self.stage(models=['a'])
        self.stage(models=['a'], name='temple')
        with self.assertRaisesRegex(ValueError, r'2 stages in this folder \(castle, temple\)'):
            stage_files.find_form(self.base)

    def test_stage_params_alone_are_not_lighting(self):
        form = stage_files.find_form(self.stage('param/castle.stprm', models=['a']))
        self.assertFalse(form.has_lighting)
        self.assertEqual(form.file_for('stprm', '').name, 'castle.stprm')


class GameDumpTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.dump = Path(self.temp.name)
        self.addCleanup(self.temp.cleanup)
        for folder in ('fe_siege/normal/model', 'fe_siege/battle/model', 'end/normal/model',
                       'campaignmap/normal/render', 'common/shared'):
            (self.dump / 'stage' / folder).mkdir(parents=True)
        (self.dump / 'stage/notes.txt').write_text('x')

    def test_finds_the_stage_folder(self):
        stages = self.dump / 'stage'
        self.assertEqual(stage_files.game_stages_dir([self.dump / 'romfs', self.dump]), stages)
        self.assertEqual(stage_files.game_stages_dir([stages]), stages)
        self.assertIsNone(stage_files.game_stages_dir([stages / 'end']))
        self.assertIsNone(stage_files.game_stages_dir([]))

    def test_lists_only_stages_with_models_of_the_form(self):
        stages = self.dump / 'stage'
        self.assertEqual(stage_files.game_stages(stages), ['end', 'fe_siege'])
        self.assertEqual(stage_files.game_stages(stages, 'battle'), ['fe_siege'])
        self.assertEqual(stage_files.game_stages(self.dump / 'gone'), [])
        self.assertEqual(stage_files.game_stages(None), [])

    def test_names_and_order(self):
        self.assertEqual(stage_names.stage_label('FE_Siege'), 'Castle Siege')
        self.assertEqual(stage_names.stage_label('my_stage'), 'my_stage')
        self.assertEqual(sorted(['training', 'my_stage', 'end', 'fe_siege'], key=stage_names.sort_key),
                         ['fe_siege', 'end', 'my_stage', 'training'])
        self.assertFalse(set(stage_names.STAGES) & set(stage_names.OTHER_STAGES))
        labels = [*stage_names.STAGES.values(), *stage_names.OTHER_STAGES.values()]
        self.assertEqual(len(labels), len(set(labels)))


if __name__ == '__main__':
    unittest.main()
