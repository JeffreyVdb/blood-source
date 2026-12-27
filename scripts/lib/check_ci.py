"""Checks that .github/workflows/ci.yml runs every step, external suite and browser test file.

Python's standard library only. Fails if a new tests/*/run.py, tests/web/*.mjs or scripts/check
step is left unassigned on either architecture.
"""

import argparse
import itertools
import pathlib
import re
import shlex
import subprocess
import sys

RUNNERS = {
    "ubuntu-24.04": "linux-x64",
    "ubuntu-24.04-arm": "linux-arm64",
}
BOTH_TARGETS = ("linux-x64", "linux-arm64")
BOTH_STEPS = {"test", "asan", "ubsan", "tsan", "build", "binary", "smoke", "external"}


def strip_comment(line):
    """Removes a # comment outside single or double quotes."""
    quote = None
    for i, ch in enumerate(line):
        if quote:
            if ch == quote and (quote == "'" or (i == 0 or line[i - 1] != "\\")):
                quote = None
        elif ch in ("'", '"'):
            quote = ch
        elif ch == "#" and (i == 0 or line[i - 1].isspace()):
            return line[:i].rstrip()
    return line.rstrip()


def parse_scalar(text):
    text = text.strip()
    if not text:
        return ""
    if len(text) >= 2 and text[0] == text[-1] and text[0] in ("'", '"'):
        return text[1:-1]
    if text.startswith("[") and text.endswith("]"):
        inner = text[1:-1].strip()
        if not inner:
            return []
        return [parse_scalar(part) for part in inner.split(",")]
    return text


def parse_yaml(text):
    """Parses the YAML subset used in GitHub Actions workflow files."""
    raw = text.splitlines()
    lines = []
    for idx, line in enumerate(raw):
        stripped = strip_comment(line)
        if not stripped.strip():
            continue
        indent = len(line) - len(line.lstrip(" "))
        lines.append((indent, stripped.lstrip(" "), idx, line))

    def read_block(pos, base_indent):
        if pos >= len(lines) or lines[pos][0] < base_indent:
            return None, pos
        if lines[pos][1].startswith("- ") or lines[pos][1] == "-":
            return read_list(pos, lines[pos][0])
        return read_map(pos, lines[pos][0])

    def read_multiline(raw_idx, parent_indent):
        collected = []
        i = raw_idx + 1
        block_indent = None
        while i < len(raw):
            line = raw[i]
            if not line.strip():
                collected.append("")
                i += 1
                continue
            ind = len(line) - len(line.lstrip(" "))
            if ind <= parent_indent:
                break
            if block_indent is None:
                block_indent = ind
            collected.append(line[block_indent:])
            i += 1
        return "\n".join(collected), i

    def skip_until_raw(pos, raw_end):
        while pos < len(lines) and lines[pos][2] < raw_end:
            pos += 1
        return pos

    def read_map(pos, map_indent):
        out = {}
        while pos < len(lines):
            indent, content, raw_idx, _ = lines[pos]
            if indent < map_indent:
                break
            if indent > map_indent or content.startswith("- ") or content == "-":
                break
            key, sep, rest = content.partition(":")
            if not sep:
                pos += 1
                continue
            key = key.strip().strip("'\"")
            rest = rest.strip()
            pos += 1
            if rest in ("|", "|-", ">", ">-"):
                value, raw_end = read_multiline(raw_idx, indent)
                out[key] = value
                pos = skip_until_raw(pos, raw_end)
            elif rest:
                out[key] = parse_scalar(rest)
            else:
                if pos < len(lines) and lines[pos][0] > indent:
                    val, pos = read_block(pos, lines[pos][0])
                    out[key] = val
                elif pos < len(lines) and lines[pos][0] == indent and (lines[pos][1].startswith("- ") or lines[pos][1] == "-"):
                    val, pos = read_list(pos, lines[pos][0])
                    out[key] = val
                else:
                    out[key] = None
        return out, pos

    def read_list(pos, list_indent):
        out = []
        while pos < len(lines):
            indent, content, raw_idx, _ = lines[pos]
            if indent != list_indent or not (content.startswith("- ") or content == "-"):
                break
            after = content[2:].strip() if content.startswith("- ") else ""
            pos += 1
            if not after:
                val, pos = read_block(pos, indent + 1)
                out.append(val)
                continue
            if ":" in after and not after.startswith(("'", '"')):
                key, _, rest = after.partition(":")
                key = key.strip().strip("'\"")
                rest = rest.strip()
                item = {}
                if rest in ("|", "|-", ">", ">-"):
                    value, raw_end = read_multiline(raw_idx, indent)
                    item[key] = value
                    pos = skip_until_raw(pos, raw_end)
                elif rest:
                    item[key] = parse_scalar(rest)
                elif pos < len(lines) and lines[pos][0] > indent + 2:
                    item[key], pos = read_block(pos, lines[pos][0])
                else:
                    item[key] = None
                if pos < len(lines) and lines[pos][0] > indent:
                    more, pos = read_map(pos, lines[pos][0])
                    if isinstance(more, dict):
                        item.update(more)
                out.append(item)
            else:
                out.append(parse_scalar(after))
        return out, pos

    parsed, _ = read_block(0, 0)
    return parsed or {}


def expand_matrix(strategy):
    """Expands strategy.matrix into a list of dicts, one per job instance."""
    matrix = (strategy or {}).get("matrix")
    if not isinstance(matrix, dict):
        return [{}]
    axes = {k: v for k, v in matrix.items() if k not in ("include", "exclude") and isinstance(v, list)}
    includes = matrix.get("include") or []
    excludes = matrix.get("exclude") or []
    if axes:
        keys = list(axes)
        rows = [dict(zip(keys, vals)) for vals in itertools.product(*(axes[k] for k in keys))]
        rows = [r for r in rows if not any(all(r.get(k) == v for k, v in ex.items()) for ex in excludes)]
        for inc in includes:
            matched = False
            for r in rows:
                if all(r.get(k) == v for k, v in inc.items() if k in r):
                    r.update(inc)
                    matched = True
            if not matched:
                rows.append(dict(inc))
        return rows
    return [dict(inc) for inc in includes] or [{}]


def subst(value, ctx):
    if not isinstance(value, str):
        return value

    def repl(match):
        expr = match.group(1).strip()
        if expr.startswith("matrix."):
            return str(ctx["matrix"].get(expr[7:], ""))
        if expr.startswith("env."):
            return str(ctx["env"].get(expr[4:], ""))
        return match.group(0)

    return re.sub(r"\$\{\{\s*([^}]+?)\s*\}\}", repl, value)


def split_commands(script):
    """Splits a shell script into simple command lines (ignoring comments and blanks)."""
    out = []
    for line in script.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        out.append(line)
    return out


def parse_command(line, base_env):
    """Returns (env_overrides, argv) for one shell command line."""
    try:
        tokens = shlex.split(line)
    except ValueError:
        return dict(base_env), line.split()
    env = dict(base_env)
    idx = 0
    while idx < len(tokens) and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", tokens[idx]):
        name, _, val = tokens[idx].partition("=")
        env[name] = val
        idx += 1
    return env, tokens[idx:]


def check(root):
    ci_path = root / ".github" / "workflows" / "ci.yml"
    if not ci_path.is_file():
        return [f"missing workflow: {ci_path}"]
    workflow = parse_yaml(ci_path.read_text(encoding="utf-8"))
    jobs = workflow.get("jobs")
    if not isinstance(jobs, dict) or not jobs:
        return [f"{ci_path}: no jobs found"]

    suites = sorted(p.parent.name for p in root.glob("tests/*/run.py") if p.parent.name != "smoke")
    web_files = sorted(
        p.name for p in (root / "tests" / "web").glob("*.mjs")
        if '"node:test"' in p.read_text(encoding="utf-8")
    ) if (root / "tests" / "web").is_dir() else []

    check_script = root / "scripts" / "check"
    listed = subprocess.run([str(check_script), "--list"], cwd=root, capture_output=True, text=True, check=True).stdout
    all_steps = [line.split()[0] for line in listed.splitlines() if line.strip()]

    problems = []
    steps_seen = {t: set() for t in BOTH_TARGETS}
    suites_seen = {t: set() for t in BOTH_TARGETS}
    web_seen = set()

    workflow_env = workflow.get("env") or {}
    for job_name, job in jobs.items():
        if not isinstance(job, dict):
            continue
        for row in expand_matrix(job.get("strategy")):
            job_env = {k: subst(str(v), {"matrix": row, "env": workflow_env}) for k, v in workflow_env.items()}
            for k, v in (job.get("env") or {}).items():
                job_env[k] = subst(str(v), {"matrix": row, "env": job_env})
            ctx = {"matrix": row, "env": job_env}
            runner = subst(str(job.get("runs-on", "")), ctx)
            target = RUNNERS.get(runner)
            if not target:
                problems.append(f"job {job_name}: runner {runner!r} is not one of the free targets {sorted(RUNNERS)}")
                continue
            declared_target = job_env.get("TARGET") or row.get("target")
            if declared_target and declared_target != target:
                problems.append(f"job {job_name}: target {declared_target!r} does not match runner {runner!r} ({target})")

            for step in job.get("steps") or []:
                if not isinstance(step, dict) or "run" not in step:
                    continue
                step_env = dict(job_env)
                for k, v in (step.get("env") or {}).items():
                    step_env[k] = subst(str(v), {"matrix": row, "env": step_env})
                run_text = subst(str(step["run"]), {"matrix": row, "env": step_env})
                for line in split_commands(run_text):
                    cmd_env, argv = parse_command(line, step_env)
                    if not argv:
                        continue
                    prog = argv[0]
                    if prog == "scripts/check":
                        called = argv[1:] or all_steps
                        for name in called:
                            steps_seen[target].add(name)
                            if name == "external":
                                raw_suites = cmd_env.get("EXTERNAL_SUITES", "").strip()
                                chosen = raw_suites.split() if raw_suites else list(suites)
                                for suite in chosen:
                                    if suite not in suites:
                                        problems.append(f"job {job_name} ({target}): unknown external suite {suite!r}")
                                    else:
                                        suites_seen[target].add(suite)
                                if "web" in chosen and target == "linux-x64":
                                    raw_web = cmd_env.get("WEB_FILES", "").strip()
                                    files = raw_web.split() if raw_web else list(web_files)
                                    for fname in files:
                                        if fname not in web_files:
                                            problems.append(f"job {job_name} ({target}): unknown web test file {fname!r}")
                                        else:
                                            web_seen.add(fname)
                    elif prog == "scripts/build":
                        steps_seen[target].add("build")
                    elif prog == "scripts/check-binary":
                        steps_seen[target].add("binary")
                    elif prog == "tests/smoke/run.py":
                        steps_seen[target].add("smoke")

    for target in BOTH_TARGETS:
        for suite in suites:
            if suite not in suites_seen[target]:
                problems.append(f"external suite {suite!r} (tests/{suite}/run.py) is not assigned to any {target} job in ci.yml")
    for fname in web_files:
        if fname not in web_seen:
            problems.append(f"web test file {fname!r} (tests/web/{fname}) is not assigned to any linux-x64 job in ci.yml")
    any_target = steps_seen["linux-x64"] | steps_seen["linux-arm64"]
    for step_name in all_steps:
        if step_name in BOTH_STEPS:
            for target in BOTH_TARGETS:
                if step_name not in steps_seen[target]:
                    problems.append(f"scripts/check step {step_name!r} is not run on {target} in ci.yml")
        elif step_name not in any_target:
            problems.append(f"scripts/check step {step_name!r} is not run in ci.yml")

    if not problems:
        print(f"ci.yml covers {len(all_steps)} steps, {len(suites)} external suites on both targets, {len(web_files)} web test files")
    return problems


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=pathlib.Path, default=pathlib.Path(__file__).resolve().parents[2])
    args = parser.parse_args()
    problems = check(args.root.resolve())
    for problem in problems:
        print(f"error: {problem}", file=sys.stderr)
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
