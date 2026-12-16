"""Update selection and the agentkit checkout/managed-file update."""
import os
import re
import subprocess
import sys
from contextlib import nullcontext

import codex
from . import auto_update, desktop, platforms, ui, update_providers


ORIGIN_MAIN = 'refs/heads/main'
TRACKING_MAIN = 'refs/remotes/origin/main'
REVISION = re.compile(r'(?:[a-f0-9]{40}|[a-f0-9]{64})\Z')
PRESELECT = {'agentkit', 'claude-cli', 'claude-desktop', 'codex-cli', 'codex-desktop', 'gstack'}
UPDATE_ERRORS = (ValueError, OSError, EOFError, codex.Fail, subprocess.SubprocessError)


def animation_enabled(life):
    return life.terminal.color and not (life.args.quiet or life.args.yes)


def progress(life, label, *, plain=False):
    if animation_enabled(life):
        return life.terminal.spinner(label)
    if plain:
        life.say(label + '...')
    return nullcontext(life.say)


def git(life, *args, timeout=15):
    env = dict(os.environ, GIT_TERMINAL_PROMPT='0', GIT_OPTIONAL_LOCKS='0',
               GIT_NO_LAZY_FETCH='1', GCM_INTERACTIVE='never', SSH_ASKPASS_REQUIRE='never')
    return platforms.run(['git', '-C', str(life.root), *args], env=env, stdin=subprocess.DEVNULL,
                         capture_output=True, text=True, errors='replace', timeout=timeout)


def revision(life, ref='HEAD'):
    result = git(life, 'rev-parse', '--verify', ref)
    sha = result.stdout.strip()
    if result.returncode or not REVISION.fullmatch(sha):
        raise ValueError('could not verify the agentkit checkout revision')
    return sha


def clean_main(life):
    result = git(life, 'status', '--porcelain')
    if result.returncode:
        raise ValueError('could not read agentkit checkout status; inspect git status')
    if result.stdout.strip():
        raise ValueError('local changes: update refused; inspect git status')
    branch = git(life, 'symbolic-ref', '--quiet', '--short', 'HEAD')
    if branch.returncode or branch.stdout.strip() != 'main':
        raise ValueError('update requires the main branch; switch this checkout to main, then retry')
    return revision(life)


def check_origin(life, before):
    current = f'{life.version} ({before[:12]})'
    try:
        result = git(life, 'ls-remote', '--exit-code', 'origin', ORIGIN_MAIN)
        remote, separator, ref = result.stdout.strip().partition('\t')
        if result.returncode or not separator or ref != ORIGIN_MAIN or not REVISION.fullmatch(remote):
            raise ValueError('origin/main could not be verified')
        # If the server commit is present locally, check for a rollback or
        # divergence before presenting it as an available fast-forward.
        if remote != before:
            present = git(life, 'cat-file', '-e', remote + '^{commit}')
            if not present.returncode and git(life, 'merge-base', '--is-ancestor', before, remote).returncode:
                return update_providers.Item('agentkit', 'agentkit', current, remote[:12], 'manual',
                                             'origin/main is not a fast-forward; inspect git status'), remote
    except (OSError, ValueError, subprocess.SubprocessError):
        return update_providers.Item('agentkit', 'agentkit', current, '', 'unknown',
                                     'Could not verify origin/main; check the Git remote'), None
    if remote == before:
        return update_providers.Item('agentkit', 'agentkit', current, remote[:12], 'current',
                                     'Select to synchronize managed agents, skills and settings'), remote
    return update_providers.Item('agentkit', 'agentkit', current, remote[:12], 'available',
                                 'origin/main has a different revision'), remote


def fetch(life, before, expected=None):
    if not animation_enabled(life):
        life.say('[1/2] Downloading updates from origin/main ...')
    try:
        # Restrict the fetch to main and disable automatic tag following.
        fetched = git(life, 'fetch', '--no-tags', '--no-recurse-submodules', 'origin',
                      ORIGIN_MAIN + ':' + TRACKING_MAIN, timeout=60)
        if fetched.returncode:
            raise ValueError('could not fetch origin/main')
        upstream = revision(life, TRACKING_MAIN)
        if expected is not None and upstream != expected:
            raise ValueError('origin/main changed after the check; retry agentkit update')
        if clean_main(life) != before:
            raise ValueError('checkout changed while fetching the update; retry agentkit update')
        # Merge the commit just inspected, so a change to the tracking ref
        # between validation and merge cannot broaden the selected update.
        merged = git(life, 'merge', '--ff-only', '--no-stat', '--no-overwrite-ignore', upstream)
        if merged.returncode:
            raise ValueError('could not fast-forward main')
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        reason = 'Git timed out' if isinstance(error, subprocess.TimeoutExpired) else str(error)
        raise ValueError(f'origin/main update failed: {reason}. Fix it by hand: cd {life.root} && git status') from None
    return revision(life)


def synchronize(life):
    animated = animation_enabled(life)
    if not animated:
        life.say('[2/2] Applying agentkit ' + life.version + ' ...')
    for target in life.targets():
        life.current = target
        if not (life.target / 'agentkit/manifest.json').is_file():
            raise ValueError('agentkit is not installed in ' + str(life.target))
        # Synchronization reports changes and may prompt. It owns the terminal.
        if animated:
            action = 'Previewing sync for' if life.args.dry_run else 'Synchronizing'
            label = life.terminal.target_label(target.capitalize())
            life.say(f'  {action} {label} agents and skills...')
        else:
            life.say('  Updating ' + life.terminal.target_label(target) + ' ...')
        life.sync('update')
        if target == 'claude':
            life.posix_integration('update')
    if animated:
        action, stage = ('Previewed', 'preview') if life.args.dry_run else ('Updated', 'done')
        life.terminal.install_stage(f'{action} agentkit {life.version}', stage, life.say, suffix='')
    else:
        action = 'Dry run' if life.args.dry_run else 'Update'
        life.say(f'{action} complete: agentkit {life.version}')
    if platforms.is_windows():
        life.say('Native Windows: gstack, karpathy plugin, Bash hooks and auto-update integrations are not installed.')
    return 0


def synchronize_revision(life, before, after, runtime_root):
    if after == before and life.root == runtime_root:
        return synchronize(life)
    # Run the on-disk code after a fast-forward, under the parent lock.
    # Only managed sync runs in the continuation.
    return platforms.run([sys.executable, '-I', str(life.root / 'lib/agentkit.py'), *life.argv,
                          '--apply-fetched-update', after]).returncode


def apply_choice(life, item, before, remote, runtime_root):
    if item.key == 'agentkit':
        if life.args.dry_run:
            if item.status == 'available':
                return 'Would fast-forward and synchronize managed files'
            synchronize(life)
            return 'Would synchronize managed files'
        label = 'Updating agentkit' if item.status == 'available' else 'Preparing to synchronize agentkit'
        with progress(life, label):
            if clean_main(life) != before:
                raise ValueError('checkout changed after the check; retry agentkit update')
            after = fetch(life, before, remote) if item.status == 'available' else before
        if synchronize_revision(life, before, after, runtime_root):
            raise ValueError('managed-file synchronization failed; see output above')
        return 'Managed files synchronized'
    if life.args.dry_run:
        return 'Would run the selected updater'
    with progress(life, 'Updating ' + item.label, plain=True) as say:
        ok, message = update_providers.apply(life, item, say=say)
    if not ok:
        raise ValueError(message)
    return message


def interactive(life, stream, runtime_root):
    life.terminal.install_banner(life.version, life.say)
    try:
        with progress(life, 'Checking for updates', plain=True):
            before = clean_main(life)
            own, remote = check_origin(life, before)
            life.refresh_install_path()
            providers = update_providers.probe(life)
        if not platforms.is_windows():
            life.say(auto_update.summary(life))
    except UPDATE_ERRORS as error:
        show_summary(life, [('Update checks', 'failed', str(error))])
        return 1

    items = [own, *providers]
    life.terminal.table(('Item', 'Installed', 'Latest', 'Status', 'Details'),
                        [(item.label, item.current or '-', item.latest or '-', item.status, item.detail)
                         for item in items], life.say, status_column=3)
    selectable = {item.key for item in items if item.status == 'available'}
    chosen = selectable & PRESELECT
    if own.status == 'current':
        selectable.add(own.key)
    arrow = '→' if '→'.encode(life.terminal.encoding, errors='ignore') else '->'

    def rows():
        result = []
        for item in items:
            mark = ' ' if item.key in selectable else '-'
            if item.key in chosen:
                mark = 'x'
            detail = item.status
            if item.status == 'available' and item.current and item.latest:
                detail = f'{item.current} {arrow} {item.latest}'
            result.append(ui.ChoiceRow(item.key, item.label, mark, detail, item.target, status=item.status))
        return result

    def toggle(key):
        if key in selectable:
            chosen.symmetric_difference_update((key,))
        else:
            return 'No automatic update is available for this item.'

    def toggle_all(keys):
        visible = selectable.intersection(keys)
        if visible <= chosen:
            chosen.difference_update(visible)
        else:
            chosen.update(visible)

    def selection_summary(keys):
        hidden = len(chosen.difference(keys))
        return f'{len(chosen)} selected' + (f' ({hidden} hidden by search)' if hidden else '')

    with desktop.menu_keys(stream) as read_key:
        if not life.terminal.checklist('Choose updates', read_key, rows, toggle, toggle_all=toggle_all,
                                      choice_group='Updates', confirm='Preview' if life.args.dry_run else 'Apply',
                                      selection_summary=selection_summary):
            life.say('Update cancelled.')
            return 0
    if not chosen:
        life.say('No updates selected.')
        return 0

    results = {}
    try:
        for item in [*providers, own]:
            if item.key not in chosen:
                continue
            results[item.key] = ('failed', 'Interrupted')
            try:
                message = apply_choice(life, item, before, remote, runtime_root)
            except UPDATE_ERRORS as error:
                results[item.key] = ('failed', str(error))
                result, stage = item.label + ' update failed', 'failed'
            else:
                results[item.key] = ('previewed' if life.args.dry_run else 'updated', message)
                if item.key == 'agentkit' and (not life.args.dry_run or item.status == 'current'):
                    # The synchronization already reported its own completion.
                    continue
                result, stage = (('Previewed ' + item.label, 'preview') if life.args.dry_run
                                 else ('Updated ' + item.label, 'done'))
            if animation_enabled(life):
                life.terminal.install_stage(result, stage, life.say, suffix='')
            else:
                life.say(result)
    finally:
        show_summary(life, [(item.label, *results.get(item.key, ('skipped', 'Action did not run')))
                            for item in items if item.key in chosen])
    return int(any(status == 'failed' for status, _ in results.values()))


def show_summary(life, rows):
    life.say('Update summary')
    life.terminal.table(('Item', 'Status', 'Result'), rows, life.say, status_column=1)


def run(life, runtime_root):
    if not (life.root / '.git').exists():
        raise ValueError(str(life.root) + ' is not a git clone, cannot update')
    for target in life.targets():
        if not (life.homes[target] / 'agentkit/manifest.json').is_file():
            raise ValueError('agentkit is not installed in ' + str(life.homes[target]))
    args = life.args
    if args.apply_fetched_update:
        if clean_main(life) != args.apply_fetched_update:
            raise ValueError('checkout changed while fetching the update; retry agentkit update')
        return synchronize(life)
    if not (args.quiet or args.yes) and life.terminal.rich and sys.stdin.isatty():
        with desktop.terminal() as stream:
            if stream is not None:
                return interactive(life, stream, runtime_root)
    if args.dry_run:
        life.say('[dry-run] fetch only origin/main (no tags), then fast-forward main')
        return synchronize(life)
    with progress(life, 'Updating agentkit'):
        before = clean_main(life)
        after = fetch(life, before)
    return synchronize_revision(life, before, after, runtime_root)
