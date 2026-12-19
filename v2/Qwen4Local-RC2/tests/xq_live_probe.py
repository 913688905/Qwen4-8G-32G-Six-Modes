"""Hidden, model-free renderer smoke test. No application or character is started."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
import xq_live as live

if __name__=="__main__":
    p=live.Live("girl",0,0,probe=True)
    try:
        p.child.join(16)
        print("renderer state",p.state[live.STATE],"exit",p.child.exitcode)
        assert p.child.exitcode==0 and p.state[live.STATE]==live.ACTIVE
    finally:
        p.close()
