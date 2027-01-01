"""Makes ``aurelia/data/english.txt.gz`` from the JSON files of the npm package ``wordlist-english`` (words of SCOWL).

    python tools/build_english.py FOLDER_OF_THE_PACKAGE
"""

import gzip
import json
import sys
from pathlib import Path

LEVELS = (10, 20, 35, 40, 50)           # the usual words; the rarer ones would make a word of any misreading


def main(folder: Path) -> None:
    words = {word.lower() for land in ("english", "american", "british", "australian", "canadian") for level in LEVELS
             for word in json.loads((folder / f"{land}-words-{level}.json").read_text("utf-8")) if word.isascii() and word.isalpha() and len(word) >= 3}
    out = Path(__file__).resolve().parents[1] / "aurelia" / "data" / "english.txt.gz"
    with open(out, "wb") as raw, gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0, compresslevel=9) as file:
        file.write("\n".join(sorted(words)).encode())
    print(len(words), "words,", out.stat().st_size, "bytes")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
