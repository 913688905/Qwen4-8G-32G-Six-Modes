"""Pinned local Basalt engines. The runtime never trusts the benchmark version environment."""
import hashlib
import json

from paths import ART, REG, read
from resources import Busy

KIT = ART / "kit_20261216"
RUNTIME_VERSION = "0.8.0"
BMANIFESTS = {
    "0.7.3":"5facccfd8fdd592b9adb15d48c34581e4570c6e020a0e4ce3fa0204fee2abe1d",
    "0.8.0":"74c2eb8c5221590c33018c8f2e6b1412083e7d765098285e74aa224e1c09aa9e",
}


def verified_registry(version=RUNTIME_VERSION, expected=None):
    if version not in BMANIFESTS or expected not in (None, BMANIFESTS[version]):
        raise Busy("unknown Basalt release")
    expected = BMANIFESTS[version]
    root=KIT/"vendor"/f"basalt-v{version}-windows-x64"
    files=read(root.parent/(version+".files.json"))
    digest=hashlib.sha256(json.dumps(files,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
    if (root.resolve()!=root or digest!=expected
            or {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}!=set(files)):
        raise Busy("release tree drift")
    for name,sha in files.items():
        item=root/name
        if item.resolve()!=item or hashlib.sha256(item.read_bytes()).hexdigest()!=sha:
            raise Busy("release file drift")
    reg=dict(REG,basalt_root=str(root),basalt_exe=str(root/"bin/basalt.exe"))
    if version=="0.8.0":
        py=root.parent/"py080"/"Scripts"/"python.exe"
        if (py.resolve()!=py or hashlib.sha256(py.read_bytes()).hexdigest()!=
                "97e3805ca87a66e5727163905523d45d7bd41e8d26ccd939d3c29ee92c78789e"):
            raise Busy("unverified Basalt interpreter")
        reg["basalt_python"]=str(py)
    return reg
