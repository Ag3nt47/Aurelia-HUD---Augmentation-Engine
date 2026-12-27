"""She, as she is here, but thinking she is an old version, installed as a person does it: she finds the newest release on
GitHub, puts it in and comes back as that release. Two things are changed in the installed copy: its version, and how long nobody must
have been there (two minutes for ten, which a test of its own covers)."""

import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

HOME = Path(sys.argv[1])
OLD = "0.0.1"
HERE = Path(__file__).resolve().parents[2]
API = "https://api.github.com/repos/Ag3nt47/Aurelia-HUD---Augmentation-Engine/releases/latest"


def running(python: Path) -> list[str]:
    found = subprocess.run(["powershell", "-NoProfile", "-Command", "Get-CimInstance Win32_Process | ForEach-Object { \"$($_.ProcessId)|$($_.CommandLine)\" }"], capture_output=True, text=True).stdout
    return [line[:220] for line in found.splitlines() if "aurelia" in line and str(python.parent.parent).lower() in line.lower()]


def version(python: Path) -> str:
    return subprocess.run([str(python), "-c", "import aurelia; print(aurelia.__version__)"], capture_output=True, text=True, cwd=HOME).stdout.strip()


HOME.mkdir(parents=True, exist_ok=True)
subprocess.run([sys.executable, "-m", "venv", str(HOME / "venv")], check=True)
python = HOME / "venv" / "Scripts" / "python.exe"
subprocess.run([str(python), "-m", "pip", "install", "-q", f"{HERE}[assistant]"], check=True)
first = Path(subprocess.run([str(python), "-c", "import aurelia; print(aurelia.__file__)"], capture_output=True, text=True, cwd=HOME).stdout.strip())
ours = re.search(r'__version__ = "(.*?)"', first.read_text(encoding="utf-8"))[1]
first.write_text(first.read_text(encoding="utf-8").replace(ours, OLD), encoding="utf-8")
idle = first.parent / "hud" / "assistant.py"
text, changed = re.subn(r"(?m)^LEFT_S = [\d.]+", "LEFT_S = 120.0", idle.read_text(encoding="utf-8"))
assert changed == 1
idle.write_text(text, encoding="utf-8")


def released() -> str:
    head = {"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}"} if os.environ.get("GITHUB_TOKEN") else {}
    return json.load(urllib.request.urlopen(urllib.request.Request(API, headers=head), timeout=30))["tag_name"].lstrip("v")


newest = released()
if os.environ.get("GITHUB_REF") == "refs/heads/main":
    # the same push releases this version a few minutes from now: that one is the one to try
    for _ in range(40):
        if newest == ours:
            break
        time.sleep(12)
        newest = released()
print("update: installed", version(python), "and the newest is", newest, flush=True)
data = HOME / "data"
data.mkdir()
env = {**os.environ, "AURELIA_HOME": str(data), "LOCALAPPDATA": str(HOME / "local")}
log = open(HOME / "log", "wb")
subprocess.Popen([str(python), "-m", "aurelia.keeper", "--brain", "none", "--listen", "off", "--no-research", "--voice", "system", "--verbose"], env=env, stdout=log, stderr=log, cwd=HOME)
began, last, ok = time.monotonic(), "", False
while time.monotonic() - began < 780:
    time.sleep(3)
    folder = data / "update"
    state = f"files {sorted(p.name for p in folder.glob('*')) if folder.is_dir() else []}; version {version(python)}; running {len(running(python))}"
    if state != last:
        print(f"update: {time.monotonic() - began:4.0f} s  {state}", flush=True)
        last = state
    if version(python) == newest and running(python):
        time.sleep(25)
        ok = bool(running(python)) and version(python) == newest
        break
    if (folder / "failed").exists():
        print("update: the release did not come up and was taken back", flush=True)
        break
print("\n".join(running(python)))
for name in ("result.json", "start.log", "failed"):
    if (data / "update" / name).exists():
        print(f"--- {name}\n" + (data / "update" / name).read_text(errors="replace")[-3000:])
log.flush()
for path in (HOME / "log", data / "run-before.log", data / "last-run.log"):
    if path.exists():
        print(f"--- {path.name}\n" + path.read_text(errors="replace")[-3500:])
print("update:", "it went well" if ok else "IT DID NOT")
sys.exit(not ok)
