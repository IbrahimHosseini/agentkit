"""macOS desktop updates from the publishers' release feeds and signed disk images."""
import json
import os
import platform
import plistlib
import re
import subprocess
import tempfile
import urllib.request
from pathlib import Path
from xml.etree import ElementTree

from . import desktop

TEAM = {'claude': 'Q6L2SF6YDW', 'codex': '2DC432GLL2'}
DMG = {'claude': 'https://claude.ai/api/desktop/darwin/universal/dmg/latest/redirect',
       'codex': 'https://persistent.oaistatic.com/codex-app-prod/Codex.dmg'}
ERRORS = (OSError, ValueError, subprocess.SubprocessError, plistlib.InvalidFileException, ElementTree.ParseError)


def _parts(version):
    if not isinstance(version, str) or not re.fullmatch(r'[0-9]{1,10}(?:\.[0-9]{1,10}){1,3}', version):
        raise ValueError('invalid desktop version')
    return tuple(map(int, version.split('.')))


def _version(target, path):
    with (path / 'Contents/Info.plist').open('rb') as source:
        info = plistlib.load(source)
    if not isinstance(info, dict) or info.get('CFBundleIdentifier') != desktop.BUNDLE_IDS[target]:
        raise ValueError('unexpected app identity')
    version = info.get('CFBundleShortVersionString')
    _parts(version)
    return version


def _latest(target):
    suffix = '' if platform.machine() == 'arm64' else '-x64'
    url = ('https://downloads.claude.ai/releases/darwin/universal/RELEASES.json' if target == 'claude'
           else 'https://persistent.oaistatic.com/codex-app-prod/appcast' + suffix + '.xml')
    with urllib.request.urlopen(url, timeout=8) as response:
        payload = response.read(2**21 + 1)
    if len(payload) > 2**21:
        raise ValueError('oversized release feed')
    if target == 'claude':
        data = json.loads(payload)
        rows = data.get('releases') if isinstance(data, dict) else None
        versions = []
        for row in rows if isinstance(rows, list) else []:
            update = row.get('updateTo') if isinstance(row, dict) else None
            if isinstance(update, dict):
                match = re.search(r'/([0-9.]+)/Claude[._-][a-f0-9]+\.zip', str(update.get('url', '')), re.I)
                if match:
                    versions.append(match[1])
    else:
        if b'<!DOCTYPE' in payload.upper():
            raise ValueError('unexpected appcast document type')
        versions = [node.text for node in ElementTree.fromstring(payload).iter()
                    if node.tag.endswith('}shortVersionString') and node.text]
    return max(versions, key=_parts)


def _idle(path):
    if path.is_symlink() or not os.access(path.parent, os.W_OK):
        raise ValueError('Use the in-app updater for this location')
    result = subprocess.run(['/bin/ps', '-axo', 'comm='], capture_output=True, timeout=5,
                            text=True, errors='replace', check=True)
    if not result.stdout.strip() or any(line.strip().startswith(str(path) + '/') for line in result.stdout.splitlines()):
        raise ValueError('Quit the desktop app and rerun agentkit update')


def probe(target, app):
    current, latest = 'installed', ''
    try:
        path = Path(app.path)
        current = _version(target, path)
        reason = desktop.support(target)
        if reason:
            return current, latest, 'manual', reason
        latest = _latest(target)
        if _parts(current) >= _parts(latest):
            return current, latest, 'current', 'No newer release in the publisher feed'
        try:
            _idle(path)
        except ValueError as exc:
            return current, latest, 'manual', str(exc)
        return current, latest, 'available', 'Signed macOS application'
    except ERRORS:
        return current, latest, 'unknown', 'Cannot verify desktop release. Use the in-app updater.'


def _command(*args):
    subprocess.run(list(args), check=True, timeout=120, stdin=subprocess.DEVNULL,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _verify(target, bundle, version):
    if bundle.is_symlink() or _version(target, bundle) != version:
        raise ValueError('desktop version changed. Check for updates again')
    requirement = ('anchor apple generic and identifier "' + desktop.BUNDLE_IDS[target] +
                   '" and certificate leaf[subject.OU] = "' + TEAM[target] + '"')
    _command('/usr/bin/codesign', '--verify', '--deep', '--strict', '-R=' + requirement, str(bundle))


def _compatible(bundle):
    with (bundle / 'Contents/Info.plist').open('rb') as source:
        info = plistlib.load(source)
    name = info.get('CFBundleExecutable')
    if not isinstance(name, str) or not name or Path(name).name != name or name == '..':
        raise ValueError('invalid executable')
    arch = platform.machine()
    requirements = info.get('LSMinimumSystemVersionByArchitecture', {})
    if not isinstance(requirements, dict):
        raise ValueError('invalid architecture requirements')
    minimum = requirements.get(arch) or info.get('LSMinimumSystemVersion')
    if not minimum or _parts(minimum) > _parts(platform.mac_ver()[0]):
        raise ValueError('unsupported macOS version')
    _command('/usr/bin/lipo', str(bundle / 'Contents/MacOS' / name), '-verify_arch', arch)


def apply(target, app, latest, *, say=print):
    path = Path(app.path)
    try:
        if desktop.support(target):
            return False, 'Unsupported desktop architecture'
        _idle(path)
        before = _version(target, path)
        if _parts(before) >= _parts(latest):
            return False, 'Desktop version changed. Check for updates again.'
        _verify(target, path, before)
        with tempfile.TemporaryDirectory(prefix='agentkit-image-') as tmp:
            image, mount = Path(tmp) / 'update.dmg', Path(tmp) / 'mounted'
            desktop.download(DMG[target], image, say)
            mount.mkdir()
            _command('/usr/bin/hdiutil', 'attach', '-readonly', '-nobrowse', '-noautoopen',
                     '-mountpoint', str(mount), str(image))
            try:
                bundle, = mount.glob('*.app')
                _verify(target, bundle, latest)
                # Stage on the destination volume. Keep the original outside
                # automatic cleanup until the replacement has been verified.
                with tempfile.TemporaryDirectory(prefix='.agentkit-stage-', dir=path.parent) as stage:
                    staged = Path(stage) / bundle.name
                    _command('/usr/bin/ditto', str(bundle), str(staged))
                    _verify(target, staged, latest)
                    _compatible(staged)
                    _idle(path)
                    _verify(target, path, before)
                    backup = Path(tempfile.mkdtemp(prefix='.agentkit-backup-', dir=path.parent)) / path.name
                    path.rename(backup)
                    try:
                        staged.rename(path)
                        _verify(target, path, latest)
                    except BaseException:
                        if path.exists():
                            path.rename(staged)
                        backup.rename(path)
                        backup.parent.rmdir()
                        raise
                    backup.rename(Path(stage) / 'previous.app')
                    backup.parent.rmdir()
            finally:
                _command('/usr/bin/hdiutil', 'detach', str(mount))
        return True, 'Verified desktop update to ' + latest
    except ERRORS:
        return False, 'Could not complete the signed desktop update. Check the installed app and use its updater.'
