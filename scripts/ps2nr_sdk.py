"""Reproduce the game SDK from a local checkout of PipeKnight/ps2nr."""
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

GAME = "wrc-rally-evolved"
REV = "4814ac0986bfa44f2387a50639f03c59c9d61b11"
SHA256 = "c50ff722b0a6b61b921b216cf4ef4073cd0ecdd56b85b740c84486452027757d"
ROOT = Path(__file__).resolve().parents[1]
NAME = f"ps2-native-recomp-{REV}"


def obtain(path):
    path = Path(path).resolve()
    if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == SHA256:
        return path
    bundle = ROOT / "ps2nr-sdk.zip"
    if bundle.is_file():
        if hashlib.sha256(bundle.read_bytes()).hexdigest() != SHA256:
            raise RuntimeError("Bundled ps2nr SDK verification failed")
        return bundle
    src = Path(os.environ.get("PIPEKNIGHT_PS2_SOURCE", ROOT.parent / "ps2nr")).resolve()
    if not (src / ".git").exists():
        raise RuntimeError("Clone PipeKnight/ps2nr beside the game or set PIPEKNIGHT_PS2_SOURCE")
    # Execute the pinned exporter even when the working tree is ahead.
    code = subprocess.check_output(["git", "-C", src, "show", REV + ":scripts/export_backend.py"], stdin=subprocess.DEVNULL)
    subprocess.run([sys.executable, "-I", "-c",
                    "__file__='scripts/export_backend.py';exec(compile(" + repr(code) +
                    ",__file__,'exec'))", GAME, REV, path, "--sha256", SHA256], cwd=src, check=True)
    if hashlib.sha256(path.read_bytes()).hexdigest() != SHA256:
        raise RuntimeError("ps2nr archive verification failed")
    return path


def prepare(folder):
    folder = Path(folder)
    destination = folder / NAME
    marker = destination / "PIPEKNIGHT"
    if destination.exists():
        if marker.read_text().splitlines() != [GAME, REV]:
            raise RuntimeError(f"Unexpected backend in {destination}")
        return destination
    folder.mkdir(parents=True, exist_ok=True)
    archive = obtain(folder / (NAME + ".zip"))
    with tempfile.TemporaryDirectory(dir=folder) as temp, zipfile.ZipFile(archive) as z:
        z.extractall(temp)
        source = Path(temp) / NAME
        for script in source.rglob("*.sh"):
            script.chmod(0o755)
        source.rename(destination)
    return destination


if __name__ == "__main__":
    print(obtain(sys.argv[1] if len(sys.argv) > 1 else ROOT / "local/setup" / (NAME + ".zip")))
