"""Windows PowerShell loads its modules by name before the first command of the script that runs at every start: no start looks through all others."""
import re
import unittest
from pathlib import Path

COMMAND = re.compile(r"\b(?:Add|Convert\w*|Copy|ForEach|Get|Import|Join|Measure|Move|New|Out|Remove|Resolve|Select|Set|Sort|Split|Start|Test|Where|Write)-[A-Z][A-Za-z]+")


def commands(script):
    """The commands in their order, without comments."""
    return [m[0] for line in script.splitlines() for m in COMMAND.finditer(re.sub(r"(^|\s)#.*", "", line))]


class ModuleNameTests(unittest.TestCase):
    def test_the_modules_are_loaded_before_the_first_command(self):
        script = (Path(__file__).parent / "Run-Windows.ps1").read_text(encoding="utf-8-sig")
        line = "\nImport-Module Microsoft.PowerShell.Management, Microsoft.PowerShell.Utility\n"
        self.assertEqual(script.count(line), 1)
        self.assertEqual(commands(script)[0], "Import-Module")
        self.assertNotEqual(commands(script.replace(line, "\n"))[0], "Import-Module")  # the test sees its absence


if __name__ == "__main__":
    unittest.main()
