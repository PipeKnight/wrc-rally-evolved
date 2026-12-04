import importlib.util
import tempfile
import unittest
from pathlib import Path


spec = importlib.util.spec_from_file_location("inspect_disc", Path(__file__).with_name("Inspect-Disc.py"))
disc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(disc)


class RunnerSlotTests(unittest.TestCase):
    def setUp(self):
        space = tempfile.TemporaryDirectory()
        self.addCleanup(space.cleanup)
        self.backend = Path(space.name)
        self.identity = {"serial": "SCES-53247", "program": "SCES_532.47", "version": "1.01"}

    def save_boot_file(self, slot, elf):
        directory = self.backend / "games" / slot / "disc"
        directory.mkdir(parents=True)
        (directory / self.identity["program"]).write_bytes(elf)

    def test_exact_executable_is_reused_across_revisions(self):
        first = disc.runner_slot(self.backend, self.identity, b"boot code A")
        self.save_boot_file(first, b"boot code A")
        rerelease = {**self.identity, "version": "2.00"}
        self.assertEqual(disc.runner_slot(self.backend, rerelease, b"boot code A"), first)

    def test_different_executable_gets_a_new_slot(self):
        first = "wrc-sces-53247-0001"
        self.save_boot_file(first, b"boot code A")
        self.assertEqual(disc.runner_slot(self.backend, self.identity, b"boot code B"), "wrc-sces-53247-0002")

    def test_existing_build_without_boot_file_is_not_reused(self):
        (self.backend / "build" / "native-wrc-sces-53247-0001").mkdir(parents=True)
        self.assertEqual(disc.runner_slot(self.backend, self.identity, b"boot code A"), "wrc-sces-53247-0002")

    def test_legacy_cache_is_reused_only_for_an_exact_match(self):
        legacy = "wrc-sces-53247-legacy"
        self.save_boot_file(legacy, b"boot code A")
        self.assertEqual(disc.runner_slot(self.backend, self.identity, b"boot code A"), legacy)
        self.assertEqual(disc.runner_slot(self.backend, self.identity, b"boot code B"), "wrc-sces-53247-0001")


if __name__ == "__main__":
    unittest.main()
