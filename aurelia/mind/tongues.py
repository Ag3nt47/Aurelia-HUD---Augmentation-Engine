"""What a sign in another language says in English, worked out on this computer.

First by a table of what stands on signs all over the world: that is exact, and takes no time. Then by a small translator
for that one language, which is fetched when a sign in it is first met. What is neither in the table nor translated with some
certainty is left as it is: a wrong translation is worse than none, and many a name means nothing.
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time
import unicodedata
from functools import lru_cache
from pathlib import Path
from typing import Any, NamedTuple, Optional

import numpy as np

from .. import quiet
from . import scripts

log = logging.getLogger("aurelia.mind")

NAMES = {"pt": "Portuguese", "es": "Spanish", "ca": "Catalan", "fr": "French", "it": "Italian", "ro": "Romanian", "de": "German", "nl": "Dutch", "zh": "Chinese", "ja": "Japanese", "ko": "Korean",
         "ru": "Russian", "uk": "Ukrainian", "pl": "Polish", "cs": "Czech", "hu": "Hungarian", "tr": "Turkish", "ar": "Arabic", "vi": "Vietnamese", "th": "Thai", "sv": "Swedish", "fi": "Finnish",
         "el": "Greek", "fa": "Persian", "ur": "Urdu", "sl": "Slovenian", "hr": "Croatian", "sr": "Serbian", "sk": "Slovak", "bg": "Bulgarian", "da": "Danish", "no": "Norwegian", "he": "Hebrew"}
#: Which translator knows it. For the others there is the table alone.
TRANSLATOR = {**dict.fromkeys(("pt", "es", "ca", "fr", "it", "ro"), "ROMANCE"), **{one: one for one in ("de", "nl", "zh", "ja", "ko", "ru", "uk", "pl", "cs", "hu", "tr", "ar", "vi", "th", "sv", "fi")}}
#: What is spoken where, the first the likeliest on a sign.
SPOKEN = {"PT": "pt", "BR": "pt", "AO": "pt", "MZ": "pt", "ES": "es ca", "MX": "es", "AR": "es", "CO": "es", "CL": "es", "PE": "es", "EC": "es", "UY": "es", "CU": "es", "BO": "es", "PY": "es", "VE": "es", "CR": "es",
          "PA": "es", "GT": "es", "DO": "es", "FR": "fr", "MC": "fr", "SN": "fr", "CI": "fr", "BE": "nl fr", "LU": "fr de", "CH": "de fr it", "IT": "it", "SM": "it", "VA": "it", "RO": "ro", "MD": "ro ru", "DE": "de",
          "AT": "de", "LI": "de", "NL": "nl", "CN": "zh", "TW": "zh", "HK": "zh", "MO": "zh pt", "JP": "ja", "KR": "ko", "RU": "ru", "BY": "ru", "KZ": "ru", "KG": "ru", "UA": "uk ru", "PL": "pl", "CZ": "cs", "SK": "sk cs",
          "HU": "hu", "TR": "tr", "MA": "ar fr", "TN": "ar fr", "DZ": "ar fr", "EG": "ar", "SA": "ar", "AE": "ar", "JO": "ar", "LB": "ar fr", "QA": "ar", "KW": "ar", "OM": "ar", "IQ": "ar", "VN": "vi", "TH": "th",
          "SE": "sv", "FI": "fi sv", "GR": "el", "CY": "el tr", "SI": "sl", "HR": "hr", "BA": "hr", "RS": "sr", "ME": "sr", "MK": "sr", "BG": "bg", "DK": "da", "NO": "no", "IL": "he ar", "AD": "ca es",
          "IR": "fa", "AF": "fa", "PK": "ur", "SY": "ar", "YE": "ar", "LY": "ar fr", "SD": "ar", "PS": "ar he", "BH": "ar", "MR": "ar fr"}
#: The reader for the letters of a country, where the one she has knows them badly or not at all.
READER = {**dict.fromkeys(("pt", "es", "ca", "fr", "it", "ro", "de", "nl", "pl", "cs", "sk", "hu", "tr", "vi", "sv", "fi", "da", "no", "sl", "hr"), "latin"), **dict.fromkeys(("ru", "uk"), "eslav"),
          **dict.fromkeys(("bg", "sr"), "cyrillic"), "el": "greek", "ko": "korean", "th": "thai", **dict.fromkeys(("ar", "fa", "ur"), "arabic")}
#: Letters that only one language of a table has, or that tell it well enough.
_LETTERS = (("ja", r"[\u3040-\u30ff]"), ("ko", r"[\uac00-\ud7af]"), ("zh", r"[\u4e00-\u9fff]"), ("th", r"[\u0e00-\u0e7f]"), ("he", r"[\u0590-\u05ff]"), ("ur", r"[ٹڈڑںے]"), ("fa", r"[پچژگ]"), ("ar", r"[\u0600-\u06ff]"), ("el", r"[\u0370-\u03ff]"),
            ("uk", r"[іїєґІЇЄҐ]"), ("ru", r"[\u0400-\u04ff]"), ("vi", r"[ạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹđĐơưƠƯ]"), ("de", r"ß"), ("pt", r"[ãõÃÕ]|ção\b|ções\b"), ("tr", r"[ğĞıİ]"), ("pl", r"[łŁąęśźż]"), ("cs", r"[řŘěĚů]"), ("hu", r"[őűŐŰ]"), ("ro", r"[țșȚȘ]"), ("es", r"[ñÑ¿¡]"))
#: Small words that hardly stand in another language's signs.
_WORDS = (("pt", "do da dos das em ao à aos uma não com para os"), ("es", "el los las del al una con para y sin"), ("fr", "le les des du au aux une et sur chez pour avec sans"), ("it", "il gli dei della delle degli di per con e al"),
          ("de", "der die das und im am zum zur für nicht mit von ein eine kein bitte"), ("nl", "het een van voor niet met geen op naar"), ("ca", "els amb"), ("sl", "je za na v ter"), ("pl", "na do nie w z dla i"), ("cs", "na pro není do s"))
_SMALL = frozenset(word for _, small in _WORDS for word in small.split())
ENGLISH = frozenset("""the and of for to in on at with is are no not open closed street road shop store sale entrance exit parking please this that your our you we from by all free only new best now here welcome
                       tickets ticket inside outside tour tours tourist sightseeing official bus tramcar car hire rent sale coffee breakfast lunch dinner food drinks drink beer wine burger burgers
                       house room rooms history historical premium since hills old town city center centre beach gifts gift souvenirs fashion life day""".split())
#: So well must a sign be read before a whole sentence is made of it: of half a word a translator makes something that was never written.
READ_WELL = 0.93
#: Arabic is read less surely, and one dot more or less is another word.
READ_ARABIC = 0.8
#: So sure must a translator be of each piece of what it says, on average, as a logarithm. Of 50 signs those below were wrong more often than right.
LEAST = -0.95


class Said(NamedTuple):
    english: str
    tongue: str                     # "pt"
    exact: bool                     # from the table, and not from a translator

    @property
    def language(self) -> str:
        return NAMES.get(self.tongue, "")


def plain(text: str) -> str:
    """For comparing: small letters, single spaces, without marks at the ends."""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text).lower().replace("’", "'")).strip(" .,;:!?¡¿\"'()[]-–—·•*|/\\")


def bare(text: str) -> str:
    """The same without accents: the reader often misses them, and capitals often go without. Other scripts keep theirs: they are letters of their own."""
    return "".join(c for c in unicodedata.normalize("NFD", scripts.folded(plain(text))) if not ("\u0300" <= c <= "\u036f")).replace("ß", "ss").replace("ł", "l").replace("ø", "o").replace("ı", "i").replace("đ", "d")


@lru_cache(1)
def table() -> dict[str, str]:
    out: dict[str, str] = {}
    for line in (Path(__file__).parent.parent / "data" / "signwords.txt").read_text(encoding="utf-8").splitlines():
        if line.startswith("#") or " = " not in line:
            continue
        english, others = line.split(" = ", 1)
        for one in others.split("|"):
            for key in (plain(one), bare(one)):
                if key and key != english.lower():
                    out.setdefault(key, english)
    return out


def script(text: str) -> str:
    """The language its letters give away, or nothing."""
    return next((tongue for tongue, letters in _LETTERS if re.search(letters, text)), "")


def tongue(text: str, land: str = "") -> str:
    """Which language a sign is in: by its letters, by its small words, and by where it stands. Nothing for English, or when it cannot be told."""
    spoken = SPOKEN.get(land, "").split()
    if found := script(text):
        if found in ("ru", "uk") and spoken and spoken[0] in ("bg", "sr", "uk"):
            return spoken[0]
        if found in ("ar", "fa", "ur") and (here := next((one for one in spoken if one in ("ar", "fa", "ur")), "")):
            return here                         # they share their letters, and a reader takes one form for the other
        if found == "zh" and "ja" in spoken:
            return "ja"
        return found
    words = plain(text).split()
    if sum(word in ENGLISH for word in words) >= max(1, len(words) // 4) and not any(word in small.split() for _, small in _WORDS for word in words):
        return ""
    best, most = "", 0
    for one, small in _WORDS:
        hits = sum(word in small.split() for word in words)
        if hits > most or hits == most and hits and one in spoken:
            best, most = one, hits
    if best and (len(words) >= 3 or best in spoken):
        return best if best in spoken or not spoken else spoken[0]
    return spoken[0] if spoken else ""


#: Letters a stroke or two apart, which a reading from a moving picture takes for each other: only words the table knows are looked for with them.
_ALIKE = str.maketrans("童意平千于孑国國瑰瑚电九陽湯阳汤兴奥奧士入租稚難", "章章干干子子圈圈塊塊丸丸腸腸肠肠臭臭臭土人粗雞雞")


@lru_cache(maxsize=1)
def _by_looks() -> dict[str, str]:
    """The table's Chinese and Japanese words of three letters and more, with letters that look alike written as one."""
    return {key.translate(_ALIKE): english for key, english in table().items() if len(key) >= 3 and re.search(r"[\u4e00-\u9fff]", key)}


@lru_cache(maxsize=1)
def _by_strokes() -> dict[str, str]:
    """The table's Arabic and Persian words of five letters and more by their strokes alone: in a moving picture the dots go first. Those that
    become one that way, and do not mean the same, are left out."""
    out: dict[str, str] = {}
    for key, english in table().items():
        if len(re.findall(r"[\u0620-\u06d3]", key)) >= 5:
            strokes = scripts.without_dots(key)
            out[strokes] = english if out.get(strokes, english) == english else ""
    return {strokes: english for strokes, english in out.items() if english}


def ordinary(text: str) -> bool:
    """A word any street has, such as a dish or "Exit", and no name: by it nothing can be found on a map."""
    said = plain(text)
    if said in table() or script(text) in ("ar", "fa", "ur") and bare(text) in table() or said in {plain(meaning) for meaning in table().values()} or said.rstrip("s") in ("donut", "doughnut"):
        return True
    return bool(re.search(r"[\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7af\u0e00-\u0e7f]", text)) and bool(by_table(text))


def by_table(text: str) -> str:
    """What the table says of it, whole or by its first and last words: "Farmácia Central" is a pharmacy called Central. "" when it is not in there."""
    known = table()
    for form in (plain(text), bare(text), plain(text).replace("ソ", "ン")):         # the two letters are one stroke apart
        if form in known:
            return known[form]
    if re.search(r"[\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7af\u0e00-\u0e7f]", text):         # written without gaps: what sort of place it is stands at the end
        flat, price = re.fullmatch(r"(.*?)(\d*)", re.sub(r"\s", "", plain(text)), re.S).groups()       # "大份50": a price stands behind it
        long = max((key for key in known if len(key) >= 2 and flat.endswith(key) and not key.isascii()), key=len, default="")
        if long:
            return f"{known[long]} {price}".strip()
        looks = flat.translate(_ALIKE)              # "童魚燒" is "章魚燒", misread: octopus balls, and no child
        near = max((key for key in _by_looks() if looks.endswith(key)), key=len, default="")
        return f"{_by_looks()[near]} {price}".strip() if near else ""
    words = bare(text).split()
    arabic = script(text) in ("ar", "fa", "ur")
    if arabic:                                      # what sort of place it is stands first, in short words: the vowels are not written
        flat = scripts.without_dots(" ".join(words))
        if flat in _by_strokes():
            return _by_strokes()[flat]
        part = next((many for many in range(min(4, len(words) - 1), 0, -1) if len(" ".join(words[:many])) >= 3 and (" ".join(words[:many]) in known or scripts.without_dots(" ".join(words[:many])) in _by_strokes())), 0)
        if not part or len(words) - part > 4:
            return ""
        first = " ".join(words[:part])
        return f"{known.get(first) or _by_strokes()[scripts.without_dots(first)]}: {' '.join(plain(text).split()[part:])}" if len(plain(text).split()) == len(words) else ""
    for many in range(min(4, len(words) - 1), 0, -1):
        for part, rest in ((words[:many], words[many:]), (words[-many:], words[:-many])):
            found = known.get(" ".join(part))
            if found and len(" ".join(part)) >= 5 and rest and len(rest) <= 4:
                left = plain(text).split()
                if (left[many] if part == words[:many] else left[-many - 1]) in _SMALL:
                    return found                    # "Museu do Azulejo": what follows belongs to the sentence, and is no name
                name = " ".join(left[many:] if part == words[:many] else left[:-many])
                return f"{found}: {name.title()}"
    return ""


class Translator:
    """One language at a time is held, and let go when none was met for a while. Safe to use from any thread."""

    REST_S = 120.0

    def __init__(self, abilities: Any, threads: int = 2) -> None:
        self.abilities, self.threads = abilities, threads
        self._lock, self._held, self._used = threading.RLock(), None, 0.0
        self._known: dict[tuple[str, str], Optional[Said]] = {}

    def english(self, text: str, land: str = "", wait: bool = False, read: float = 1.0) -> Optional[Said]:
        """None when it is English already, a name, or not known well enough. ``read``: how well the lettering was read, up to 1. ``wait``: a translator that has to be fetched first is waited for."""
        tongue_ = tongue(text, land)
        if (text, tongue_) in self._known:
            return self._known[text, tongue_]
        found = by_table(text)
        whole = plain(text) in table() or bare(text) in table()
        if found and not whole and ": " not in found and TRANSLATOR.get(tongue_) and script(text) not in ("zh", "ja", "ko", "th") and self.abilities.has(f"translate_{TRANSLATOR[tongue_].lower()}"):
            found = ""                              # a whole phrase, of which the table knows the first word: the translator does better
        if found and not (tongue_ == "" and land and land not in SPOKEN):
            said: Optional[Said] = Said(found, tongue_, True)
        elif not tongue_ or tongue_ not in TRANSLATOR or len(re.sub(r"[\W\d]", "", text)) < 2:
            return None
        elif read < READ_WELL and script(text) not in ("zh", "ja", "ko", "th", "ar", "he") or read < READ_ARABIC and script(text) == "ar":
            return None
        else:
            key = f"translate_{TRANSLATOR[tongue_].lower()}"
            if not self.abilities.want(key, wait=wait):
                return None                         # it is on its way: this one is asked again
            try:
                english, sure = self._translate(key, plain(text).capitalize() if text.isupper() else text)
            except Exception:
                log.exception("A sign was not translated")
                return None
            english = english.strip(" .")
            stayed = [word for word in plain(english).split() if len(word) > 2 and word in plain(text).split()]
            good = sure >= LEAST and english and 2 * len(stayed) < len(plain(english).split()) and bare(english) != bare(text) and not re.search(r"(\b\w+\b)(\W+\1){2}", english)
            said = Said(english[:1].upper() + english[1:], tongue_, False) if good else None
        if len(self._known) > 400:
            self._known.clear()
        self._known[text, tongue_] = said
        return said

    def rest(self, after_s: Optional[float] = None) -> None:
        with self._lock:
            if self._held is not None and time.monotonic() - self._used >= (self.REST_S if after_s is None else after_s):
                self._held = None

    def _translate(self, key: str, text: str) -> tuple[str, float]:
        with self._lock:
            self._used = time.monotonic()
            if self._held is None or self._held.key != key:
                self._held = None                   # let go of first: two would be 250 MB
                self._held = _Net(key, self.abilities, self.threads)
            return self._held.say(text)


class _Net:
    """A Marian translator: an encoder, and a decoder that says one piece after the other, the four likeliest ways side by side."""

    MOST = 40

    def __init__(self, key: str, abilities: Any, threads: int) -> None:
        import onnxruntime
        from tokenizers import Tokenizer
        self.key = key
        made = json.loads(abilities.file(key, "tokenizer.json").read_text(encoding="utf-8"))
        if (made.get("normalizer") or {}).get("type") == "Precompiled" and not made["normalizer"].get("precompiled_charsmap"):
            made["normalizer"] = {"type": "NFKC"}           # the file has a gap there, which the library does not forgive
        self.pieces = Tokenizer.from_str(json.dumps(made))
        self.end, self.start = self.pieces.token_to_id("</s>"), self.pieces.token_to_id("<pad>")
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = threads
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        options.log_severity_level = 3
        read = lambda name: quiet.workers(lambda: onnxruntime.InferenceSession(str(abilities.file(key, name)), options, providers=["CPUExecutionProvider"]), quiet.LOWEST)      # noqa: E731
        self.encoder, self.decoder = read("encoder.onnx"), read("decoder.onnx")
        self.past = {one.name: (one.shape[1], one.shape[3]) for one in self.decoder.get_inputs() if "past" in one.name}
        self.out = [one.name.replace("present", "past_key_values") for one in self.decoder.get_outputs()][1:]

    def say(self, text: str, ways: int = 4) -> tuple[str, float]:
        ids = np.array([self.pieces.encode(text).ids[:96]], np.int64)
        mask = np.ones_like(ids)
        with quiet.counting():
            seen = self.encoder.run(None, {"input_ids": ids, "attention_mask": mask})[0]
            past = {name: np.zeros((1, heads, 0, wide), np.float32) for name, (heads, wide) in self.past.items()}
            live: list[tuple[float, list[int]]] = [(0.0, [self.start])]
            done: list[tuple[float, list[int]]] = []
            going = False
            for _ in range(self.MOST):
                n = len(live)
                logits, *now = self.decoder.run(None, {"input_ids": np.array([[said[-1]] for _, said in live], np.int64), "encoder_attention_mask": np.repeat(mask, n, 0),
                                                       "encoder_hidden_states": np.repeat(seen, n, 0), "use_cache_branch": np.array([going]), **past})
                odds = logits[:, -1].astype(np.float64)
                odds[:, self.start] = -1e9
                odds -= odds.max(1, keepdims=True)
                odds -= np.log(np.exp(odds).sum(1, keepdims=True))
                now_past = {name: past[name] if going and "encoder" in name else value for name, value in zip(self.out, now)}
                best = sorted(((live[way][0] + odds[way, k], way, int(k)) for way in range(n) for k in np.argpartition(-odds[way], ways)[:ways]), reverse=True)
                kept = []
                for score, way, k in best[:2 * ways]:
                    if k == self.end:
                        done.append((score / len(live[way][1]), live[way][1]))
                    elif len(kept) < ways:
                        kept.append((score, live[way][1] + [k], way))
                if len(done) >= ways or not kept:
                    break
                past = {name: value[[way for *_, way in kept]] for name, value in now_past.items()}
                live, going = [(score, said) for score, said, _ in kept], True
        score, said = max(done) if done else (live[0][0] / len(live[0][1]), live[0][1])
        return self.pieces.decode(said[1:]), float(score)
