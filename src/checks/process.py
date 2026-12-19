"""Only launch known local tools using argv. Never invoke a shell."""

import os
import shutil
import subprocess  # nosec B404 - required for local git, Ruff and Docker tools
import sys

PIPE = subprocess.PIPE
STDOUT = subprocess.STDOUT
TimeoutExpired = subprocess.TimeoutExpired


def run(argv, **options):
    program, *args = argv
    if program == sys.executable and args[:2] == ["-m", "ruff"]:
        binary = program
    elif (
        program == "git"
        and len(args) >= 3
        and args[0] == "-C"
        and args[2] in {"fetch", "archive", "apply"}
    ) or (program == "docker" and args[0] in {"run", "rm"}):
        paths = os.pathsep.join(p for p in os.get_exec_path() if os.path.isabs(p))
        binary = shutil.which(program, path=paths) if paths else None
        if not binary or not os.path.isabs(binary):
            raise FileNotFoundError(program)
    else:
        raise ValueError("Unsupported local command")
    return subprocess.run([binary, *args], shell=False, **options)  # nosec B603 - validated tool and argument list
