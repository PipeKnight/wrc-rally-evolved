"""Windows duplicates inherited stdin when a child redirects its output."""
import ast
from pathlib import Path
import unittest


def unprotected(text):
    tree = ast.parse(text)
    modules, names = set(), {}
    guarded = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(a.asname or a.name for a in node.names if a.name == "subprocess")
        if isinstance(node, ast.ImportFrom) and node.module == "subprocess":
            names.update({a.asname or a.name: a.name for a in node.names})
        if isinstance(node, ast.FunctionDef) and node.name == "started":
            for line in node.body:
                if isinstance(line, ast.Expr) and ast.unparse(line) == "options.setdefault('stdin', subprocess.DEVNULL)":
                    guarded.update(n for n in ast.walk(node) if isinstance(n, ast.Call) and n.lineno > line.lineno
                                   and any(k.arg is None and ast.unparse(k.value) == "options" for k in n.keywords))
    for call in ast.walk(tree):
        if not isinstance(call, ast.Call):
            continue
        fn = call.func
        kind = names.get(getattr(fn, "id", None))
        if isinstance(fn, ast.Attribute) and getattr(fn.value, "id", None) in modules:
            kind = fn.attr
        if kind not in {"Popen", "call", "run", "check_call", "check_output"}:
            continue
        keys = {item.arg for item in call.keywords}
        if keys & {"stdin", "input"} or call in guarded:
            continue
        if kind == "check_output" or keys & {None, "stdout", "stderr", "capture_output"}:
            yield call.lineno


class PlayerInput(unittest.TestCase):
    def test_redirected_starts(self):
        root = Path(__file__).resolve().parents[1]
        for path in PLAYER_FILES:
            with self.subTest(path=path):
                self.assertEqual(list(unprotected((root / path).read_text(encoding="utf-8-sig"))), [])

    def test_probes_and_forwarding(self):
        sample = """import subprocess as sp
from subprocess import check_output as output
sp.Popen(cmd, **options)
output(cmd)
sp.run(cmd, capture_output=True)
sp.run(cmd, stdout=log, input=data)
sp.check_call(cmd, stdin=sp.DEVNULL, stderr=log)
"""
        self.assertEqual(list(unprotected(sample)), [3, 4, 5])


PLAYER_FILES = (
    "scripts/Run-PreparedWindows.py",
    "scripts/Vector-Programs.py",
    "scripts/Warm-Card.py",
    "scripts/Warm-Stage.py",
    "scripts/ps2nr_sdk.py",
)

if __name__ == "__main__":
    unittest.main()
