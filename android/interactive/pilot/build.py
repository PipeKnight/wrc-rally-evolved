"""Build the TEST app of the acceptance races around the unchanged libdriver.so of an APK.
Usage: build.py REPO CANDIDATE.apk ENGINE_INCLUDE OUT.apk      REPO is a TOCA repository or a folder of ../../games, ENGINE_INCLUDE the runtime's include folder.
Set ANDROID_HOME, JAVA_HOME, ANDROID_JAR (platform 35) and ANDROID_NDK_HOME. The key is made anew for every build: a TEST app is never updated."""
import hashlib, os, re, secrets, shutil, subprocess, sys, tempfile, zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
repo, candidate, include, out = (Path(p).resolve() for p in sys.argv[1:])
own, exe = repo if (repo / "game.hpp").is_file() else repo / "android", ".exe" if os.name == "nt" else ""
android = HERE.parent.parent / "app" if own == repo else own              # the sources; game.env lies with the game
tools = sorted((Path(os.environ["ANDROID_HOME"]) / "build-tools").iterdir())[0]
java = Path(os.environ["JAVA_HOME"]) / "bin"
llvm = next((Path(os.environ["ANDROID_NDK_HOME"]) / "toolchains/llvm/prebuilt").iterdir()) / "bin"
jar = os.environ["ANDROID_JAR"]
game = dict(re.findall(r"^(\w+)='?([^'\n]*)'?$", (own / "game.env").read_text().replace("\r", ""), re.M))
DRIVER = "lib/arm64-v8a/libdriver.so"


def run(*command, cwd):
    subprocess.run([str(c) for c in command], check=True, cwd=cwd, stdout=subprocess.DEVNULL)


with tempfile.TemporaryDirectory() as temporary:
    work = Path(temporary)
    with zipfile.ZipFile(candidate) as z:
        driver = z.read(DRIVER)
        notice, icon = z.read("assets/NOTICE.txt"), z.read("res/mipmap-nodpi-v4/driver.png")
    (work / "libdriver.so").write_bytes(driver)
    (work / "icon.png").write_bytes(icon)
    for folder in ("res/mipmap-nodpi", "classes", "dex", "assets"):
        (work / folder).mkdir(parents=True)
    (work / "assets/NOTICE.txt").write_bytes(notice)
    run(llvm / f"clang++{exe}", "--target=aarch64-linux-android28", "-std=c++20", "-O2", "-fPIC", "-shared", "-static-libstdc++",
        f"-Wl,-z,max-page-size=16384,-z,defs,-s,-soname,libpilot.so,--version-script={(HERE / 'exports.map').as_posix()}",
        "-I", include, HERE / "pilot.cpp", "libdriver.so", "-llog", "-ldl", "-o", "libpilot.so", cwd=work)
    run(java / f"java{exe}", "-Djava.awt.headless=true", HERE.parent / "bench/TestIcon.java", "icon.png", "res/mipmap-nodpi/driver.png", cwd=work)
    (work / "BuildDisc.java").write_text(f'''package org.pipeknight.mobile;
final class BuildDisc {{
    static final String ABOUT = "TEST: the acceptance races", VERSION = "TEST around libdriver {hashlib.sha256(driver).hexdigest()[:12]}", SHA = "{game['elf_sha']}";
    static final String MODE = "TEST", ID = "{game['boot']}";       // older start screens
    static final boolean BENCH = true, HALF = {game['half']};
}}''')
    run(java / f"javac{exe}", "-nowarn", "--release", "11", "-encoding", "UTF-8", "-classpath", jar, "-d", "classes", android / "Driver.java",
        *android.glob("Discs.java"), *android.glob("NewCard.java"),       # its packed card is left out here, so a test starts with a blank card unless it brings one
        HERE.parent.parent / "touch/TouchView.java", HERE / "Pilot.java", "BuildDisc.java", cwd=work)
    run(java / f"java{exe}", "-cp", tools / "lib/d8.jar", "com.android.tools.r8.D8", "--lib", jar, "--min-api", "28", "--output", "dex",
        *sorted((work / "classes").rglob("*.class")), cwd=work)
    manifest = (android / "package.sh").read_text(encoding="utf-8").replace("\r", "").split("cat >AndroidManifest.xml <<EOF\n", 1)[1].split("\nEOF\n", 1)[0]
    package = game["package"] + ".bench"
    for name, value in (("$package", package), ("$number", "0-TEST"), ("0.1.0-$flavor", "0-TEST"), ("$code", "1"), ("$label", "TEST " + game["title"])):
        manifest = manifest.replace(name, value)
    manifest = manifest.replace("<application ", '<application android:name="org.pipeknight.mobile.Pilot" ', 1)
    if "$" in manifest: raise ValueError("a value is missing in the manifest")
    (work / "AndroidManifest.xml").write_text(manifest, encoding="utf-8")
    run(tools / f"aapt2{exe}", "compile", "--no-crunch", "--dir", "res", "-o", "resources.zip", cwd=work)
    run(tools / f"aapt2{exe}", "link", "-I", jar, "--manifest", "AndroidManifest.xml", "-A", "assets", "-o", "base.apk", "resources.zip", cwd=work)
    with zipfile.ZipFile(work / "base.apk", "a") as z:
        z.write(work / "dex/classes.dex", "classes.dex")
        for name in ("libdriver.so", "libpilot.so"): z.write(work / name, "lib/arm64-v8a/" + name)
    run(tools / f"zipalign{exe}", "-P", "16", "-f", "4", "base.apk", "aligned.apk", cwd=work)
    word = secrets.token_hex(16)
    (work / "word").write_text(word)
    run(java / f"keytool{exe}", "-genkeypair", "-keystore", "key.p12", "-storetype", "PKCS12", "-alias", "test", "-keyalg", "RSA", "-keysize", "2048", "-validity", "90",
        "-storepass:file", "word", "-dname", "CN=TEST", cwd=work)
    run(java / f"java{exe}", "-jar", tools / "lib/apksigner.jar", "sign", "--ks", "key.p12", "--ks-pass", "file:word", "--v1-signing-enabled", "false",
        "--v4-signing-enabled", "false", "--out", "test.apk", "aligned.apk", cwd=work)
    with zipfile.ZipFile(work / "test.apk") as z:
        if z.read(DRIVER) != driver: raise ValueError("libdriver.so changed")
    out.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(work / "test.apk", out)
digest = lambda data: hashlib.sha256(data).hexdigest()
print(f"candidate {digest(candidate.read_bytes())}\nTEST app  {digest(out.read_bytes())}  {package}\nthe same libdriver.so in both: {digest(driver)}")
