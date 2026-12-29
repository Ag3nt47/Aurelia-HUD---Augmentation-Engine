"""Today's real news through the newsroom, to see what she makes of it: any topic, none of them known to her code."""

import sys
import time
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from aurelia.mind import newsroom  # noqa: E402
from aurelia.mind.lookup import Lookup  # noqa: E402

room = newsroom.Newsroom(Lookup().raw)
began = time.monotonic()
latest = room.latest()
print(f"FEEDS {len(latest)} reports of {len({r.outlet for r in latest})} outlets in {time.monotonic() - began:.1f} s", {o: sum(r.outlet == o for r in latest) for o in dict.fromkeys(r.outlet for r in latest)})


def tell(found, took):
    print(f"\nSTORY {found.topic!r} names {found.names} in {took:.1f} s, {sum(r.whole for r in found.reports)} read in full")
    for r in found.reports:
        print("  REPORT", r.outlet, "|", r.article.title[:110], "|", r.article.at, "|", "whole" if r.whole else "lines")
    for h in found.happenings[-14:]:
        print("  WHEN", h.day, h.kind, h.outlets, [p.name for p in h.places], "|", h.said[:170])
    print("  PINS", [said for _, said, _ in newsroom.pins(found)])
    print("  DIFFER", found.differ, "AGREE", found.agree)
    for o in found.outlook:
        print("  MAY COME", o.kind, o.chance, o.day, o.outlets, "|", o.what[:200], "|", o.rests)
    for line in newsroom.words(found):
        print("  SAID", line)


for topic in ("Ukraine", "ceasefire"):
    began = time.monotonic()
    tell(room.brief(None, topic, date.today()), time.monotonic() - began)
for word in ("Ukrain", "", "econom"):               # an article she comes upon, as the person would
    report = next((r for r in latest if word.lower() in r.article.whole.lower() and room._whole(r) is not None), None)
    if report is not None:
        began = time.monotonic()
        tell(room.brief(room._whole(report), today=date.today()), time.monotonic() - began)
