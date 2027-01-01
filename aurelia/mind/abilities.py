"""Everything she can add to herself, and when each is of use. Nothing of it has to be there from the start.

An installation is small. What is below she knows about: what it is for, how large it is, where it comes from. She
fetches it the first time she needs it, says so, and keeps it where large things are kept. It can also be asked for
("what can you add", "get the sharpener"), and taken away again.

Every file comes from a fixed version and is checked against a fixed digest before it is used. These are data that
known code reads, never programs: something that would need new code is a request to the person, not a download. The one
exception is the globe, God's Eye View: a finished program of another project, which the person asked her to install.
mind/globe.py says where it comes from and how each part of it is checked.
"""

from __future__ import annotations

import logging
import re
import shutil
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from .. import quiet
from ..spatial.paths import store_dir
from . import card, fetch, globe
from .languages import READERS, TRANSLATORS

HF = "https://huggingface.co/"
_SIGLIP = HF + "onnx-community/siglip2-base-patch16-224-ONNX/resolve/dedd1e350003/"
_OWL = HF + "onnx-community/owlv2-base-patch16-ensemble-ONNX/resolve/7516a13d8548c538079085d51907b8921e490dc8/"
_PADDLE = HF + "PaddlePaddle/PP-OCRv5_mobile_{}_onnx/resolve/{}/inference.{}"
_DET, _REC = "e6f4fa85f00e168c862bc462aebca69eef9b3d3d", "ed152b8b495f84de93cda5709d768548a9127622"
log = logging.getLogger("aurelia.mind")

Files = dict[str, tuple[str, int, str]]         # name here -> address, size, SHA-256


@dataclass(frozen=True)
class Ability:
    key: str
    name: str
    does: str                       # what she can do with it, after "I can"
    when: str                       # when she reaches for it
    source: str
    licence: str
    files: Files = field(default_factory=dict)
    called: str = ""                # other words for it, a pattern
    folder: str = ""                # under the folder for large things
    by_herself: bool = True         # whether she may fetch it without being asked
    program: bool = False           # another project's program, which she installs: only the globe
    megabytes: int = 0              # of a program, about
    listed: bool = True             # one of a family of many: it stands in her list only once it is here

    @property
    def size(self) -> int:
        return self.megabytes * 1_000_000 if self.program else sum(size for _, size, _ in self.files.values())


CATALOGUE: tuple[Ability, ...] = (
    Ability("eyes", "Recognising pictures", "say what is in a picture", "you rest on a picture", "SigLIP 2, Google", "Apache-2.0", called=r"eyes|recogni[sz]\w*|pictures?", folder="eyes",
            files={"seeing.onnx": (_SIGLIP + "onnx/vision_model_fp16.onnx", 186039516, "a1959f7bd3993a607e48839f6d01e25b876fe76afda301b028b78eef68aabd95")}),
    Ability("quick_eyes", "Quicker eyes", "name a picture in little more than half the time on many processors", "you look at pictures often and a look takes long here", "SigLIP 2, Google", "Apache-2.0",
            called=r"quick(er)? eyes|fast(er)? eyes|quick(er)? recogni[sz]\w*", folder="eyes",
            files={"seeing32.onnx": (_SIGLIP + "onnx/vision_model.onnx", 371807752, "c0573e3f4140c3a7c4e9cc5912bd6b26a033b46a6a8e8af26cbea262b163bcad")}),
    Ability("naming", "Learning new names", "learn every kind of a thing, such as each helicopter", "I know what kind of thing it is, but not which one", "SigLIP 2, Google", "Apache-2.0", called=r"naming|names|kinds|words half", folder="eyes",
            files={"naming.onnx": (_SIGLIP + "onnx/text_model_fp16.onnx", 564862230, "711da56ada0a4aa11c7dd3320df741081a3cae4f0ae1b5e5c6d5b294738d0eb0"),
                   "tokenizer.json": (_SIGLIP + "tokenizer.json", 34363039, "cb9140fae3ac5122c972d37adf83e1248471a38147ad76f8215c8872c6fd8322")}),
    Ability("finder", "Finding details", "find each thing in a picture and lock on to it", "you keep looking at a picture", "D-FINE, trained on Objects365", "Apache-2.0", called=r"finder|details?|objects?", folder="abilities/finder",
            files={"finder.onnx": (HF + "onnx-community/dfine_s_obj365-ONNX/resolve/a61e4cdfe4f9d3188a305d91e37dbf38688ffbb8/onnx/model.onnx", 42123225, "372feaa33ac6ba67d7df8589628f6abc395b3c6981c4edc70dfcfe2949751120")}),
    Ability("tracker", "Following in videos", "follow several things at once in a playing video", "a video plays under the pointer", "D-FINE small, trained on COCO", "Apache-2.0", called=r"tracker|tracking|follow\w*|videos?", folder="abilities/tracker",
            files={"following.onnx": (HF + "onnx-community/dfine_s_coco-ONNX/resolve/a3cf03147a9b86c78475139115c8ac142577352d/onnx/model.onnx", 41535197, "cd8a49a945feda6d28c6304ae8ae85c2759ba1d78a5a83a22c5ce8db82ef7238")}),
    Ability("seeker", "Finding by name", "look for a thing by its name: the tyres, the number plate, a fly", "you look at a picture for a long time, or ask where something is in it", "OWLv2, Google", "Apache-2.0", called=r"seeker|by name|search in pictures", folder="abilities/seeker",
            files={"seeker.onnx": (_OWL + "onnx/model_quantized.onnx", 163173645, "88efc8080e992f8a600c069f2cf5a33b5012dff048c1fe1991e94cdb4e3127c5"),
                   "words.json": (_OWL + "tokenizer.json", 3642208, "e277946093d72c7748281a6a344d6c79a5226c48954d6797dc36984aea23ac60")}),
    Ability("reader", "Reading lettering", "read lettering on things: number plates, tail numbers, brand names, signs", "there is lettering on what you look at", "PP-OCRv5, PaddlePaddle", "Apache-2.0", called=r"reader|reading|letter\w*|number plates?|ocr", folder="abilities/reader",
            files={"where.onnx": (_PADDLE.format("det", _DET, "onnx"), 4826518, "a431985659dc921974177a95adcfbb90fd9e51989a5e04d70d0b75f597b6e61d"),
                   "what.onnx": (_PADDLE.format("rec", _REC, "onnx"), 16534782, "da72dc72ca4dc220df0dfde68c1dedc31c58d3e76a25871122e5056227d50092"),
                   "signs.yml": (_PADDLE.format("rec", _REC, "yml"), 148345, "5dfeb2777f6d0db8177d8128a8acfcf6e6276dc4ac73ea3bf0dc06d6a5e85d8e")}),
    # Five times the size of the reader and slow: only for snapshots of signs that the quick one was not sure of.
    Ability("reader_fine", "Reading difficult lettering", "read slanted, ornate and hazy signs", "a sign in a video could not be read well", "PP-OCRv5 server reader, PaddlePaddle", "Apache-2.0",
            called=r"(difficult|hard|ornate|slanted|hazy) (letter\w*|signs?|writing)|(better|larger|second|fine) reader", folder="abilities/reader_fine",
            files={"what.onnx": (HF + "PaddlePaddle/PP-OCRv5_server_rec_onnx/resolve/b70df217f4fd99d14f970bad092cebe7d74cc4d1/inference.onnx", 84503027, "d9dc333c9c7b042c6dffb8e33d72b6f65c9c1d463d0a3c2f78174fea55e94752"),
                   "signs.yml": (HF + "PaddlePaddle/PP-OCRv5_server_rec_onnx/resolve/b70df217f4fd99d14f970bad092cebe7d74cc4d1/inference.yml", 148345, "2c719dba044c4e2228aef8ff92f5f575394d75d24c16de096a33b7cfd902f66d")}),
    Ability("reader_plates", "Reading number plates", "read a number plate, which is small and has only letters and figures", "a car in a video shows its plate", "PP-OCRv5 English reader, PaddlePaddle", "Apache-2.0",
            called=r"plate reader|reading (number |licen[cs]e )?plates", folder="abilities/reader_plates",
            files={"what.onnx": (HF + "PaddlePaddle/en_PP-OCRv5_mobile_rec_onnx/resolve/3fafbc3b5dcf93dd72add9f48368be8a3a2cd33b/inference.onnx", 7848423, "b5f833dfc5d0eb71da397b4efa06ebeee9b431b690a47d6af40d77d8eabc557f"),
                   "signs.yml": (HF + "PaddlePaddle/en_PP-OCRv5_mobile_rec_onnx/resolve/3fafbc3b5dcf93dd72add9f48368be8a3a2cd33b/inference.yml", 3964, "27e91d0582f40168aa218303c76e184bc78fa7a5d105aad0cfbad8458b441067")}),
    # It says where a plate is and cannot read one. It stands after the reader, which keeps the words "number plates" for itself.
    Ability("plates", "Finding number plates", "find the number plate on a car in a video", "a car in a video is large enough to show its plate",
            "D-FINE nano plate detector, tinylens, trained on Open Images", "Apache-2.0", called=r"((number|licen[cs]e) )?plate (finder|marker|spotter|detector)|(finding|marking|spotting) (number |licen[cs]e )?plates", folder="abilities/plates",
            files={"plates.onnx": (HF + "tinylens/license-plate-detector-small/resolve/1b6f82f3be16c1fa1214576807721202275357e7/onnx/model.onnx", 17973932, "c30c931be34b0ac05ef02595030b6a5a2877a8adecb7c062a703457e2145a2f0")}),
    Ability("places", "An eye for places", "work out where in the world a picture was taken", "you ask where a picture was taken", "GeoCLIP, Vicente Vivanco Cepeda and others, with CLIP, OpenAI", "MIT",
            called=r"places?|geo\w*|locations?|(an )?eye for places|where (it|things) (was|were) taken", folder="abilities/places",
            files={"places.onnx": (HF + "Xenova/clip-vit-large-patch14/resolve/c307790166907339eed5a9a53a249af534102536/onnx/vision_model_quantized.onnx", 307001500, "9a658de8944a2001719beabf6c5030cfe7b3dc80e85983f69fc648d6b4d7ec0f"),
                   "geoclip.whl": ("https://files.pythonhosted.org/packages/1c/07/d2253a204731ef8d1b2f9d6acdeb66ae7a0ea2fee8b274626b2b29f73119/geoclip-1.3.0-py3-none-any.whl", 40292198, "08a93791166a279d52b95c466a952c75f17f654cc61bdf6ab20355325b564dec")}),
    Ability("sharpener", "Clearing pictures", "clear up a small or hazy picture", "a number or a detail is not clear", "Real-ESRGAN general x4 v3, Xintao Wang", "BSD-3-Clause", called=r"sharp\w*|enhanc\w*|clear\w*|upscal\w*|image tools?|video tools?|picture tools?", folder="abilities/sharpener",
            files={"sharpener.onnx": (HF + "CoderViking/realesr-general-x4v3-onnx/resolve/c6a971706797c7502945a2b4c4274fce4900d4ab/realesr-general-x4v3.onnx", 4866417, "1940a93ee08283a0a7286183186357b1688fe9fa8ede74604b424586aaddf112")}),
    *((Ability("card", "Working on the graphics card", "follow videos on the graphics card from my next start on, which leaves the processor to the video", "a video plays and this computer has a good graphics card",
               "ONNX Runtime with DirectML, Microsoft", "MIT", called=r"(the )?(graphics|video) card|gpu|directml", folder="abilities/card", files=card.FILES),) if card.FILES else ()),
    # Its two networks say where the joints of a hand are, and nothing about whose hand it is.
    Ability("hands", "Following hands", "move my own windows by your hands in the air", "you switch on the hand gestures",
            "MediaPipe palm detector and hand landmarks, Google, as ONNX by OpenCV Zoo", "Apache-2.0", called=r"hands?|hand (tracker|tracking|gestures?)|gestures?", folder="abilities/hands",
            files={"palm.onnx": (HF + "opencv/palm_detection_mediapipe/resolve/233e619dcea1759bf6de707b9b904fe30881ea55/palm_detection_mediapipe_2023feb.onnx", 3905734, "78ff51c38496b7fc8b8ebdb6cc8c1abb02fa6c38427c6848254cdaba57fcce7c"),
                   "hand.onnx": (HF + "opencv/handpose_estimation_mediapipe/resolve/4b2a0b446e5cf2f11fb6b2c7251091c035d2c1f7/handpose_estimation_mediapipe_2023feb.onnx", 4099621, "db0898ae717b76b075d9bf563af315b29562e11f8df5027a1ef07b02bef6d81c")}),
    Ability("globe", globe.NAME, "show a place on a live 3D globe and ask what flies, sails and lies there", "a place is worked out, or you ask for the globe", "God's Eye View by Bilawal Sidhu, and Node.js",
            "MIT; some of its data is for non-commercial use", called=r"(the )?(3d |live )?globe|god'?s eye( view)?|earth view", folder="globe", program=True, megabytes=globe.MEGABYTES),
    *(Ability(f"reader_{key}", name, does, "a sign is written in them", "PP-OCRv5, PaddlePaddle", "Apache-2.0", called=rf"{name.split()[1].lower()} (letters|reader)", folder=f"abilities/reader_{key}", listed=False,
              files={"what.onnx": (f"{HF}{repo}/resolve/{version}/inference.onnx", *net), "signs.yml": (f"{HF}{repo}/resolve/{version}/inference.yml", *letters)})
      for key, name, does, repo, version, net, letters in READERS),
    *(Ability(f"translate_{key}", f"Translating {tongue}", f"translate {tongue} into English", "a sign is in that language", "OPUS-MT, Helsinki-NLP, University of Helsinki, as ONNX by Xenova", licence,
              called=rf"(translat\w* )?(from )?({'|'.join(tongue.lower().replace(' and ', ', ').split(', '))})( translat\w*)?", folder=f"abilities/translate_{key}", listed=False,
              files={"encoder.onnx": (f"{HF}{repo}/resolve/{version}/onnx/encoder_model_quantized.onnx", *first), "decoder.onnx": (f"{HF}{repo}/resolve/{version}/onnx/decoder_model_merged_quantized.onnx", *second),
                     "tokenizer.json": (f"{HF}{repo}/resolve/{version}/tokenizer.json", *pieces)})
      for key, tongue, licence, repo, version, first, second, pieces in TRANSLATORS),
)
BY_KEY = {a.key: a for a in CATALOGUE}


def megabytes(size: int) -> str:
    return f"{size / 1e6:,.0f} MB" if size >= 1e7 else f"{size / 1e6:.1f} MB"


class OnItsWay(OSError):
    """It is being fetched at this moment, by somebody else."""


class Abilities:
    """``tell`` gets a line for the person when something is fetched. ``allowed`` says whether the internet may be used now."""

    AGAIN_S = 600.0                 # after a failure, this long before the next try

    def __init__(self, tell: Callable[[str], None] = lambda line: None, allowed: Callable[[], bool] = lambda: True, folder: Optional[Path] = None,
                 get: Callable[..., None] = fetch.fetch, done: Callable[[Ability, float, str], None] = lambda ability, ms, error: None) -> None:
        self._tell, self._allowed, self._where, self._get, self._done = tell, allowed, folder, get, done
        self._lock = threading.Lock()
        self.getting: dict[str, int] = {}               # key -> percent
        self._failed: dict[str, float] = {}
        self.by_herself = True

    def folder(self, key: str) -> Path:
        return (self._where or store_dir()) / BY_KEY[key].folder

    def has(self, key: str) -> bool:
        if BY_KEY[key].program:
            return globe.installed(self.folder(key) if self._where else None)
        return fetch.here(self.folder(key), BY_KEY[key].files)

    def file(self, key: str, name: str) -> Path:
        return self.folder(key) / name

    def fetch(self, key: str, told: Callable[[int], None] = lambda percent: None) -> None:
        """Now, on this thread. Raises OSError or ValueError."""
        ability = BY_KEY[key]
        with self._lock:
            if key in self.getting:
                raise OnItsWay(f"{ability.name} is being fetched already")
            self.getting[key] = 0
        began, error = time.monotonic(), ""

        def percent(value: int) -> None:
            self.getting[key] = value
            told(value)
        try:
            if ability.program:             # its own source, its own packages: mind/globe.py says how each is checked
                steps = iter((8, 30, 55))
                globe.install(lambda step: percent(next(steps, 80)), self.folder(key) if self._where else None)
            else:
                self._get(self.folder(key), ability.files, "", percent)
            self._failed.pop(key, None)
        except (OSError, ValueError) as wrong:
            self._failed[key], error = time.monotonic(), str(wrong)
            raise
        finally:
            self.getting.pop(key, None)
            self._done(ability, (time.monotonic() - began) * 1000, error)

    def want(self, key: str, why: str = "", wait: bool = False) -> bool:
        """She needs this now. True when it is there. Else it is fetched, once and with a word about it, if she may."""
        if self.has(key):
            return True
        ability = BY_KEY[key]
        if not (self.by_herself and ability.by_herself and self._allowed()) or key in self.getting or time.monotonic() - self._failed.get(key, -1e9) < self.AGAIN_S:
            return False
        self._tell(f"To {ability.does.split(':')[0]}, I need one more thing. Getting it: {megabytes(ability.size)}.")
        if wait:
            return self._bring(key)
        quiet.start(threading.Thread(target=self._bring, args=(key,), name=f"aurelia-get-{key}", daemon=True))
        return False

    def _bring(self, key: str) -> bool:
        try:
            self.fetch(key)
        except OnItsWay:
            return False                            # two signs asked at once: the one that came first says how it went
        except (OSError, ValueError) as error:
            log.warning("%s could not be fetched: %s", key, error)
            self._tell(f"I could not get what I need to {BY_KEY[key].does.split(':')[0]}. I will try again later.")
            return False
        self._tell(f"I have it. I can {BY_KEY[key].does} now.")
        return True

    def remove(self, key: str) -> bool:
        """Takes the files away. What was learned with them stays."""
        if BY_KEY[key].program:
            return globe.remove(self.folder(key) if self._where else None)
        there = [self.folder(key) / name for name in BY_KEY[key].files if (self.folder(key) / name).is_file()]
        for path in there:
            path.unlink()
        if not any(self.folder(key).glob("*")) and self.folder(key).is_dir():
            shutil.rmtree(self.folder(key), ignore_errors=True)
        return bool(there)

    def match(self, words: str) -> Optional[Ability]:
        """The one that is meant."""
        words = words.lower().strip(" .?!")
        words = re.sub(r"^(the|your|a|an) | (ability|skill|tool|tools|model|download)$", "", words)
        return next((a for a in CATALOGUE if words == a.key or words == a.name.lower()), None) or next((a for a in CATALOGUE if re.fullmatch(a.called, words)), None) or next((a for a in CATALOGUE if re.search(rf"\b(?:{a.called})\b", words)), None)

    def rows(self) -> list[tuple[Ability, str]]:
        """Each, with how it stands: here, 40 %, or its size."""
        return [(a, "here" if self.has(a.key) else f"{self.getting[a.key]} %" if a.key in self.getting else megabytes(a.size)) for a in CATALOGUE if a.listed or a.key in self.getting or self.has(a.key)]
