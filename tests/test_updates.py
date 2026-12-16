"""Offline regression coverage for update scheduling and background state."""
import json
import io
import os
from contextlib import nullcontext
from pathlib import Path
import tempfile
from threading import Event
import unittest
from unittest import mock

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'lib'))
from agentkit_core import auto_update, scheduler, ui, update_providers, updates


class UpdateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='agentkit-update-test-')
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        self.env = mock.patch.dict(os.environ, {'XDG_CONFIG_HOME': str(self.home / 'xdg')})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.root = self.home / 'repo'
        self.root.mkdir()
        self.homes = {'claude': self.home / 'claude', 'codex': self.home / 'codex'}
        for path in self.homes.values():
            path.mkdir()
        state = self.homes['codex'] / 'agentkit'
        state.mkdir()
        (state / 'manifest.json').write_text('{}')

    def test_daily_schedule_is_opt_in_dry_run_writes_nothing(self):
        messages = []
        with mock.patch.object(scheduler.sys, 'platform', 'linux'), \
             mock.patch.object(scheduler, '_manager') as manager:
            scheduler.configure(self.root, self.home, self.homes, True, dry=True, say=messages.append)
        manager.assert_not_called()
        self.assertIn('[dry-run] enable daily updates', messages[0])
        self.assertFalse((self.home / 'xdg/systemd/user').exists())

    def test_daily_enable_requires_user_install_and_can_be_disabled(self):
        (self.homes['codex'] / 'agentkit/manifest.json').unlink()
        with mock.patch.object(scheduler.sys, 'platform', 'linux'), \
             self.assertRaisesRegex(ValueError, 'user-level agentkit installation'):
            scheduler.configure(self.root, self.home, self.homes, True)
        state = self.homes['codex'] / 'agentkit'
        (state / 'manifest.json').write_text('{}')
        messages = []
        with mock.patch.object(scheduler, '_manager', side_effect=[False, True, True, None, False]) as manager, \
             mock.patch.object(scheduler.sys, 'platform', 'linux'):
            scheduler.configure(self.root, self.home, self.homes, True, say=messages.append)
            files = scheduler.definition(self.root, self.home, self.homes)
            self.assertTrue(all(path.is_file() for path in files))
            scheduler.configure(self.root, self.home, self.homes, False, say=messages.append)
        self.assertTrue(all(not path.exists() for path in files))
        self.assertEqual(manager.call_count, 5)
        self.assertIn('Daily update enabled', messages[0])

    def test_partial_or_edited_schedule_is_refused(self):
        with mock.patch.object(scheduler.sys, 'platform', 'linux'), \
             self.assertRaisesRegex(ValueError, 'incomplete daily schedule'):
            files = scheduler.definition(self.root, self.home, self.homes)
            path, data = next(iter(files.items()))
            path.parent.mkdir(parents=True)
            path.write_bytes(data)
            scheduler.configure(self.root, self.home, self.homes, False)

    def test_activation_timeout_preserves_schedule_for_recovery(self):
        with mock.patch.object(scheduler.sys, 'platform', 'linux'), \
             mock.patch.object(scheduler, '_manager', side_effect=[False, TimeoutError('activation timed out')]):
            with self.assertRaisesRegex(ValueError, 'Kept the daily schedule files'):
                scheduler.configure(self.root, self.home, self.homes, True)
            leftovers = [str(path) for path in scheduler.definition(self.root, self.home, self.homes) if path.exists()]
            self.assertEqual(len(leftovers), 2)

    def test_scheduler_status_reports_inactive_when_user_manager_returns_false(self):
        with mock.patch.object(scheduler.sys, 'platform', 'linux'):
            files = scheduler.definition(self.root, self.home, self.homes)
            for path, data in files.items():
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
            with mock.patch.object(scheduler, '_manager', return_value=False):
                self.assertEqual(scheduler.status(self.root, self.home, self.homes), 'inactive')

    def test_provider_actions_reject_unverified_items_without_running_commands(self):
        item = update_providers.Item('codex-cli', 'Codex CLI', '1.0', '2.0', 'manual')
        with mock.patch.object(update_providers, '_run') as run:
            self.assertEqual(update_providers.apply(mock.Mock(), item),
                             (False, 'No verified automatic update is available'))
        run.assert_not_called()

    def interactive_life(self, dry_run=False):
        life = mock.Mock()
        life.version = '1.0'
        life.args.dry_run = dry_run
        life.args.project = False
        life.terminal.encoding = 'utf-8'
        life.terminal.install_banner = mock.Mock()
        life.terminal.table = mock.Mock()
        life.terminal.checklist = mock.Mock()
        life.say = mock.Mock()
        life.install_stage.return_value.__enter__ = mock.Mock()
        life.install_stage.return_value.__exit__ = mock.Mock(return_value=False)
        return life

    def test_interactive_selection_applies_selected_items_and_reports_partial_errors(self):
        life = self.interactive_life()
        own = update_providers.Item('agentkit', 'agentkit', '1.0', '2.0', 'current')
        provider = update_providers.Item('codex-cli', 'Codex CLI', '1.0', '2.0', 'available')
        second = update_providers.Item('bun', 'Bun', '1.0', '2.0', 'available')
        def checklist(title, read_key, rows, toggle, **kwargs):
            self.assertEqual({row.key for row in rows()}, {'agentkit', 'codex-cli', 'bun'})
            kwargs['toggle_all'](['codex-cli', 'bun'])
            return True
        life.terminal.checklist.side_effect = checklist
        with mock.patch.object(updates, 'clean_main', return_value='a' * 40), \
             mock.patch.object(updates, 'check_origin', return_value=(own, 'b' * 40)), \
             mock.patch.object(updates.update_providers, 'probe', return_value=[provider, second]), \
             mock.patch.object(updates.auto_update, 'summary', return_value='off'), \
             mock.patch.object(updates.desktop, 'menu_keys', return_value=nullcontext(lambda: 'enter')), \
             mock.patch.object(updates, 'apply_choice', side_effect=[ValueError('provider failed'), 'synced']) as apply:
            self.assertEqual(updates.interactive(life, object(), self.root), 1)
        self.assertEqual(apply.call_count, 2)
        self.assertIn('Update summary', [call.args[0] for call in life.say.call_args_list])

    def test_interactive_cancel_does_not_apply_any_provider(self):
        life = self.interactive_life()
        own = update_providers.Item('agentkit', 'agentkit', '1.0', '2.0', 'available')
        life.terminal.checklist.return_value = False
        with mock.patch.object(updates, 'clean_main', return_value='a' * 40), \
             mock.patch.object(updates, 'check_origin', return_value=(own, 'b' * 40)), \
             mock.patch.object(updates.update_providers, 'probe', return_value=[]), \
             mock.patch.object(updates.auto_update, 'summary', return_value='off'), \
             mock.patch.object(updates.desktop, 'menu_keys', return_value=nullcontext(lambda: 'cancel')), \
             mock.patch.object(updates, 'apply_choice') as apply:
            self.assertEqual(updates.interactive(life, object(), self.root), 0)
        apply.assert_not_called()

    def test_selected_provider_dry_run_does_not_execute_updater(self):
        life = self.interactive_life(dry_run=True)
        item = update_providers.Item('codex-cli', 'Codex CLI', '1.0', '2.0', 'available')
        with mock.patch.object(updates.update_providers, 'apply') as apply:
            self.assertEqual(updates.apply_choice(life, item, 'a' * 40, 'b' * 40, self.root),
                             'Would run the selected updater')
        apply.assert_not_called()

    def test_progress_uses_spinner_for_interactive_terminal(self):
        class TTY(io.StringIO):
            def __init__(self):
                super().__init__()
                self.frames = set()
                self.two_frames = Event()
            def isatty(self):
                return True
            def write(self, text):
                result = super().write(text)
                if text.startswith('\r\x1b[K') and len(text) > 4:
                    self.frames.add(text[4:10])
                    if len(self.frames) >= 2:
                        self.two_frames.set()
                return result
        stream = TTY()
        life = self.interactive_life()
        life.args.quiet = False
        life.args.yes = False
        with mock.patch.dict(os.environ, {'TERM': 'xterm-256color', 'COLUMNS': '80'}, clear=False):
            os.environ.pop('NO_COLOR', None)
            with mock.patch.object(ui, '_windows_vt', return_value=True):
                life.terminal = ui.Terminal(stream)
            with updates.progress(life, 'Updating Claude CLI'):
                self.assertTrue(stream.two_frames.wait(2), 'spinner did not draw two frames')
        output = stream.getvalue()
        self.assertGreaterEqual(len(stream.frames), 2)
        self.assertIn('Updating Claude CLI', output)
        self.assertTrue(output.endswith('\r\x1b[K'))

    def test_progress_falls_back_to_plain_status_without_animation(self):
        life = self.interactive_life()
        life.terminal.color = False
        with updates.progress(life, 'Checking for updates', plain=True):
            pass
        life.say.assert_called_once_with('Checking for updates...')
        life.terminal.spinner.assert_not_called()

    def test_progress_closes_spinner_when_action_raises(self):
        life = self.interactive_life()
        class TTY(io.StringIO):
            def isatty(self):
                return True
        stream = TTY()
        life.args.quiet = False
        life.args.yes = False
        with self.assertRaises(KeyboardInterrupt):
            with mock.patch.dict(os.environ, {'TERM': 'xterm-256color'}, clear=False):
                os.environ.pop('NO_COLOR', None)
                with mock.patch.object(ui, '_windows_vt', return_value=True):
                    life.terminal = ui.Terminal(stream)
                with updates.progress(life, 'Updating Codex CLI'):
                    raise KeyboardInterrupt()
        self.assertTrue(stream.getvalue().endswith('\r\x1b[K'))

    def test_background_result_parsing_and_unsafe_state_guard(self):
        state = self.home / 'state'
        state.mkdir()
        receipt = state / 'background-result.json'
        receipt.write_text(json.dumps({'attempt': 123, 'result': 'failed'}))
        self.assertEqual(auto_update._result(state), {'attempt': 123, 'result': 'failed'})
        receipt.write_text('broken')
        self.assertEqual(auto_update._result(state), {})
        receipt.unlink()
        (self.home / 'outside').write_text('external')
        if os.name == 'nt':
            self.skipTest('symlink creation is not portable across Windows configurations')
        else:
            receipt.symlink_to(self.home / 'outside')
            with self.assertRaisesRegex(ValueError, 'unsafe auto-update state'):
                auto_update._safe(receipt)

    def test_background_run_receipts_cover_unchanged_updated_failed_and_throttle(self):
        if os.name == 'nt':
            self.skipTest('background runner uses POSIX-only file flags')
        root = self.home / 'checkout'
        state = self.home / 'state'
        (root / 'bin').mkdir(parents=True)
        state.mkdir()
        runner = root / 'bin/agentkit'
        runner.write_text('#!/bin/sh\n')
        runner.chmod(0o755)
        revisions = iter(['a' * 40, 'a' * 40, 'b' * 40, 'c' * 40, 'd' * 40])
        results = [mock.Mock(returncode=0), mock.Mock(returncode=0), mock.Mock(returncode=1)]
        env = mock.patch.dict(os.environ, {'AGENTKIT_UPDATE_INTERVAL': '0'})
        with env, mock.patch.object(auto_update, '_revision', side_effect=lambda _root: next(revisions)), \
             mock.patch.object(auto_update.time, 'time', return_value=100), \
             mock.patch.object(auto_update.subprocess, 'run', side_effect=results) as run:
            self.assertEqual(auto_update._run(root, state, False), 0)
            self.assertEqual(json.loads((state / 'background-result.json').read_text())['result'], 'unchanged')
            os.environ['AGENTKIT_UPDATE_INTERVAL'] = '86400'
            self.assertEqual(auto_update._run(root, state, False), 0)  # throttled
            self.assertEqual(run.call_count, 1)
            os.environ['AGENTKIT_UPDATE_INTERVAL'] = '0'
            self.assertEqual(auto_update._run(root, state, False), 0)
            updated = json.loads((state / 'background-result.json').read_text())
            self.assertEqual(updated['result'], 'updated')
            self.assertIn('updated', updated)
            self.assertEqual(auto_update._run(root, state, False), 1)
            failed = json.loads((state / 'background-result.json').read_text())
            self.assertEqual(failed['result'], 'failed')
            self.assertEqual((state / 'update-status').read_text(), 'agentkit: auto-update failed, see update.log\n')
        self.assertEqual(run.call_count, 3)

    def test_background_lock_rejects_concurrent_run(self):
        if os.name == 'nt':
            self.skipTest('directory flock is POSIX-only')
        with auto_update.update_lock(self.root):
            with self.assertRaisesRegex(ValueError, 'another agentkit update is running'):
                with auto_update.update_lock(self.root):
                    pass


if __name__ == '__main__':
    unittest.main()
