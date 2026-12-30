"""Is the person on a call? Windows keeps, for each program, when it last used the microphone; one that has
not stopped is using it now. Her own listening is hers and does not count. Nothing is listened to here.

On other systems the answer is "not known", and she speaks as she always does."""

from __future__ import annotations

import sys

STORE = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone"
CAMERA = STORE.replace("microphone", "webcam")
#: Programs that hold the microphone open without anybody talking: dictation, the settings page, a sound mixer.
NOT_A_CALL = ("search", "cortana", "systemsettings", "voiceaccess", "speechruntime", "textinputhost", "nvcontainer", "steelseries", "voicemeeter", "audiodg", "soundrecorder")


def _name(key: str) -> str:
    """"C:#Program Files#Zoom#bin#Zoom.exe" and "MSTeams_8wekyb3d8bbwe" as a person would call them."""
    base = key.split("#")[-1]
    base = base[:-4] if base.lower().endswith(".exe") else base.split("_")[0].split(".")[-1]
    return {"msteams": "Teams", "ms-teams": "Teams", "skypeapp": "Skype", "msedge": "Edge", "chrome": "Chrome", "firefox": "Firefox"}.get(base.lower(), base[:1].upper() + base[1:])


def using(entries: dict[str, int], mine: str = "", talk: bool = True) -> list[str]:
    """Who has the microphone now. ``entries``: a program's key in the store -> when it stopped using it (0: it has not).
    ``talk``: only programs somebody may be talking in; without it, whatever has it."""
    mine = (mine or sys.executable).replace("\\", "#").replace("/", "#").lower()
    home = mine.rsplit("#", 1)[0]
    out = []
    for key, stopped in entries.items():
        low = key.lower()
        if stopped or low == mine or low.rsplit("#", 1)[0] == home and low.rsplit("#", 1)[-1].startswith(("python", "aurelia")):
            continue                            # still in use by nobody, or by her own listening
        name = _name(key)
        if not (talk and any(word in name.lower() for word in NOT_A_CALL)) and name not in out:
            out.append(name)
    return out


def _entries(store: str = STORE) -> dict[str, int]:
    import winreg
    found: dict[str, int] = {}

    def read(path: str, deeper: bool) -> None:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
                for index in range(winreg.QueryInfoKey(key)[0]):
                    name = winreg.EnumKey(key, index)
                    if deeper and name == "NonPackaged":
                        read(path + "\\" + name, False)
                        continue
                    try:
                        with winreg.OpenKey(key, name) as one:
                            found[name] = int(winreg.QueryValueEx(one, "LastUsedTimeStop")[0])
                    except OSError:
                        continue
        except OSError:
            return
    read(store, True)
    return found


def on_a_call() -> list[str]:
    """The programs that use the microphone now, hers left out. Empty when nobody does, or where it cannot be known."""
    if sys.platform != "win32":
        return []
    try:
        return using(_entries())
    except Exception:           # a store that reads differently on some build of Windows: she speaks as always
        return []
