"""Read-only update discovery and narrowly scoped update actions.

Provider commands are invoked as argument vectors with timeouts. Discovery never
executes shell text; package manager output is treated as data.
"""
import hashlib
import http.client
import json
import os
from concurrent.futures import ThreadPoolExecutor
import re
import subprocess
import urllib.request
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Tuple

from . import desktop, desktop_updates, platforms
from .managed import linked_parent


@dataclass
class Item:
    key: str
    label: str
    current: str
    latest: str
    status: str
    detail: str = ''
    target: str = ''
    source: str = ''


def _run(args: List[str], timeout: int = 12, cwd=None) -> Optional[subprocess.CompletedProcess]:
    try:
        env = dict(os.environ, GIT_TERMINAL_PROMPT='0', GIT_OPTIONAL_LOCKS='0', HOMEBREW_NO_AUTO_UPDATE='1',
                   HOMEBREW_NO_INSTALL_CLEANUP='1', DISABLE_AUTOUPDATER='1')
        return platforms.run(args, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                             errors='replace', timeout=timeout, env=env, cwd=cwd)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def _version(name: str, args: Optional[List[str]] = None) -> str:
    if not platforms.find_command(name):
        return ''
    result = _run([name] + (args or ['--version']))
    if result is None or result.returncode:
        return ''
    match = re.search(r'(?<![0-9])\d{1,10}(?:\.\d{1,10}){1,3}(?:[-+][\w.-]+)?', result.stdout + result.stderr)
    return match.group(0) if match else ''


def _registry_version(package: str) -> str:
    """Read only the stable package version from npm's fixed HTTPS endpoint."""
    request = urllib.request.Request('https://registry.npmjs.org/' + package.replace('/', '%2f') + '/latest',
                                     headers={'Accept': 'application/json', 'User-Agent': 'agentkit'})
    try:
        with urllib.request.urlopen(request, timeout=8) as response:
            data = response.read(1024 * 1024 + 1)
        if len(data) > 1024 * 1024:
            return ''
        metadata = json.loads(data.decode('utf-8'))
        version = metadata.get('version', '') if isinstance(metadata, dict) else ''
        return version if isinstance(version, str) and re.fullmatch(r'[0-9]{1,10}\.[0-9]{1,10}\.[0-9]{1,10}', version) else ''
    except (OSError, ValueError, UnicodeError, subprocess.SubprocessError, http.client.HTTPException):
        return ''


def _same_version(a: str, b: str) -> bool:
    return bool(a and b and a.lstrip('v') == b.lstrip('v'))


def _newer_version(latest: str, current: str) -> bool:
    def parts(value):
        match = re.match(r'^v?(\d+(?:\.\d+){1,3})', value)
        return tuple(int(part) for part in match.group(1).split('.')) if match else ()
    new, old = parts(latest), parts(current)
    return bool(new and old and new > old)


def _npm_owns_executable(name: str, package: str) -> bool:
    found = platforms.find_command(name)
    root_result = _run(['npm', 'root', '-g']) if found and platforms.find_command('npm') else None
    if not root_result or root_result.returncode:
        return False
    scope = package.split('/')[0] if package.startswith('@') else ''
    for key in (['registry', scope + ':registry'] if scope else ['registry']):
        registry = _run(['npm', 'config', 'get', key, '--global'])
        if not registry or registry.returncode:
            return False
        url = registry.stdout.strip().rstrip('/')
        if url != 'https://registry.npmjs.org' and not (key != 'registry' and url == 'undefined'):
            return False
    try:
        exe = Path(found).resolve()
        root = (Path(root_result.stdout.strip()) / package).resolve()
        return exe == root or root in exe.parents
    except OSError:
        return False


def _git(repo: Path, args: List[str], timeout: int = 12):
    return _run(['git', '-C', str(repo)] + args, timeout)


SHA = re.compile(r'[a-f0-9]{40}')
GSTACK = 'https://github.com/garrytan/gstack.git'
PROVIDER_ERRORS = (OSError, ValueError, RuntimeError, subprocess.SubprocessError, http.client.HTTPException)
PACKAGES = {'claude': '@anthropic-ai/claude-code', 'codex': '@openai/codex', 'bun': 'bun', 'npm': 'npm'}
TOOLS = {'claude-cli': ('Claude CLI', 'claude'), 'codex-cli': ('Codex CLI', 'codex'),
         'bun': ('Bun', 'bun'), 'git': ('Git', 'git'), 'python': ('Python', 'python' if os.name == 'nt' else 'python3'),
         'gh': ('GitHub CLI', 'gh'), 'node': ('Node.js', 'node'), 'npm': ('npm', 'npm')}
PLUGIN = 'andrej-karpathy-skills@karpathy-skills'


def _remote(url):
    result = _run(['git', 'ls-remote', '--exit-code', url, 'refs/heads/main'])
    if result and not result.returncode:
        rev, _, ref = result.stdout.strip().partition('\t')
        if SHA.fullmatch(rev) and ref == 'refs/heads/main':
            return rev
    return ''


def _gstack(life):
    item = Item('gstack', 'gstack', '', '', 'missing', 'No supported checkout found')
    claude = life.homes['claude'] / 'skills/gstack'
    candidates = [claude, life.home / 'gstack']
    links = list((life.homes['codex'] / 'skills').glob('gstack-*'))
    for repo in candidates:
        anchor = life.homes['claude'] if repo == claude else life.home
        if linked_parent(repo / '.git', anchor) or not (repo / '.git').is_dir():
            continue
        hosts = []
        if repo == claude and 'claude' in life.targets():
            hosts.append('claude')
        if 'codex' in life.targets() and any(link.resolve(strict=True).is_relative_to(repo.resolve()) for link in links):
            hosts.append('codex')
        if not hosts:
            continue
        item.source = str(repo)
        item.target = ','.join(hosts)
        origin = _git(repo, ['remote', 'get-url', 'origin'])
        branch = _git(repo, ['branch', '--show-current'])
        status = _git(repo, ['status', '--porcelain', '--untracked-files=normal'])
        head = _git(repo, ['rev-parse', 'HEAD'])
        if (not origin or origin.returncode or origin.stdout.strip().removesuffix('.git') not in
                (GSTACK.removesuffix('.git'), 'git@github.com:garrytan/gstack') or
                not branch or branch.returncode or branch.stdout.strip() != 'main' or
                not status or status.returncode or status.stdout.strip() or
                not head or head.returncode or not SHA.fullmatch(head.stdout.strip())):
            item.status, item.detail = 'manual', 'Requires a clean official gstack main checkout'
            return item
        item.current, item.latest = head.stdout.strip(), _remote(GSTACK)
        if not item.latest:
            item.status, item.detail = 'unknown', 'Could not verify upstream main'
        elif item.current == item.latest:
            item.status, item.detail = 'current', 'Up to date'
        elif not platforms.find_command('bun'):
            item.status, item.detail = 'manual', 'Bun is required for setup'
        else:
            item.status, item.detail = 'available', 'Run gstack setup for ' + item.target
        return item
    return item


def _update_gstack(life, item):
    if _gstack(life) != item:
        return False, 'gstack checkout or upstream changed. Run agentkit update again.'
    repo = Path(item.source)
    # Fetch the reviewed object only. Do not follow a mutable FETCH_HEAD at merge time.
    for command in (['fetch', '--no-tags', '--no-recurse-submodules', GSTACK, item.latest],
                    ['merge', '--ff-only', '--no-overwrite-ignore', '--no-stat', item.latest]):
        result = _git(repo, command, 90)
        if not result or result.returncode:
            return False, 'Cannot fast-forward gstack. Inspect its checkout.'
    head = _git(repo, ['rev-parse', 'HEAD'])
    setup = repo / 'setup'
    blob = _git(repo, ['rev-parse', '--verify', item.latest + ':setup'])
    if (not head or head.returncode or head.stdout.strip() != item.latest or setup.is_symlink()
            or not setup.is_file() or not blob or blob.returncode):
        return False, 'Could not verify gstack setup'
    contents = setup.read_bytes()
    digest = hashlib.sha1(b'blob %d\0' % len(contents) + contents).hexdigest()
    if digest != blob.stdout.strip():
        return False, 'Could not verify gstack setup'
    for host in item.target.split(','):
        result = _run([str(setup), '--host', host], 180, cwd=repo)
        if not result or result.returncode:
            return False, f'gstack checkout updated. Rerun ./setup --host {host} in {repo}.'
    return True, 'Updated gstack to ' + item.latest[:12]


def _brew_updates():
    if not platforms.find_command('brew'):
        return {}
    result = _run(['brew', 'outdated', '--json=v2', '--greedy'], 20)
    if not result or result.returncode:
        return {}
    try:
        payload = json.loads(result.stdout)
        entries = {}
        for record in payload.get('formulae', []) + payload.get('casks', []):
            versions = record.get('installed_versions') or [record.get('installed_version')]
            latest = record.get('current_version')
            if versions and isinstance(versions[0], str) and isinstance(latest, str):
                entries[record['name']] = (versions[0], latest)
        return entries
    except (ValueError, KeyError, TypeError, AttributeError):
        return {}


def _source(life, name, exe):
    if name == 'claude' and exe.is_relative_to((life.home / '.local/share/claude/versions').resolve()):
        return 'native'
    if name == 'codex' and exe == (life.homes['codex'] / 'packages/standalone/current/bin/codex').resolve():
        return 'native'
    if name == 'bun' and exe == (life.home / '.bun/bin/bun').resolve():
        return 'native'
    if platforms.find_command('brew'):
        brew = Path(platforms.find_command('brew')).absolute()
        prefix = brew.parent.parent
        for folder in ('Cellar', 'Caskroom'):
            base = prefix / folder
            if exe.is_relative_to(base):
                package = exe.relative_to(base).parts[0]
                expected = {'claude': 'claude-code', 'python3': 'python'}.get(name, name)
                if package == expected or (name == 'python3' and re.fullmatch(r'python@3\.\d+', package)):
                    return 'brew:' + package
    if name in PACKAGES and _npm_owns_executable(name, PACKAGES[name]):
        return 'npm'
    return ''


def _tool(life, key, brew):
    label, name = TOOLS[key]
    item = Item(key, label, '', '', 'missing', 'Not installed', name if key.endswith('-cli') else '')
    path = platforms.find_command(name)
    if not path:
        return item
    item.current = _version(name)
    if not item.current:
        item.status, item.detail = 'unknown', 'Could not read the installed version'
        return item
    item.source = _source(life, name, Path(path).resolve())
    if item.source.startswith('brew:'):
        versions = brew.get(item.source[5:])
        if versions and versions[0] == item.current:
            item.latest = versions[1]
    elif name in PACKAGES:
        item.latest = _registry_version(PACKAGES[name])
    if not item.latest:
        item.status, item.detail = ('unknown', 'No verified release information') if item.source else (
            'manual', 'Check the system package manager')
    elif not _newer_version(item.latest, item.current):
        item.status, item.detail = 'current', 'No newer version found'
    elif not item.source:
        item.status, item.detail = 'manual', 'Use the original installation method'
    else:
        item.status, item.detail = 'available', item.source
    return item


def _plugin(life):
    item = Item('karpathy', 'Karpathy guidelines', '', '', 'missing', 'Claude plugin not installed', 'claude')
    index = life.homes['claude'] / 'plugins/installed_plugins.json'
    if not index.is_file():
        return item
    try:
        records = json.loads(index.read_bytes()).get('plugins', {}).get(PLUGIN, [])
        record = next((r for r in records if r.get('scope') == 'user'), None)
        if not record:
            return item
        revision = record.get('gitCommitSha', '')
        latest = _remote('https://github.com/forrestchang/andrej-karpathy-skills.git')
        if not SHA.fullmatch(revision) or not latest:
            item.status, item.detail = 'unknown', 'Cannot verify plugin revisions'
            return item
        item.current, item.latest = revision[:12], latest[:12]
        item.status = 'current' if latest == revision else 'manual'
        item.detail = 'Up to date' if latest == revision else 'Run claude plugin update ' + PLUGIN
    except (OSError, ValueError, TypeError, AttributeError):
        item.status, item.detail = 'unknown', 'Cannot read installed plugin metadata'
    return item


def _app(target, app):
    item = Item(target + '-desktop', target.capitalize() + ' Desktop', '', '', 'missing', 'Not installed', target)
    if app:
        item.source = app.path
        if sys.platform == 'darwin':
            item.current, item.latest, item.status, item.detail = desktop_updates.probe(target, app)
        else:
            item.current, item.status, item.detail = 'installed', 'manual', 'Use the official desktop updater'
    return item


def _safe_tool(life, key, brew):
    label, name = TOOLS[key]
    try:
        return _tool(life, key, brew)
    except PROVIDER_ERRORS:
        return Item(key, label, '', '', 'unknown', 'Could not inspect this installation', name if key.endswith('-cli') else '')


def _safe_app(target, app):
    try:
        return _app(target, app)
    except PROVIDER_ERRORS:
        return Item(target + '-desktop', target.capitalize() + ' Desktop', '', '', 'unknown',
                    'Could not inspect this desktop installation', target)


def _safe_gstack(life):
    try:
        return _gstack(life)
    except PROVIDER_ERRORS:
        return Item('gstack', 'gstack', '', '', 'unknown', 'Could not inspect gstack checkout')


def _safe_plugin(life):
    try:
        return _plugin(life)
    except PROVIDER_ERRORS:
        return Item('karpathy', 'Karpathy guidelines', '', '', 'unknown', 'Could not inspect plugin metadata', 'claude')


def probe(life) -> List[Item]:
    if life.args.project:
        return []
    targets = [life.args.target] if life.args.target in ('claude', 'codex') else ['claude', 'codex']
    discovery_failed = False
    try:
        apps = desktop.discover(life.home)
    except PROVIDER_ERRORS:
        apps = {}
        discovery_failed = True
    with ThreadPoolExecutor(max_workers=6) as pool:
        inventory = pool.submit(_brew_updates)
        jobs = [pool.submit(lambda target=target: Item(target + '-desktop', target.capitalize() + ' Desktop', '', '',
                                                       'unknown', 'Could not inspect desktop installations', target)
                            if discovery_failed else _safe_app(target, apps.get(target))) for target in targets]
        if not platforms.is_windows():
            if 'gstack' not in life.args.skip:
                jobs.append(pool.submit(_safe_gstack, life))
            if 'claude' in targets and 'karpathy' not in life.args.skip:
                jobs.append(pool.submit(_safe_plugin, life))
        try:
            brew = inventory.result()
        except PROVIDER_ERRORS:
            brew = {}
        checks = [pool.submit(_safe_tool, life, key, brew) for key in TOOLS
                  if not key.endswith('-cli') or key[:-4] in targets]
        return [job.result() for job in checks + jobs]


def _apply(life, item: Item, *, say=print) -> Tuple[bool, str]:
    if item.status != 'available' or not item.source or life.args.project:
        return False, 'No verified automatic update is available'
    if item.key == 'gstack':
        return _update_gstack(life, item)
    if item.key.endswith('-desktop'):
        app = desktop.discover(life.home).get(item.target)
        if not app or app.path != item.source:
            return False, 'Desktop installation changed'
        return desktop_updates.apply(item.target, app, item.latest, say=say)
    _, name = TOOLS[item.key]
    path = platforms.find_command(name)
    if not path or _source(life, name, Path(path).resolve()) != item.source or _version(name) != item.current:
        return False, 'Installation changed. Check for updates again.'
    if item.source.startswith('brew:'):
        package = item.source[5:]
        if _brew_updates().get(package) != (item.current, item.latest):
            return False, 'Homebrew package changed. Check for updates again.'
        args = ['brew', 'upgrade', package]
    elif item.source == 'native':
        args = [name, 'upgrade' if name == 'bun' else 'update']
    else:
        args = ['npm', 'install', '-g', '--registry=https://registry.npmjs.org/', PACKAGES[name] + '@' + item.latest]
    result = _run(args, 240)
    if not result or result.returncode:
        return False, item.label + ' update failed. Check the original installer.'
    current = _version(name)
    if not _same_version(current, item.latest):
        return False, 'Could not confirm version ' + item.latest + ' after running the updater'
    return True, 'Verified version ' + current


def apply(life, item: Item, *, say=print) -> Tuple[bool, str]:
    try:
        return _apply(life, item, say=say)
    except PROVIDER_ERRORS:
        return False, 'Update action failed safely; inspect the installation and retry discovery.'
