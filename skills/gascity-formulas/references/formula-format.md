# Gas City formula format – digest

Digest of the formulas v2 and v1 specs (both "Last verified" 2026-06-12, checked against `gc` edge-20261118). The specs are authoritative: https://github.com/gastownhall/gascity/blob/main/docs/reference/specs/formula-spec-v2.md and `formula-spec-v1.md` beside it. Everything up to "v1 formulas" describes v2. Most of the authoring surface is shared, and the last section lists where v1 differs.

Contents: Model · Files and layers · Top-level keys · Steps · Variables · Conditions · Loops · Extends and expansion · Description files · Graph-only constructs (check, retry, drain, on_complete, scopes) · Gates · Compiled shape · Inert constructs · Deprecated surfaces · v1 formulas

## Model

A formula is a TOML recipe for *how* work is done. Cooking it creates beads. Under v2 the result is a flat graph: a root bead (`gc.kind = "workflow"`), one bead per step linked only by `blocks` edges, and control beads the orchestrator runs (check, retry, fanout, drain, scope-check, workflow-finalize). Agents only work plain step beads, and each step routes independently.

Every formula we write is v2, declared with:

```toml
[requires]
formula_compiler = ">=2.0.0"
```

Never use the deprecated `contract = "graph.v2"`. `formula_compiler` is the only `[requires]` axis; any other key fails. A child inherits every parent's requirement and may only tighten it. The host switch `[daemon] formula_v2` in city.toml defaults to `true`.

`gc converge` accepts only v1 formulas; use a `check` loop for iterate-until-verified work.

## Files and layers

- Canonical: `formulas/<name>.toml`. `<name>.formula.toml` and `<name>.formula.json` are deprecated.
- The filename is the lookup name. Keep `formula = "<name>"` equal to it; gc does not check.
- Layers, lowest to highest: city-pack imports → city `formulas/` → rig-pack imports → rig `formulas_dir`. Last wins. Within a layer `.toml` beats `.formula.toml` beats `.formula.json`.
- `[formulas].dir` in city.toml is a hard error.
- To see which layer won: `gc formula list --json` (source path per name).

## Top-level keys

| Key | Notes |
|---|---|
| `formula` | Required. Name; equal to the filename |
| `description` | Supports `{{var}}` |
| `requires` | `formula_compiler` semver comparator |
| `contract` | Deprecated; only `"graph.v2"`. Use `requires` |
| `extends` | `[]string` of parents |
| `vars` | See Variables |
| `steps` | `[[steps]]` |
| `scope` | `[[scope]]` membership by step id (see Scopes) |
| `type` | `workflow` (default), `expansion`, `aspect` |
| `catalog` | `{name, description}` for `gc formula catalog` |
| `metadata` | Formula-level, for inspection APIs; not copied onto beads |
| `template` | Steps of an `expansion` formula; `{target}`, `{target.description}` |
| `compose`, `advice`, `pointcuts` | Advanced composition; see Extends |
| `phase`, `pour` | Legacy v1 materialization. Leave them out of new formulas |

Unknown top-level keys are silently ignored. Official packs also carry `version`, `target_required`, `internal`, `mode`, `single_lane`, `sling_container_mode`; the formula compiler does not read them.

## Steps

| Key | Notes |
|---|---|
| `id` | Required, unique across the whole formula including `children` and loop bodies |
| `title` | Required unless `expand` is set; `{{var}}` |
| `description` / `description_file` / `notes` | Agent instructions; `{{var}}` |
| `type` | `task`, `bug`, `feature`, `epic`, `chore` (not validated) |
| `priority` | 0–4 |
| `tags` | Labels. A TOML `labels` key is silently ignored |
| `metadata` | String→string, copied to the bead. `gc.*` reserved (see Scopes, Routing) |
| `needs` / `depends_on` | Step ids; merged. Must exist |
| `condition` | Compile-time filter (see Conditions) |
| `children` | Nested steps. Ids namespaced `parent.child` in the compiled graph |
| `assignee` | `{{var}}`. Not allowed with `check`, `drain` |
| `expand` / `expand_vars` | Inline an expansion formula here |
| `loop` | See Loops |
| `waits_for` | `all-children`, `any-children`, `children-of(<step>)` |
| `gate` | `{type, id, timeout}` |
| `check`, `retry`, `drain`, `on_complete`, `timeout` | Graph-only (see below) |

**Unknown step keys are silently ignored.** `dependson = ["a"]` compiles cleanly and the dependency vanishes. `scripts/check_formulas.py` catches this.

**Container gap (#3451).** A step that `needs` a step with `children` waits only for the parent bead, not its children. List the children in `needs` explicitly.

**Routing.** `metadata."gc.run_target"` names the agent or pool for a step; `gc.<role>` is a role alias resolved in the rig. Provider options go in `opt_<key>` metadata (`opt_model`, `opt_effort`). `gc.model` is deprecated for `opt_model`.

## Variables

```toml
[vars]
branch = "main"                 # shorthand: default only

[vars.env]
description = "Deployment environment"
required = true                 # never together with default
enum = ["dev", "staging", "prod"]
pattern = "^[a-z]+$"
# default = "dev"               # may reference other vars: "{{branch}}-x"
# type = "int"                  # parsed, never enforced
```

- `{{name}}` substitutes into title, description, notes, assignee, metadata values and the formula description. An undeclared `{{name}}` renders literally unless `--var`, rig `formula_vars` or sling supply it.
- Values: `--var key=value` on `gc formula show|cook` and `gc sling`. `enum`/`pattern`/`required` are checked at instantiation; `gc formula show --var …` previews the check.
- Reserved in v2: never declare or pass `convoy_id` or `bead_id`.
  - `{{convoy_id}}` = the input convoy. Using it makes the formula targeted: `gc sling --on <formula>` or `gc formula cook --attach`. Untargeted runs fail with `requires a target convoy`.
  - `{{bead_id}}` is forbidden; derive the bead from `{{convoy_id}}`.
  - `{{issue}}` is a deprecated alias for the single convoy member.
- `range` loops and `on_complete.vars` use single braces: `{n}`, `{item}`, `{index}`.

## Conditions

`condition` on a step, evaluated at compile time:

| Form | Include when |
|---|---|
| `{{var}}` / `!{{var}}` | truthy / falsy |
| `{{var}} == value` / `!=` | equal / not equal (quotes stripped) |

Falsy: `""`, `false`, `0`, `no`, `off`. Excluded steps take their edges with them.

## Loops

`[steps.loop]` with a non-empty `[[steps.loop.body]]` and exactly one of:

- `count = N` – integer literal (a quoted string fails). Iterations chain.
- `range = "1..{n}"`, `var = "i"` – integers, `+ - * / ^`, parentheses, `{var}`. Body sees `{i}`.
- `until = "<runtime condition>"`, `max = N` – **inert**: runs exactly one iteration. Grammar is the runtime evaluator's (`probe.status == 'complete'`, `children(x).all(status == 'complete')`), not `{{var}} == value`. Use `check` instead.

Body ids compile to `<formula>.<loop-step>.iter<N>.<body-id>`.

## Extends and expansion

- Child steps replace parent steps with the same id **whole** – no field merge. An override must restate `needs`, `condition`, metadata (incl. scope keys) it wants to keep. Its position stays the parent's; new child steps append.
- Vars: parent inherited, child overrides. `requires`/`contract`: child, else first parent, but every parent's constraint is still enforced. `pour` sticks once true.
- Cycles fail: `circular extends detected`.
- `advice` and `pointcuts` are dropped by `extends`, the child's own included. When both sides declare `compose`, only `bond_points`, `hooks`, `expand`, `map` survive.
- Expansion formula: `type = "expansion"` plus `[[template]]` steps using `{target}`, `{target.description}`. Use it with `expand = "<expansion>"` on a step, plus `expand_vars`.

## Description files

`description_file` resolves relative to the formula file. Keep step prose in `assets/workflows/<formula>/<step-id>.md` and point at it with `../assets/workflows/<formula>/<step-id>.md`. `../assets/…` paths resolve through the formula layers, so a higher layer can override only the prose. Files over 4096 bytes are not inlined; the agent gets a pointer to read the file. v2 fails on an unresolvable path.

## Graph-only constructs

`check`, `retry`, `drain`, `on_complete`, and reserved `gc.*` metadata (`gc.kind` values, `gc.scope_name`, `gc.scope_role`, `gc.scope_ref`, `gc.continuation_group`, `gc.on_fail`) need the `[requires]` declaration, or compile fails.

### check – verify with a script, re-run until it passes

```toml
[[steps]]
id = "implement"
title = "Implement the feature"
timeout = "5m"                  # optional; check.timeout wins

[steps.check]
max_attempts = 3                # or "{{attempts}}"

[steps.check.check]
mode = "exec"                   # only mode
path = "scripts/verify.sh"      # runs in the step's working directory
timeout = "2m"
```

Script exit codes:

| Exit | Meaning | Costs an attempt |
|---|---|---|
| 0 | pass, step closes | – |
| 75 | infrastructure unreachable, no verdict | no (separate infra budget) |
| 78 | cannot run on this machine as configured; step held open until fixed | no |
| other nonzero | "not yet"; next iteration | yes |
| timeout | no verdict | no |
| script missing / not executable | held open, `control.check_unlaunchable` event | no |

Map child failures to your own codes (`cmd || exit 1`), or a child's 78 holds the step. Put a stable diagnostic on the first stderr line. Exit 78 before expensive work.

An iteration that closes `gc.outcome = fail` with `gc.failure_class = hard` ends the loop failed. Not combinable with `loop`, `on_complete`, `gate`, `expand`, `assignee`, `retry` (route with `gc.run_target`).

Compiled: `<step>.spec`, `<step>.iteration.1` (the agent's work), `<step>` (control, kind `ralph`).

### retry – re-run transient failures

```toml
[steps.retry]
max_attempts = 3
on_exhausted = "soft_fail"      # or hard_fail (default)
```

The orchestrator classifies each attempt pass / hard / transient. `soft_fail` closes as pass with `gc.final_disposition = soft_fail`, so downstream work continues. Not combinable with `check`, `loop`, `on_complete`, `gate`, `expand`, `children`. Compiled: `<step>.attempt.N` + control `<step>`.

### drain – one item formula per convoy member

```toml
[steps.drain]
formula = "mol-do-work"         # must itself declare [requires] v2; no {{templating}}
context = "separate"            # or "shared" (needs [steps.drain.item] single_lane = true)
member_access = "read"          # or "exclusive"
max_units = 20                  # 1–100
on_item_failure = "continue"    # or skip_remaining (default for shared)
# continuation_group = "x"      # shared only
```

Forces a targeted invocation. The item formula gets the parent's vars as caller values and its own unit convoy as `{{convoy_id}}`. A drain whose direct predecessor failed does not expand and closes `predecessor_failed`. Not combinable with `assignee`, `expand`, `gate`, `loop`, `on_complete`, `check`, `retry`, `children`, `timeout`, authored `gc.kind`.

### on_complete – fan out over a step's JSON output

```toml
[steps.on_complete]
for_each = "output.items"       # must start with output.; needs bond
bond = "mol-handle-item"
vars = { name = "{item.name}", n = "{index}" }
sequential = true               # or parallel (default); not both
```

Injects `<step>-fanout`; downstream `needs` on the step wait for the fan-out. Prefer `drain` for convoy work. `[steps.tally]` is removed and fails.

### Scopes – shared failure policy

**Version skew:** `gc` edge-20261118 silently ignores `[[scope]]` (no `-scope-check` steps appear in `gc formula show`). Use per-step metadata until the installed `gc` honours it; `check_formulas.py` fails a `[[scope]]` formula that compiles without scope-checks.

Per step (works everywhere):

```toml
[[steps]]
id = "body"
title = "Worktree scope"
needs = ["implement"]           # the body needs its members
metadata = { "gc.kind" = "scope", "gc.scope_name" = "worktree", "gc.scope_role" = "body" }

[[steps]]
id = "implement"
title = "Implement the change"
metadata = { "gc.scope_ref" = "body", "gc.scope_role" = "member", "gc.on_fail" = "abort_scope" }

[[steps]]
id = "cleanup"
title = "Tear down the worktree"
needs = ["body"]                # teardown needs the body
metadata = { "gc.kind" = "cleanup", "gc.scope_ref" = "body", "gc.scope_role" = "teardown" }
```

Each member gets a `<step>-scope-check`; finalize skips teardown.

By step id (newer `gc`; survives `extends` without restating metadata):

```toml
[[scope]]
name = "worktree"
body = "body"                   # a step; becomes gc.kind = "scope"
members = ["setup", "implement", "submit"]
teardown = ["cleanup"]
on_fail = "abort_scope"         # only value
```

Don't mix both forms on one step: a conflicting hand-written key is an error.

- On a member failure: remaining members are skipped, the body closes `fail`. A member closing with no `gc.outcome` counts as failed.
- Teardown runs after the workflow settles and may read the final outcome. It never blocks finalize.
- With `extends` and per-step metadata: an override drops the parent's scope keys unless restated (`gc.scope_ref = ""` leaves on purpose); a new terminal step must declare membership.

## Gates

`[steps.gate] type = "human", id = "...", timeout = "24h"` creates a gate bead that blocks the step until closed (`gc bd close <id>`). Only `human` has a bundled consumer (core pack mails and re-nudges). `gh:run`, `gh:pr`, `timer`, `mail` are unvalidated and nothing closes them. `waits_for` adds a readiness edge; its modes are not interpreted.

## Compiled shape

`gc formula show <name>` prints the recipe. Expect:

- ids prefixed `<formula>.`
- `<formula>.workflow-finalize` appended, needing every sink (teardown excluded)
- check/retry/on_complete/scope steps expanded as above
- cycles rejected: `contains a dependency cycle`

`gc formula cook <name>` creates the beads without routing (count = steps + finalize + root). `gc sling <target> <name> --formula` starts and routes the workflow. Cooked roots carry `gc.formula_hash`; `gc formula version-check <bead>` exits 1 when the on-disk formula has drifted.

## Inert constructs

Accepted, but nothing acts on them: `until` re-execution, gate types other than `human`, `waits_for` mode distinctions, `vars.*.type`.

## Deprecated surfaces

| Surface | Replacement |
|---|---|
| `contract = "graph.v2"` | `[requires] formula_compiler = ">=2.0.0"` |
| `<name>.formula.toml` / `.formula.json` | `formulas/<name>.toml` |
| TOML `labels` | `tags` |
| authored `gc.output_json_required` fan-out | `drain` |
| `{{issue}}` | derive from `{{convoy_id}}` |
| `gc.model` | `opt_model` |

## v1 formulas

v1 is the default contract: a formula with no `[requires]`, or with a constraint that capability 1.0.0 satisfies (`">=1.0.0"`), is v1. An existing v1 formula stays v1 until the user asks to migrate it.

**Shared with v2:** files and layers, top-level keys, steps (except the graph-only ones below), variables, conditions, loops, extends and expansion, description files, gates, inert constructs. The sections above apply as written.

**Not available:** `check`, `retry`, `drain`, `on_complete`, `tally`, `timeout`, `[[scope]]`, and reserved `gc.*` metadata (control `gc.kind` values, `gc.scope_*`, `gc.continuation_group`, `gc.on_fail`). Compile fails with `requires: formulas that use graph-only constructs must declare [requires] formula_compiler = ">=2.0.0" …`. A bare `timeout` points to `--gate-timeout` for converge gate scripts.

**Accidental migration:** requirements are inherited. A v1 formula that `extends`, `expand`s or composes in a v2 formula becomes v2. Treat that as a migration and ask first.

**Compiled shape: a molecule.**
- Root: type `molecule`, priority 2. Its title is the formula name, or `{{title}}` when a `title` var is declared; its description is the formula description, or `{{desc}}` when a `desc` var is declared.
- Each step is a child of its container (the root, or the enclosing step for `children`). A step with `children` becomes an `epic`, and `gc formula show` marks it `(epic)`.
- Default-typed (`task`) steps are stamped type `step` and are not Ready-visible. The molecule routes as a unit to the agent it is slung to; spreading steps across agents is manual.
- No `workflow-finalize`. `gc formula cook` creates steps + root.
- No runtime engine. Conditions and loops resolve at cook time, and agents advance the steps. The root auto-closes once every descendant is terminal.

**Container dependencies (the opposite of v2):** `needs` on a step with `children` waits for its whole subtree. But a `blocks` edge between an `epic` and a non-epic step fails at `gc formula cook` (`tasks can only block other tasks, not epics`), although `gc formula show` passes. Make the dependent a container too, or depend on the container's last child.

**Root-only wisps:** `phase = "vapor"` without `pour` (or a formula with no steps) materializes a single `task` root with `gc.kind = "wisp"`, and the steps are not created as beads. Put the instructions in the formula `description`. `pour = true` forces full materialization. Use only to keep existing behaviour.

**Pools:** a stepped molecule's root is not Ready-visible, so it cannot wake a scale-from-zero pool. `gc sling --formula` rejects it for a target with a namepool or `max_active_sessions` other than 1 (`root is a molecule container, not Ready-visible work`). Root-only wisps may go to pools. Otherwise route to a single agent or migrate.

**Variables:** no reserved names. `gc sling <target> <bead> --on <formula>` injects `{{issue}}` (the target bead ID), `rig_name`, `binding_name`, `binding_prefix`, and `base_branch` / `target_branch` when referenced. Formula orders get the same context. Precedence: `--var` > rig `formula_vars` > routing-injected > defaults. `{{issue}}` without a target fails cook: `unresolved variable(s) issue`. `{{convoy_id}}` means nothing in v1.

**description_file:** an unresolvable path is skipped silently, and the inline `description` stays. (v2 fails.)

**Convergence:** `gc converge` accepts only v1 formulas. The evaluate prompt comes from `gc converge create --evaluate-prompt` as the `{{evaluate_prompt}}` variable. Top-level `convergence`, `required_vars` and `evaluate_prompt` keys are ignored. A formula used by converge must stay v1.

**Diagnostics:** `gc doctor` check `formula-requirements` reports parse failures, `contract = "graph.v2"`, v2-only constructs without a v2 requirement, and host capability mismatches.

### Migrating v1 → v2 (on request only)

Mechanical: add `[requires] formula_compiler = ">=2.0.0"` (replace `contract`), rename `<name>.formula.toml` → `<name>.toml`, `labels` → `tags`, `gc.model` → `opt_model`, `{{issue}}` → derive from `{{convoy_id}}` (the formula becomes targeted), authored `gc.output_json_required` → `drain`, `until` → `check`.

Behavioural, so check each:
- Container `needs` no longer wait for children (#3451): list the children.
- Steps become independently routable: add `gc.run_target` where a step must stay with one agent or move to another.
- The root is no longer the work handle. It surfaces only when the workflow completes, and `workflow-finalize` is added.
- `phase` / `pour` mean nothing in v2; a root-only wisp becomes an ordinary one-step formula.
- An unresolvable `description_file` now fails.
- Formulas used by `gc converge` cannot migrate; use a `check` loop in a new v2 formula instead.
