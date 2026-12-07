"""Contracts for the optional specialist-family catalog and role boundaries."""
import io
import json
from pathlib import Path
import re
import shutil
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
AGENTS = ROOT / 'agents'

import sys
sys.path.insert(0, str(ROOT / 'lib'))
from agentkit_core import selection, ui

EXPECTED_FAMILIES = {
    'design': ['design-ux-research', 'design-ux-architecture'],
    'seo': ['seo-aeo-foundations', 'seo-agentic-search', 'seo-ai-citations'],
    'marketing': [
        'marketing-aso', 'marketing-dev-community', 'marketing-email',
        'marketing-instagram', 'marketing-linkedin', 'marketing-publishing',
        'marketing-reddit', 'marketing-tiktok', 'marketing-x-engagement',
        'marketing-x-research',
    ],
    'product': ['product-trends', 'product-behavior', 'product-experiments'],
    'security': [
        'security-ai-code', 'security-architecture', 'security-compliance',
        'security-appsec', 'security-credentials', 'security-threat-intel',
        'security-detection',
    ],
    'tester': ['test-accessibility', 'test-api', 'test-performance', 'test-e2e'],
}
EXPECTED_EXTRA_PARENTS = {'architect', 'payments', 'workflow-optimizer', 'product'}


class FamilyCatalogTests(unittest.TestCase):
    def routing(self):
        path = AGENTS / 'routing.json'
        self.assertTrue(path.is_file(), 'agents/routing.json is missing')
        return json.loads(path.read_text(encoding='utf-8'))['families']

    def test_family_catalog_is_separate_from_required_and_dependency_rules(self):
        self.assertEqual(self.routing(), EXPECTED_FAMILIES)

        selection = json.loads((AGENTS / 'selection.json').read_text(encoding='utf-8'))
        self.assertEqual(set(selection), {'required', 'dependencies'})
        children = {child for family in self.routing().values() for child in family}
        self.assertFalse(children & set(selection['required']))
        self.assertFalse(children & {child for deps in selection['dependencies'].values() for child in deps})

    def test_catalog_has_exact_fifty_roles_and_all_sources(self):
        families = self.routing()
        children = {child for members in families.values() for child in members}
        roles = {path.stem for path in AGENTS.glob('*.md')}
        parents = roles - children
        self.assertEqual(set(families), {'design', 'seo', 'marketing', 'product', 'security', 'tester'})
        self.assertEqual(len(children), 29)
        self.assertTrue(EXPECTED_EXTRA_PARENTS <= parents)
        self.assertEqual(len(parents | children), 50)
        self.assertFalse(parents & children, 'a specialist child must not also be a parent role')
        for name in parents | children:
            with self.subTest(role=name):
                self.assertTrue((AGENTS / (name + '.md')).is_file())

    def test_parent_roles_define_scoped_child_delegation_and_report_fix_path(self):
        families = self.routing()
        for parent, children in families.items():
            source = (AGENTS / (parent + '.md')).read_text(encoding='utf-8').lower()
            with self.subTest(parent=parent):
                self.assertTrue(re.search(r'parent.{0,40}child|child.{0,40}parent', source))
                self.assertIn('approved', source)
                self.assertIn('objective', source)
                self.assertIn('acceptance', source)
                self.assertTrue(re.search(r'no (?:scope )?expansion|must not expand', source))
                self.assertTrue(re.search(r'report.{0,60}fix|fix.{0,60}report', source))

    def test_children_include_english_memory_and_learning_sections(self):
        families = self.routing()
        children = [child for members in families.values() for child in members]
        for name in children:
            body = (AGENTS / (name + '.md')).read_text(encoding='utf-8')
            lower = body.lower()
            with self.subTest(role=name):
                self.assertRegex(body, r'(?m)^#')
                self.assertRegex(lower, r'(?m)^##? .*memory')
                self.assertIn('learning', lower)
                self.assertNotRegex(body, r'[\u0600-\u06ff\u0750-\u077f\u08a0-\u08ff]')
                self.assertRegex(body, r'(?m)^---\s*$')

    def test_security_children_are_defensive_and_static_or_read_only(self):
        children = self.routing()['security']
        for name in children:
            body = (AGENTS / (name + '.md')).read_text(encoding='utf-8').lower()
            with self.subTest(role=name):
                self.assertRegex(body, r'defensive|authorized|owned system')
                self.assertRegex(body, r'static|read.only|analysis only')
                self.assertRegex(body, r'fake service|test double|fixture')

    def test_specialist_e2e_and_api_roles_require_fakes(self):
        families = self.routing()
        for name in families['tester']:
            body = (AGENTS / (name + '.md')).read_text(encoding='utf-8').lower()
            with self.subTest(role=name):
                self.assertRegex(body, r'fake|fixture|stub|mock')
                self.assertRegex(body, r'failure|edge case|negative')

    def test_picker_shows_only_parent_and_restores_locked_family_children(self):
        available = ('backend', 'database', 'security', 'supervisor-plan',
                     'supervisor-review', 'tester', 'test-api', 'test-e2e')
        rules = (['supervisor-plan', 'supervisor-review'],
                 {'backend': ['database', 'security', 'tester']})
        initial = selection.resolve(available, ('test-api',), rules)
        stream = io.StringIO()
        keys = iter(['up', 'toggle', 'enter'])
        result = selection.choose('codex', available, initial, rules, ui.Terminal(stream),
                                  keys.__next__, families={'tester': ('test-api', 'test-e2e')})
        self.assertTrue({'test-api', 'test-e2e'} <= result.active)
        self.assertIn('partially selected', stream.getvalue())
        self.assertIn('locked: required by backend', stream.getvalue())
        self.assertNotIn('test-api', stream.getvalue())
        self.assertNotIn('test-e2e', stream.getvalue())

    def test_picker_toggles_entire_optional_family(self):
        names = ('design', 'design-ux-research', 'design-ux-architecture', 'backend')
        families = {'design': ('design-ux-research', 'design-ux-architecture')}
        rules = ([], {})
        original = selection.resolve(names, (), rules)
        for turns, expected in ((['toggle', 'enter'], {'backend'}),
                                (['toggle', 'toggle', 'enter'], set(names))):
            with self.subTest(turns=turns):
                keys = iter(turns)
                result = selection.choose('claude', names, original, rules, ui.Terminal(io.StringIO()),
                                          keys.__next__, families=families)
                self.assertEqual(result.active, expected)

    def test_search_and_select_all_only_toggle_filtered_optional_families(self):
        names = ('backend', 'database', 'required', 'design', 'design-ux-research',
                 'design-ux-architecture', 'marketing', 'marketing-email')
        families = {
            'design': ('design-ux-research', 'design-ux-architecture'),
            'marketing': ('marketing-email',),
        }
        rules = (['required'], {'backend': ['database']})
        original = selection.resolve(names, (), rules)
        stream = io.StringIO()
        keys = iter(['d', 'e', 's', 'i', 'g', 'n', 'select-all', 'enter'])

        result = selection.choose('codex', names, original, rules, ui.Terminal(stream),
                                  keys.__next__, families=families)

        self.assertNotIn('design', result.active)
        self.assertNotIn('design-ux-research', result.active)
        self.assertNotIn('design-ux-architecture', result.active)
        self.assertTrue({'marketing', 'marketing-email', 'backend', 'database', 'required'} <= result.active)
        rendered = stream.getvalue()
        self.assertIn('Required agents', rendered)
        self.assertIn('Optional agents', rendered)
        self.assertIn('Search: design', rendered)
        self.assertNotIn('No matching optional agents', rendered)

    def test_select_all_full_catalog_clears_every_optional_agent_but_required_closure(self):
        available = tuple(sorted(path.stem for path in AGENTS.glob('*.md')))
        rules = selection.load_rules(ROOT)
        families = selection.load_families(ROOT, rules)
        initial = selection.resolve(available, (), rules)
        keys = iter(['select-all', 'enter'])

        result = selection.choose('codex', available, initial, rules, ui.Terminal(io.StringIO()),
                                  keys.__next__, families=families)

        required_closure = selection.resolve(available, set(available) - set(rules[0]), rules)
        self.assertEqual(result.active, required_closure.active)

    def test_install_banner_and_stages_adapt_to_terminal_width(self):
        wide_stream = io.StringIO()
        wide = ui.Terminal(wide_stream)
        wide.color = True
        wide.columns = 100
        wide.install_banner('1.2.3', lambda line: wide_stream.write(line + '\n'))
        wide.install_stage('Installing agents', 'active', lambda line: wide_stream.write(line + '\n'))
        wide.install_stage('Installing agents', 'done', lambda line: wide_stream.write(line + '\n'))
        wide.install_stage('Optional integrations', 'preview', lambda line: wide_stream.write(line + '\n'))
        wide.install_stage('Installing agents', 'failed', lambda line: wide_stream.write(line + '\n'))
        wide_output = wide_stream.getvalue()
        self.assertIn('████', wide_output)
        self.assertIn('\x1b[36m◆\x1b[0m', wide_output)
        self.assertIn('\x1b[32m◇\x1b[0m', wide_output)
        self.assertIn('previewed', wide_output)
        self.assertIn('failed', wide_output)

        narrow_stream = io.StringIO()
        narrow = ui.Terminal(narrow_stream)
        narrow.color = True
        narrow.columns = 48
        narrow.install_banner('1.2.3', lambda line: narrow_stream.write(line + '\n'))
        self.assertIn('AGENTKIT', narrow_stream.getvalue())
        self.assertNotIn('████', narrow_stream.getvalue())

        class AsciiStream:
            encoding = 'ascii'

            def __init__(self):
                self.lines = []

            def isatty(self):
                return False

            def write(self, line):
                self.lines.append(line)

            def flush(self):
                pass

        ascii_stream = AsciiStream()
        ascii_terminal = ui.Terminal(ascii_stream)
        ascii_terminal.color = True
        ascii_terminal.install_stage('Install failed', 'failed', lambda line: ascii_stream.write(line + '\n'))
        plain = re.sub(r'\x1b\[[0-9;]*m', '', ''.join(ascii_stream.lines))
        self.assertIn('!  Install failed failed', plain)

    def test_saved_child_exclusions_survive_update_and_legacy_parent_exclusion(self):
        families = {'tester': ('test-api', 'test-e2e')}
        saved_manifest = {
            'excluded_agents': ['test-api'],
            'family_selection_version': selection.FAMILY_VERSION,
            'files': {'agents/test-api.md': 'owned'},
        }
        self.assertEqual(selection.restore_exclusions(saved_manifest, 'claude', families), {'test-api'})

        # Before family children existed, an excluded parent represented an opted-out group.
        legacy_manifest = {'excluded_agents': ['tester'], 'files': {'agents/backend.md': 'owned'}}
        self.assertEqual(
            selection.restore_exclusions(legacy_manifest, 'claude', families),
            {'tester', 'test-api', 'test-e2e'},
        )

    def test_dependency_reenabling_opted_out_parent_does_not_select_its_children(self):
        available = ('backend', 'security', 'security-appsec', 'database')
        rules = ([], {'backend': ['security']})
        selected = selection.resolve(available, ('security', 'security-appsec'), rules)
        self.assertIn('security', selected.active)
        self.assertNotIn('security-appsec', selected.active)
        self.assertEqual(selected.excluded, {'security', 'security-appsec'})

    def test_family_loader_rejects_missing_and_duplicate_children(self):
        with tempfile.TemporaryDirectory(prefix='agentkit-routing-') as temp:
            root = Path(temp)
            shutil.copytree(AGENTS, root / 'agents')
            path = root / 'agents/routing.json'
            families = self.routing()
            families['tester'].append('test-absent')
            path.write_text(json.dumps({'families': families}), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'missing from the catalog'):
                selection.load_families(root, selection.load_rules(root))

            families = self.routing()
            families['tester'].append(families['seo'][0])
            path.write_text(json.dumps({'families': families}), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'invalid or repeated'):
                selection.load_families(root, selection.load_rules(root))


if __name__ == '__main__':
    unittest.main()
