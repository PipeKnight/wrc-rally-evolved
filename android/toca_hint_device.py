"""Verify the Android-only performance hint adapter, code segment and serial producer controls."""
import hashlib
import zipfile

from pilot_manifest import file_hash
from rig_report import save_audit
from toca_elf import Elf
from toca_hint import SRC,WINDOW
from toca_samples import executable


FILES={"toca_hint.hpp":"4f999490dd66c1a0e97b6131313ba09e682f56921c1fe8d2718070a79f14bb1a",
       "toca_hint.py":"1fbba0247e8421789a79bb2e080b6b4bd3e7a06cac16915332fa0f7f41a186eb",
       "test_toca_hint.cpp":"ac3f1e5d5acc76f22d0104d0add960aecf0d8220b8d7c90461fb531f795626d3",
       "toca_sound.py":"3b81055908d069cc12e9456fb80230e24114a249d001089b04431f7a83443914",
       "game.cpp":"df952d926dcbc8c860a53614af6a4de095f35fcdf5569612407d78bc6b591cb2",
       "pilot_rig.hpp":"a6d7985f60d8b3e303a2fc6d9e2a83e72ecb2b784ba2fbd30b62fca805263a92"}
API=("getManager","createSession","getPreferredUpdateRateNanos","reportActualWorkDuration","closeSession")
LINKED={"toca2":"acdd7baaffe21240f236a5d11495e0ecc4fa6f9597b74bb800901a94e6d0feca",
        "toca3":"ecb3c06b12f154fef00395352fbd38c7d666ba536a5740a19a5bd205dbc8e54b"}


def inspect(apk,game,digest):
    if file_hash(apk)!=digest or any(file_hash(SRC/name)!=sha for name,sha in FILES.items()):
        raise ValueError("different hint APK or adapter")
    with zipfile.ZipFile(apk) as z:
        native=z.read("lib/arm64-v8a/libpilot.so")
        dex=z.read("classes.dex")
    elf=Elf(native)
    imports={s.name for s in elf.symbols(elf.section(".dynsym")) if not s.section}
    if (b"tocaHint" not in dex or b"Invalid serial performance hint arm" not in dex or
            b"[hint-work]" not in native or b"[toca-hint]" not in native or b"[toca-group]" in native or
            any(native.count(b"APerformanceHint_"+api.encode()+b"\0")!=1 for api in API) or
            "dlsym" not in imports or any(s.startswith("APerformanceHint_") for s in imports) or
            b"libandroid.so\0" not in elf.bytes(elf.section(".dynstr"))):
        raise ValueError("different hint instrumentation or static API dependency")
    checkpoint,first,last,hz=WINDOW[game]
    return dict(apk=digest,game=game,native=hashlib.sha256(native).hexdigest(),segment=executable(native),
                sources=FILES,first=first,fields=last-checkpoint,target_ns=10**9//hz-10**6,api=list(API))


def clearance(stage,minute):
    from sound_audit import HINT_APKS
    import toca_split
    game=minute.game
    if minute.grid or minute.window!=WINDOW[game]: raise ValueError("wrong producer hint route")
    digest=HINT_APKS[game]
    folder=SRC.parents[1]/("toca-race-driver-"+game[-1])/"local/android/private-controls"/digest[:12]
    data=inspect(folder/(game+"-ordered.apk"),game,digest)
    data["geometry"]=toca_split.clearance(stage,minute)
    path=folder/"linked-hint-v1.json"
    save_audit(path,data)
    if file_hash(path)!=LINKED[game]: raise ValueError("unmatched hint adapter")
    return dict(linked=file_hash(path),geometry=data["geometry"],target_ns=data["target_ns"])
