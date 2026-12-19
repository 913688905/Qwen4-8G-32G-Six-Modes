"""Run the private Strata service with console-free Windows helper probes."""
import os
from pathlib import Path
import runpy
import subprocess
import sys


def service_command(cmd):
    index = cmd.index("-m")
    if index < 1 or list(cmd[index:index+2]) != ["-m", "serve.server"]:
        raise ValueError("unexpected Strata service command")
    return [*cmd[:index], str(Path(__file__).resolve()), *cmd[index+2:]]


def main():
    # This interpreter belongs to one private Job. Keep the installed server,
    # Popen type, env, stdio pipes, argv and process lifetime management intact.
    run = subprocess.run
    def quiet_run(*args, **kw):
        flags = kw.get("creationflags", 0)
        if not flags & (subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_CONSOLE):
            kw["creationflags"] = flags | subprocess.CREATE_NO_WINDOW
        return run(*args, **kw)

    src = Path(__file__).resolve().parent
    if sys.path and Path(sys.path[0]).resolve() == src:
        sys.path.pop(0)
    sys.path.insert(0, os.getcwd())
    subprocess.run = quiet_run
    try:
        runpy.run_module("serve.server", run_name="__main__", alter_sys=True)
    finally:
        subprocess.run = run


if __name__ == "__main__":
    main()
