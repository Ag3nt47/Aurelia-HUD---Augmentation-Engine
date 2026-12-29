"""Places, dates and what a task needs: what is found in a text, and what is brought up because of it."""

import json
from datetime import datetime, timedelta, timezone

import pytest

from aurelia.mind.agenda import Agenda, Event, read_calendar, read_events, read_when
from aurelia.mind.braid import Braid
from aurelia.mind.commands import understand
from aurelia.mind.foresight import Foresight
from aurelia.mind.places import Atlas, distance_km, far, find, heading, look_up
from aurelia.mind.understanding import Attention
from aurelia.mind.workspace import Shelf, Workspaces, path_in
from aurelia.spatial import globe
from aurelia.spatial.schema import accept

NOW = datetime(2026, 12, 25, 10, 0).astimezone()   # a Friday
MAIL = ("Hi Sam,\nThe Falcon offsite is in Lisbon on Monday at 3pm.\nWe stay at 12 Harbour Street, Lisbon.\n"
        "The slides are at https://example.com/falcon-slides\nHalf the team flies in from Berlin.\nThe budget report is due Thursday.")


# -- places ----------------------------------------------------------------------------------------------
@pytest.mark.parametrize("text, names", [
    ("The offsite is in Lisbon on Friday.", ["Lisbon, Portugal"]),
    ("Austin said the Reading list is Nice.", []),
    ("From: Austin\nTo: Paris", []),
    ("Meet me in Austin, TX", ["Austin, Texas, United States"]),
    ("Reading, UK office", ["Reading, United Kingdom"]),
    ("Venue: Nice", ["Nice, France"]),
    ("We fly to New York from São Paulo via Frankfurt", ["New York, New York, United States", "São Paulo, Brazil", "Frankfurt, Germany"]),
    ("Meet at 1600 Pennsylvania Avenue, Washington, DC on Monday.", ["1600 Pennsylvania Avenue, Washington, United States"]),
    ("12 Harbour Street, Lisbon. Some fly from Madrid.", ["12 Harbour Street, Lisbon, Portugal", "Madrid, Spain"]),
    ("Paris, Texas", ["Paris, Texas, United States"]),
    ("The best man in May. Budget in March. Sam and Priya of Marketing.", []),
    ("Look at 40.7484, -73.9857", ["40.7484, -73.9857"]),
    ("Cologne is in Germany", ["Cologne, Germany"]),
    ("We drive from Las Vegas to Denver.", ["Las Vegas, Nevada, United States", "Denver, Colorado, United States"]),
    ("Visit to Washington next week.", ["Washington, United States"]),
    ("Rendez-vous à Genève mardi.", ["Geneva, Switzerland"]),
    ("Wir fahren nach Hamburg und Köln.", ["Hamburg, Germany", "Cologne, Germany"]),
    ("Vuelo desde Bogotá hacia Lima.", ["Bogotá, Colombia", "Lima, Peru"]),
    ("Customer sites in Auckland, New Zealand and Suva, Fiji.", ["Auckland, New Zealand", "Suva, Fiji"]),
    ("Delhi to Kathmandu by bus", ["Delhi, India", "Kathmandu, Nepal"]),
    ("Portland, Maine or Portland, OR?", ["Portland, Maine, United States", "Portland, Oregon, United States"]),
    ("Fly from JFK to LAX on Monday.", ["John F. Kennedy Airport (JFK), New York, United States", "Los Angeles Airport (LAX), California, United States"]),
    ("Arrive at Heathrow at 9am.", ["London Heathrow Airport (LHR), United Kingdom"]),
    ("The CEO met the CTO via the API and sent a PDF from HR.", []),
    ("Send the FAQ to DEN and the SAT scores to SEA team.", []),
    ("Sofia and Milan are joining the call.", []),
    ("The Berlin project is late. The Seoul release ships first.", []),
])
def test_a_name_is_a_place_when_the_words_around_it_say_so(text, names):
    assert [place.full for place in find(text)] == names


def test_looking_a_place_up_and_measuring_from_it():
    london, lisbon = look_up("London"), look_up("lisbon")
    assert 1550 < distance_km(london, lisbon) < 1620 and heading(london, lisbon) == "south-west"
    assert look_up("Paris, TX").state == "TX" and look_up("Köln").name == "Cologne" and look_up("my phone") is None
    assert look_up("95.0, 10.123456") is None
    assert far(1772.4) == "1,772 km" and far(12.2) == "12 km" and far(3.14) == "3.1 km"
    assert look_up("Tokyo").clock(datetime(2026, 7, 1, 12, tzinfo=timezone.utc)).hour == 21


def test_a_long_text_is_read_in_no_time():
    import time
    find("warm up in Lisbon")
    began = time.perf_counter()
    find("The Team Of Many Capital Words Met Again. " * 480)
    assert time.perf_counter() - began < 0.5


def test_the_lines_of_the_world_are_where_they_belong():
    coasts, borders = globe.lines()
    assert len(coasts) > 1000 and len(borders) > 300
    x, y = globe.forward(38.72, -9.14)
    assert globe.back(x, y) == pytest.approx((38.72, -9.14))
    assert globe.within(coasts, (x - 0.002, y - 0.002, x + 0.002, y + 0.002), 0)          # Lisbon is by the sea
    x, y = globe.forward(50.0, 90.0)
    assert not globe.within(coasts, (x - 0.002, y - 0.002, x + 0.002, y + 0.002), 0)      # and the Altai is not


# -- dates -------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("text, title, start, all_day, due", [
    ("Maths homework is due Friday.", "Maths homework", "2026-12-25 00:00", True, True),
    ("The Falcon review is on Monday at 3pm in Lisbon.", "Falcon review", "2026-12-28 15:00", False, False),
    ("Call with Sam at 5", "Call with Sam", "2026-12-25 17:00", False, False),
    ("Essay submission: 14 January", "Essay submission", "2027-01-14 00:00", True, True),
    ("The release moved to Friday next week", "Release", "2027-01-01 00:00", True, False),
    ("meeting in 20 minutes", "Meeting", "2026-12-25 10:20", False, False),
    ("Submit the lab report by next Tuesday", "Submit the lab report", "2026-12-29 00:00", True, True),
    ("Lunch at noon with Priya", "Lunch with Priya", "2026-12-25 12:00", False, False),
    ("Flight to Porto on Jan 4 at 07:15", "Flight to Porto", "2027-01-04 07:15", False, False),
])
def test_dates_as_people_write_them(text, title, start, all_day, due):
    event, = read_events(text, "x", NOW)
    assert (event.title, f"{event.start:%Y-%m-%d %H:%M}", event.all_day, event.due) == (title, start, all_day, due)


@pytest.mark.parametrize("text", ["The meeting was on 3 March 2020.", "I saw 3 cats on Monday.", "Version 10.30 is out", "Meeting notes", "Release 31 February 2027"])
def test_what_is_no_date_to_keep(text):
    assert read_events(text, "x", NOW) == []


def test_a_house_number_is_no_time_of_day():
    assert read_events("The workshop is at 1 Macquarie Street, Sydney.", "x", NOW) == []
    event, = read_events("The workshop is at 1 Macquarie Street, Sydney at 4pm.", "x", NOW)
    assert event.start.hour == 16


def test_two_mails_from_two_people_do_not_contradict_each_other():
    from aurelia.mind.understanding import facts
    one = facts("From: Aiko\nTo: Sam\nDate: 3 May\n\nBudget: $50", "mail")
    assert [(f.key, f.value) for f in one] == [("budget", "$50")]


def test_an_airport_is_its_code_beside_a_pin():
    s = Setup()
    shown = s.read("flight.txt", "BA178 flight from JFK to LHR")
    pins = shown.scene["windows"][0]["payload"]["pins"]
    assert [pin["label"] for pin in pins] == ["JFK", "LHR"] and shown.said[1] == "It is 5,540 km from LHR."


def test_a_way_between_two_places():
    s = Setup()
    s.guess.atlas.home = look_up("Leeds")
    order = understand("Show me the flight from JFK to Heathrow")
    assert (order.name, order.text) == ("route", "from JFK to Heathrow")
    from aurelia.mind.places import ends_of
    ends = ends_of(order.text)
    shown = s.guess.map(ends[0], along=ends[1:], way=True)
    accept(shown.scene)
    assert shown.said[0] == "JFK to LHR is 5,540 km, about 7 hours in the air." and "at JFK and" in shown.said[1] and "5 hours ahead" in shown.said[1]
    assert [pin["label"] for pin in shown.scene["windows"][0]["payload"]["pins"]] == ["JFK", "LHR"]
    assert [p.name for p in ends_of("from Paris to Tokyo via Dubai")] == ["Paris", "Dubai", "Tokyo"]
    assert ends_of("from here to eternity") == []
    assert understand("how far is Lisbon from Berlin?").name == "route"


def test_coordinates_say_what_is_there():
    s = Setup()
    order = understand("What is at -33.8568, 151.2153?")
    assert (order.name, order.text) == ("map", "-33.8568, 151.2153")
    shown = s.guess.map(look_up(order.text))
    accept(shown.scene)
    assert shown.said[0].startswith("That is in Sydney, Australia")
    far_out = s.guess.map(look_up("0.0000, -140.0000"))
    assert " km " in far_out.said[0]


def test_a_time_that_has_passed_today_means_tomorrow():
    assert read_when("at 9:00", NOW)[0].day == 26 and read_when("at 11:00", NOW)[0].day == 25


ICS = (b"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:x\r\nBEGIN:VEVENT\r\nUID:a\r\nDTSTART:20261221T090000Z\r\nDTEND:20261221T091500Z\r\nRRULE:FREQ=DAILY;COUNT=10\r\n"
       b"EXDATE:20261227T090000Z\r\nSUMMARY:Standup\r\nLOCATION:https://meet.example.com/x\r\nEND:VEVENT\r\nBEGIN:VEVENT\r\nUID:b\r\nDTSTART;VALUE=DATE:20261231\r\nSUMMARY:Rent due\r\n"
       b"END:VEVENT\r\nBEGIN:VEVENT\r\nUID:c\r\nDTSTART:20261226T090000Z\r\nSTATUS:CANCELLED\r\nSUMMARY:Gone\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n")


def test_a_calendar_file_with_what_repeats_and_what_was_called_off():
    found = read_calendar(ICS, NOW)
    assert "Gone" not in [e.title for e in found]
    standups = [e for e in found if e.title == "Standup"]
    assert 27 not in [e.start.astimezone(timezone.utc).day for e in standups] and len(standups) >= 5
    assert standups[0].link == "https://meet.example.com/x" and not standups[0].where
    assert next(e for e in found if e.title == "Rent due").due


def test_the_agenda_keeps_tells_once_and_forgets(tmp_path):
    clock = [NOW]
    agenda = Agenda(tmp_path, clock_now=lambda: clock[0])
    agenda.note("Falcon review today at 11:00")
    assert agenda.note("nothing to see") is None
    assert agenda.due() == []
    clock[0] = NOW + timedelta(minutes=50)
    (event, stage), = agenda.due()
    assert event.title == "Falcon review" and stage == "soon" and agenda.due() == []
    again = Agenda(tmp_path, clock_now=lambda: clock[0])
    assert again.next().title == "Falcon review"
    assert again.finish("the falcon review").done and again.coming() == []
    # The same thing read somewhere is not a second one, and something else at that time clashes.
    agenda.see("Falcon review today at 11:00 as planned", "mail")
    assert len(agenda.coming()) == 1
    other, = agenda.see("Dentist appointment today at 11:15", "note")
    assert [e.title for e in agenda.clashes(other)] == ["Falcon review"]


def test_a_calendars_private_address_is_kept_for_this_person_only(tmp_path):
    import os
    import stat
    Agenda(tmp_path, ["https://calendar.example.com/private-key/basic.ics"])
    assert Agenda(tmp_path).calendars == ["https://calendar.example.com/private-key/basic.ics"]
    if os.name == "posix":
        assert stat.S_IMODE((tmp_path / "calendars.txt").stat().st_mode) == 0o600


def test_a_calendar_that_cannot_be_read_never_shows_its_address(tmp_path, caplog):
    agenda = Agenda(tmp_path, [str(tmp_path / "secret-name.ics")])
    agenda._read()
    assert "secret-name" not in agenda.trouble + caplog.text and agenda.trouble


# -- workspaces ----------------------------------------------------------------------------------------------
def test_workspaces_are_kept_and_found_by_name_or_kind(tmp_path):
    shelf = Workspaces(tmp_path)
    assert shelf.save("Coding", ["/usr/bin/code", "/usr/bin/code", ""]) == ["/usr/bin/code"]
    again = Workspaces(tmp_path)
    assert again.find("fix the login bug") == "coding" and again.find("Coding") == "coding" and again.find("bake a cake") == ""
    assert path_in("notes.txt (~/work) - gedit") == "~/work/notes.txt" and path_in("Inbox - Mail") == ""


def test_a_plan_gathers_what_was_read_about_the_task():
    braid, shelf = Braid(), Shelf()
    braid.look(Attention("Offsite mail", "Mail", "", "line", "", MAIL), 3)
    shelf.put("Offsite mail", MAIL + " https://example.com")
    shelf.put("Cooking", "https://example.com/pasta")
    plan = Workspaces().plan("falcon offsite", braid, shelf)
    assert [(item.what, item.why, item.name) for item in plan.items] == [("https://example.com/falcon-slides", "Offsite mail", "example.com/falcon-slides")]


# -- what is brought up -----------------------------------------------------------------------------------------
class Setup:
    def __init__(self):
        self.t = 100.0
        self.braid, self.agenda = Braid(), Agenda(clock_now=lambda: NOW)
        self.guess = Foresight(self.braid, self.agenda, Workspaces(), now=lambda: self.t)

    def read(self, subject, text, sentence=""):
        attention = Attention(subject, "Mail", "", "line", sentence, text)
        self.braid.look(attention, 3)
        showing = self.guess.read(attention)
        if showing:
            accept(showing.scene)
            self.guess.was_shown(showing)
        return showing


def test_a_place_brings_up_a_map_and_says_how_it_ties_in():
    s = Setup()
    s.guess.atlas.home = look_up("Leeds")
    s.read("notes.txt", "The Falcon team works from Berlin.\nBudget: 5900")
    s.t += 60
    shown = s.read("Offsite mail", "The Falcon offsite is in Lisbon on Monday at 3pm.")
    assert shown.kind == "map" and shown.places[0].name == "Lisbon"
    assert shown.said[0].startswith("Lisbon is in Portugal") and "From home it is 1,772 km south." in shown.said
    assert "Berlin, which notes.txt names; both are about Falcon." in shown.said[2]
    assert any("Falcon offsite" in line for line in shown.said)
    beats = shown.scene["briefing"]["beats"]
    assert [beat["focus_key"] for beat in beats[:3]] == ["p0", "p1", "p2"]


def test_what_was_shown_or_put_away_does_not_come_back_by_itself():
    s = Setup()
    first = s.read("a", "The offsite is in Lisbon.")
    s.t += 60
    assert s.read("a", "The offsite is in Lisbon.") is None
    s.t += 3600
    assert s.read("a", "The offsite is in Lisbon.") is not None
    s.guess.put_away(first.key)
    s.t += 36000
    assert s.read("a", "The offsite is in Lisbon.") is None


def test_two_windows_never_come_at_once_and_the_date_gets_its_turn():
    s = Setup()
    assert s.read("mail", MAIL, "The Falcon offsite is in Lisbon on Monday at 3pm.").kind == "map"
    assert s.read("mail", MAIL, "The budget report is due Thursday.") is None
    s.t += 20
    day = s.read("mail", MAIL, "The budget report is due Thursday.")
    assert day.kind == "day" and day.said == ["Budget report on Thursday, says mail."]


def test_a_date_that_clashes_says_so():
    s = Setup()
    s.agenda.note("Dentist on Monday at 15:10")
    shown = s.read("mail", "The Falcon review is on Monday at 3pm.")
    assert "You already have Dentist then." in shown.said


def test_two_that_are_too_far_apart_cannot_both_be_kept():
    s = Setup()
    s.agenda.note("Falcon review in Lisbon on Monday at 9:00")
    shown = s.guess.day(s.agenda.see("Dinner in Tokyo on Monday at 18:00", "mail")[0])
    assert any(said.startswith("You cannot keep both that and Falcon review") and "hours" in said for said in shown.said), shown.said
    near = s.guess.day(s.agenda.see("Lunch in Porto on Monday at 14:00", "mail")[0])
    assert not any("Falcon review" in said for said in near.said), near.said


def test_getting_ready_lists_everything_before_anything_opens():
    s = Setup()
    s.read("mail", MAIL)
    shown = s.guess.prepare("falcon offsite")
    accept(shown.scene)
    assert shown.event.title == "Falcon offsite" and shown.places[0].name == "Lisbon"
    table = shown.scene["windows"][0]["payload"]
    assert table["rows"] == [["example.com/falcon-slides", "mail"]]
    empty = s.guess.prepare("piano practice")
    accept(empty.scene)
    assert "save this as my" in empty.said[-1]


def test_a_trip_is_known_by_where_it_goes():
    s = Setup()
    s.read("mail", "Dinner with Aiko is in Kyoto on 7 January at 8pm.\nTrain: https://example.com/kyoto-train")
    shown = s.guess.prepare("Kyoto trip")
    assert shown.event.title == "Dinner with Aiko" and shown.places[0].name == "Kyoto" and shown.plan.items


def test_places_and_schedule_in_words():
    def order(text):
        found = understand(text)
        return (found.name, found.text) if found else None
    assert order("Aurelia, where is Lisbon?") == ("map", "Lisbon")
    assert order("show me a map of Porto") == ("map", "Porto")
    assert order("put this on the map") == ("map", "this")
    assert order("Show me Arusha on a map.") == ("map", "Arusha")
    assert order("My home is in Leeds.") == ("home", "Leeds")
    assert order("remind me to call Sam at 3pm tomorrow") == ("remind", "call Sam at 3pm tomorrow")
    assert order("what's next?")[0] == "agenda" and order("what is on today")[0] == "agenda"
    assert order("save this as my coding workspace") == ("save_workspace", "coding")
    assert order("set up for coding") == ("prepare", "coding")
    assert order("prepare my maths homework") == ("prepare", "maths homework")
    assert order("I finished the essay") == ("finished", "essay")
    assert order("check for updates")[0] == "update" and order("hide the instruments")[0] == "visor_off"
    assert order("why is the build failing") is None


def test_a_stay_of_several_days_and_a_park_make_a_trip():
    from datetime import datetime
    from aurelia.mind.agenda import Agenda, read_events
    from aurelia.mind.trip import plan_trip
    from aurelia.mind.workspace import Shelf
    now = datetime(2026, 12, 26, 20).astimezone()
    camp = read_events("Camp: Serengeti National Park, 6 to 11 January.", "Safari.txt", now)[0]
    assert (camp.title, camp.where, camp.when(now)) == ("Camp", "Serengeti National Park, Tanzania", "from 6 to 11 January")
    assert read_events("The conference runs from 28 December to 3 January.", "", now)[0].when(now) == "from 28 December to 3 January"
    agenda = Agenda(clock_now=lambda: now)
    agenda.see("Our flight lands in Arusha, Tanzania on 5 January 2027 at 14:20.", "Mail")
    agenda.see("The camp is in Serengeti National Park, from 6 to 11 January.", "Mail")
    trip = plan_trip("trip to Arusha", agenda, Shelf())
    assert [(s.place.name, s.nights) for s in trip.stops] == [("Arusha", 1), ("Serengeti National Park", 5)]
    assert not agenda.coming(7) and len(agenda.coming(200)) == 2


def test_what_is_far_ahead_is_still_the_schedule_and_a_date_is_told_once():
    s = Setup()
    s.agenda.note("Dentist on 20 February at 15:10")
    assert s.guess.schedule(7) is not None and s.guess.schedule(1) is None
    s.read("mail", "The Falcon review is in Lisbon on Monday at 3pm.")
    s.t += 60
    day = s.read("mail", "The Falcon review is in Lisbon on Monday at 3pm.")
    assert day.kind == "day" and day.said == ["Shall I keep “Falcon review” for you?"]


def test_a_small_town_is_known_where_its_country_is_named():
    from aurelia.mind.places import find
    assert [p.full for p in find("Our flight lands in Bergen, Norway. The cabin is in Tromsø, from 6 to 11 March.")] == ["Bergen, Norway", "Tromsø, Norway"]
    assert find("in Queenstown, New Zealand")[0].country == "NZ" and find("Banff, Canada")[0].country == "CA"
    assert find("We met in London and spoke about Canada.")[0].country == "GB"
    assert find("The cabin is in Moab, he said.") == []


def test_a_town_counts_after_a_place_of_its_country_and_after_going_on_to():
    """Seen in the real program: "We fly to Oslo and go on to Tromso by train" gave a map of Oslo alone."""
    from aurelia.mind.places import find
    assert [p.full for p in find("We fly to Oslo on 9 February and go on to Tromso by train.")] == ["Oslo, Norway", "Tromsø, Norway"]
    assert [p.full for p in find("We land in Madrid and head to Toledo on Sunday.")] == ["Madrid, Spain", "Toledo, Spain"]
    assert find("The cabin near Tromso is booked.") == []         # by itself, written like this, it stays a word
    assert find("Later we go on to the next point.") == []
