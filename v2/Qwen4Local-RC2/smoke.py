"""No weights, no real inference. Real Windows loopback HTTP, fake model, mock search and mock cloud."""
import os
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parent
sys.path[:0]=[str(ROOT/"src"),str(ROOT),str(ROOT/"tests")]


def main():
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)
        os.environ["QW4_BASE"]=tmp
        modes={k:dict(engine="strata",profile="fake.json") for k in ("1_std_strata","3_ext_strata")}
        (path/"modes_registry.json").write_text(json.dumps(dict(strata_terminal_root=tmp,modes=modes)))
        (path/"fake.json").write_text(json.dumps(dict(args=["--kv","int8"],env={},user_defaults={})))
        with patch("profiles.enable_vision",side_effect=lambda cfg,**kw:cfg), \
             patch("contract.ObservationCount.version",return_value=(path,())):
            suite = unittest.defaultTestLoader.loadTestsFromNames(
                ["test_xiaoqian_backend","test_xiaoqian_cloud","test_xiaoqian_cloud_api","test_xq_shell","test_xq_live_input","test_xq_identity"])
            result=unittest.TextTestRunner(verbosity=2).run(suite)
            return 0 if result.testsRun>=50 and result.wasSuccessful() and not result.skipped else 1


if __name__=="__main__":
    sys.exit(main())
