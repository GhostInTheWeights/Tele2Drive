"""Checks what the drive needs and says where to get anything missing."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

VC_LINK = "https://aka.ms/vs/17/release/vc_redist.x64.exe"
PYTHON_LINK = "https://www.python.org/downloads/windows/"
REPO_LINK = "https://github.com/GhostInTheWeights/Tele2Drive"


def offer_vc_install(problems, ask=input, run=subprocess.run):
    """Offers to install the Visual C++ package. True if the installer succeeded."""
    if not any(VC_LINK in problem for problem in problems) or not shutil.which("winget"):
        return False
    answer = ask("The Microsoft Visual C++ Redistributable is missing. Install it now? [y/N] ")
    if answer.strip().lower() != "y":
        return False
    return run(["winget", "install", "--id", "Microsoft.VCRedist.2015+.x64",
                "-e", "--source", "winget"]).returncode == 0


def missing(tdlib, system32=None):
    """Returns one message per unmet requirement."""
    system32 = Path(system32 or Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32")
    problems = []
    if sys.maxsize <= 2 ** 32:
        problems.append(f"64-bit Python is needed (this one is 32-bit): {PYTHON_LINK}")
    if not all((system32 / dll).is_file()
               for dll in ("vcruntime140.dll", "vcruntime140_1.dll", "msvcp140.dll")):
        problems.append(f"Microsoft Visual C++ Redistributable (x64): {VC_LINK}")
    absent = [dll for dll in ("tdjson.dll", "libcrypto-3-x64.dll", "libssl-3-x64.dll", "libz.dll")
              if not (Path(tdlib) / dll).is_file()]
    if absent:
        problems.append(f"TDLib files ({', '.join(absent)}): download the project again from {REPO_LINK}")
    service = subprocess.run(["sc", "qc", "WebClient"], capture_output=True, text=True)
    if service.returncode or "DISABLED" in service.stdout:
        problems.append("The Windows 'WebClient' service is missing or disabled. Open services.msc "
                        "and set WebClient to Manual.")
    return problems
