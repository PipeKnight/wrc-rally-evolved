"""The check of recomplauncher.json with the website down, changed or answering nonsense. Without a network."""
import contextlib
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import types
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import check_schema as check  # noqa: E402

KNOWN, NEWER = (json.dumps({"$id": check.SITE, "properties": {"format": {}}, "title": title}).encode() for title in ("known", "newer"))


class Wrong(Exception):
    absolute_path, message = ("start", "arguments"), "is not\nallowed"


class Schema(unittest.TestCase):
    def run_with(self, site, github, fits=True):
        """The answers of both places (None: down); returns the exit code or message, the output, the schema that was used and the places asked."""
        asked, used, out = [], [], io.StringIO()

        def curl(command, **_):
            asked.append(command[-1])
            data = site if command[-1] == check.SITE else github
            return subprocess.CompletedProcess(command, 22 if data is None else 0, data or b"", b"error: 522" if data is None else b"")

        def validate(profile, schema):
            used.append(schema["title"])
            if not fits:
                raise Wrong
        module = types.SimpleNamespace(validate=validate, ValidationError=Wrong)
        with mock.patch.dict(sys.modules, jsonschema=module), mock.patch.object(check.subprocess, "run", curl), mock.patch.object(check.time, "sleep"), \
                mock.patch.object(check, "SHA256", hashlib.sha256(KNOWN).hexdigest()), contextlib.redirect_stdout(out):
            try:
                code = check.main()
            except SystemExit as stop:
                code = stop.code
        return code, out.getvalue(), used, asked

    def test_the_site_answers(self):
        code, out, used, asked = self.run_with(KNOWN, None)
        self.assertEqual((code, used, asked), (None, ["known"], [check.SITE]))
        self.assertNotIn("::", out)

    def test_the_site_has_a_newer_one(self):
        code, out, used, asked = self.run_with(NEWER, KNOWN)
        self.assertEqual((code, used, asked), (None, ["newer"], [check.SITE]))
        self.assertIn("::warning", out)

    def test_the_site_is_down(self):
        for site in (None, b"", b"<html>back soon</html>", b"[]", b"{}", b"null"):
            with self.subTest(site=site):
                code, out, used, asked = self.run_with(site, KNOWN)
                self.assertEqual((code, used, asked), (None, ["known"], [check.SITE] * check.TRIES + [check.KNOWN]))
                self.assertEqual(out.count("::warning"), 1)

    def test_a_wrong_profile_fails_with_every_answer(self):
        for site in (KNOWN, NEWER, None):
            with self.subTest(site=site):
                code, _, used, _ = self.run_with(site, KNOWN, fits=False)
                self.assertEqual((code, len(used)), ("::error file=recomplauncher.json::start/arguments: is not allowed", 1))

    def test_nothing_unchecked_passes(self):
        for github in (None, NEWER):  # GitHub down, or another file than the one that belongs to the hash
            with self.subTest(github=github):
                code, _, used, _ = self.run_with(None, github)
                self.assertTrue(code.startswith("::error"))
                self.assertFalse(used)


if __name__ == "__main__":
    unittest.main()
