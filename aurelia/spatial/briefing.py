"""Storyline briefings: a scene told in order, one sentence and one window at a time.

A provider may send its own beats. When it sends none, ``script_for`` writes them from the scene
itself (what each window shows, then what ties the windows together), so every storyline can be
narrated. ``BriefingPolicy`` decides whether one is spoken, shown silently, or held as a pill
until the person asks for it. Nothing here needs a display; ``narrator`` does the speaking.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time as clock_time
from typing import Literal, Optional, Sequence

from .journal import Entry
from .schema import (
    WHOLE_WINDOW, ActionDeck, Approval, Beat, Chart, ChartDiff, Diff, EntityCard, Form, ImageCanvas, Kanban, MapPin, Matrix,
    Poll, SceneSpawn, Schedule, SplitDiff, Stats, Steps, Table, Timeline, Tree, WindowSpec, day, label_keys, number_key,
)

MAX_BEATS = 14
#: How long a sentence stays up when nothing is speaking it.
MS_PER_CHARACTER = 62
MIN_BEAT_MS = 1600
GAP_MS = 350


def reading_ms(text: str) -> int:
    return max(MIN_BEAT_MS, len(text) * MS_PER_CHARACTER)


def _num(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else f"{value:.2f}".rstrip("0").rstrip(".")


def _with_unit(value: float, unit: str) -> str:
    return f"{_num(value)} {unit}".strip() if unit and unit != "%" else f"{_num(value)}{unit}"


_MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")
#: An approval's three answers, as they are said.
_ANSWERS = {"approve_once": "approve once", "approve_session": "approve for this session", "reject": "reject"}


def _spoken_day(text: str) -> str:
    when = day(text)
    return f"{when.day} {_MONTHS[when.month - 1]} {when.year}"


def _count(number: int, one: str, many: str) -> str:
    return f"1 {one}" if number == 1 else f"{number} {many}"


def _key_of(labels: list, index: int) -> Optional[str]:
    """The key an element takes from its label, or None when the label gives it none."""
    return label_keys(labels)[index]


def describe(window: WindowSpec, key: str) -> str:
    """How a person would name one element of a window."""
    if key == WHOLE_WINDOW:
        return window.title
    data = window.data()
    if isinstance(data, ChartDiff):
        return f"{key} in {window.title}"
    if isinstance(data, SplitDiff):
        return next((row.label for row in data.rows if row.key == key), key)
    if isinstance(data, EntityCard):
        return next((f"{item.label} of {data.name}" for item in data.fields if item.key == key), key)
    if isinstance(data, Timeline):
        return next((event.label for event in data.events if event.id == key), key)
    if isinstance(data, MapPin):
        return next((pin.label for pin in data.pins if pin.id == key), key)
    if isinstance(data, ImageCanvas):
        return next((region.label for region in data.regions if region.id == key), key)
    if isinstance(data, ActionDeck):
        return next((action.label for action in data.actions if action.id == key), key)
    if isinstance(data, (Chart, Table, Matrix)):
        return f"{key} in {window.title}"
    if isinstance(data, Steps):
        return next((step.title for step in data.steps if step.id == key), key)
    if isinstance(data, Kanban):
        return next((card.title for column in data.columns for card in column.cards if card.id == key), key)
    if isinstance(data, Tree):
        return next((node.label for node in data.nodes if node.id == key), key)
    if isinstance(data, Poll):
        return next((option.label for option in data.options if option.id == key), key)
    if isinstance(data, Form):
        return next((item.label for item in data.fields if item.id == key), key)
    if isinstance(data, Diff):
        return next((change.heading or change.id for change in data.changes if change.id == key), key)
    if isinstance(data, Approval):
        return f"the choice to {_ANSWERS.get(key, key)}"
    if isinstance(data, Schedule):
        return next((item.label for item in data.items if item.id == key), key)
    return key


def _window_beat(window: WindowSpec) -> tuple[str, Optional[str]]:
    """One sentence about a window, and the element in it worth pointing at."""
    data = window.data()
    if isinstance(data, ChartDiff):
        best, gap = None, -1.0
        for index, (now, before) in enumerate(zip(data.current.values, data.baseline.values)):
            if now is not None and before is not None and abs(now - before) > gap:
                best, gap = index, abs(now - before)
        if best is None:
            return f"{window.title}.", None
        now, before = data.current.values[best], data.baseline.values[best]
        sentence = (f"{window.title}: {data.current.label} is {_with_unit(now, data.unit)} at {data.x_axis[best]}, "
                    f"against {_with_unit(before, data.unit)} for {data.baseline.label}.")
        if data.threshold is not None and now > data.threshold >= before:
            sentence += f" That is over the limit of {_with_unit(data.threshold, data.unit)}."
        return sentence, data.x_axis[best]
    if isinstance(data, SplitDiff):
        differing = [row for row in data.rows if (row.change or ("same" if row.left == row.right else "changed")) != "same"]
        if not differing:
            return f"{window.title}: {data.left_label} and {data.right_label} match on all {len(data.rows)} rows.", None
        return (f"{window.title}: {len(differing)} of {len(data.rows)} rows differ between {data.left_label} and "
                f"{data.right_label}, starting with {differing[0].label}."), differing[0].key
    if isinstance(data, Timeline):
        first, last = data.events[0], data.events[-1]
        if len(data.events) == 1:
            return f"{window.title}: {first.label} at {first.ts}.", first.id
        return f"{window.title}: {len(data.events)} events, from {first.label} at {first.ts} to {last.label} at {last.ts}.", first.id
    if isinstance(data, EntityCard):
        return f"{window.title}: {data.name}" + (f", {data.subtitle}." if data.subtitle else "."), None
    if isinstance(data, MapPin):
        worst = next((pin for level in ("critical", "warning") for pin in data.pins if pin.severity == level), data.pins[0])
        count = "one place" if len(data.pins) == 1 else f"{len(data.pins)} places"
        return f"{window.title}: {count}" + (f" in {data.region}" if data.region else "") + f", {worst.label} first.", worst.id
    if isinstance(data, ImageCanvas):
        return f"{window.title}: {data.alt}.", data.regions[0].id if data.regions else None
    if isinstance(data, ActionDeck):
        labels = [action.label for action in data.actions]
        choices = labels[0] if len(labels) == 1 else ", ".join(labels[:-1]) + " or " + labels[-1]
        return (f"{data.prompt} " if data.prompt else "Your call: ") + f"{choices}.", None
    return _card_beat(window, data)


def _card_beat(window: WindowSpec, data) -> tuple[str, Optional[str]]:
    """The same for a card: what it holds in a sentence, and the element that matters most."""
    title = window.title
    if isinstance(data, Chart):
        # The highest value anywhere on the chart, and whose it is.
        best = None
        for series in data.series:
            points = list(enumerate(series.values)) if series.values is not None else [(x, y) for x, y in series.points]
            for at, value in points:
                if value is not None and (best is None or value > best[2]):
                    best = (series.name, at, value)
        if best is None:
            return f"{title}.", None
        name, at, value = best
        if data.categories is not None:
            key, where = _key_of(list(data.categories), at), data.categories[at]
        else:
            key = where = number_key(at)
        return f"{title}: {name} is highest at {where}, {_with_unit(value, data.unit)}.", key
    if isinstance(data, Table):
        columns = data.columns[0] if len(data.columns) == 1 else ", ".join(data.columns[:-1]) + " and " + data.columns[-1]
        return f"{title}: {_count(len(data.rows), 'row', 'rows')} of {columns}.", None
    if isinstance(data, Stats):
        index = next((index for state in ("bad", "warn") for index, item in enumerate(data.items) if item.state == state), 0)
        item = data.items[index]
        value = _num(item.value) if isinstance(item.value, (int, float)) else item.value
        figure = f"{value} {item.unit}".strip() if item.unit != "%" else f"{value}%"
        return f"{title}: {item.label} is {figure}.", _key_of([one.label for one in data.items], index)
    if isinstance(data, Steps):
        done = sum(1 for step in data.steps if step.state == "done")
        sentence = f"{title}: {done} of {_count(len(data.steps), 'step', 'steps')} done"
        failed = next((step for step in data.steps if step.state == "failed"), None)
        doing = next((step for step in data.steps if step.state == "doing"), None)
        if failed:
            return f"{sentence}. {failed.title} failed.", failed.id
        if doing:
            return f"{sentence}. Now on: {doing.title}.", doing.id
        return f"{sentence}.", None
    if isinstance(data, Kanban):
        parts = [f"{len(column.cards)} in {column.title}" for column in data.columns]
        return f"{title}: {', '.join(parts)}.", None
    if isinstance(data, Tree):
        done = sum(1 for node in data.nodes if node.status == "done")
        stuck = next((node for state in ("failed", "blocked") for node in data.nodes if node.status == state), None)
        sentence = f"{title}: {done} of {_count(len(data.nodes), 'task', 'tasks')} done"
        if stuck:
            return f"{sentence}. {stuck.label} is {stuck.status}.", stuck.id
        return f"{sentence}.", None
    if isinstance(data, Matrix):
        states = [[cell if isinstance(cell, str) else cell.state for cell in row.cells] for row in data.rows]
        failed = sum(row.count("fail") for row in states)
        total = sum(len(row) for row in states)
        if not failed:
            return f"{title}: no failures in {_count(total, 'check', 'checks')}.", None
        first = next(index for index, row in enumerate(states) if "fail" in row)
        return (f"{title}: {failed} of {_count(total, 'check', 'checks')} failed, first in {data.rows[first].label}.",
                _key_of([row.label for row in data.rows], first))
    if isinstance(data, Poll):
        return f"{data.question} {'Pick any that apply.' if data.multiple else 'Pick one.'}", None
    if isinstance(data, Form):
        first = data.fields[0]
        return f"{title}: {_count(len(data.fields), 'thing', 'things')} to fill in, starting with {first.label}.", first.id
    if isinstance(data, Diff):
        where = f" to {data.subject}" if data.subject else ""
        return f"{title}: {_count(len(data.changes), 'proposed change', 'proposed changes')}{where}, for you to accept or reject.", data.changes[0].id
    if isinstance(data, Approval):
        # Said aloud as plainly as it is written on the card: an answer here is a report, not a permission.
        asked = data.action if data.action.endswith((".", "!", "?")) else data.action + "."
        return (f"{title}: {asked} The risk is given as {data.risk}. "
                "Your answer is reported to the app that asked and does nothing else."), None
    if isinstance(data, Schedule):
        first = min(item.start for item in data.items)
        last = max(item.end or item.start for item in data.items)
        stuck = next((item for state in ("failed", "blocked") for item in data.items if item.status == state), None)
        sentence = f"{title}: {_count(len(data.items), 'item', 'items')}, from {_spoken_day(first)} to {_spoken_day(last)}."
        if stuck:
            return f"{sentence} {stuck.label} is {stuck.status}.", stuck.id
        return sentence, None
    return f"{title}.", None


_RELATION = {
    "CAUSAL_SUSPECT": "{a} lines up with {b}, a possible cause.",
    "CAUSES": "{a} leads to {b}.",
    "BEFORE_AFTER": "{a} comes before {b}.",
    "SAME_ENTITY": "{a} and {b} are the same thing.",
    "REFERENCES": "{a} refers to {b}.",
    "CONTRADICTS": "{a} disagrees with {b}.",
}


def script_for(scene: SceneSpawn, earlier: Optional[Entry] = None) -> list[Beat]:
    """The beats to narrate: the provider's own, or ones written from the scene.

    ``earlier`` is a resolved storyline this one follows on from; it is named first so the
    person hears the thread, not a cold start.
    """
    beats: list[Beat] = []
    if earlier and (earlier.summary or earlier.title):
        beats.append(Beat(id="follows", say=f"Following up on {earlier.summary or earlier.title}."[:400]))
    if scene.briefing and scene.briefing.beats:
        return (beats + list(scene.briefing.beats))[:24]
    opening = scene.title or scene.hypothesis
    if opening:
        beats.append(Beat(id="open", say=opening if opening.endswith((".", "!", "?")) else f"{opening}."))
    for window in scene.windows:
        sentence, key = _window_beat(window)
        beats.append(Beat(id=f"w-{window.id}"[:64], say=sentence[:400], window=window.id, focus_key=key))
    for index, link in enumerate(scene.links):
        source, target = scene.window(link.from_window), scene.window(link.to_window)
        if not source or not target:
            continue
        pattern = _RELATION.get(link.relation, "{a} moves with {b}.")
        sentence = pattern.format(a=describe(source, link.from_key), b=describe(target, link.to_key))
        beats.append(Beat(id=f"l-{index}", say=(sentence[0].upper() + sentence[1:])[:400], window=source.id, focus_key=link.from_key))
    return beats[:MAX_BEATS]


Mode = Literal["full", "silent", "held"]


@dataclass
class BriefingPolicy:
    """When Aurelia speaks up. The person's settings always win over what a provider asks for."""

    muted: bool = False
    quiet_from: Optional[clock_time] = None
    quiet_to: Optional[clock_time] = None
    snoozed_until: Optional[datetime] = None
    away: bool = False          # out of the way of a full-screen app

    def quiet(self, now: datetime) -> bool:
        if self.quiet_from is None or self.quiet_to is None or self.quiet_from == self.quiet_to:
            return False
        moment = now.time()
        if self.quiet_from < self.quiet_to:
            return self.quiet_from <= moment < self.quiet_to
        return moment >= self.quiet_from or moment < self.quiet_to  # across midnight

    def mode(self, now: datetime, wants_voice: bool = True) -> Mode:
        """``held``: nothing opens or speaks, the storyline waits in the dock.
        ``silent``: windows and captions, no voice. ``full``: windows, captions and voice."""
        if self.away or (self.snoozed_until and now < self.snoozed_until) or self.quiet(now):
            return "held"
        return "silent" if self.muted or not wants_voice else "full"

    def snooze(self, now: datetime, minutes: int) -> None:
        from datetime import timedelta
        self.snoozed_until = now + timedelta(minutes=max(1, minutes))


def recap(entries: Sequence[Entry], open_titles: Sequence[str]) -> list[str]:
    """The story so far, as sentences: what was resolved and how, and what is still open."""
    resolved = [entry for entry in entries if entry.resolved_at is not None]
    lines: list[str] = []
    total = len(resolved) + len(open_titles)
    if not total:
        return ["Nothing to report. No storylines have been opened."]
    lines.append("One storyline so far." if total == 1 else f"{total} storylines so far.")
    for entry in resolved[-5:]:
        ending = {"ttl": "expired unanswered", "user": "acknowledged by you"}.get(entry.resolved_by, "resolved")
        lines.append(f"{entry.title or entry.storyline_id}: {entry.summary}." if entry.summary and entry.summary != entry.title
                     else f"{entry.title or entry.storyline_id}, {ending}.")
    if open_titles:
        lines.append("Still open: " + "; ".join(open_titles[:5]) + ".")
    return lines
