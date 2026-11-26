# Gas City pack format – digest

Digest of the pack spec, schema 2 (spec "Last verified" 2026-05-30, checked against `gc` edge-20261118). The spec is authoritative: https://github.com/gastownhall/gascity/blob/main/docs/reference/specs/pack-spec.md

Contents: Layout · pack.toml · Imports · Agents · Other pack.toml tables · Commands and doctor checks · Formulas, overlays, assets · Names and load order · Legacy forms · Publishing

## Layout

```text
pack-root/
  pack.toml            required
  agents/<name>/       agent.toml (optional) + prompt.template.md
  commands/<path>/     run.sh + help.md + command.toml (optional)
  doctor/<name>/       run.sh + fix.sh + help.md + doctor.toml (optional)
  formulas/            the only formula directory
  orders/<name>.toml
  skills/              pack skill catalog
  mcp/                 MCP configuration
  template-fragments/  shared prompt fragments
  overlay/             pack-level overlay layer, collected automatically
  assets/              private files; used only when a definition points at them
```

These are the only allowed top-level names besides `pack.toml`. Helper scripts that are not command or doctor entrypoints go in `assets/`.

## pack.toml

UTF-8 TOML. Unknown keys fail loading.

```toml
[pack]
name = "code-review"          # required, non-empty
schema = 2                    # required; 0, missing or >2 fails
version = "1.0.0"             # metadata; import constraints choose versions
description = "Reviews changes"
requires_gc = ">=0.13.0"      # metadata only, not enforced

[[pack.requires]]             # checked after expansion
scope = "city"                # city | rig
agent = "reviewer"            # local name

[agent_defaults]              # pack-scoped defaults for this pack's agents
provider = "claude"           # no `scope` here: gc warns it is unsupported; set scope per agent
```

Allowed tables: `[pack]`, `[imports.<binding>]`, `[agent_defaults]`, `[[named_session]]`, `[[service]]`, `[providers.<name>]`, `[runtimes.<name>]`, `[[patches.agent]]`, `[global]`, `[[pricing]]`.

City-only, rejected in `pack.toml`: `[agents]` (use `city.toml` `[agent_defaults]`), `[defaults.rig.imports]`, `[formulas].dir`, `[[patches.rigs]]`, `[[patches.providers]]`.

Defaults fill blank fields only. Active inherited defaults: `provider`, `default_sling_formula`, `append_fragments`. For a bound import, the pack's own `provider` default beats the city's. An explicit agent field always wins.

## Imports

```toml
[imports.review]                 # binding = local name; qualifies imported agents
source = "../review"             # relative to the importing pack
[imports.gastown]
source = "https://github.com/gastownhall/gascity-packs/tree/main/gastown"
version = "^1"                   # semver constraint, or "sha:<commit>"
agents_exclude = ["polecat"]     # optional; drops local agents on this edge only
```

- Allowed keys: `source` (required), `version`, `agents_exclude`. Not allowed: `path`, `ref`, `commit`, `hash`. `transitive`, `shadow` and `export` are compatibility leftovers; leave them out.
- GitHub subpaths use browser `/tree/<ref>/<path>` URLs.
- Never write a registry handle (`main:gascity`) or a cache path as `source`.
- The exact resolved version lives in `packs.lock`, not in `pack.toml`.
- Rig imports go in `city.toml` under `[[rigs]]` as `[rigs.imports.<binding>]`. Default rig imports go in `city.toml` `[defaults.rig.imports.<binding>]`. `rigs.includes` hard-fails in schema 2.
- Cycles fail; diamonds are fine.
- Tools: `gc import add|remove|list|status|why|install|check|upgrade`.

## Agents

`agents/<name>/`: the directory name is the identity; a `name` key in `agent.toml` is ignored. Name: `^[A-Za-z0-9][A-Za-z0-9_-]*$`; `.`/`_`-prefixed directories and plain files are skipped.

Prompt discovery order: `prompt.template.md`, `prompt.md.tmpl`, `prompt.md`. Use `prompt.template.md`.

`scope`: omitted = city and rig; `city` = city loading only; `rig` = rig loading only (gets stamped with the rig name).

`agent.toml` fields (curated list; the generated schema has the full inventory):

| Group | Fields |
|---|---|
| Identity / placement | `description`, `dir` (identity prefix; reusable packs omit it), `work_dir`, `scope`, `suspended` |
| Prompt | `prompt_template`, `nudge`, `inject_fragments`, `append_fragments`, `inject_assigned_skills` |
| Provider | `provider`, `start_command`, `args`, `prompt_mode` (`arg`/`flag`/`none`), `prompt_flag`, `option_defaults`, `env`, `resume_command`, `wake_mode` (`resume`/`fresh`) |
| Session | `session` (`acp` or omitted), `attach`, `ready_delay_ms`, `ready_prompt_prefix`, `process_names`, `emits_permission_warning` |
| Lifecycle | `pre_start`, `session_setup`, `session_setup_script`, `session_live`, `on_boot`, `on_death`, `depends_on`, `install_agent_hooks`, `hooks_installed`, `overlay_dir` |
| Scaling / work | `min_active_sessions`, `max_active_sessions`, `scale_check`, `drain_timeout`, `idle_timeout`, `sleep_after_idle` (duration or `off`), `namepool`, `work_query`, `sling_query`, `default_sling_formula` |

- Relative `prompt_template`, `session_setup_script` and `overlay_dir` resolve against the pack directory.
- `{{.ConfigDir}}` in commands expands to the pack directory, e.g. `pre_start = ["{{.ConfigDir}}/assets/scripts/setup.sh {{.RigRoot}}"]`.
- Agent-level `skills`, `mcp` and `fallback` are dead keys; use the pack-level `skills/` and `mcp/` directories.

## Other pack.toml tables

```toml
[[named_session]]
template = "reviewer"     # required: agent name (qualified for imported agents)
scope = "city"            # city | rig | omitted
mode = "always"           # always | on_demand

[[patches.agent]]         # modifies an existing agent; a missing target fails
name = "mayor"            # LOCAL name, even for an imported agent (gc lint rejects "gastown.mayor" here)
provider = "codex"        # scalar replaces; list replaces
session_setup_append = ["tmux set status-left '[review]'"]
[patches.agent.env]
GC_MODE = "coordination"

[global]
session_live = ["{{.ConfigDir}}/assets/scripts/theme.sh {{.Session}}"]   # appended to agents

[runtimes.cloudflare]     # name: no ':', '/', whitespace
command = "gc-runtime-cloudflare"   # bare = PATH; relative = pack dir; absolute as written
protocol = 0
# prompt_delivery = "nudge-fallback"  only if the runtime really supports nudge

[[pricing]]
provider = "codex"
model = "gpt-5"
last_verified = "2026-05-30"
[pricing.tier]
prompt_usd_per_1m = 1.25
completion_usd_per_1m = 10.0
```

- `_append` fields: `pre_start_append`, `session_setup_append`, `session_live_append`, `install_agent_hooks_append`, `inject_fragments_append`.
- `[[service]]`: city-level packs only (a rig-imported pack with a service fails). Never `publish_mode = "direct"`.
- `[providers.<name>]`: same fields as in `city.toml`; merged additively, the first provider already in the city wins.
- Runtimes: verify with `gc runtime check <name>` and `gc runtime conformance <name>`, only against a disposable backend no live city uses: both send `server-stop`, which ends every session on a server the runtime does not scope by `GC_EXEC_CITY_PATH`. Name collisions fail.

## Commands and doctor checks

`commands/repo/sync/run.sh` becomes `gc <binding> repo sync`. `command.toml`: `command` (word list), `description`, `run`. The script gets `GC_BIN` (use it for recursive `gc` calls), `GC_CITY`, `GC_CITY_PATH`, `GC_CITY_NAME`, `GC_CITY_RUNTIME_DIR`, `GC_PACK_DIR`, `GC_PACK_NAME`, `GC_PACK_STATE_DIR`, and `GC_SUPERVISOR_URL` (only for a loopback http supervisor). `--city` and `--rig` belong to `gc`; a command needing such a flag picks another name. Arguments after `--` go to the script.

`doctor/<name>/run.sh` is the check; `fix.sh` enables `gc doctor --fix`. `doctor.toml`: `description`, `run`, `fix`, `warmup` (also run during `gc start`).

## Formulas, overlays, assets

- Formulas live only in `formulas/<name>.toml` (`<name>.formula.toml` is deprecated). The higher layer wins: city packs < city-local < rig packs < rig-local. Spec: https://github.com/gastownhall/gascity/blob/main/docs/reference/specs/formula-spec-v2.md
- A formula step's `description_file = "../assets/<path>"` resolves across layers, so a higher layer can override the asset alone.
- `overlay/` is a pack-wide overlay layer. An agent's `overlay_dir` points at a private tree, usually `assets/overlays/<agent>`.
- Orders: `orders/<name>.toml`, a trigger (cooldown, cron, condition, event, manual) plus a formula or exec action. Check with `gc order list` / `gc order show`.

## Names and load order

- Qualified name: `[dir/][binding.]name`. Example: `mayor` imported as `gastown` into rig `backend` is `backend/gastown.mayor`. Sessions, sling targets and `city.toml` refer to imported agents by the qualified name; `[[patches.agent]]` in `pack.toml` uses the local name.
- Same qualified name on one surface (the city, or one rig) from two source directories fails. Same local name under different bindings is fine.
- Order: imports load → pack patches → city packs expand → city patches → rig packs expand → rig overrides → pack globals → implicit agents → city `[agent_defaults]`. A patch can only target agents that exist at its stage.

## Legacy forms

| Legacy | Current |
|---|---|
| `[[agent]]` in pack.toml | `agents/<name>/agent.toml` + `prompt.template.md` (`gc doctor --fix` for a city's root pack) |
| `[[doctor]]` | `doctor/<name>/run.sh` |
| `[[commands]]` | `commands/<path>/run.sh` |
| `[pack].includes` | `[imports.<binding>]` |
| `[formulas].dir` | `formulas/` (hard error now) |
| top-level `scripts/` | beside the command/check, or `assets/scripts/` |
| `prompt.md.tmpl` | `prompt.template.md` |
| `workspace.includes`, `[packs.*]`, `rigs.includes` in city.toml | `[imports.*]` in pack.toml, `[rigs.imports.*]` in city.toml |

During a migration inside one pack, an inline `[[agent]]` beats a directory agent with the same name. A v1 inline agent and a v2 directory agent with the same name in different layers is an error.

## Publishing

- `[pack].name` must be `<github-owner>/<pack>`, with the owner lowercased and equal to the source repo's GitHub owner.
- Bump `[pack].version` with each release.
- `gc pack registry login`, then `gc pack registry publish .`; `gc pack registry requests` shows the status.
- For a self-hosted registry: `gc pack release hash|stamp|validate|verify`.
- Consumers: `gc pack registry search|show`, then `gc import add <source> --version '^x.y'`.
