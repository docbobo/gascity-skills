---
name: gascity-formulas
description: Create, edit, migrate, review and run Gas City formulas (formulas/*.toml workflow recipes for gc sling and gc formula cook). Use when writing or changing a formula, adding steps, vars, check/retry loops, drain or on_complete fan-out, scopes or extends overrides, migrating a v1 formula to v2, listing, previewing, cooking or slinging formulas, or checking, validating or debugging whether a formula is correct and runs.
---

# Gas City formulas

Sources of truth, strongest first:

1. **The installed `gc`.** `gc formula show <name>` is the compiler: it validates the formula and prints the compiled graph. `gc formula <cmd> --help` beats any document. `gc lint` does not check formulas.
2. **The live specs**: https://github.com/gastownhall/gascity/blob/main/docs/reference/specs/formula-spec-v2.md, and `formula-spec-v1.md` beside it for v1 formulas.
3. **[references/formula-format.md](references/formula-format.md)**: a digest of both specs (verified 2026-06-12, `gc` edge-20261118). Read it before you write formula content. For a v1 formula, also read its "v1 formulas" section.

When the digest is silent or disagrees with `gc`, fetch the spec, follow what `gc` does, and report the discrepancy. The spec can be ahead of the installed `gc` (`[[scope]]` is one case). Update the digest only when the task is maintaining this skill.

**Every formula we create is v2**: it declares `[requires] formula_compiler = ">=2.0.0"`, never the deprecated `contract = "graph.v2"`. An existing v1 formula stays v1 until the user asks to migrate it. When you edit it, use only v1 constructs. If the change needs a v2-only construct (`check`, `retry`, `drain`, `on_complete`, scopes), or would `extends`/`expand` a v2 formula (which makes it v2), stop and ask whether to migrate. A formula used by `gc converge` must stay v1.

## Steps

1. **Locate.** Find the `formulas/` directory and what owns it: a city (`city.toml` beside it), a reusable pack (`pack.toml`), or a rig `formulas_dir`. For an existing formula, run `gc formula list --json` inside the city to see which file wins the name across layers; editing a shadowed file changes nothing.
   Done when: you can name the file that gc resolves (or will resolve) for the formula.

2. **Baseline.** Run `scripts/check_formulas.py <city-or-pack-root>`. It runs static checks for what gc ignores silently, then `gc formula show` on every formula. For a pack it uses a scratch city that imports the pack. Note the existing errors and warnings so you neither take credit for them nor hide them. For a new formula in a new directory, skip this.
   Done when: you have the baseline output, or there is nothing to baseline.

3. **Change.** Pick the branch and read its section in the digest:
   - **New formula**: `formulas/<name>.toml` with `formula = "<name>"` (equal to the filename), `description`, `[requires]`, and `[[steps]]` with `id`, `title`, `description_file`, `needs`. Step descriptions always go in `description_file` (see Conventions).
   - **Inputs**: `[vars]` with `required`, `enum` or `pattern`; reference them as `{{name}}`. Work that targets a convoy uses `{{convoy_id}}`.
   - **Verify until done**: `[steps.check]` with a script that follows the exit-code table. Write the script too, executable, and map child failures to its own codes.
   - **Transient failures**: `[steps.retry]`.
   - **Per-item work**: `[steps.drain]` over the input convoy (the item formula must also be v2), or `[steps.on_complete]` over a step's JSON output.
   - **Shared failure / cleanup**: a scope with per-step `gc.scope_*` metadata.
   - **Variant of an existing formula**: `extends`, then override steps by id. An override replaces the whole step, so restate its `needs`, `condition` and scope metadata.
   - **Edit v1**: v1 constructs only. A container dependency waits for the whole subtree, but `needs` between an `epic` (a step with `children`) and a plain step fails at cook. Targeted runs get `{{issue}}`.
   - **Migrate v1** (only when the user asks): follow "Migrating v1 → v2" in the digest, both the mechanical renames and the behavioural checklist. Make the migration its own change, separate from behaviour changes.
   - **Run**: `gc formula show <name> --var k=v` to preview, `gc formula cook <name>` to create beads without routing, `gc sling <target> <name> --formula --var k=v` to start and route (`--on <formula>` for a targeted run). `gc formula version-check <bead>` detects drift for a running workflow.

4. **Verify.** Done when all of these hold:
   - `scripts/check_formulas.py <root>` reports no errors and no new warnings over the baseline. A new or migrated formula has no v1 warning; an edited v1 formula keeps its existing one.
   - `gc formula show <name>` lists every step you expect with the `needs` you intended. For v2 it also lists `workflow-finalize` needing every sink; v1 has none. Check overrides and container steps here: a missing edge only shows in this tree.
   - With required vars, `gc formula show <name> --var …` with realistic values passes.
   - Every `check.path` script and `description_file` exists, and the scripts are executable.

## Conventions

- **Descriptions live in external markdown files.** Never write a step `description` inline, however short. Use `description_file = "../assets/workflows/<formula-name>/<step-id>.md"` (the pack layout: `formulas/<formula-name>.toml` beside `assets/workflows/<formula-name>/`), one file per step. Applies to new formulas and to steps you add or touch in existing ones; leave untouched inline steps alone unless asked.
- **No URLs or URL templates in the markdown.** Declare each as a `[vars]` entry with a `default` and reference it as `{{name}}` in the description file. This lets callers override it with `--var` and keeps one place to change it. The same goes for other environment-specific values such as hosts and org names.
- **Data between steps or formulas has a schema.** Any output another step or formula consumes (`on_complete` input, a handed-off file) gets a schema file beside the formula, e.g. `../schemas/<formula-name>/<step-id>.*`. JSON output: a JSON Schema file. Markdown output: YAML front matter for everything a consumer parses, validated with a JSON Schema, plus a required-headings list for the body. Free prose is not schema'd. Set `metadata.output_schema` on the producing step to the schema path, name it in the step's `description_file`, and have the consumer validate its input against it. `check_formulas.py` warns when an `on_complete` step has none.
- The formula-level `description` has no `_file` form, so keep it to one line.
- Files over 4096 bytes are not inlined; the agent gets a pointer to read the file, so write the instruction so it still works that way.
- Verify: every `description_file` exists (already in Verify).

## Silent gaps

`gc formula show` passes these. `check_formulas.py` flags the first seven; check the rest by eye:

- Unknown step keys (`dependson`, `label`) are dropped, edge and all.
- `formula = "x"` that differs from the filename; gc looks the formula up by filename.
- `{{var}}` that no `[vars]` entry declares renders literally.
- An `extends` override that drops the parent's `needs`, `condition` or scope keys.
- v2: `needs` on a step with `children` waits for the parent bead only (#3451).
- v1: `needs` across the task/epic boundary fails only at `gc formula cook`.
- v1: an unresolvable `description_file` is skipped silently.
- `[[scope]]` on `gc` edge-20261118 is ignored (the checker fails it after compiling).
- `vars.*.type`, gate types other than `human`, `waits_for` modes and `until` loops have no runtime effect.
- `{{convoy_id}}` (v2) or `{{issue}}` (v1) without a target only fails at `gc sling` / `gc formula cook`, not at `show`.
- v1: a stepped molecule slung to a pool is rejected at `gc sling`; pool orders only warn.
- Check script semantics: a child's exit 78 passed through holds the step open forever.
