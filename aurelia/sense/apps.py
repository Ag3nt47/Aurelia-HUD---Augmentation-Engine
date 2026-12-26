"""What this computer knows about an app: who made it, its version, when it was installed, updated and last used, and whether its signature holds.

Windows keeps this in the registry, the program file and its signature. Everything stays on this computer.
"""

from __future__ import annotations

import base64
import json
import os
import re
import subprocess
import sys
import threading
import time
from typing import Any, Optional

_lock = threading.Lock()
_all: tuple[float, dict[str, dict[str, Any]]] = (0.0, {})

# One question for everything, in PowerShell: the shortcuts, the installed list, Store apps, and the last use.
_LIST = r"""
$ErrorActionPreference='SilentlyContinue'; [Console]::OutputEncoding=[Text.Encoding]::UTF8
$out=@{links=@();apps=@();store=@();used=@()}
$sh=New-Object -ComObject WScript.Shell
$dirs=@("$env:ProgramData\Microsoft\Windows\Start Menu","$env:APPDATA\Microsoft\Windows\Start Menu","$env:PUBLIC\Desktop",[Environment]::GetFolderPath('Desktop'),"$env:APPDATA\Microsoft\Internet Explorer\Quick Launch\User Pinned\TaskBar")
foreach($f in Get-ChildItem -LiteralPath $dirs -Recurse -Filter *.lnk){$l=$sh.CreateShortcut($f.FullName); if($l.TargetPath){$out.links+=@{name=$f.BaseName;target=$l.TargetPath}}}
foreach($k in 'HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*','HKLM:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*','HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*'){
 foreach($a in Get-ItemProperty $k){if($a.DisplayName -and -not $a.SystemComponent){$out.apps+=@{name="$($a.DisplayName)";publisher="$($a.Publisher)";version="$($a.DisplayVersion)";installed="$($a.InstallDate)";place="$($a.InstallLocation)";icon="$($a.DisplayIcon)";size=[long]$a.EstimatedSize;site="$($a.URLInfoAbout)"}}}}
foreach($p in Get-AppxPackage){$out.store+=@{name=$p.Name;publisher=($p.Publisher -replace '^CN=([^,]+).*','$1');version="$($p.Version)";place=$p.InstallLocation;signed="$($p.SignatureKind)"}}
ConvertTo-Json $out -Depth 4 -Compress
"""
_ONE = r"""
$ErrorActionPreference='SilentlyContinue'; [Console]::OutputEncoding=[Text.Encoding]::UTF8
$p=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('@@')); $f=Get-Item -LiteralPath $p; $s=Get-AuthenticodeSignature -LiteralPath $p; $v=$f.VersionInfo
$run=Get-Process | Where-Object {$_.Path -eq $p}
ConvertTo-Json -Compress @{path=$p;made=$f.CreationTime.ToString('yyyy-MM-dd');changed=$f.LastWriteTime.ToString('yyyy-MM-dd');version="$($v.ProductVersion)";product="$($v.ProductName)";company="$($v.CompanyName)";what="$($v.FileDescription)";signed="$($s.Status)";signer=($s.SignerCertificate.Subject -replace '^.*?CN="?([^",]+).*','$1');running=@($run).Count;memory=[long](($run|Measure-Object WorkingSet64 -Sum).Sum)}
"""


def _ask(script: str, seconds: float) -> Any:
    done = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", base64.b64encode(script.encode("utf-16-le")).decode()],
                          capture_output=True, timeout=seconds, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), stdin=subprocess.DEVNULL)
    return json.loads(done.stdout.decode("utf-8", "replace") or "{}")


def _plain(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", re.sub(r"\s*(\(.*?\)|- \d+ running windows?|pinned|\d+(\.\d+)+)", "", name.lower()))


def last_used() -> dict[str, float]:
    """When each program was last started from the Start menu, the taskbar or Explorer, as Windows notes it (UserAssist)."""
    out: dict[str, float] = {}
    if sys.platform != "win32":
        return out
    import codecs
    import struct
    import winreg
    base = r"Software\Microsoft\Windows\CurrentVersion\Explorer\UserAssist"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, base) as top:
            for n in range(winreg.QueryInfoKey(top)[0]):
                with winreg.OpenKey(top, winreg.EnumKey(top, n) + r"\Count") as counts:
                    for m in range(winreg.QueryInfoKey(counts)[1]):
                        name, data, _ = winreg.EnumValue(counts, m)
                        if isinstance(data, bytes) and len(data) >= 68:
                            at = struct.unpack_from("<Q", data, 60)[0] / 1e7 - 11644473600
                            if at > 0:
                                key = os.path.basename(codecs.decode(name, "rot13").replace("\\", "/")).lower()
                                out[key] = max(at, out.get(key, 0.0))
    except OSError:
        pass
    return out


def installed() -> dict[str, dict[str, Any]]:
    """Every app by its plain name. Asked anew after ten minutes."""
    global _all
    with _lock:
        if _all[1] and time.monotonic() - _all[0] < 600:
            return _all[1]
        if sys.platform != "win32":
            return {}
        try:
            got = _ask(_LIST, 40)
        except (OSError, ValueError, subprocess.SubprocessError):
            return {}
        return remember(got)


def remember(got: dict[str, Any]) -> dict[str, dict[str, Any]]:
    global _all
    out: dict[str, dict[str, Any]] = {}
    for app in got.get("store") or []:
        out[_plain(app["name"].rsplit(".", 1)[-1])] = {**app, "store": True}
    for app in got.get("apps") or []:
        out[_plain(app["name"])] = app
    for link in got.get("links") or []:
        known = out.get(_plain(link["name"])) or next((a for a in out.values() if a.get("place") and link["target"].lower().startswith(a["place"].lower().rstrip("\\") + "\\")), {})
        out[_plain(link["name"])] = {**known, "shown": link["name"], "target": link["target"]}
    _all = (time.monotonic(), out)
    return out


def _date(raw: str) -> str:
    return f"{raw[:4]}-{raw[4:6]}-{raw[6:8]}" if re.fullmatch(r"\d{8}", raw or "") else ""


def _part_of_windows(name: str) -> Optional[dict[str, str]]:
    """What is on the desktop and the taskbar, and is no app."""
    if name.startswith("Clock ") and re.search(r"\d:\d\d", name):
        now = time.localtime()
        return {"App": "clock", "Now": time.strftime("%H:%M on %A", now), "Date": f"{now.tm_mday} {time.strftime('%B %Y', now)}", "Week": time.strftime("%V", now), "Time zone": time.strftime("%Z", now)}
    if name == "Recycle Bin" and sys.platform == "win32":
        import ctypes

        class Info(ctypes.Structure):
            _fields_ = [("cbSize", ctypes.c_uint32), ("size", ctypes.c_int64), ("count", ctypes.c_int64)]
        info = Info(cbSize=ctypes.sizeof(Info))
        if ctypes.windll.shell32.SHQueryRecycleBinW(None, ctypes.byref(info)) == 0:
            return {"App": name, "Holds": f"{info.count} thing{'s' if info.count != 1 else ''}, {info.size / 1e6:.1f} MB" if info.count else "nothing", "What it is": "Deleted files wait here until it is emptied"}
    return None


def about(name: str, path: str = "") -> Optional[dict[str, str]]:
    """The rows about one app, or None when it is not one that is installed here."""
    if own := _part_of_windows(name):
        return own
    key = _plain(name)
    if len(key) < 2:
        return None
    apps = installed()
    app = apps.get(key) or next((a for k, a in sorted(apps.items(), key=lambda i: len(i[0])) if len(key) > 3 and (k.startswith(key) and not (a.get("store") and a.get("signed") == "System") or key.startswith(k) and len(k) > 3 or a.get("store") and k.endswith(key))), None)
    target = path or (app or {}).get("target", "")
    if not target and app:
        icon = re.sub(r",-?\d+$", "", app.get("icon", "")).strip('"')
        target = icon if icon.lower().endswith(".exe") else ""
    if app is None and not target:
        return None
    file: dict[str, Any] = {}
    if target.lower().endswith(".exe") and sys.platform == "win32":
        try:
            file = _ask(_ONE.replace("@@", base64.b64encode(target.encode()).decode()), 25)
        except (OSError, ValueError, subprocess.SubprocessError):
            file = {}
    app = app or {}
    signed = {"Valid": "yes", "NotSigned": "no signature", "HashMismatch": "NO: the file was changed after it was signed", "NotTrusted": "not trusted"}.get(file.get("signed", ""), file.get("signed", ""))
    if not signed and app.get("store"):
        signed = {"Store": "yes, from the Microsoft Store", "System": "yes, part of Windows"}.get(app.get("signed", ""), "")
    used = last_used().get(os.path.basename(target.replace("\\", "/")).lower())
    if re.fullmatch(r"\w+(?:\.\w+)+", file.get("what") or ""):
        file = {**file, "what": ""}              # "Microsoft.Windows.StartMenuExperienceHost" is a name for programmers
    rows = {"App": file.get("what") or file.get("product") or (name if app.get("store") else app.get("name")) or name, "Made by": file.get("company") or app.get("publisher") or "", "Version": file.get("version") or app.get("version") or "",
            "Installed": _date(app.get("installed", "")) or file.get("made", ""), "Updated": file.get("changed", ""), "Last opened": time.strftime("%Y-%m-%d %H:%M", time.localtime(used)) if used else "",
            "Verified": f"{signed}, signed by {file['signer']}" if signed == "yes" and file.get("signer") else signed,
            "Running": f"yes, {file['memory'] // 1_000_000} MB of memory" if file.get("running") and file.get("memory") else "no" if file else "",
            "Size": f"{app['size'] / 1024:.0f} MB" if app.get("size") else ""}
    return {k: str(v)[:160] for k, v in rows.items() if v}
