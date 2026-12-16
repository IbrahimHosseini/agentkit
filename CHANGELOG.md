# Changelog

All notable changes to this project are in this file.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

## [0.13.1] - 2026-12-16

### Changed

- `agentkit update` now shows an animated spinner while checking for updates and applying each selection in an interactive terminal. Messages such as `Updating Claude CLI…` show which tool is running, followed by its result.
- Progress clears before prompts and summaries, including after an interruption. Desktop download messages stay visible. Plain and quiet output remain free of animation.

## [0.13.0] - 2026-12-16

### Added

- Choose updates for Agentkit, Claude and Codex apps and CLIs, gstack, and supported tools in the terminal. Review versions, search the list, toggle items with Space, and press Enter to apply the selection.
- Schedule daily Agentkit updates at 10:00 local time with `agentkit auto-update on --daily` on macOS and Linux. Check the last result with `agentkit auto-update status --verbose`. Background updates leave external tools alone.

### Changed

- Use `gpt-6.2-sol` for the default Codex mapping of `opus`. Keep `gpt-6-luna`, Claude model aliases, and saved model and effort choices.

### Fixed

- Keep the shared checkout, launcher, and daily schedule when you purge one provider and another remains installed.

## [0.12.0] - 2026-12-07

### Changed

- The terminal installer displays a grayscale AGENTKIT wordmark and marks active, completed, skipped, and failed stages. Narrow terminals use a compact banner.
- The agent picker groups required and optional agents. Type to filter optional roles, press Space to toggle one, or use Ctrl+A to toggle the filtered list. Agent dependencies remain enforced.

## [0.11.1] - 2026-12-06

### Changed

- Expand the `architect` role with ECC guidance for system design, scalability reviews, and architecture decision records. Include a design checklist and examples alongside AgentKit’s read-only review and rollback requirements.

## [0.11.0] - 2026-11-28

### Changed

- Plan independent testing for meaningful behavior changes, including single-file fixes, and require evidence during review. Schedule security review based on the risk of the change.
- Install the `security` role when `frontend` or `mobile` is selected. Preserve saved specialist exclusions on update.
- Plan design decisions before web or mobile implementation when needed. Schedule visual review after implementation when requested or required by acceptance criteria.
- Keep the README focused on getting started. Move detailed installation, workflow, model, and maintenance instructions into dedicated guides.

## [0.10.3] - 2026-11-25

### Fixed

- Prevent `curl | bash` installations from silently skipping launcher creation and PATH setup when a child process reads from standard input. Rerun the installer and approve the PATH prompt to repair an affected installation.

## [0.10.2] - 2026-11-25

### Fixed

- Make `agentkit` available in new Bash and Zsh terminals on macOS and Linux. The standalone installer asks before adding `~/.local/bin` to the shell's PATH. Rerun the bootstrap and approve the PATH prompt to repair an existing installation.

## [0.10.1] - 2026-11-24

### Changed

- Use color terminal checklists for choosing Claude Code, Codex, and agents during installation. Use Up and Down to move, Space to toggle, Enter to confirm, and Esc to cancel. Set `NO_COLOR=1` for plain output.
- Show standalone roles and whole families together in the Agents checklist. Toggle a family's specialists from the parent row. Saved individual exclusions continue to apply until the family selection changes.

### Fixed

- Continue macOS desktop discovery when an app has malformed `Info.plist` metadata. Installation and `agentkit doctor` can still find other installed apps.
- Apply updates with the installer code from the fetched revision so changes to workflow generation take effect in the same invocation. Report the status of `AGENTS.md` and `CLAUDE.md` and preserve personal content outside their managed blocks. An older updater may need a second invocation during its first upgrade.

## [0.9.0] - 2026-11-24

### Added

- Expand the catalog to 50 roles, with 29 specialists across design, SEO, marketing, product, security, and testing. Add a product parent and standalone architecture, payments, and workflow optimization roles.
- Select roles during installation for each host. Toggle a family together or deselect specialists individually. The repeatable `--skip-agent` option supports unattended installs. Updates retain exclusions and model choices, and managed removal backs up unchanged files.
- Route approved assignments from a family parent to an eligible specialist. The main session can launch the selected role and return its evidence when the parent cannot enforce the installed role settings and assignment limits. Review fixes go through the same parent and specialist.

### Changed

- Expand existing engineering, design, documentation, marketing, product planning, research, security, and testing guidance. Each role includes memory guidance and practices for recording verified findings.

## [0.8.0] - 2026-11-22

### Added

- The Codex model picker lists Claude models. A Codex agent set to one relays its task to `claude -p` with the chosen model and effort and runs with `danger-full-access`, because the default Codex sandbox blocks the network and `~/.claude`. Switching back to a Codex model restores the agent.

### Changed

- The `supervisor` agent is split into `supervisor-plan` (PLAN mode) and `supervisor-review` (REVIEW mode), so each can use its own model and effort. Both default to opus/high. `agentkit update` removes the old `supervisor` file unless you edited it, and the workflow blocks point at the new agents. Select models with `agentkit models`.

## [0.7.0] - 2026-11-22

### Added

- The Claude model picker lists OpenAI models. A Claude agent set to one relays its task to `codex exec` with the chosen model and effort. Switching back to a Claude model restores the agent.

### Fixed

- Codex agent dispatch uses installed role settings instead of silently inheriting the parent model. Model changes require a new agent.
- Quiet updates rejected on a non-main branch create the failure notification shown at the next session start.
- Generated Codex agent files now start with `name` and `description`. Current Codex versions ignore a standalone role file without them. Reinstall or update to regenerate the files.

## [0.6.0] - 2026-11-19

### Changed

- Model settings and interactive choices use aligned terminal tables, with clay-orange Claude labels and teal Codex labels. The model picker shows advertised effort levels and proposed changes in the same format.
- Application detection, installation summaries, `doctor`, uninstall plans, and POSIX log reports display structured lists with separators.
- Narrow terminals use compact layouts, and `NO_COLOR` keeps the table structure in monochrome. Redirected output keeps its existing plain format.

## [0.5.0] - 2026-11-18

### Added

- Live Claude model and effort discovery through the official Agent SDK and the existing Claude Code login, without sending prompts or requesting inference. The optional SDK is pinned and installed in an isolated target runtime; Node.js is never installed automatically.
- A target picker for Claude, Codex or both before configuring models, plus an explicit option to show hidden Codex models.

### Changed

- Model choices display names, IDs and advertised effort levels. Safe new effort values such as `ultra` survive saving and updates; unknown capabilities inherit the CLI setting.
- Discovery failures show an actionable reason and label the local fallback as unverified. Interrupted Claude SDK setup is retried on the next request.

### Fixed

- Linux and WSL installations no longer offer or launch Claude Desktop installation. Claude Code CLI remains required for the Claude target.
- Model configuration reads and changes only the selected target's settings. Dry runs never install the Claude SDK runtime.

## [0.4.0] - 2026-11-17

### Added

- Per-agent model and effort selection for Claude Code and Codex after installation prerequisites, with a final confirmation before saving.
- `agentkit models` to change installed agents independently, including `--agent`, `--target`, Claude project installations and dry runs. Saved choices survive updates; unmanaged, edited and linked agents are skipped.
- Bounded Codex model discovery through app-server, offline catalogs, manual model IDs, and access guidance. Model preferences contain no credentials; saves back up files and roll back on failure.
- Separate desktop-app detection and optional desktop installation. A desktop app does not replace its required target CLI.

### Changed

- Installation reports progress, completed/skipped stages and actionable failures. Accepted gstack installation requires Bun and propagates setup errors.
- Unattended installation and `--yes` preserve existing/default model settings. Interactive model selection supports keeping inherited effort and restoring upstream defaults.

### Fixed

- README icon rendering now uses a local PNG asset.
- Noninteractive Windows installs skip optional desktop prompts instead of reopening a console that may wait indefinitely for input.

## [0.3.1] - 2026-11-14

### Changed

- User-level Claude installation on macOS and Linux includes the SessionStart auto-update hook by default. Install still requires confirmation or `--yes` before adding it. `--project` does not add this hook by default. `--skip hooks` and `--dry-run` retain their behavior.
- `agentkit auto-update off` saves the choice across updates and repeated installations. `agentkit auto-update on` enables the hook again.
- Updates preserve existing hook state. Older installations without an auto-update hook stay off until the user enables it. Codex and native Windows still have no auto-update hook.

## [0.3.0] - 2026-11-11

### Added

- A local cat icon for the README, based on the terminal logo.
- Linux dependency installation through `zypper` and `apk`, including the Alpine `github-cli` package name.
- Isolated package-manager regression tests and container CI jobs for Fedora, Arch, openSUSE Tumbleweed, and Alpine. The pre-rewrite run at `bc897d1` passed all four containers and the existing Ubuntu/macOS jobs.
- Platform status, Alpine bootstrap prerequisites, and Windows WSL2 setup and manual verification instructions. Actual WSL2 verification remains pending.
- Native Windows launcher and PowerShell bootstrap for the shared Python lifecycle. Lifecycle and PowerShell bootstrap tests passed with Python 3.9 and 3.13 in the [12-job CI run at `9cb96b4`](https://github.com/IbrahimHosseini/agentkit/actions/runs/42972579681).
- Offline lifecycle, path, managed-file, and bootstrap tests. CI includes Python 3.9 and 3.13 on Linux, macOS, and Windows.

### Changed

- Lifecycle commands use a common Python stdlib engine on all platforms. POSIX ancillary commands and optional integrations retain their shell helpers. Native Windows skips gstack, the Karpathy plugin, Bash hooks, and auto-update.
- Agent body instructions use host-native skill, web and delegation capabilities instead of Claude tool names. Claude tool lists and Codex sandbox rules are unchanged.

## [0.2.0] - 2026-11-09

### Added

- Codex support. `agentkit install --target claude|codex|both`. Without `--target`, install uses every CLI it finds. `update`, `uninstall` and `doctor` use every installed target.
- Conversion of `agents/*.md` to `~/.codex/agents/<name>.toml` and `[agents.<name>]` blocks in `~/.codex/config.toml` (between `# agentkit:start` and `# agentkit:end`). `codex/models.map` maps `opus` and `sonnet` to Codex models and efforts. An `effort:` line in the agent file overrides it.
- Sandbox rule for Codex agents: `workspace-write` when `tools` has `Edit` or `Write`, else `read-only`. `security` is always `read-only`.
- `codex/karpathy-guidelines.md`: a Codex equivalent of the karpathy plugin, adapted from andrej-karpathy-skills and appended to agents that use it.
- Workflow block for `~/.codex/AGENTS.md` (`templates/AGENTS.md.snippet`). Skills are copied to `~/.codex/skills`. gstack installs with `./setup --host codex` (experimental). A codex-only install clones gstack to `~/gstack`. With claude as a target, one clone in `~/.claude/skills/gstack` serves both hosts.
- Requirements check at install: tool list, suggested commands, y/N prompts. The check follows `--target`. `--yes` accepts package-manager installs, never remote scripts. `--dry-run` only reports.
- New install output: logo, `[i/N]` steps, progress, summary table. Plain output without a terminal, with `NO_COLOR`, or with `--quiet`.
- `CODEX_HOME` environment variable.

### Changed

- `doctor` checks `codex` and the Codex files.
- Codex agent files that agentkit did not install are skipped and left out of `config.toml`. `--force` replaces them.

### Limits

- No automatic agent log (no SubagentStop hook) and no auto-update hook for Codex. `--project` is for Claude only.

## [0.1.1] - 2026-11-07

### Fixed

- Agent log scope rule: edits under `/tmp` were always ignored, so a project inside `/tmp` was never checked. `/tmp` is now ignored only outside the project. This also fixes the Linux CI run.
- `tests/run.sh`: replaced `ls | grep` with `find` (shellcheck SC2010).

## [0.1.0] - 2026-11-07

### Added

- 16 agents: backend, database, debugger, design, devops, docs, frontend, marketing, mobile, planner, researcher, security, seo, supervisor, tester, writing.
- Skills: `agent-report` (review the agent log), and vendored `security-audit` (Cloudflare) and `write-swift` (Emil Kowalski).
- `agentkit` CLI: `install`, `update`, `auto-update on|off|status`, `uninstall`, `doctor`, `log`, `feedback`, `version`, `help`.
- `install.sh` bootstrap for `curl | bash` install, with `--dry-run`, `--yes`, `--project`, `--skip` and `--force`.
- Safe file sync: manifest with hashes, backups, `.agentkit-new` files for edited files, no overwrite of files that agentkit did not install. Deleted files stay deleted. Symlinked skills and agent files are skipped, not written through.
- `uninstall` removes only hook entries that agentkit marked. `--purge` removes `~/.agentkit` only when it is the default git clone.
- `install` converts an unmarked agentkit-looking hook, warns about an existing `# Multi-agent workflow` section outside the markers, and `install.sh` asks before it replaces a different `~/.local/bin/agentkit`.
- `update` refreshes marked hook entries whose path changed.
- CLAUDE.md workflow block (supervisor PLAN, approval, waves, REVIEW, fixes) between `agentkit` markers.
- SubagentStop agent-log hook (`hooks/agent-log.py`) with 13 rules, and `report`, `resolve`, `export` and `merge` commands.
- Anonymized sharing of the agent log with `agentkit feedback` and `agentkit log export`. Some rules export less than a command sample. Masks cover Bearer, Basic, GitHub, AWS and Slack tokens. `feedback` sends nothing when there are no open issues and keeps unsent exports in the state folder.
- SessionStart auto-update hook (`hooks/update-check.sh`): daily, in the background, fast-forward only.
- Optional install of gstack and the karpathy-guidelines plugin.
- Claude Code plugin mode: `.claude-plugin/plugin.json` and `marketplace.json`. The agent log handles agent names with the `agentkit:` prefix.
- `scripts/validate.sh`, `scripts/sync.sh` and a CI workflow for Ubuntu and macOS.

[Unreleased]: https://github.com/IbrahimHosseini/agentkit/compare/v0.13.1...HEAD
[0.13.1]: https://github.com/IbrahimHosseini/agentkit/compare/v0.13.0...v0.13.1
[0.13.0]: https://github.com/IbrahimHosseini/agentkit/compare/v0.12.0...v0.13.0
[0.12.0]: https://github.com/IbrahimHosseini/agentkit/compare/v0.11.1...v0.12.0
[0.11.1]: https://github.com/IbrahimHosseini/agentkit/compare/v0.11.0...v0.11.1
[0.11.0]: https://github.com/IbrahimHosseini/agentkit/compare/v0.10.3...v0.11.0
[0.10.3]: https://github.com/IbrahimHosseini/agentkit/compare/v0.10.2...v0.10.3
[0.10.2]: https://github.com/IbrahimHosseini/agentkit/compare/v0.10.1...v0.10.2
[0.10.1]: https://github.com/IbrahimHosseini/agentkit/compare/v0.9.0...v0.10.1
[0.9.0]: https://github.com/IbrahimHosseini/agentkit/compare/v0.8.0...v0.9.0
[0.8.0]: https://github.com/IbrahimHosseini/agentkit/compare/v0.7.0...v0.8.0
[0.7.0]: https://github.com/IbrahimHosseini/agentkit/compare/v0.6.0...v0.7.0
[0.6.0]: https://github.com/IbrahimHosseini/agentkit/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/IbrahimHosseini/agentkit/compare/dc29d80cfa3dd02991f5eeeeeb13c51e88cf555a...v0.5.0
[0.4.0]: https://github.com/IbrahimHosseini/agentkit/compare/v0.3.1...v0.4.0
[0.3.1]: https://github.com/IbrahimHosseini/agentkit/compare/v0.3.0...v0.3.1
[0.3.0]: https://github.com/IbrahimHosseini/agentkit/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/IbrahimHosseini/agentkit/compare/v0.1.1...v0.2.0
[0.1.1]: https://github.com/IbrahimHosseini/agentkit/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/IbrahimHosseini/agentkit/releases/tag/v0.1.0
