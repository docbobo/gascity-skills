#!/usr/bin/env python3
"""Check Gas City formulas for what `gc formula show` misses, then compile them.

Usage:
  check_formulas.py <path>        path = formula file (.toml or .formula.json, checked in its
                                  formulas/ dir), formulas/ dir, pack root or city root
  check_formulas.py --no-compile <path>
  check_formulas.py --self-test

Static checks cover the silent gaps of formulas v1 and v2 (unknown keys are
ignored, undeclared {{vars}} render literally, extends overrides drop needs,
v1 task/epic edges that only fail at cook time, ...).
The compile pass runs `gc formula show` on every formula through the city, or
through a scratch city that imports the pack. Exit 1 on any error.
"""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

TOP_KEYS = {
    "formula", "description", "requires", "contract", "extends", "vars", "steps", "scope",
    "type", "phase", "pour", "catalog", "template", "compose", "advice", "pointcuts", "metadata",
}
# Not read by the formula compiler, but used across the official gastownhall packs.
# Unknown top-level keys outside both sets are warnings, not errors.
PACK_CONVENTION_KEYS = {"version", "target_required", "internal", "mode", "single_lane", "sling_container_mode"}
STEP_KEYS = {
    "id", "title", "description", "description_file", "notes", "type", "priority", "tags",
    "metadata", "depends_on", "needs", "condition", "children", "assignee", "expand",
    "expand_vars", "loop", "waits_for", "gate", "check", "retry", "drain", "on_complete",
    "tally", "timeout",
}
VAR_KEYS = {"description", "default", "required", "enum", "pattern", "type"}
# Injected by gc sling / orders on both contracts; {{issue}} is the v1 target bead.
INJECTED_VARS = {"issue", "rig_name", "binding_name", "binding_prefix", "base_branch", "target_branch"}
VAR_RE = re.compile(r"\{\{\s*([A-Za-z_][\w-]*)\s*\}\}")


def walk_steps(steps):
    for s in steps or []:
        if not isinstance(s, dict):
            continue
        yield s
        yield from walk_steps(s.get("children"))
        yield from walk_steps((s.get("loop") or {}).get("body"))


def var_refs(obj):
    if isinstance(obj, str):
        return set(VAR_RE.findall(obj))
    if isinstance(obj, dict):
        return set().union(set(), *(var_refs(v) for v in obj.values()))
    if isinstance(obj, list):
        return set().union(set(), *(var_refs(v) for v in obj))
    return set()


def resolved_vars(name, docs, seen=()):
    """Var names declared by a formula and its extends chain; None if a parent is unknown."""
    doc = docs.get(name)
    if doc is None or name in seen:
        return None
    names = set(doc.get("vars") or {})
    for parent in doc.get("extends") or []:
        inherited = resolved_vars(parent, docs, seen + (name,))
        if inherited is None:
            return None
        names |= inherited
    return names


def v1_satisfies(constraint):
    """True when compiler capability 1.0.0 satisfies a formula_compiler constraint.

    gc compiles a formula as v2 exactly when 1.0.0 does not satisfy its constraint.
    ponytail: caret/tilde on 0.x versions use the 1.x+ rule; nobody writes them here.
    """
    v = (1, 0, 0)
    for op, ver in re.findall(r"(>=|<=|!=|==|>|<|=|\^|~)?\s*v?(\d+(?:\.\d+){0,2})", constraint):
        parts = [int(x) for x in ver.split(".")]
        lo = tuple(parts + [0] * (3 - len(parts)))
        if op in ("^", "~"):
            hi = (lo[0] + 1, 0, 0) if op == "^" or len(parts) == 1 else (lo[0], lo[1] + 1, 0)
            ok = lo <= v < hi
        else:
            ok = {">=": v >= lo, "<=": v <= lo, ">": v > lo, "<": v < lo, "!=": v != lo}.get(op, v == lo)
        if not ok:
            return False
    return True


def is_v2(name, docs, seen=()):
    """True when the formula or an extends parent opts into the v2 contract."""
    doc = docs.get(name) or {}
    req = (doc.get("requires") or {}).get("formula_compiler")
    if doc.get("contract") == "graph.v2" or (req is not None and not v1_satisfies(str(req))):
        return True
    return any(is_v2(p, docs, seen + (name,)) for p in doc.get("extends") or [] if p not in seen)


def is_epic(step):
    return bool(step.get("children")) or step.get("type") == "epic"


def extends_cycle(name, docs, path=None):
    """The extends path that leads back to `name`, or None."""
    path = path or (name,)
    for parent in (docs.get(path[-1]) or {}).get("extends") or []:
        if parent == name:
            return path + (parent,)
        if parent not in path and (found := extends_cycle(name, docs, path + (parent,))):
            return found
    return None


def parent_steps(name, docs, seen=()):
    """Step id -> step dict across the extends chain of `name` (parents only)."""
    out = {}
    for parent in (docs.get(name) or {}).get("extends") or []:
        if parent in docs and parent not in seen and parent != name:
            out.update(parent_steps(parent, docs, seen + (name,)))
            out.update({s["id"]: s for s in walk_steps(docs[parent].get("steps")) if "id" in s})
    return out


def check_doc(name, path, doc, docs):
    """Return a list of (level, message) for one parsed formula."""
    out = []
    err = lambda m: out.append(("error", m))
    warn = lambda m: out.append(("warn", m))

    if path.name.endswith((".formula.toml", ".formula.json")):
        warn(f"deprecated filename {path.name}; rename to {name}.toml")
    cycle = extends_cycle(name, docs)
    if cycle:
        err("extends cycle: " + " -> ".join(cycle))
    if doc.get("formula") != name:
        err(f'formula = "{doc.get("formula")}" does not match the filename; gc looks it up as "{name}"')
    for k in sorted(set(doc) - TOP_KEYS - PACK_CONVENTION_KEYS):
        warn(f"unknown top-level key {k!r} (the formula compiler ignores it)")
    v2 = is_v2(name, docs)
    if not v2:
        warn('v1 formula (no [requires]); stays v1 until migrated on request; new formulas must be v2')
    if doc.get("contract") == "graph.v2":
        warn('deprecated contract = "graph.v2"; use [requires] formula_compiler = ">=2.0.0"')

    for vname, v in (doc.get("vars") or {}).items():
        if isinstance(v, dict):
            for k in sorted(set(v) - VAR_KEYS):
                err(f"vars.{vname}: unknown key {k!r} (silently ignored)")
            if "type" in v:
                warn(f"vars.{vname}.type is parsed but never enforced; use enum or pattern")

    steps = list(walk_steps(doc.get("steps"))) + list(walk_steps(doc.get("template")))
    by_id = {s.get("id"): s for s in steps}
    for s in steps:
        sid = s.get("id", "?")
        for k in sorted(set(s) - STEP_KEYS - ({"labels"} if path.suffix == ".json" else set())):
            hint = " (TOML spells it 'tags')" if k == "labels" else ""
            err(f"step {sid}: unknown key {k!r}{hint} (silently ignored by gc)")
        meta = s.get("metadata") or {}
        if "gc.output_json_required" in meta:
            warn(f"step {sid}: authored gc.output_json_required fan-out is deprecated; use [steps.drain]")
        if s.get("on_complete"):
            sch = meta.get("output_schema")
            if not sch:
                warn(f"step {sid}: on_complete consumes this step's output but metadata.output_schema is not set")
            elif not (path.parent / sch).exists():
                warn(f"step {sid}: output_schema {sch!r} not found")
        if "gc.model" in meta:
            warn(f"step {sid}: gc.model is deprecated; use opt_model")
        if "until" in (s.get("loop") or {}):
            alt = "use [steps.check]" if v2 else "[steps.check] needs a v2 migration"
            warn(f"step {sid}: until loops run exactly one iteration (inert); {alt}")
        df = s.get("description_file")
        if not v2 and df and not df.startswith("../assets/") and not (path.parent / df).exists():
            err(f"step {sid}: description_file {df!r} not found; v1 silently keeps the inline description")
        gate = s.get("gate")
        if isinstance(gate, dict) and gate.get("type") != "human":
            warn(f"step {sid}: gate type {gate.get('type')!r} has no bundled watcher; something must close the gate bead")
        for dep in (s.get("needs") or []) + (s.get("depends_on") or []):
            target = by_id.get(dep) or {}
            if v2 and target.get("children"):
                warn(f"step {sid}: needs container {dep!r}; v2 does not wait for its children (#3451), list them")
            elif not v2 and dep in by_id and is_epic(target) != is_epic(s):
                err(f"step {sid}: needs {dep!r} across the task/epic boundary; gc formula cook fails "
                    "('tasks can only block other tasks, not epics'). Give both children, or depend on a child")

    if doc.get("type", "workflow") == "workflow":
        declared = resolved_vars(name, docs)
        if declared is not None:
            body = {k: v for k, v in doc.items() if k not in ("vars", "extends", "formula")}
            for ref in sorted(var_refs(body) - declared - INJECTED_VARS - ({"convoy_id"} if v2 else set())):
                if v2 and ref == "bead_id":
                    err("{{bead_id}} is not available in v2 formulas; use {{convoy_id}}")
                else:
                    warn(f"{{{{{ref}}}}} is not declared in [vars]; it renders literally unless --var, rig formula_vars or sling supply it")
        if v2 and "issue" in var_refs(doc):
            warn("{{issue}} is a deprecated alias; derive the work bead from {{convoy_id}}")

    for sid, ps in parent_steps(name, docs).items():
        cs = next((s for s in walk_steps(doc.get("steps")) if s.get("id") == sid), None)
        if cs is None:
            continue
        for k in ("needs", "depends_on", "condition"):
            if ps.get(k) and k not in cs:
                warn(f"step {sid}: override drops parent's {k} = {ps[k]!r} (whole-step replace)")
        pm, cm = ps.get("metadata") or {}, cs.get("metadata") or {}
        for k in ("gc.scope_ref", "gc.scope_role"):
            if k in pm and k not in cm:
                warn(f"step {sid}: override drops parent's {k}; redeclare it or set it to \"\" to leave the scope")
    return out


def collect(root):
    """Return (formula files of the layer, selected names or None for all, formulas dir, city dir, pack dir).

    A single file is checked in its layer, so its parents, expansions and assets resolve.
    """
    root = root.resolve()
    only = {formula_name(root)} if root.is_file() else None
    fdir = root.parent if root.is_file() else root if root.name == "formulas" else root / "formulas"
    files = sorted(p for p in fdir.glob("*") if p.name.endswith((".toml", ".formula.json"))) if fdir.is_dir() else []
    base = fdir.parent if fdir.name == "formulas" else None
    city = base if base and (base / "city.toml").exists() else None
    pack = base if base and city is None and (base / "pack.toml").exists() else None
    return files, only, fdir, city, pack


def formula_name(path):
    return path.name.removesuffix(".toml").removesuffix(".json").removesuffix(".formula")


def layer_rank(path):
    """Within one layer gc prefers <name>.toml over <name>.formula.toml over <name>.formula.json."""
    return 0 if not path.name.endswith((".formula.toml", ".formula.json")) else 1 if path.suffix == ".toml" else 2


def compile_all(names, fdir, city, pack, scoped=()):
    """Run `gc formula show` on each name; return list of (name, error text).

    Names in `scoped` declare [[scope]]; older gc builds ignore it silently,
    so a scoped formula that compiles without a scope-check step fails here.
    """
    if not shutil.which("gc"):
        print("note: gc not on PATH, skipped compile pass")
        return []
    tmp = None
    if city is None:
        tmp = Path(tempfile.mkdtemp(prefix="formula-check-"))
        if pack:
            (tmp / "city.toml").write_text(f'[imports.under_test]\nsource = "{pack}"\n')
        else:
            (tmp / "city.toml").write_text("")
            # the whole directory, so description_file assets and sibling parents come along
            shutil.copytree(fdir, tmp / "formulas")
        city = tmp
    failures = []
    for n in names:
        r = subprocess.run(["gc", "formula", "show", n, "--city", str(city)], capture_output=True, text=True)
        if r.returncode:
            # drop city-config warnings that precede gc's own error line
            err = r.stderr[r.stderr.find("gc formula show:"):] if "gc formula show:" in r.stderr else r.stderr
            failures.append((n, err.strip()))
        elif n in scoped and "-scope-check" not in r.stdout:
            failures.append((n, "[[scope]] produced no scope-check step: this gc ignores [[scope]]; "
                                "declare scope membership with per-step gc.scope_* metadata"))
    if tmp:
        shutil.rmtree(tmp, ignore_errors=True)
    return failures


def main(argv):
    compile_ = "--no-compile" not in argv
    args = [a for a in argv if not a.startswith("--")]
    if len(args) != 1:
        print(__doc__)
        return 2
    files, only, fdir, city, pack = collect(Path(args[0]))
    if not files:
        print(f"no formula files under {args[0]}")
        return 2
    docs, paths, errors = {}, {}, 0
    for f in sorted(files, key=layer_rank):
        name = formula_name(f)
        if name in paths:
            if only is None or name in only:
                print(f"warn {f.name}: shadowed by {paths[name].name} in the same layer")
            continue
        paths[name] = f
        try:
            docs[name] = json.loads(f.read_text()) if f.suffix == ".json" else tomllib.loads(f.read_text())
        except (tomllib.TOMLDecodeError, json.JSONDecodeError) as e:
            if only is None or name in only:
                print(f"error {f.name}: parse: {e}")
                errors += 1
    selected = sorted(n for n in docs if only is None or n in only)
    if not selected and not errors:
        print(f"{args[0]}: not a formula file (.toml or .formula.json)")
        return 2
    for name in selected:
        doc = docs[name]
        for level, msg in check_doc(name, paths[name], doc, docs):
            print(f"{level} {paths[name].name}: {msg}")
            errors += level == "error"
    if compile_:
        for name, msg in compile_all(selected, fdir, city, pack, {n for n in selected if docs[n].get("scope")}):
            print(f"error {name}: gc formula show failed:\n  " + msg.replace("\n", "\n  "))
            errors += 1
    print(f"{len(selected)} formula(s), {errors} error(s)")
    return 1 if errors else 0


def self_test():
    base = tomllib.loads('''
formula = "base"
[requires]
formula_compiler = ">=2.0.0"
[vars]
env = "dev"
[[steps]]
id = "a"
title = "A {{env}}"
[[steps]]
id = "b"
title = "B"
needs = ["a"]
metadata = { "gc.scope_ref" = "body", "gc.scope_role" = "member" }
''')
    child = tomllib.loads('''
formula = "child"
extends = ["base"]
bogus = 1
[[steps]]
id = "b"
title = "B {{env}} {{missing}} {{convoy_id}}"
dependson = ["a"]
labels = ["x"]
[[steps]]
id = "box"
title = "Box"
[[steps.children]]
id = "k"
title = "K"
[[steps]]
id = "after"
title = "After"
needs = ["box"]
[steps.loop]
until = "x.status == 'complete'"
max = 2
[[steps.loop.body]]
id = "x"
title = "X"
''')
    docs = {"base": base, "child": child}
    msgs = [m for _, m in check_doc("child", Path("child.formula.toml"), child, docs)]
    text = "\n".join(msgs)
    for needle in ["unknown top-level key 'bogus'", "unknown key 'dependson'", "spells it 'tags'",
                   "{{missing}} is not declared", "drops parent's needs", "drops parent's gc.scope_ref",
                   "needs container 'box'", "until loops", "deprecated filename"]:
        assert needle in text, f"missing: {needle}\n{text}"
    assert "{{env}}" not in text and "convoy_id" not in text, text
    assert check_doc("base", Path("base.toml"), base, docs) == []
    old = tomllib.loads('''
formula = "old"
[[steps]]
id = "a"
title = "A {{issue}} {{convoy_id}}"
description_file = "missing.md"
[[steps]]
id = "p"
title = "P"
[[steps.children]]
id = "c"
title = "C"
[[steps]]
id = "d"
title = "D"
needs = ["p"]
''')
    text = "\n".join(m for _, m in check_doc("old", Path("old.toml"), old, {"old": old}))
    for needle in ["v1 formula", "task/epic boundary", "{{convoy_id}} is not declared", "'missing.md' not found"]:
        assert needle in text, f"missing: {needle}\n{text}"
    assert "#3451" not in text and "{{issue}}" not in text, text
    assert any("does not match" in m for _, m in check_doc("other", Path("other.toml"), base, docs))
    for c, v1 in {">=1.0.0": True, "<3.0.0": True, ">1.0.0": False, ">=1.1.0": False, "^2": False,
                  ">=2": False, "!=1.0.0": False, ">=1.0.0, <2.0.0": True}.items():
        assert v1_satisfies(c) == v1, c
    loop = {"a": {"formula": "a", "extends": ["b"]}, "b": {"formula": "b", "extends": ["a"]}}
    assert any("extends cycle: a -> b -> a" in m for _, m in check_doc("a", Path("a.toml"), loop["a"], loop))
    with tempfile.TemporaryDirectory() as td:
        f = Path(td) / "formulas"
        f.mkdir()
        (f / "old.formula.json").write_text('{"formula": "old", "steps": [{"id": "a", "title": "A", '
                                            '"labels": ["x"], "dependson": ["b"]}]}')
        (f / "kid.toml").write_text('formula = "kid"\nextends = ["v2"]\n[[steps]]\nid = "a"\ntitle = "A"\n'
                                    'description_file = "prompt.md"\n')
        (f / "v2.toml").write_text('formula = "v2"\n[requires]\nformula_compiler = ">1.0.0"\n')
        (f / "prompt.md").write_text("hi")
        import contextlib, io
        for target, rc, needles, absent in [
            (f / "old.formula.json", 1, ["unknown key 'dependson'", "1 formula(s)"], ["'labels'"]),
            (f / "kid.toml", 0, ["1 formula(s), 0 error(s)"], ["v1 formula", "prompt.md"]),
            (f / "prompt.md", 2, ["not a formula file"], []),
            (f / "self.toml", 1, ["extends cycle"], []),
        ]:
            if target.name == "self.toml":
                target.write_text('formula = "self"\nextends = ["self"]\n')
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                got = main(["--no-compile", str(target)])
            assert got == rc, f"{target.name}: rc {got}\n{out.getvalue()}"
            assert all(n in out.getvalue() for n in needles) and not any(a in out.getvalue() for a in absent), out.getvalue()
    print("self-test ok")
    return 0


if __name__ == "__main__":
    sys.exit(self_test() if "--self-test" in sys.argv else main(sys.argv[1:]))
