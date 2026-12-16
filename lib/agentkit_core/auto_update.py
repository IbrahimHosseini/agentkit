"""Shared POSIX background runner, diagnostics and scheduler entry point."""
import contextlib
import datetime
import json
import os
from pathlib import Path
import subprocess
import sys
import time

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agentkit_core import scheduler
from agentkit_core.managed import atomic_write, linked_parent


@contextlib.contextmanager
def update_lock(root):
    """Lock the directory without adding files to the checkout or leaving stale locks."""
    if os.name == 'nt' or not root.is_dir():
        yield
        return
    import fcntl
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError('another agentkit update is running') from None
        yield
    finally:
        os.close(fd)


def remove_if_last(life):
    if life.args.project or os.name == 'nt':
        return
    installed = {k for k, p in life.homes.items() if (p / 'agentkit/manifest.json').is_file()}
    if installed and installed == set(life.targets()):
        scheduler.configure(life.root, life.home, life.homes, False, life.args.dry_run, life.say)


def _state(homes):
    claude = homes['claude'] / 'agentkit'
    codex = homes['codex'] / 'agentkit'
    if (codex / 'manifest.json').is_file() and not (claude / 'manifest.json').is_file():
        return codex
    return claude


def _safe(path):
    if linked_parent(path, path.parent.parent) or (
            path.exists() and (not path.is_file() or path.stat().st_nlink != 1)):
        raise ValueError('unsafe auto-update state: ' + str(path))
    return path


def _read(path):
    if not _safe(path).is_file():
        return ''
    with path.open(encoding='utf-8', errors='replace') as source:
        return source.read(4096).strip()


def _number(value, fallback=0):
    return int(value) if isinstance(value, str) and value.isascii() and value.isdigit() and len(value) <= 11 else fallback


def _time(stamp):
    return datetime.datetime.fromtimestamp(stamp).strftime('%Y-%m-%d %H:%M:%S') if stamp else 'unknown'


def _result(state):
    try:
        data = json.loads(_read(state / 'background-result.json'))
        if isinstance(data, dict):
            return data
    except ValueError:
        pass
    return {}


def _revision(root):
    if (root / '.git').exists():
        try:
            result = subprocess.run(['git', '-C', str(root), 'rev-parse', 'HEAD'],
                                    capture_output=True, timeout=5, text=True, check=True)
            return result.stdout.strip()
        except (OSError, subprocess.SubprocessError):
            pass
    return ''


def _run(root, state, daily):
    with update_lock(state):
        now = int(time.time())
        stamp = state / 'last-update-check'
        last = _number(_read(stamp))
        interval = _number(os.getenv('AGENTKIT_UPDATE_INTERVAL'), 86400)
        if 0 <= now - last < interval:
            # A daily job may fire a few seconds earlier than yesterday.
            if not (daily and interval == 86400 and _time(last)[:10] != _time(now)[:10]):
                return 0
        log = _safe(state / 'update.log')
        notice = _safe(state / 'update-status')
        receipt = _safe(state / 'background-result.json')
        if log.exists() and log.stat().st_size > 262144:
            with log.open('rb') as previous:
                previous.seek(-102400, os.SEEK_END)
                atomic_write(log, previous.read())
        record = _result(state)
        record.update(attempt=now, result='incomplete')
        atomic_write(stamp, (str(now) + '\n').encode())
        atomic_write(receipt, json.dumps(record).encode())
        before = _revision(root)
        env = dict(os.environ, AGENTKIT_HOME=str(root), GIT_TERMINAL_PROMPT='0')
        with os.fdopen(os.open(log, os.O_CREAT | os.O_APPEND | os.O_WRONLY | os.O_NOFOLLOW, 0o600), 'ab') as out:
            try:
                code = subprocess.run([str(root / 'bin/agentkit'), 'update', '--quiet'],
                                      env=env, stdin=subprocess.DEVNULL, stdout=out,
                                      stderr=subprocess.STDOUT).returncode
            except OSError as error:
                out.write((str(error) + '\n').encode())
                code = 1
        if code:
            record['result'] = 'failed'
            atomic_write(notice, b'agentkit: auto-update failed, see update.log\n')
        else:
            after = _revision(root)
            record['result'] = 'completed'
            if before and after:
                record['result'] = 'unchanged' if before == after else 'updated'
            record['success'] = int(time.time())
            if record['result'] == 'updated':
                record['updated'] = record['success']
            notice.unlink(missing_ok=True)
        atomic_write(receipt, json.dumps(record).encode())
        return code


def _hook(root, state):
    if not state.is_dir() or not os.access(root / 'bin/agentkit', os.X_OK):
        return
    notice = state / 'update-status'
    line = _read(notice)
    if line:
        print(''.join(c for c in line.splitlines()[0] if c.isprintable())[:240])
        notice.unlink(missing_ok=True)
    if (state / 'auto-update-disabled').exists():
        return
    subprocess.Popen([sys.executable, '-I', str(Path(__file__).resolve()), 'worker', str(root)],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)


def _report(root, home, homes, hook, verbose):
    state = _state(homes)
    daily = scheduler.status(root, home, homes)
    enabled = hook or daily == 'active'
    lines = ['auto-update: ' + ('on' if enabled else 'off')]
    if verbose:
        data = _result(state)
        last = _number(_read(state / 'last-update-check'))
        result = data.get('result')
        if data.get('attempt') != last or result not in ('failed', 'updated', 'unchanged', 'completed', 'incomplete'):
            result = 'unknown'
        lines += ['Daily scheduler: ' + daily + (' (10:00 local)' if daily == 'active' else ''),
                  'Claude SessionStart: ' + ('on' if hook else 'off'),
                  'Last check: ' + _time(last), 'Last result: ' + result,
                  'Last successful check: ' + _time(_number(str(data.get('success')))),
                  'Last successful update: ' + _time(_number(str(data.get('updated')))),
                  'Log: ' + str(state / 'update.log')]
    return lines


def summary(life):
    if life.args.project:
        return 'Background updates: user installations only'
    try:
        state = _state(life.homes)
        daily = scheduler.status(life.root, life.home, life.homes)
        data = _result(state)
        last = _number(_read(state / 'last-update-check'))
        result = data.get('result') if last and data.get('attempt') == last else None
        if result not in ('failed', 'updated', 'unchanged', 'completed', 'incomplete'):
            result = 'unknown'
        return f'Daily scheduler: {daily} | Last background check: {_time(last)} ({result})'
    except (ValueError, OSError, subprocess.SubprocessError):
        return 'Background status unavailable. Run agentkit auto-update status --verbose.'


def main(args):
    action, location, *options = args
    home, root = Path.home(), Path(location).resolve()
    if action == 'daily':
        os.environ['CLAUDE_CONFIG_DIR'], os.environ['CODEX_HOME'] = options
        os.environ['PATH'] = os.pathsep.join([str(Path(sys.executable).parent), '/opt/homebrew/bin',
                                             '/usr/local/bin', '/usr/bin', '/bin', '/usr/sbin', '/sbin'])
    homes = {'claude': Path(os.environ.get('CLAUDE_CONFIG_DIR') or home / '.claude'),
             'codex': Path(os.environ.get('CODEX_HOME') or home / '.codex')}
    state = _state(homes)
    if action == 'hook':
        _hook(root, state)
    elif action in ('worker', 'daily'):
        if state.is_dir() and not linked_parent(state, state.parent):
            if action == 'daily' and not (state / 'manifest.json').is_file():
                return 0
            return _run(root, state, action == 'daily')
    elif action in ('on', 'off'):
        scheduler.configure(root, home, homes, action == 'on', 'dry' in options)
    elif action == 'status':
        print('\n'.join(_report(root, home, homes, 'hook' in options, 'verbose' in options)))
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main(sys.argv[1:]))
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print('error: ' + str(exc), file=sys.stderr)
        sys.exit(1)
