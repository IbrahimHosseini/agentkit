"""Offline update-source checks. No system updater or live network is used."""
import hashlib
import http.client
import io
import json
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'lib'))
from agentkit_core import desktop_updates as apps, update_providers as providers


class SourceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        home = Path(temp.name)
        homes = {k: home / ('.' + k) for k in ('claude', 'codex')}
        env = mock.patch.dict(os.environ, HOME=str(home), CODEX_HOME=str(homes['codex']),
                              CLAUDE_CONFIG_DIR=str(homes['claude']))
        env.start()
        self.addCleanup(env.stop)
        self.life = SimpleNamespace(home=home, homes=homes, args=SimpleNamespace(project=None),
                                    targets=lambda: ['claude'])
        self.app = SimpleNamespace(path=str(home / 'Claude.app'))

    def test_project_has_no_external_discovery_or_updates(self):
        self.life.args.project = self.life.home
        item = providers.Item('gstack', 'gstack', 'old', 'new', 'available', source='repo')
        with mock.patch.object(providers, '_run') as run, mock.patch.object(providers.desktop, 'discover') as discover:
            self.assertEqual(providers.probe(self.life), [])
            self.assertFalse(providers.apply(self.life, item)[0])
        run.assert_not_called()
        discover.assert_not_called()

    def test_registry_requires_numeric_versions(self):
        for version in ('1.2.3', '2.0.0-beta', 'invalid', None):
            body = io.BytesIO(json.dumps({'version': version}).encode())
            with mock.patch.object(providers.urllib.request, 'urlopen', return_value=body):
                self.assertEqual(providers._registry_version('@openai/codex'), '1.2.3' if version == '1.2.3' else '')

    @unittest.skipIf(os.name == 'nt', 'gstack requires POSIX')
    def test_bad_checkout_and_interrupted_registry_leave_other_rows_usable(self):
        self.life.args = SimpleNamespace(target='codex', project=None, skip=[])
        self.life.targets = lambda: ['codex']
        skills = self.life.homes['codex'] / 'skills'
        skills.mkdir(parents=True)
        link = skills / 'gstack-link'
        link.symlink_to(link)
        (self.life.home / 'gstack/.git').mkdir(parents=True)

        def find(name):
            if name == 'bun':
                return str(self.life.home / '.bun/bin/bun')
            if name == 'codex':
                return str(self.life.homes['codex'] / 'packages/standalone/current/bin/codex')
            return str(self.life.home / name) if name == 'git' else None

        def metadata(request, **kwargs):
            if request.full_url.endswith('/bun/latest'):
                return io.BytesIO(b'{"version":"1.1.0"}')
            raise http.client.IncompleteRead(b'')

        with mock.patch.object(providers.platforms, 'find_command', side_effect=find), \
             mock.patch.object(providers, '_version', return_value='1.0.0'), \
             mock.patch.object(providers.desktop, 'discover', return_value={}), \
             mock.patch.object(providers.urllib.request, 'urlopen', side_effect=metadata):
            rows = {item.key: item for item in providers.probe(self.life)}
        self.assertEqual(rows['gstack'].status, 'unknown')
        self.assertEqual(rows['codex-cli'].status, 'unknown')
        self.assertEqual(rows['git'].current, '1.0.0')
        self.assertEqual(rows['bun'].status, 'available')

    def test_npm_private_scope_is_not_updated_from_public_metadata(self):
        package = '@openai/codex'
        exe = self.life.home / package / 'bin/codex'
        replies = [subprocess.CompletedProcess([], 0, output) for output in
                   (str(self.life.home), 'https://registry.npmjs.org/', 'https://private.invalid/')]
        with mock.patch.object(providers.platforms, 'find_command', return_value=str(exe)), \
             mock.patch.object(providers, '_run', side_effect=replies):
            self.assertFalse(providers._npm_owns_executable('codex', package))

    def test_vendor_cli_checks_installation_and_verifies_update(self):
        for name in ('codex', 'claude'):
            exe = (self.life.homes['codex'] / 'packages/standalone/current/bin/codex' if name == 'codex'
                   else self.life.home / '.local/share/claude/versions/1.0.0')
            with mock.patch.object(providers.platforms, 'find_command', return_value=str(exe)), \
                 mock.patch.object(providers, '_version', side_effect=['1.0.0', '1.0.0', '1.1.0']), \
                 mock.patch.object(providers, '_registry_version', return_value='1.1.0'), \
                 mock.patch.object(providers, '_run', return_value=subprocess.CompletedProcess([], 0)) as run:
                item = providers._tool(self.life, name + '-cli', {})
                self.assertEqual(item.status, 'available')
                run.assert_not_called()
                self.assertTrue(providers.apply(self.life, item)[0])
                run.assert_called_once_with([name, 'update'], 240)

    def test_gstack_setup_must_match_reviewed_git_blob(self):
        repo = self.life.homes['claude'] / 'skills/gstack'
        repo.mkdir(parents=True)
        setup = repo / 'setup'
        setup.write_bytes(b'changed')
        item = providers.Item('gstack', 'gstack', 'a' * 40, 'b' * 40, 'available', target='claude', source=str(repo))
        expected = hashlib.sha1(b'blob 4\0safe').hexdigest()
        def git(path, args, *rest):
            return subprocess.CompletedProcess(args, 0, expected if args[-1].endswith(':setup') else item.latest)
        with mock.patch.object(providers, '_gstack', return_value=item), \
             mock.patch.object(providers, '_git', side_effect=git), \
             mock.patch.object(providers, '_run', return_value=subprocess.CompletedProcess([], 0)) as run:
            self.assertFalse(providers.apply(self.life, item)[0])
            run.assert_not_called()
            setup.write_bytes(b'safe')
            self.assertTrue(providers.apply(self.life, item)[0])
            run.assert_called_once_with([str(setup), '--host', 'claude'], 180, cwd=repo)

    def test_desktop_feeds_and_running_app(self):
        feeds = {'codex': b'<rss xmlns:sparkle="urn:sparkle"><sparkle:shortVersionString>26.10.1</sparkle:shortVersionString></rss>',
                 'claude': b'{"releases":[{"updateTo":{"url":"https://downloads.claude.ai/releases/darwin/universal/19.12.1/Claude-abcd.zip"}}]}'}
        for target, payload in feeds.items():
            with mock.patch.object(apps.urllib.request, 'urlopen', return_value=io.BytesIO(payload)):
                self.assertEqual(apps._latest(target), '19.12.1' if target == 'claude' else '26.10.1')
        with mock.patch.object(apps, '_version', return_value='19.1.0'), \
             mock.patch.object(apps, '_latest', return_value='19.2.0'), \
             mock.patch.object(apps.desktop, 'support', return_value=''), \
             mock.patch.object(apps, '_idle', side_effect=ValueError('Quit the desktop app')):
            self.assertEqual(apps.probe('claude', self.app)[2], 'manual')

    def test_desktop_rolls_back_if_installed_signature_check_fails(self):
        def bundle(path, version):
            (path / 'Contents').mkdir(parents=True)
            data = {'CFBundleIdentifier': apps.desktop.BUNDLE_IDS['claude'], 'CFBundleShortVersionString': version}
            (path / 'Contents/Info.plist').write_bytes(plistlib.dumps(data))
        destination = Path(self.app.path)
        bundle(destination, '1.0')
        def command(program, *args):
            if program.endswith('/hdiutil') and args[0] == 'attach':
                bundle(Path(args[-2]) / 'Claude.app', '2.0')
            elif program.endswith('/ditto'):
                shutil.copytree(*args)
            elif program.endswith('/codesign') and Path(args[-1]) == destination:
                if apps._version('claude', destination) == '2.0':
                    raise ValueError('failed post-install verification')
        with mock.patch.object(apps.desktop, 'support', return_value=''), \
             mock.patch.object(apps.desktop, 'download'), mock.patch.object(apps, '_idle'), \
             mock.patch.object(apps, '_compatible') as compatible, mock.patch.object(apps, '_command', side_effect=command):
            self.assertFalse(apps.apply('claude', self.app, '2.0')[0])
            compatible.assert_called_once()
            self.assertEqual(apps._version('claude', destination), '1.0')
