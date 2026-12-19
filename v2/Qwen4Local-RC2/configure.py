"""Expand a portable configuration next to this package. Never modify an existing installation."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import tempfile

ROOT = Path(__file__).resolve().parent
SWITCHER = "62aee6ede3e9c4dd4e479eca734e32f05656e2219c2267c07e1a774add428751"


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def expand(value, mapping):
    if isinstance(value,dict):
        return {k:expand(v,mapping) for k,v in value.items()}
    if isinstance(value,list):
        return [expand(v,mapping) for v in value]
    if isinstance(value,str) and value.startswith("@"):
        token,_,tail = value.partition("/")
        if token not in mapping or any(p in (".","..") for p in tail.split("/")) or "\\" in tail or ":" in tail:
            raise ValueError("unknown template")
        return str(mapping[token]/tail)
    return value


def configure(strata, assets, engine=None):
    rt = ROOT/"runtime"
    dest = rt/"bundle"
    if os.name!="nt" or " " in str(ROOT) or rt.resolve()!=rt or dest.exists() or dest.is_symlink():
        raise SystemExit("Use a new, space-free Windows folder. Existing runtime/bundle is never replaced.")
    for p in (strata, assets, engine):
        if p and (not p.is_absolute() or p.drive.startswith("\\") or not p.is_dir()
                  or p.resolve().is_relative_to(ROOT) or ROOT.is_relative_to(p.resolve())):
            raise SystemExit("Choose existing absolute local installation folders outside the package.")
    # Keep the installed spelling of validated roots, including relocated Windows junctions.
    roots = {"@STRATA":strata, "@DATA":assets,
             "@BASALT":ROOT/"artifacts/kit_20261216/vendor/basalt-v0.8.0-windows-x64"}
    if engine:
        roots["@ENGINE"]=engine
    else:
        roots["@ENGINE"]=roots["@STRATA"]/"components/shapes/q4_lite/engine/0.1.77-windows-x86_64-cuda-cuda13"
    source = ROOT/"templates"
    raw = (source/"qwen4_mode_switcher.py").read_bytes()
    if hashlib.sha256(raw).hexdigest()!=SWITCHER:
        raise SystemExit("Switcher integrity check failed. Preserve LF line endings.")
    reg = expand(read(source/"modes_registry.json"),roots)
    if len(reg["modes"])!=7:
        raise SystemExit("Missing profile")
    rt.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=rt) as work:
        stage = Path(work)/"bundle"
        (stage/"profiles").mkdir(parents=True)
        (stage/"qwen4_mode_switcher.py").write_bytes(raw)
        files = {"modes_registry.json":reg}
        for key,entry in reg["modes"].items():
            rel = entry["profile"]
            if not key.replace("_","").isalnum() or rel!="profiles/"+key+".json":
                raise ValueError("unexpected profile path")
            files[rel]=expand(read(source/rel),roots)
        for name,data in files.items():
            (stage/name).write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
        stage.rename(dest)
    print("Created",dest)
    print("This only writes paths. Verify the external engines, weights and tokenizer separately.")
    if os.environ.get("QW4_BASE"):
        print("QW4_BASE is set and takes precedence over this bundle.")


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--strata",required=True,type=Path)
    parser.add_argument("--assets",required=True,type=Path)
    parser.add_argument("--engine",type=Path)
    args=parser.parse_args()
    configure(args.strata,args.assets,args.engine)
