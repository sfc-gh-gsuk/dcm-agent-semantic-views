# Plan: CLAUDE.md -> AGENTS.md, .claude/skills -> standard skill paths

## Context

Verified in the Cortex Code docs (2026-11-24):

| Topic | Documented paths |
|---|---|
| Instruction files, user scope | `~/.snowflake/cortex/` (primary; Personalization edits `AGENTS.md` here), `~/`, `~/.claude/` |
| Skills, project | `.cortex/skills/`, `.claude/skills/`; `.agents/skills/` (changelog 1.0.77) |
| Skills, user | `~/.snowflake/cortex/skills/`, `~/.claude/skills/` |
| Skill file | `SKILL.md` at the root of each skill folder |

What's on disk:
- `~/.claude/CLAUDE.md` is a symlink to `~/dotfiles/.claude/CLAUDE.md` (12.5 KB).
- `~/.claude/skills` is a symlink to `~/dotfiles/.claude/skills` (27 skills + `_common/`).
- `~/.snowflake/cortex/skills/` is a real folder. It holds `cortex-code`, `developing-with-streamlit-in-snowflake`, `ontology-stack-builder` and catalog state files.
- The two `cortex-code` copies are **byte-identical** (`diff -rq` is empty; same size and mtime). Nothing to choose between: keep the dotfiles copy and back up the other.
- 28 files under `~/dotfiles/.claude/` match `CLAUDE.md|.claude/`.
- In this repo, `.claude/` appears in `README.md` and `AGENTS.md`. The project skill is 93 lines at `.claude/skills/dcm-agent-semantic-views/SKILL.md`.

Decisions (confirmed):
1. No Claude Code stub. `~/.claude/CLAUDE.md` is removed.
2. Fold the project skill into `AGENTS.md` and delete `.claude/`.
3. `cortex-code`: keep the dotfiles copy, back up the other. They are identical.
4. New dotfiles home: `~/dotfiles/cortex/`.

## Target layout

| What | Source of truth | Live path (symlink) |
|---|---|---|
| Global rules | `~/dotfiles/cortex/AGENTS.md` | `~/.snowflake/cortex/AGENTS.md` |
| User skills | `~/dotfiles/cortex/skills/<name>/SKILL.md` | `~/.snowflake/cortex/skills/<name>` (one symlink per skill, plus `_common`) |
| Project rules | `AGENTS.md`, required for demos and tools | |
| Project skill | `.agents/skills/<project>/SKILL.md`, optional | |

## Implementation steps

### 1. Back up
- Make a `tar` of `~/dotfiles/.claude` and `~/.snowflake/cortex/skills` in `~/Desktop/backup-agents-migration-2026-11-24.tgz`.
- Verify the archive with `ls -la` and `tar -tzf | head`.

### 2. Move the global rules
- Run `git mv ~/dotfiles/.claude/CLAUDE.md ~/dotfiles/cortex/AGENTS.md`.
- Make surgical edits in the moved file:
  - Required-files table: replace `.claude/skills/` with `AGENTS.md` (required) and `.agents/skills/<name>/SKILL.md` (optional).
  - "Project Skill Standards": the project skill becomes optional. Use one only when the how-tos are too long for `AGENTS.md`.
  - Security rule "Include per-project AGENTS.md and .claude/skills/": change to `.agents/skills/` (when present).
  - Both structure trees: change `.claude/skills/` to `.agents/skills/` (optional).
  - "Skill References": `_common/SKILL_DELEGATION.md` resolves under `~/.snowflake/cortex/skills/_common/`.
- Create the symlink `~/.snowflake/cortex/AGENTS.md` -> `~/dotfiles/cortex/AGENTS.md`.
- Remove the `~/.claude/CLAUDE.md` symlink.

### 3. Move the user skills
- Run `git mv ~/dotfiles/.claude/skills ~/dotfiles/cortex/skills`.
- Move `~/.snowflake/cortex/skills/cortex-code` into the backup folder. It is identical to the dotfiles copy.
- Create a symlink in `~/.snowflake/cortex/skills/` for each skill dir and `_common` in `~/dotfiles/cortex/skills/`.
- Leave the two other Cortex skills and the state files untouched.
- Keep the `~/.claude/skills` symlink until step 6 passes, then remove it. It will dangle after the `git mv`, which is harmless (changelog 1.2.18: a broken skill symlink doesn't block other skills). Removing it at once is also fine.
- Move `~/dotfiles/.claude/README.md` to `~/dotfiles/cortex/README.md` and update its paths.
- Drop `~/dotfiles/.claude/` if it's empty.
- Check the dotfiles install script, if one exists, for `.claude` links and update it.

### 4. Update references in the skills
Read each file first and make surgical edits.

Changes to the project convention:
- `applyrules/SKILL.md` and `examples.md`: `AGENTS.md` is required. A project skill is optional; when present it should be at `.agents/skills/`. Flag a legacy `.claude/skills/` as a warning, not a failure. Rename the README "Development Tools" check to match.
- `sfe-demo-standards/SKILL.md`: update the AGENTS.md template; "every demo ships a skill" becomes optional.
- `builddemo/SKILL.md` and `references/checkpoints.md`: scaffold `.agents/skills/` only on request or when the how-tos are long.
- `deployment-patterns/SKILL.md`: update the required-files table and trees.
- `migrate-to-private/SKILL.md`: update the retrofit steps.
- `updatetheworld/SKILL.md`: the audit lists projects still on `.claude/skills/` for migration.

Path changes in the rest: `~/.claude/CLAUDE.md` becomes `~/.snowflake/cortex/AGENTS.md`, and `~/.claude/skills/` becomes `~/.snowflake/cortex/skills/`. Files:
- snowhouse, autotier, dr-workbook, health-check, snowline, sql-excellence, summit, architecture-diagrams
- cortex-code (SKILL.md, both `default_policy.yaml`, `config.yaml.example`)
- snowflake-docs-search, snowflake-patterns, `_common/COMPACTION_RECOVERY.md`, `office/ARCHITECTURE.md`, usage-diagrams

For each match, check whether it's a real path or a generic mention of Claude Code (for example, the cortex-code security policy may block `~/.claude` on purpose). Leave matches that are about Claude Code the product.

Stale paths from another machine:
- `health-check/SKILL.md:301`, `usage-diagrams/SKILL.md:282-283` and `usage-diagrams/ISSUES.md:116` point at `/Users/mwhitaker/...`. Change them to paths relative to the skill's own folder.

### 5. This repo (dcm-agent-semantic-views)
- Read `.claude/skills/dcm-agent-semantic-views/SKILL.md` (93 lines). Fold its playbooks and gotchas into `AGENTS.md` as a "How to" section. Don't repeat the three rules already there.
- Remove the pointer "the project skill in `.claude/skills/...`" from `AGENTS.md`.
- Update the `.claude/` mention in `README.md`.
- Run `git rm -r .claude/`.

## Verification
- `ls -la` each new symlink, and `readlink` resolves to `~/dotfiles/cortex/...`.
- `grep -rn "\.claude/\|CLAUDE\.md" ~/dotfiles/cortex` shows only the intentional Claude Code product mentions. Same for this repo.
- `grep -rn mwhitaker ~/dotfiles/cortex` returns nothing.
- Always-loaded size: `wc -c` of `~/.snowflake/cortex/AGENTS.md` and this repo's `AGENTS.md`. The combined total must be well under ~100k characters.
- Fresh Cortex Code session:
  - The global rules load (ask "what are my SQL rules").
  - `/skill list` shows all 27 user skills, `_common` resolves and `cortex-code` appears once.
- After that, remove the `~/.claude/skills` symlink.

## Commit (only on your go-ahead)
- In `~/dotfiles`: one commit with the move and the edits.
- In this repo: one commit on the PR #10 branch with the folded `AGENTS.md`, `README.md` and the removed `.claude/`.

## Out of scope
Other monorepo demos still on `.claude/skills/`. The updated `updatetheworld` lists them; migrate them separately.

## Critical files
- `~/dotfiles/.claude/CLAUDE.md` (becomes `~/dotfiles/cortex/AGENTS.md`): global rules.
- `~/dotfiles/.claude/skills/applyrules/SKILL.md`: the audit that currently fails projects without `.claude/skills/`.
- `~/dotfiles/.claude/skills/sfe-demo-standards/SKILL.md`: the AGENTS.md template and skill rule.
- [AGENTS.md](AGENTS.md) and `.claude/skills/dcm-agent-semantic-views/SKILL.md`: the fold target and source.
