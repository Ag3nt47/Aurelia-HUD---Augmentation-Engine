"""Two articles side by side, and what an article has to do with the rest. No internet is asked."""

from aurelia.mind.articles import Article, compare, figures_in, names_in, relate, spoken, voices_in

ONE = Article("Earthquake of magnitude 7.1 strikes southern Peru, killing at least 12", "The Herald", "2026-12-27", "Ana Ruiz", """A powerful earthquake of magnitude 7.1 struck southern Peru on Sunday, killing at least 12 people and injuring more than 200, officials said.
The quake hit at 05:36 local time near the city of Arequipa, according to the US Geological Survey. Buildings shook in Cusco, 320 km away, and tourists were evacuated from Machu Picchu.
President Maria Flores said the government would send $40 million in emergency aid. "We will rebuild every home," she told reporters in Lima.
Roads to several villages remain blocked by landslides. About 3,000 homes were damaged, the civil defence agency said.""", "https://herald.example/world/peru-quake")
TWO = Article("Peru earthquake: death toll rises to 15 as rescuers reach villages | World news", "The Courier", "2026-12-28", "Tom Hill", """The death toll from the earthquake that struck southern Peru has risen to 15, with more than 200 people injured, authorities said on Monday.
The magnitude 7.1 quake was centred near Arequipa, Peru's second city. Rescuers reached the village of Chivay after landslides had cut it off for a day.
Seismologist Carlos Vega said aftershocks could continue for weeks. The government has promised $40 million in aid, but opposition leader Jorge Paz said it was too little.
In Cusco, the railway to Machu Picchu was closed for inspections. About 4,500 homes were damaged, according to the United Nations.""", "https://courier.example/2026/dec/28/peru")
OTHER = Article("New telescope spots the most distant galaxy yet", "Science Daily", "2026-12-20", "", "Astronomers using a new telescope have found a galaxy that formed 280 million years after the Big Bang. "
                "Dr Lin Wu said the find was a surprise. The galaxy is small but bright, and its light took 13 billion years to arrive.")


def test_two_reports_of_one_event_are_told_apart_by_their_figures():
    both = compare(ONE, TWO)
    assert both.same_story and both.alike > 60
    assert {"Peru", "Arequipa", "Cusco", "Machu Picchu"} <= set(both.both)
    assert ("the death toll", "12", "15") in both.differ
    assert any(what.startswith("homes") and (a, b) == ("3,000 homes", "4,500 homes") for what, a, b in both.differ)
    assert ("the magnitude", "7.1") in both.agree and ("the injured", "200") in both.agree and any(value == "$40 million" for _, value in both.agree)
    assert "President Maria Flores" in both.voices_one and "Jorge Paz" in both.voices_two
    assert "Chivay" in both.names_two and "Lima" in both.names_one
    said = both.words()
    assert said.startswith("The Herald and The Courier write about the same story.") and "They differ on the death toll: The Herald says 12, The Courier says 15." in said
    assert "The Courier's is a day newer." in said and "Only The Herald lets President Maria Flores speak." in said
    rows = both.rows()
    assert rows[0] == ["Differs: the death toll", "12", "15"] and ["Published", "2026-12-27", "2026-12-28"] in rows
    assert all(len(cell) <= 110 for row in rows for cell in row)


def test_two_different_stories_are_called_that():
    both = compare(ONE, OTHER)
    assert not both.same_story and not both.differ and not both.agree
    assert both.words().startswith("These are two different stories.") and "They have no name in common." in both.words()


def test_a_figure_needs_to_say_what_it_counts():
    told = {(f.said, f.unit) for f in figures_in("The quake hit at 05:36 in 2026. It measured 7.1 in magnitude. 40% of 3,000 homes fell, and $2.5 billion is needed. Two bridges fell. Nine were hurt.")}
    assert ("40%", "percent") in told and ("3,000 homes", "hom") in told and ("$2.5 billion", "money") in told and ("7.1", "magnitude") in told
    assert not any(said.startswith(("05", "36", "2026")) for said, _ in told)


def test_names_and_voices_are_found_without_the_word_that_opens_a_sentence():
    names = names_in("However, the mayor of Lima said nothing. Maria Flores visited Cusco. The visit to Cusco was short.")
    assert "Lima" in names and "Maria Flores" in names and names["Cusco"] == 2 and "However" not in names and "The" not in names
    assert voices_in('"It was loud," Maria Flores said. According to Carlos Vega Ruiz, more will follow.') == ["Maria Flores", "Carlos Vega Ruiz"]


def test_an_article_is_tied_to_notes_and_to_things_looked_at():
    ties = relate(TWO, [("Peru notes", ["Lima", "Cusco", "Machu Picchu"]), ("Shopping", ["Milk"])], ["railway", "lion"])
    assert ties[0] == "Peru notes: both name Cusco and Machu Picchu" and any("railway" in t for t in ties) and not any("lion" in t or "Shopping" in t for t in ties)


def test_what_is_said_is_cut_between_sentences():
    pieces = spoken("One is short. " + "Two is a much longer sentence that goes on. " * 8, 120)
    assert all(len(p) <= 120 for p in pieces) and pieces[0].startswith("One is short.") and len(pieces) > 2
