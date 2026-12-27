"""An older release, installed as a person does it, finds the newest one on GitHub, puts it in and comes back."""

import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

HOME = Path(sys.argv[1])
OLD = "0.3.0"
API = "https://api.github.com/repos/Ag3nt47/Aurelia-HUD---Augmentation-Engine/releases/latest"


def running(python: Path) -> list[str]:
    found = subprocess.run(["powershell", "-NoProfile", "-Command", "Get-CimInstance Win32_Process | ForEach-Object { \"$($_.ProcessId)|$($_.CommandLine)\" }"], capture_output=True, text=True).stdout
    return [line[:220] for line in found.splitlines() if "aurelia" in line and str(python.parent.parent).lower() in line.lower()]


def version(python: Path) -> str:
    return subprocess.run([str(python), "-c", "import aurelia; print(aurelia.__version__)"], capture_output=True, text=True, cwd=HOME).stdout.strip()


HOME.mkdir(parents=True, exist_ok=True)
subprocess.run([sys.executable, "-m", "venv", str(HOME / "venv")], check=True)
python = HOME / "venv" / "Scripts" / "python.exe"
wheel = f"https://github.com/Ag3nt47/Aurelia-HUD---Augmentation-Engine/releases/download/v{OLD}/aurelia_hud-{OLD}-py3-none-any.whl"
subprocess.run([str(python), "-m", "pip", "install", "-q", f"aurelia-hud[assistant] @ {wheel}"], check=True)
head = {"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}"} if os.environ.get("GITHUB_TOKEN") else {}
newest = json.load(urllib.request.urlopen(urllib.request.Request(API, headers=head)))["tag_name"].lstrip("v")
print("update: installed", version(python), "and the newest is", newest, flush=True)
data = HOME / "data"
data.mkdir()
env = {**os.environ, "AURELIA_HOME": str(data), "LOCALAPPDATA": str(HOME / "local")}
log = open(HOME / "log", "wb")
subprocess.Popen([str(HOME / "venv" / "Scripts" / "aurelia.exe"), "--brain", "none", "--listen", "off", "--no-research", "--voice", "system", "--verbose"], env=env, stdout=log, stderr=log, cwd=HOME)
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
print("\n".join(running(python)))
for name in ("result.json", "start.log", "failed"):
    if (data / "update" / name).exists():
        print(f"--- {name}\n" + (data / "update" / name).read_text(errors="replace")[-3000:])
log.flush()
print("--- the old one's log\n" + (HOME / "log").read_text(errors="replace")[-3000:])
print("update:", "it went well" if ok else "IT DID NOT")
sys.exit(not ok)
