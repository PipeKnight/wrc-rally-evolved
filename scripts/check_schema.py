"""Check recomplauncher.json against RecompLauncher's schema, also while the launcher's website is down.

Asks the website a few times. If it does not answer, the same file comes from the launcher's own repository on GitHub, at the commit below and only with the hash
below. A wrong recomplauncher.json fails either way; the website alone never does. If it has another schema by now, that one counts, and a warning says so.

The schema itself is not kept here: it is part of RecompLauncher (GPL-3.0), and this project has another licence. Needs curl and the jsonschema module."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time

SITE = "https://recomplauncher.com/schema/recomplauncher.json"
COMMIT, DATE = "6fb63cf073da0e85139640dc64925b0e168d6b5b", "2026-12-30"  # to renew: this commit, its date and the file's SHA-256
KNOWN = f"https://raw.githubusercontent.com/elripalda/RecompLauncher/{COMMIT}/docs/recomplauncher.schema.json"
SHA256 = "14593fa8aa1c8bb13a4a6347620ff6d60d6ed94e760b66c2f4c207214ad23255"
TRIES, PAUSE, LIMIT = 3, 5, 20
PROFILE = Path(__file__).resolve().parents[1] / "recomplauncher.json"


def warn(text):
    print(f"::warning title=RecompLauncher schema::{text}", flush=True)


def fetch(url, good):
    """The file's bytes, or None. A page that says "down for maintenance" with code 200 is not GOOD either."""
    for left in range(TRIES - 1, -1, -1):
        done = subprocess.run(["curl", "-fsSL", "--max-time", str(LIMIT), url], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if not done.returncode and good(done.stdout):
            return done.stdout
        print(f"{url}: {done.stderr.decode(errors='replace').strip() or 'not the schema'}", flush=True)
        if left:
            time.sleep(PAUSE)
    return None


def is_schema(data):
    try:
        found = json.loads(data)
        return found["$id"] == SITE and bool(found["properties"])
    except (ValueError, TypeError, KeyError):
        return False


def is_known(data):
    return hashlib.sha256(data).hexdigest() == SHA256


def schema():
    data = fetch(SITE, is_schema)
    if data is None:
        warn(f"recomplauncher.com did not give its schema in {TRIES} tries. recomplauncher.json is checked against the one of {DATE} from GitHub.")
        data = fetch(KNOWN, is_known)
        if data is None:
            sys.exit(f"::error title=RecompLauncher schema::Neither recomplauncher.com nor GitHub gave the schema. recomplauncher.json is NOT checked. {KNOWN}")
    elif not is_known(data):
        warn(f"recomplauncher.com has another schema than on {DATE}, SHA-256 {hashlib.sha256(data).hexdigest()}. recomplauncher.json is checked against the new one.")
    return json.loads(data)


def main():
    import jsonschema
    try:
        jsonschema.validate(json.loads(PROFILE.read_text(encoding="utf-8")), schema())
    except jsonschema.ValidationError as wrong:
        sys.exit(f"::error file=recomplauncher.json::{'/'.join(map(str, wrong.absolute_path)) or 'the whole file'}: {' '.join(wrong.message.split())[:600]}")
    print("recomplauncher.json fits the schema")


if __name__ == "__main__":
    argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter).parse_args()
    main()
