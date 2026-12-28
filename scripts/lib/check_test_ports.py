"""Reject common timing, network and port mistakes in the local test suites."""

import ast
import re
import sys
import warnings
from urllib.parse import urlsplit
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LISTENERS = {"bind", "create_server", "TCPServer", "ThreadingTCPServer", "HTTPServer", "ThreadingHTTPServer"}


def mistakes(tree):
    polling = set()
    for loop in ast.walk(tree):
        if not isinstance(loop, (ast.For, ast.While)):
            continue
        if isinstance(loop, ast.While) and not isinstance(loop.test, ast.Constant) or any(
                isinstance(n, (ast.Break, ast.Return, ast.Raise)) for n in ast.walk(loop)):
            polling.update(id(child) for statement in loop.body for child in ast.walk(statement))
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            # Embedded shell programs also need a gate. Allow polling in "while ... do sleep ...".
            if re.search(r"^[ \t]*sleep[ \t]+[0-9]", node.value, re.MULTILINE):
                yield node, "wait for an event in the shell program"
        if isinstance(node, ast.Call) and node.args:
            name = getattr(node.func, "attr", None) or getattr(node.func, "id", None)
            address = node.args[0]
            if name in ("sleep", "Timer") and id(node) not in polling:
                yield node, "wait for an event instead of sleeping"
            if name in ("urlopen", "urlretrieve", "Request", "get", "post"):
                # Only check a literal host. A path or query may be interpolated.
                if isinstance(address, ast.JoinedStr):
                    prefix = getattr(address.values[0], "value", "") if address.values else ""
                    url = prefix if isinstance(prefix, str) and re.match(r"https?://[^/:?#]+[/:?#]", prefix) else ""
                else:
                    url = getattr(address, "value", "")
                if isinstance(url, str) and url.startswith(("http://", "https://")) and urlsplit(url).hostname not in ("localhost", "127.0.0.1", "::1"):
                    yield node, "fetch pinned inputs during preparation, before tests"
            if name in LISTENERS and isinstance(address, ast.Tuple) and len(address.elts) == 2:
                host, port = (getattr(item, "value", None) for item in address.elts)
                if host in ("127.0.0.1", "localhost", "::1", "", "0.0.0.0", "::") and isinstance(port, int) and port > 0:
                    yield node, "bind the test listener to port zero"
        if isinstance(node, ast.With):
            for item in node.items:
                if isinstance(item.optional_vars, ast.Name):
                    port = f"{item.optional_vars.id}.getsockname()[1]"
                    for statement in node.body:
                        if isinstance(statement, ast.Return) and statement.value and ast.unparse(statement.value) == port:
                            yield statement, "keep the socket bound until the listener takes over"


failed = False
for path in sorted((ROOT / "tests").rglob("*.py")):
    if path.name.startswith(("measure", "compare", "example", "probe_")):
        continue
    # Some test programs contain sample code in strings, including escapes of other languages.
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SyntaxWarning)
        tree = ast.parse(path.read_bytes(), filename=str(path))
    for node, message in mistakes(tree):
        print(f"{path.relative_to(ROOT)}:{node.lineno}: {message}", file=sys.stderr)
        failed = True
sys.exit(failed)
