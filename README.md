# gascity-skills

Agent skills for working with Gas City. Each skill is a folder under `skills/` with a `SKILL.md` that coding agents (Claude Code, pi, Copilot, etc.) load when the task matches.

## Skills

| Skill              | Use it to                                                                                                                                                                                                                                            |
| ------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `gascity-formulas` | Create, edit, migrate, review and run formulas (`formulas/*.toml` workflow recipes for `gc sling` and `gc formula cook`). Covers steps, vars, check/retry loops, drain / `on_complete` fan-out, scopes, `extends` overrides, and v1 to v2 migration. |
| `gascity-packs`    | Create, extend, migrate and review packs (`pack.toml`, `agents/`, `formulas/`, `orders/`, `commands/`, `doctor/`, imports, patches). Covers adding agents, commands and doctor checks, wiring imports, schema 2 migration, and registry prep.        |

## Install

Uses the [`skills`](https://github.com/vercel-labs/skills) CLI. Needs Node.js and SSH access to `git.corp.adobe.com`.

List what the repo offers:

```sh
npx skills add git@github.com/docbobo/gascity-skills.git --list
```

Install all skills:

```sh
npx skills add git@github.com/docbobo/gascity-skills.git --skill '*'
```

Install a single skill:

```sh
npx skills add git@github.com/docbobo/gascity-skills.git --skill gascity-formulas
```

Useful flags:

| Flag                   | Effect                                                        |
| ---------------------- | ------------------------------------------------------------- |
| `-g`, `--global`       | Install to your user directory instead of the current project |
| `-a`, `--agent <name>` | Target a specific agent (e.g. `claude-code`)                  |
| `-s`, `--skill <name>` | Install only the named skill                                  |
| `-y`, `--yes`          | Skip prompts                                                  |

Without `-g`, skills go into the current project (e.g. `.claude/skills/` or `.agents/skills/`). Run `npx skills --help` for the full list.

## Update and remove

```sh
npx skills update
npx skills remove gascity-formulas
```

## Contributing

Add a folder `skills/<name>/SKILL.md` with `name` and `description` frontmatter. The description should say what the skill does and when to use it, since agents use it to decide when to load the skill.

`.agents/skills/skill-creator` is a local dev tool (from `anthropics/skills`, pinned in `skills-lock.json`) for authoring skills. It is not part of the published set.
