"""The player's scripts have to work with Python 3.9, which Apple delivers. This looks at their source only; GitHub also runs them with that Python."""
import ast
from pathlib import Path
import unittest

FILES = [Path(__file__).parent / name for name in ("Inspect-Disc.py", "Warm-Stage.py", "Warm-Card.py", "Vector-Programs.py", "Tidy-Build.py")]  # as scripts/Package-Linux.sh packs them


def newer(source):
    """What in this source needs Python 3.10 or newer, of the things that the setup has used or is likely to use"""
    found = []
    for node in ast.walk(ast.parse(source, feature_version=(3, 9))):  # match and the like end here
        if not isinstance(node, ast.Call):
            continue
        name = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
        words = {word.arg for word in node.keywords}
        if ("ignore_cleanup_errors" in words or name in ("format_exception", "format_exception_only", "print_exception") and len(node.args) + len(words) < 2
                or name == "zip" and "strict" in words or name == "write_text" and "newline" in words or name == "dataclass" and words & {"slots", "kw_only"}
                or name in ("pairwise", "file_digest", "bit_count", "hardlink_to", "batched")):
            found.append(f"line {node.lineno}: {name}")
    return found


class Python39(unittest.TestCase):
    def test_the_players_scripts(self):
        self.assertGreater(len(FILES), 4)
        for file in FILES:
            with self.subTest(file.name):
                self.assertEqual(newer(file.read_text(encoding="utf-8-sig")), [])

    def test_this_test_sees_what_it_looks_for(self):
        for line in ("TemporaryDirectory(dir=x, ignore_cleanup_errors=True)", "traceback.format_exception(error)", "zip(a, b, strict=True)", "p.write_text('x', newline='')"):
            self.assertEqual(len(newer(line)), 1, line)
        for line in ("traceback.format_exception(type(e), e, e.__traceback__)", "path.resolve(strict=True)", "TemporaryDirectory(dir=x)"):
            self.assertEqual(newer(line), [], line)
        with self.assertRaises(SyntaxError):
            newer("match x:\n    case 1: pass")


if __name__ == "__main__":
    unittest.main()
