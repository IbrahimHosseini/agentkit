"""Opt-in daily updates for the logged-in user. No system-wide jobs."""
import os
import plistlib
import subprocess
import sys
from pathlib import Path

from .managed import linked_parent

LABEL = 'org.agentkit.daily-update'


def _quote(arg):
    # systemd parses specifiers and variable references even in quoted arguments.
    return '"' + arg.replace('\\', '\\\\').replace('"', '\\"').replace('%', '%%').replace('$', '$$') + '"'


def definition(root, home, homes):
    args = [sys.executable, '-I', str(root / 'lib/agentkit_core/auto_update.py'),
            'daily', str(root), str(homes['claude']), str(homes['codex'])]
    if not all(Path(p).is_absolute() for p in (root, home, *homes.values())) or any(
            not arg.isprintable() for arg in args):
        raise ValueError('daily updates require printable, absolute installation paths')
    if sys.platform == 'darwin':
        path = home / 'Library/LaunchAgents' / (LABEL + '.plist')
        return {path: plistlib.dumps({
            'Label': LABEL, 'ProgramArguments': args,
            'StartCalendarInterval': {'Hour': 10, 'Minute': 0},
        })}
    if not sys.platform.startswith('linux'):
        raise ValueError('daily updates require macOS launchd or Linux systemd --user')
    config = Path(os.environ.get('XDG_CONFIG_HOME') or home / '.config')
    if not config.is_absolute():
        raise ValueError('XDG_CONFIG_HOME must be absolute')
    directory = config / 'systemd/user'
    service = ('[Unit]\nDescription=Agentkit background update\n'
               '[Service]\nType=oneshot\nTimeoutStartSec=15min\nExecStart=' +
               ' '.join(map(_quote, args)) + '\n')
    timer = ('[Unit]\nDescription=Daily Agentkit update\n[Timer]\n'
             'OnCalendar=*-*-* 10:00:00\nPersistent=true\n[Install]\nWantedBy=timers.target\n')
    return {directory / (LABEL + '.service'): service.encode(),
            directory / (LABEL + '.timer'): timer.encode()}


def _owned(files, home):
    found = 0
    for path, data in files.items():
        anchor = home if path.is_relative_to(home) else path.parent.parent.parent
        if linked_parent(path, anchor):
            raise ValueError('refusing linked scheduler path: ' + str(path))
        if path.exists():
            if not path.is_file() or path.read_bytes() != data:
                raise ValueError('refusing to replace a different or edited scheduler file: ' + str(path))
            found += 1
    if 0 < found < len(files):
        raise ValueError('incomplete daily schedule, inspect ' + str(path.parent))
    return bool(found)


def _manager(files, action):
    if sys.platform == 'darwin':
        domain = 'gui/' + str(os.getuid())
        commands = {'status': [['launchctl', 'print', domain + '/' + LABEL]],
                    'on': [['launchctl', 'bootstrap', domain, str(next(iter(files)))]],
                    'off': [['launchctl', 'bootout', domain, str(next(iter(files)))]]}
    else:
        def systemctl(*args):
            return ['systemctl', '--user', *args]
        timer = LABEL + '.timer'
        commands = {'status': [systemctl('is-active', '--quiet', timer)],
                    'on': [systemctl('daemon-reload'), systemctl('enable', '--now', timer)],
                    'off': [systemctl('disable', '--now', timer)]}
    for cmd in commands[action]:
        result = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, timeout=15)
        if result.returncode:
            if action == 'status' and ((sys.platform == 'darwin' and result.returncode == 113)
                                       or (sys.platform != 'darwin' and result.returncode in (3, 4))):
                return False
            raise ValueError('cannot change daily schedule: ' + ' '.join(cmd) +
                             ' failed. Check your user session and scheduler.')
    return True


def status(root, home, homes):
    files = definition(root, home, homes)
    if not _owned(files, home):
        return 'off'
    return 'active' if _manager(files, 'status') else 'inactive'


def configure(root, home, homes, enable, dry=False, say=print):
    files = definition(root, home, homes)
    exists = _owned(files, home)
    if not enable and not exists:
        return
    if enable and not any((p / 'agentkit/manifest.json').is_file() for p in homes.values()):
        raise ValueError('daily updates require a user-level agentkit installation')
    if dry:
        say('[dry-run] ' + ('enable' if enable else 'disable') + ' daily updates: ' +
            ', '.join(map(str, files)))
        return
    active = _manager(files, 'status')
    if not exists and active:
        raise ValueError('a different scheduler job already uses ' + LABEL)
    if enable:
        if active:
            say('Daily update already active.')
            return
        created = []
        try:
            if not exists:
                for path, data in files.items():
                    path.parent.mkdir(parents=True, exist_ok=True)
                    with path.open('xb') as stream:
                        created.append(path)
                        stream.write(data)
        except OSError:
            for path in created:
                if path.is_file() and not path.is_symlink() and path.read_bytes() == files[path]:
                    path.unlink()
            raise
        # A manager timeout may occur after the job was loaded. Keep its
        # definition so status and off can still locate and stop it.
        try:
            _manager(files, 'on')
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            raise ValueError('could not confirm activation. Kept the daily schedule files. '
                             'Check agentkit auto-update status --verbose or use agentkit auto-update off. '
                             + str(error)) from error
        say('Daily update enabled at 10:00 local time.')
    else:
        if active or sys.platform != 'darwin':
            _manager(files, 'off')
            if _manager(files, 'status'):
                raise ValueError('daily update is still active. Kept the scheduler files.')
        _owned(files, home)
        for path in files:
            path.unlink()
        say('Daily update disabled.')
