"""Reject fixed loopback listeners and returning the port of a socket closed on return."""

import ast
import sys
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LISTENERS = {"bind", "create_server", "TCPServer", "ThreadingTCPServer", "HTTPServer", "ThreadingHTTPServer"}


def mistakes(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and node.args:
            name = getattr(node.func, "attr", None) or getattr(node.func, "id", None)
            address = node.args[0]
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
    # Some test programs contain sample code in strings, including escapes of other languages.
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SyntaxWarning)
        tree = ast.parse(path.read_bytes(), filename=str(path))
    for node, message in mistakes(tree):
        print(f"{path.relative_to(ROOT)}:{node.lineno}: {message}", file=sys.stderr)
        failed = True
sys.exit(failed)
