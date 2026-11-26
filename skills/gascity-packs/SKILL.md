---
name: gascity-packs
description: Create, extend, migrate and review Gas City packs (pack.toml, agents/, formulas/, orders/, commands/, doctor/, imports, patches). Use when writing or editing a pack.toml or pack directory, adding an agent, command or doctor check to a pack, wiring pack imports, migrating a legacy pack to schema 2, preparing a pack for the registry, or checking, validating, diagnosing or verifying that a pack is correctly set up (including gc doctor or pack load errors).
---

# Gas City packs

Sources of truth, strongest first:

1. **The installed `gc`.** It is the loader that will run the pack. `gc lint`, `gc <cmd> --help` and `gc <cmd> --json-schema` beat any document.
2. **The live spec**: https://github.com/gastownhall/gascity/blob/main/docs/reference/specs/pack-spec.md, the authoring guide https://github.com/gastownhall/gascity/blob/main/docs/guides/shareable-packs.md, and the generated field inventory https://raw.githubusercontent.com/gastownhall/gascity/main/docs/reference/schema/pack-schema.json.
3. **[references/pack-format.md](references/pack-format.md)**: a digest of the spec (spec verified 2026-05-30, `gc` edge-20261118). Read it before you write pack content.

When the digest is silent or disagrees with `gc`, fetch the spec, follow what `gc` does, and report the discrepancy. Update the digest only when the task is maintaining this skill.

## Steps

1. **Locate.** Find the pack root (the directory with `pack.toml`). If `city.toml` sits beside it, it is a **city pack**; otherwise it is a **reusable pack**. A reusable pack follows stricter rules: it knows nothing about the city or rigs that will import it. For a new pack, pick the root and kind it will have.
   Done when: you can name the pack root and its kind.

2. **Baseline.** Run `gc lint <pack-root>` (or `gc lint .` for a tree of packs) before you edit. Note the failures that were already there, so you neither take credit for nor hide them. For a new pack, skip this: there is no baseline.
   Done when: you have the baseline output, or the pack is new.

3. **Change.** Pick the branch and read its section in the digest:
   - **New pack**: `pack.toml` with `[pack]` `name`, `schema = 2`, `version`, `description`. Create only the directories the pack uses. For registry publishing, `name` is `<github-owner>/<pack>`.
   - **Agent**: `agents/<name>/prompt.template.md`, plus `agent.toml` only for fields that differ from `[agent_defaults]`. In a city, `gc agent add --name <name>` scaffolds a city-scoped agent.
   - **Command / doctor check**: `commands/<path>/run.sh` or `doctor/<name>/run.sh`, executable, with `help.md`. Add `command.toml` / `doctor.toml` only to override defaults.
   - **Import**: in a city, `gc import add <source> [--version …]` writes the durable entry and the lock. It pins a pack in a Git worktree to its current commit, so for an uncommitted local pack write `[imports.<binding>]` with the local path by hand instead. In a reusable pack, write `[imports.<binding>]` with `source` and an optional `version` by hand.
   - **Customize an imported agent**: `[[patches.agent]]` with the agent's local name (`mayor`, not `gastown.mayor`). Patch it; do not redefine it.
   - **Migrate**: in a city, `gc doctor --fix` moves root inline `[[agent]]` tables into `agents/`. Everything else follows the legacy table in the digest.
   - **Publish**: the publishing section of the digest.

4. **Verify.** Done when all of these hold:
   - `gc lint <pack-root>` exits 0, with no new warnings over the baseline.
   - Every item under **Lint gaps** is checked against the changed files.
   - Inside a city: `gc import check` passes, `gc config explain` shows the agents under the qualified names you expect (`binding.agent`, `rig/binding.agent`), and `gc doctor` reports no new failures.

## Lint gaps

`gc lint` (edge-20261118) passes these, although the spec forbids or discourages them. Check each one by eye:

- **`agent.toml` fields**: unknown keys and invalid values (for example `scope = "town"`) pass. Compare against the agent field list in the digest. `scope` is `city`, `rig` or omitted.
- **Agent directory names**: must match `^[A-Za-z0-9][A-Za-z0-9_-]*$`. Lint does not reject others, and names starting with `.` or `_` are skipped without notice.
- **`command.toml` / `doctor.toml`**: unknown keys pass. A directory without its `run.sh` (or the `run` override) defines nothing, without warning. Scripts must be executable.
- **Legacy forms load cleanly**: `[[agent]]`, `[[doctor]]`, `[[commands]]` and `[pack].includes`. New packs use `agents/`, `doctor/`, `commands/` and `[imports.*]`.
- **`[[pack.requires]]`**: only checked when a city loads the pack. Confirm each required agent exists with the right `scope`.
- **Top-level layout**: only the reserved names (see the digest). A top-level `scripts/` or any invented directory moves to `assets/` or to the directory that owns it.
- **Reusable-pack leaks**: consumer rig names, `dir` on agents or named sessions, cache paths (`~/.gc/…`, `.gc/…`) or registry handles (`main:foo`) in `source`, and `path`/`ref`/`commit`/`hash` import keys. Use `scope = "rig"` and let the loader stamp the rig.
- **Prompt variables**: a misspelled `{{.Var}}` renders empty and passes lint. Only undefined `{{template}}` names fail it.
