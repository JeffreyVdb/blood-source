"""Checks the workflows in .forgejo/workflows: what runs where, how many jobs that takes, and what they may write.

docs/CI.md explains the rules. Each of them has a test in tests/scripts. Python's standard library only.
"""

import argparse
import fnmatch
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
X64, ARM64 = "linux-x64", "linux-arm64"

# Each entry of a matrix is a job, and one that is skipped is listed too.
MOST_IN_CI = 8
MOST_ON_A_PULL_REQUEST = 10
MOST_ON_MAIN_ONLY = 4

# These depend on the architecture. The other steps of scripts/check say the same everywhere.
BOTH_STEPS = {"test", "asan", "ubsan", "tsan", "build", "binary", "smoke", "external"}
# tests/smoke/run.py in the container of Enterprise Linux 9, which is no step of scripts/check.
EL9 = "smoke --container"
# What a pull request has to run on arm64. The rest of arm64 may wait for main.
ARM64_STEPS = {"build", "binary", "smoke", EL9}
ARM64_SUITES = {"git", "repos"}
# There is no Chrome for Linux on arm64.
ONLY_X64 = {"web"}
# Count arm64 coverage when a native runner is available.
WHERE_ARM64_IS = "vars.HAS_ARM64_RUNNER == 'true'"
# The only condition under which a cache may be written.
ON_MAIN = ("github.event_name == 'push'", "github.ref == 'refs/heads/main'")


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
    anchors = {}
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
            elif rest.startswith("*"):
                if rest[1:] not in anchors:
                    raise ValueError(f"line {raw_idx + 1}: nothing is called {rest}")
                out[key] = anchors[rest[1:]]
            elif rest and not rest.startswith("&"):
                out[key] = parse_scalar(rest)
            else:
                if " " in rest:
                    raise ValueError(f"line {raw_idx + 1}: an anchor is only understood on a line of its own")
                if pos < len(lines) and lines[pos][0] > indent:
                    val, pos = read_block(pos, lines[pos][0])
                    out[key] = val
                elif pos < len(lines) and lines[pos][0] == indent and (lines[pos][1].startswith("- ") or lines[pos][1] == "-"):
                    val, pos = read_list(pos, lines[pos][0])
                    out[key] = val
                else:
                    out[key] = None
                if rest:
                    anchors[rest[1:]] = out[key]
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
        if not re.fullmatch(r"[\w.-]+", expr):
            return match.group(0)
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


def triggers(workflow):
    """The events that start a workflow, each with its filters."""
    on = workflow.get("on")
    if isinstance(on, str):
        on = [on]
    if isinstance(on, list):
        return {event: {} for event in on}
    return {event: filters if isinstance(filters, dict) else {} for event, filters in (on or {}).items()}


def as_list(value):
    return value if isinstance(value, list) else [value]


def on_a_pull_request(events):
    """Whether its jobs show on a pull request. A push to the branch of one is listed there as well."""
    if "pull_request" in events or "pull_request_target" in events:
        return True
    push = events.get("push")
    return push is not None and "branches" not in push and "tags" not in push


def always_on_main(events):
    """Whether every push to main starts it."""
    push = events.get("push")
    return push is not None and reaches_main(push) and not {"paths", "paths-ignore"} & set(push)


def reaches_main(push):
    if "branches" in push:
        return any(fnmatch.fnmatchcase("main", pattern) for pattern in as_list(push["branches"]))
    return "tags" not in push and "branches-ignore" not in push


def runners_of(runs_on, ctx):
    """The machines that `runs-on` can mean, also in `${{ condition && 'one' || 'another' }}`."""
    value = subst(str(runs_on), ctx)
    if "${{" not in value:
        return [value]
    return re.findall(r"(?:&&|\|\|)\s*'([^']*)'", value) or [value]


def cache_problems(where, step):
    """A pull request that can write a cache can put something into it that other runs use."""
    uses = str(step.get("uses") or "")
    action = uses.partition("@")[0].lower()
    condition = str(step.get("if") or "")
    if action == "actions/cache":
        yield f"{where}: actions/cache also writes. Use actions/cache/restore, and actions/cache/save on main"
    elif action == "actions/cache/save" and ("||" in condition or not all(part in condition.split(" && ") for part in ON_MAIN)):
        yield f"{where}: this cache can be written outside main. It needs: if: {' && '.join(ON_MAIN)}"
    elif action.startswith("actions/setup-"):
        given = step.get("with") or {}
        if given.get("cache"):
            yield f"{where}: {action} writes a cache in every run. Leave its `cache` out"
        if action == "actions/setup-node" and given.get("package-manager-cache") != "false":
            yield f"{where}: actions/setup-node may write a cache. It needs: package-manager-cache: false"


class Seen:
    """What runs on one architecture after one kind of event."""

    def __init__(self):
        self.steps, self.suites, self.web = set(), set(), set()

    def __or__(self, other):
        both = Seen()
        for name in vars(both):
            setattr(both, name, getattr(self, name) | getattr(other, name))
        return both


class Project:
    def __init__(self, root):
        self.suites = sorted(p.parent.name for p in root.glob("tests/*/run.py") if p.parent.name != "smoke")
        self.web_files = sorted(p.name for p in (root / "tests" / "web").glob("*.mjs") if '"node:test"' in p.read_text(encoding="utf-8"))
        listed = subprocess.run([str(root / "scripts" / "check"), "--list"], cwd=root, capture_output=True, text=True, check=True).stdout
        self.steps = [line.split()[0] for line in listed.splitlines() if line.strip()]

    def look_at(self, argv, env, target, seen):
        """Notes what a command runs. Answers what is wrong with it."""
        prog = argv[0]
        if prog == "scripts/build":
            seen.steps.add("build")
        elif prog == "scripts/check-binary":
            seen.steps.add("binary")
        elif prog == "tests/smoke/run.py":
            seen.steps.add(EL9 if "--container" in argv else "smoke")
        elif prog == "scripts/check":
            for name in argv[1:] or self.steps:
                seen.steps.add(name)
                if name == "external":
                    yield from self.look_at_suites(env, target, seen)

    def look_at_suites(self, env, target, seen):
        chosen = env.get("EXTERNAL_SUITES", "").split() or self.suites
        for suite in chosen:
            if suite in self.suites:
                seen.suites.add(suite)
            else:
                yield f"unknown external suite {suite!r}"
        if "web" in chosen and target == X64:
            for name in env.get("WEB_FILES", "").split() or self.web_files:
                if name in self.web_files:
                    seen.web.add(name)
                else:
                    yield f"unknown web test file {name!r}"


def check_job(where, job, project, notes):
    """Answers what is wrong with a job. `notes` are the Seen for each architecture, or None if it does not always run."""
    for row in expand_matrix(job.get("strategy")):
        env = dict(job["workflow_env"])
        ctx = {"matrix": row, "env": env}
        for k, v in (job.get("env") or {}).items():
            env[k] = subst(str(v), ctx)
        machines = runners_of(job.get("runs-on", ""), ctx)
        for machine in machines:
            if machine not in RUNNERS:
                yield f"{where}: runner {machine!r} is not one of {sorted(RUNNERS)}"
        if len(machines) != 1 or machines[0] not in RUNNERS:
            continue
        target = RUNNERS[machines[0]]
        declared = env.get("TARGET") or row.get("target")
        if declared and declared != target:
            yield f"{where}: target {declared!r} does not match runner {machines[0]!r} ({target})"
        # Asked for each row, because a matrix can have both architectures.
        condition = str(job.get("if", ""))
        if target == ARM64 and ("||" in condition or WHERE_ARM64_IS not in condition.split(" && ")):
            yield f"{where}: arm64 jobs need 'if: {WHERE_ARM64_IS}'"
        always = "if" not in job or (target == ARM64 and job["if"] == WHERE_ARM64_IS)
        for step in job.get("steps") or []:
            if not isinstance(step, dict) or "run" not in step:
                continue
            # A step that may be left out, or may fail, checks nothing for certain.
            certain = notes is not None and always and "if" not in step and not any("continue-on-error" in part for part in (job, step))
            step_env = dict(env)
            for k, v in (step.get("env") or {}).items():
                step_env[k] = subst(str(v), {"matrix": row, "env": step_env})
            for line in split_commands(subst(str(step["run"]), {"matrix": row, "env": step_env})):
                cmd_env, argv = parse_command(line, step_env)
                if argv:
                    for problem in project.look_at(argv, cmd_env, target, notes[target] if certain else Seen()):
                        yield f"{where} ({target}): {problem}"


def missing(project, on_pull_request, everywhere):
    """What runs nowhere, or not on a pull request."""
    x64, arm64 = on_pull_request[X64], on_pull_request[ARM64]
    late = "for a pull request"
    for step in [*project.steps, EL9]:
        if step not in x64.steps and step not in {"asan", "tsan", "ubsan"}:
            yield f"step {step!r} does not run on {X64} {late}"
    for step in sorted(ARM64_STEPS - arm64.steps):
        yield f"step {step!r} does not run on {ARM64} {late}"
    for suite in project.suites:
        if suite not in x64.suites:
            yield f"external suite {suite!r} (tests/{suite}/run.py) does not run on {X64} {late}"
        if suite in ARM64_SUITES and suite not in arm64.suites:
            yield f"external suite {suite!r} (tests/{suite}/run.py) does not run on {ARM64} {late}"
    for name in project.web_files:
        if name not in x64.web:
            yield f"web test file {name!r} (tests/web/{name}) does not run {late}"
    for target, seen in everywhere.items():
        for step in project.steps:
            if step in BOTH_STEPS and step not in seen.steps:
                yield f"step {step!r} runs neither {late} nor on main, on {target}"
        for suite in project.suites:
            if suite not in seen.suites and not (target == ARM64 and suite in ONLY_X64):
                yield f"external suite {suite!r} (tests/{suite}/run.py) runs neither {late} nor on main, on {target}"


def check(root):
    directory = root / ".forgejo" / "workflows"
    if not (directory / "ci.yml").is_file():
        return [f"missing workflow: {directory / 'ci.yml'}"]
    mirror = root / ".github" / "workflows"
    if any(mirror.glob("*.yml")) or any(mirror.glob("*.yaml")):
        return ["GitHub is a mirror. Put all workflows in .forgejo/workflows"]
    project = Project(root)
    problems, counts = [], {}
    on_pull_request, on_main = ({t: Seen() for t in (X64, ARM64)} for _ in range(2))
    for path in sorted([*directory.glob("*.yml"), *directory.glob("*.yaml")]):
        try:
            workflow = parse_yaml(path.read_text(encoding="utf-8"))
        except ValueError as error:
            problems.append(f"{path.name}: {error}")
            continue
        events, jobs = triggers(workflow), workflow.get("jobs")
        if not events or not isinstance(jobs, dict) or not jobs:
            problems.append(f"{path.name}: no events or no jobs found")
            continue
        count = sum(len(expand_matrix(job.get("strategy"))) for job in jobs.values())
        if on_a_pull_request(events):
            counts[path.name] = count
        elif always_on_main(events) and count > MOST_ON_MAIN_ONLY:
            problems.append(f"{path.name} has {count} jobs that run only on main. {MOST_ON_MAIN_ONLY} are allowed: put it into one that is there")
        # A workflow that looks at which files or branches changed does not run for every pull request.
        always = "pull_request" in events and not events["pull_request"]
        notes = on_pull_request if always else on_main if always_on_main(events) else None
        if path.name == "ci.yml" and not (always and always_on_main(events)):
            problems.append("ci.yml has to run for every pull request and for every push to main")
        for name, job in jobs.items():
            where = f"{path.name}, job {name}"
            problems += check_job(where, {**job, "workflow_env": workflow.get("env") or {}}, project, notes)
            for step in job.get("steps") or []:
                problems += cache_problems(where, step)

    if counts.get("ci.yml", 0) > MOST_IN_CI:
        problems.append(f"ci.yml has {counts['ci.yml']} jobs. {MOST_IN_CI} are allowed: put it into one that is there")
    total = sum(counts.values())
    if total > MOST_ON_A_PULL_REQUEST:
        problems.append(f"a pull request can have {total} jobs ({', '.join(f'{n}: {c}' for n, c in counts.items())}). {MOST_ON_A_PULL_REQUEST} are allowed")
    problems += missing(project, on_pull_request, {t: on_pull_request[t] | on_main[t] for t in (X64, ARM64)})
    problems = list(dict.fromkeys(problems))
    if not problems:
        print(f"{total} jobs for a pull request. {len(project.steps)} steps, {len(project.suites)} external suites and {len(project.web_files)} web test files have their place")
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
