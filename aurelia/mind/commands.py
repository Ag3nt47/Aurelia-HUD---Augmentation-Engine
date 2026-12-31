"""What can be asked of the HUD itself. These are understood here, at once, with or without a model."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable, Optional

from . import spoken
from .abilities import CATALOGUE

#: Her name, also as a listener writes it down that does not know it: "or Elia", "or a liar", "or rely on", "Orlia".
_NAME = r"(?:aur[aeiouy]*l+[aeiouy]*(?:'?s)?|or[aeiouy]*l[aeiouy]{2,3}[hs]?|or,? (?:elia[sh]?|a liar|rely (?:on|a)|l(?:yia|eah|iah?)))"
CALLED = re.compile(rf"^\s*(?:hey,? |ok(?:ay)?,? |hi,? |so,? |or,? (?=aur))?{_NAME}\b[\s,.!:?-]*", re.IGNORECASE)

#: Each is the whole of what was said, not a word inside it: "stop" is an order, "stop the server
#: from crashing" is a request.
_CONSILIUM = r"(the )?(con[sc]il+ium|council|counsel)"         # as it is heard, too
_GLOBE = r"(?:the |a |your )?(?:3d |live )?(?:globe|god'?s eye(?: view)?)"
_PATTERNS: tuple[tuple[str, str], ...] = (
    ("lay_out_copied", r"(lay out|break down|(make|build|show|give me) (me )?(a |the )?(card|board|breakdown|layout) (of|for|from)) (what i (just )?(copied|selected|marked|highlighted)|(my|the) (clipboard|selection))"),
    ("copied", r"(what did i (just )?(copy|select|mark|highlight)|what(['’]s| is) (in|on) (my|the) clipboard|what do(es)? (what i (just )?(copied|selected|marked|highlighted)|(my|the) (clipboard|selection)) say"
               r"|(read|say|tell me|summari[sz]e|explain|sum up) (me |to me )?(what i (just )?(copied|selected|marked|highlighted)|(my|the) (clipboard|selection))( to me)?)"),
    ("lay_out", r"(lay (this|that|it) out|(make|build|show|give me) (me )?(a |the )?(card|board|breakdown|layout) (of|for|from) (this|that|it)|(show|put) (this|that|it) (as|on) (a )?cards?|break (this|that|it) down)"),
    ("noca_stop", r"(stop noca|noca,? stop|(stop|cancel|end) the noca task|cancel noca)"),
    ("noca_health", r"((is|do you have) noca( (there|here|installed|ready|running|working|set up))?|check noca|noca (health|version))"),
    ("noca_status", r"(how is noca (doing|getting on)|noca (status|progress)|what is noca doing|is noca (done|finished)( yet)?)"),
    ("stop", r"(stop|halt|abort|freeze|cancel( that| it)?|enough|stop (it|that|everything|now|talking)|never ?mind|be quiet|quiet|shut up|hush)"),
    ("help", r"(help( me)?|what can (you|i) (do|say|ask)( here)?|(show me |what are )?(the |your |my )?(keys|commands|shortcuts)|how do(es)? (this|you) work)"),
    ("brief", r"(brief me|give me (a |the )?(brief|briefing|rundown|summary)|catch me up|what('s| is) (the story|going on|happening)( so far)?|where (are|were) we|status( report)?|sitrep)"),
    ("what", r"(what('s| is) (this|that|here)|what am i (looking at|pointing at|on))"),
    ("what_changed", r"(what('s| is| has)? (changed|different|new) (here|in (this|the|that) (picture|photo|image|video|page|scene|clip))( since( then| before| i looked)?)?|spot the differences?)"),
    ("figure", r"(figure|work) (this|that|it) out( for me)?|(figure|work) out (what (this|that) is|how (this|that|it) works|what to do( here| next)?|the rules)|how does (this|that|it) work|what (do|should|can) i do (here|next)|"
               r"what are the rules( here| of this)?|how (do|would) (i|you) (play|use|solve|win) (this|that|it)|help me (with|solve|win|play) (this|that|it)|what is the (best|next) (move|step)( here)?"),
    ("document", r"(analy[sz]e|go through|read through|sum up|summari[sz]e|review|check) (this|that|the|my) (document|doc|file|note|notes|paper|report|essay|draft|research|text|letter)( for me)?|"
                 r"what (is|'s) (in|open in|left to do in|still open in) (this|that|the|my) (document|doc|file|note|notes|paper|report|draft)|what (is|'s) still open( here| in (this|it))?"),
    ("edit", r"(delete|remove|erase|cut) (this|that)( word| line| sentence| paragraph)?|(make|turn) (this|that|it)( word| line)? (bold|italic|italics|underlined)|(bold|italici[sz]e|underline) (this|that|it)( word| line)?|"
             r"select (this|that)( word| line| sentence| paragraph)?|select (all|everything)|undo( that| it)?|redo( that| it)?|save (this|the|my) (document|doc|file|note|notes)|save it"),
    ("zoom", r"zoom (in|out)( (here|there|on (this|that|it|the map)))?( a (bit|little|lot)| more| further| closer)?( on the map)?|(closer|further (out|away))( on the map)?"),
    ("pan", r"((pan|drag)( the)?( map| globe| view)?|(move|go|scroll)( on)? the (map|globe|view)|(move|go|head)) (to the )?(north|south|east|west)( on the map| a (bit|little|lot))?|"
            r"((pan|drag)( the)?( map| globe| view)?|(move|go|scroll)( on)? the (map|globe|view)) (to the )?(left|right|up|down)( on the map| a (bit|little|lot))?"),
    ("case", r"(who (did|done|has done) (it|this)|who (is|was) (the (thief|culprit|killer|murderer)|guilty|lying)|who(dunn?it| stole (it|this)| took (it|this))|what (does not|doesn't|does n't) (add up|fit( together)?|match)|what (is|'s) (wrong|off|odd) (with|in) (this|the|their) (story|case|statements?|alibis?|account)|(lay|set) out the case|"
             r"(build|make|show)( me)? (a|the) timeline( of (this|the case|events|the evening|the night))?|who was where( and when| when)?|(cross[- ]?check|check) (the |their |these )?(statements|alibis|story|stories|case|accounts)|"
             r"(who|which one) (is lying|lied)|open the case|work the case)"),
    ("write_up", r"(write|type|put|enter|note) (that|this|it|the (story|news|briefing|summary|findings)|what you found|your findings|what we (know|have))( all)? (up|down|in|into (the|this|my) (document|report|doc|note|page|file))( (in|into) (the|this|my) (document|report|doc|note|page|file))?( for me)?|(write|draft|type) (me )?(a |the )?(report|summary|write-?up|briefing)( (on|of|about) (this|that|it|the (story|news)))?( (in|into) (the|this|my) (document|report|doc|note|page|file))?"),
    ("headline", r"((open|read|show( me)?|go to|research|dig into) (the )?(first|second|third|fourth|fifth|sixth|seventh|eighth|last) (story|article|headline|report)( (further|in depth|deeper))?|(open|read|research|dig into) (the )?(story|article|headline|report) (number )?\d{1,2}( (further|in depth|deeper))?|"
                 r"(open|read) (the )?(first|second|third|fourth|fifth|sixth|seventh|eighth|last) one)"),
    ("news", r"(what are )?(the |today'?s |latest )*headlines|((open|go to|pull up|bring up|show( me)?|get( me)?|read( me)?|check) (the |today'?s |some |me the )*(latest |top |world )*(news|headlines)( (page|site|today|now))?( (about|on|from) .{2,80})?|"
             r"what('s| is) (in |new in )?(the )?(latest |top )?(news|headlines)( today| now)?( (about|on|from) .{2,80})?|what('s| is) (happening|going on|new) in the world( today| now)?)"),
    ("articles", r"(compare (the|these|those|both|the two|two|these two) (articles|stories|reports|pages)|(how|where) do (they|these|the (two )?(articles|stories|reports|pages)) (differ|disagree)|"
                 r"what do (they|these|the (two )?(articles|stories|reports|pages)) (agree|disagree) on|compare (this|it|that)( (article|story|report))? (with|to) (the )?(last|other|previous|first) (article|story|report|page)|"
                 r"(what|where) (is|are) the (difference|differences) between (the|these) (two )?(articles|stories|reports))"),
    ("relates", r"(how (does|do|is|are) (this|that|it|these|they) (relate|relates|related|tie|tied|connect|connected|link|linked)( in| up)?( (to|with) .+)?|what (has|does|have) (this|that|it) (got |have )?to do with .+|"
                r"(does|is) (this|that|it) (relate|related|tied|linked|connected) to .+|what (ties|links|connects) (this|that|it) (to|with) .+|connect the dots|(how (does|will|would|could|might|do) (this|that|it|these) (affect|change|touch|concern)|what (does|do|could|would) (this|that|it|these) (mean|change) for) .+)"),
    ("side_by_side", r"(side by side|(compare|put|lay|hold) (this|that|it|these two)( (one|car|picture|photo|dog|plane|thing))? (with|to|beside|next to|against) (the )?(last|previous|other|first|one|before|earlier|listing|picture|photo|image|car|dog|plane|that|i looked at| )+|compare (the |these |both )?(two )?(pictures|photos|images|cars|dogs|planes|things))"),
    ("where_else", r"((where|what) else (does|is|did|has) (this|that|it|the)( (picture|photo|image|frame|thing|one))?( (appear|been|show up|come up|used|found|seen))*( (online|on the (web|internet)))?|(reverse )?(image|picture) search( (this|that|it))?|(find|search|look)( the (web|internet)| google| bing| tineye)? (for )?(the )?(source|origin|original|copies)( of| for)? (this|that|the)( (picture|photo|image|frame))?|search (the (web|internet)|google|google lens|bing|tineye|online) (with|for|by|using) (this|that|the) (picture|photo|image|frame)|where (is|does) (this|that|the) (picture|photo|image) (come )?from)"),
    ("is_it_real", r"((is|was|are) (this|that|it|the|they)( (picture|photo|image|video|clip|one))? ((real|genuine|authentic|fake|faked|edited|photoshopped|altered|manipulated|doctored|changed|retouched|(made|generated) by (an )?(ai|computer|machine)|ai([ -](made|generated))?|a (deep ?)?fake)( or )?)+|(check|test) (this|that|it|the)( (picture|photo|image|video|clip))? (for )?(signs of )?(edit(s|ing)|tampering|fakes?|ai)|has (this|that|it)( (picture|photo|image|video))? been (edited|altered|photoshopped|changed|manipulated|retouched))"),
    ("where_taken", r"(where (was|were|is) (this|that|it|these|the)( (one|picture|photo|image|video|clip|scene))? (taken|shot|made|filmed|recorded)|(which|what) (country|place|city) is (this|that|it)( in)?|where in the world is (this|that|it)|(guess|find) (the )?(place|location|country)( of (this|the) (picture|photo|video))?|where is this)"),
    ("sources", r"((where|who) (does|did|do) (that|this|it|you|these)( facts?)? (come|get|have) (it |that |this )?from|(who|what) says so|(what('s| is| are)|show( me)?) (your|the|its) sources?|says who|how (old|recent|fresh) (is|are) (that|this|it|these)( (fact|facts|information|info|news))?)"),
    ("was_right", r"(it|that|you|she) (was|were) right( after all| the first time)?|(undo|take back) (the |that |my )?correction|no,? you were right"),
    ("wrong", r"((no,? )?(that|this|it)('s| is) (wrong|not (right|correct|true|it)|incorrect|false)|(you('re| are)|that('s| is) where you('re| are)) (wrong|mistaken)|wrong( (one|answer|name))?|(no,? )?(guess|try) again|next guess)"),
    ("compare", r"(compare( (this|these|them|both))?|what('s| is) (different|the difference)|what (changed|has changed)|do (they|these) (agree|match))"),
    ("which", r"which (of (my|the|these|those|them|both)\b.{0,60}|one|note|number|date|departure|arrival|start|deadline|hour|mail|document|version|price|budget|cost|total|amount|time|figure) (is|are) (right|correct|true|wrong|the right one)"),
    ("pin", r"(lock( on)?( to)?( (this|that|it|here))?|pin (this|that|it)|hold (this|that|it))"),
    ("follow_off", r"(stop|quit|end) (following|tracking)( (it|that|this|them|everything|the .{2,40}))?|unfollow( (it|that|this|them))?"),
    ("follow", r"(follow|track|watch) (everything|all( of (it|them))?|the video|this video|what( i)?s (moving|going on))|(start|turn on) (tracking|following)"),
    ("signs_seen", r"(?:(what|which|how many) (signs?|words|lettering|writing) (have|did|do|could|can) you (see|seen|read|catch|caught|find|found|spot|spotted|get)( so far)?( in (this|the|that) (video|film|clip))?|(show|list|give)( me)? (all )?(the|your) signs( you (saw|have seen|read|found))?|did you (miss|get|catch|read) (any|every|all)( of)?( the)? signs?)"),
    ("passed", r"(what|who|how many( \w+){1,2}) (have|has|did|came|went|was|were)( (you|we))?( (see|seen|come|gone|go))?( (by|past|there))?( so far)?( in (this|the|that) (video|film|clip))?"),
    ("for_sale", r"((find|show|get|look for|search for)( me| us)? )?(one|it|this|that|this one|that one|another|the (car|same)|(this|that) (car|truck|van|bike|motorcycle|plane|boat))( like (this|that|it))? for sale( near me| online)?|(is (it|this|that)|where can i buy (one|it|this|that|this one|that one))( for sale)?"),
    ("unpin", r"(unlock|unpin|let go|release( (this|that|it))?)( (this|that|it))?"),
    ("widen", r"(wider|widen|zoom out|bigger|expand|the whole (thing|line|paragraph|window))"),
    ("narrow", r"(narrower|narrow|zoom in|smaller|just the word)"),
    ("missed", r"(what did i miss|did i miss (anything|something|much)|what came up( while i was (away|gone|busy))?|anything new|what(['’]s| is) new)"),
    ("click", r"(click|(double|right|middle)[- ]?click|click twice)( (this|that|it|here|there|on (this|that|it)))?|press (this|that|it)"),
    ("scroll", r"scroll (up|down|left|right)( a (bit|little|lot)| more| further| (\d{1,2}))?|page (up|down)|scroll to the (top|bottom)|(up|down) a page"),
    ("copy", r"copy (this|that|it|(this|that|the) (word|line|sentence|paragraph|box|text|link|number|amount)|all of (it|this)|everything here)"),
    ("counts", r"(how many (words|characters|letters|lines|sentences)( (is|are|in|does|has|do))?( (this|that|it|there|here))?( (have|hold|in it|in this))?|count (the |its )?(words|characters|letters|lines|sentences)( (in|of) (this|that|it))?"
               r"|(the )?word count|how long (does|will|would) (this|that|it) take( me)? to read|how long is (this|that|it)( to read)?|(the )?reading time)"),
    ("spell", r"spell (this|that|it|(this|that|the) word)( out)?|how (do you|is (this|that|it)) spel(l|led|t)( (this|that|it))?"),
    ("notes", r"((show|read|list|give)( me)? |what are |what(['’]s| is) in )?(my |the )?notes|what did i (note|write down|tell you to (note|remember))|what have i noted"),
    ("abilities", r"(what (else )?can you (add|download|install|get)( to yourself)?|what (abilities|skills|add-?ons) do you have|what (else )?can you learn|(show me |what are |list )?(your |the )?(abilities|skills|downloads|add-?ons|catalog(ue)?)( can you (add|get))?)"),
    ("clear_up", r"((clear|clean|sharpen|enhance|deblur|unblur|focus|improve)( (this|that|it|the (picture|image|photo|number|text)))( up)?|(read|make out) (this|that|the) (hazy |blurry )?(number|plate|text)( for me)?|enhance)"),
    ("eyes_only", r"(eyes only|(do not|don'?t|no) (peek(ing)?|cheat(ing)?|(read(ing)? (the |any )?)?(files?|meta ?data|file details)))"),
    ("all_tools", r"(use (everything|all (of )?(your |the )?tools)( you( have|'?ve)( got)?| you got)?|pull out all (of )?(the |your )?(tools|stops))"),
    ("file_facts", r"((read|show|get|check|open|give|what('s| is)( in)?)( me)? (the |its |this |that )?((file|picture|photo|image|video)'?s? )?(meta ?data|exif( data)?|properties|(file )?(details|information|info) (of|on|about) (the|this) (file|picture|photo|image|video))( (of|for|from|on) (this|that|it|the (file|picture|photo|image|video)|this (file|picture|photo|image|video)))?|read (the|this) file|(when|where|how) was (this|that|the)( (picture|photo|image|video|file))? (taken|made|recorded|shot|created)|(who|what camera) (made|took|shot|wrote) (this|that|it)( (picture|photo|image|video|file))?|what does the file say)"),
    ("how_know", r"((how|why) (do|did|can|could) you (know|tell|work (it|that) out|get (that|there))( that)?|what (makes you|made you) (think|say) (so|that)|why( do you think)?( so| that)?|why there|(show|tell)( me)? (your|the) (reasoning|working|work|steps|evidence|proof)|explain (your (reasoning|thinking|answer)|(that|it|yourself)|how you (got|worked|figured) (that|it|there)( out)?)|walk me through (it|that|your (reasoning|thinking))|what (are|were) (your|the) clues|prove it)"),
    ("globe", rf"((show|put|open|see|view|find|pull up|bring up) (me )?(it|this|that|there|here|(this|that|the) (place|spot|location|one)|.{{2,60}}?) (on|in|with) {_GLOBE}|(open|start|show( me)?|bring up|pull up|launch) {_GLOBE}|(stand|put me|take me|go|fly) there( on {_GLOBE})?|(take me|fly|go) to .{{2,60}}? (on|in|with) {_GLOBE})"),
    ("globe_about", rf"(what (does|do) {_GLOBE} (say|know|show|have) (about|of|on|for) (it|this|that|there|here|(this|that|the) (place|spot|location))|(ask|check( with)?) {_GLOBE}( about (it|this|that|there|(this|that|the) (place|spot)))?|check (it|this|that|the (place|spot)) (on|with|against) {_GLOBE})"),
    ("globe_consilium", rf"((add|give|connect|wire|hook up|link) {_GLOBE} (to|into|with|in|up to) {_CONSILIUM}|let {_CONSILIUM} use {_GLOBE}|(give|let) {_CONSILIUM}( have)? {_GLOBE})"),
    ("globe_stop", rf"((close|stop|shut( down)?|quit|end) {_GLOBE})"),
    ("how_sure", r"(how (sure|certain|confident) are you( (about|of) (this|that|it))?|are you (sure|certain)( (about|of) (this|that|it))?|what('s| is) the (chance|probability|likelihood))"),
    ("time", r"(what('s| is) the (time|date)|what time is it|what('s| is) today'?s? date|what day is it)"),
    ("deeds", r"(what (have|did) you (done|do)( (so far|for me|just now|today))?|(show|open)( me)? (your|the) (log|steps|actions|deeds)|what were your (last )?(steps|actions))"),
    ("vitals", r"(how('s| is) (the |my |this )?(computer|pc|machine|laptop|battery|memory|system)( doing| holding up)?|(what('s| is) )?(the |my )?(battery|power|memory|gpu|cpu|system)( level| usage| status| temperature)|how (much|many) (battery|power|memory|ram|disk space|space|storage)( (is|are|do i have))?( left| free)?|how hot is (the |my )?(gpu|computer|pc|graphics card)|(run )?(a )?(system|status) check)"),
    ("ignore", r"((ignore|leave) (the |my |this )?screen( alone)?|ignore (screen|everything|me)( mode)?|do not disturb( me)?|don'?t (disturb|interrupt|bother)( me)?|(leave|let) me (alone|be|work|play|watch|focus)|i('m| am) (watching (a|the) (movie|film|show|video)|playing( a game)?|doing (my )?homework)|(focus|quiet|movie|film|game|homework) mode( on)?)"),
    ("unignore", r"(come back|stop ignoring( (the |my )?screen| me)?|(focus|quiet|movie|film|game|homework|ignore) mode off|i('m| am) back)"),
    ("talk_off", r"((only )?(speak|talk) (only )?when (i (speak|talk) to you|spoken to|asked)|(stop|no more) (narrating|commentary|chatter|talking (all the time|so much|over everything))|don'?t (narrate|comment on everything|talk so much)|show,? don'?t tell|less talk(ing)?)"),
    ("talk_on", r"((tell|talk) me (through|about) (what|everything) you (see|find)|narrate( (what you see|everything|as you go))?|(say|speak) (what you see|freely|up)|you (can|may) (talk|speak)( freely)?|talk more|commentary on)"),
    ("sounds_on", r"(turn on|enable|play|use) (the |your )?(sounds?|sound effects?)|(sounds?|sound effects?) on"),
    ("sounds_off", r"(turn off|disable|no|stop( the)?|mute( the)?) (the |your )?(sounds|sound effects?)|(sounds?|sound effects?) off"),
    ("away", r"(look away|stop (looking|watching)|close your eyes|privacy( mode)?|don'?t look|pause (watching|looking))"),
    ("back", r"(look (back|again)|open your eyes|start (looking|watching)|resume (watching|looking)|you can look)"),
    ("board", r"(show|open|hide|close)( me)? the (story ?board|story|braid|board)"),
    ("visor_on", r"(show|open|turn on)( me)?( the| your)? (visor|instruments|gauges|hud)"),
    ("visor_off", r"(hide|close|turn off)( the| your)? (visor|instruments|gauges|hud)"),
    ("menu", r"(((open|show|close|hide)( me)? )?(the |your |aurelia'?s? )?(quick ?menu|menu|quick settings)|(open|show|close|hide)( me)? (your|aurelia'?s?) settings)"),
    ("update_now", r"(update( yourself| now| aurelia)( now)?|install (the|that) update)"),
    ("update", r"(update( yourself| now| aurelia)?|check for( an| any)? updates?|(are you|is there)( up to date| an(y)? updates?| a new(er)? version))"),
    ("details_on", r"(show|turn on|open)( me)?( the| your)? (details?|detail box(es)?|info box(es)?)"),
    ("details_off", r"(hide|turn off|close|no)( the| your)? (details?|detail box(es)?|info box(es)?)"),
    ("scan", r"(scan( (the|my|this))?( (screen|desktop|everything|all))?|what('s| is) on (the|my|this) screen|(show|mark|number|find) (me )?everything( (you (can )?see|on (the|my) screen))?|what (can|do) you see)"),
    ("forget", r"(clear|forget|erase|wipe) the (story ?board|story|braid|board)"),
    ("clear_windows", r"(close|clear|dismiss|hide|put away|remove) (all |everything|every |the |your |these |those |of )*(windows?|cards?|panels?|maps?|screen|hud|everything)|(close|clear|dismiss) (everything|it all|them all|all)|clean up( the screen)?"),
    ("clear_marks", r"(clear|remove|hide) (the |your |all )*(marks|drawings|annotations|arrows)"),
    ("voice_natural", r"(use|speak with|give me|turn on) (your|the|a) (own|natural|real|nice(r)?|better) voice"),
    ("voice_faster", r"(speak|talk|go)( a (bit|little))? (faster|quicker|more quickly)|speed up your voice"),
    ("voice_slower", r"(speak|talk)( a (bit|little))? (slower|more slowly)|slow down( your voice)?"),
    ("voice_other", r"(use|speak with|give me|try) (a(nother)?|a different|your other) voice|change your voice|(use|try) the (?P<voice>jane|anna|eve|vera) voice"),
    ("voice_system", r"use the (computer'?s|system'?s?|old)( own)? voice"),
    ("mute", r"(mute|voice off|stop speaking|go silent)"),
    ("unmute", r"(unmute|voice on|speak( up)?|talk to me)"),
    ("agenda", r"(what('s| is) (next|on( today| tomorrow)?|coming up|on my (schedule|calendar|agenda)( today| tomorrow)?|today|tomorrow)|(show me |what('s| is) |open )?my (schedule|calendar|agenda|day)( today| tomorrow)?( look like)?|what do i have (today|tomorrow|this week|next|on))"),
    ("streets_on", r"(show|turn on|load|use)( me)?( the)? (streets|street maps?)"),
    ("streets_off", r"(hide|turn off|no|stop)( the)? (streets|street maps?)"),
    ("needs", r"(what (do you (need|lack)|are you missing|don'?t you know)|(show me |what are )?your (needs|requests))"),
    ("learned", r"what (have|did) you (learn(ed|t)?|look(ed)? up)( today| lately)?"),
    ("research_on", r"(turn on|start|resume) (your )?(research(ing)?|looking things up)"),
    ("research_off", r"(turn off|stop|no) (your )?(research(ing)?|looking things up)"),
    ("record_on", r"(turn on|start|keep) (the |a |your )?(flight )?record(ing)?"),
    ("record_off", r"(turn off|stop|no) (the |your )?(flight )?record(ing)?"),
    ("check", r"(check|review|verify) (your|her) (work|record|answers)"),
    ("skin", r"(what (could|might|can|is) (this|that) (mark|mole|spot|rash|bump|patch)( be| mean| on (my|the) skin)?|check this (mark|mole|spot|rash)|is (this|that) (mark|mole|spot|rash) (bad|dangerous|serious|normal))"),
    ("yes", r"(yes|yeah|yep|approve(d)?|go ahead|do it|allow( it)?|confirm(ed)?|proceed)"),
    ("no", r"(no|nope|reject(ed)?|deny|denied|don'?t( do (it|that))?|refuse)"),
)
_COMPILED = tuple((name, re.compile(rf"(?:please |can you |could you |now |just )*{pattern}(?: please| now| for me| aurelia)*[.!?\s]*", re.IGNORECASE)) for name, pattern in _PATTERNS)
_WITH = (
    ("noca_sandbox", re.compile(r"(?:use |set )?(?:the )?noca sandbox(?: is| to|:|,)? ?([A-Za-z0-9][A-Za-z0-9-]{0,62})[.!\s]*", re.IGNORECASE)),
    ("noca_task", re.compile(r"(?:(?:have|let|ask|tell|get) noca (?:to )?|noca[:,] ?|give noca (?:this|the) task[:,]? ?)(.{4,4000})", re.IGNORECASE | re.DOTALL)),
    ("get_ability", re.compile(r"(?:get|download|install|fetch|add) (?:the |your |a |yourself )*(.{3,40}?)(?: (?:ability|skill|model|pack))?[.!\s]*", re.IGNORECASE)),
    ("drop_ability", re.compile(r"(?:remove|uninstall|delete|drop) (?:the |your )*(.{3,40}?) (?:ability|skill|tools?|model|download|pack)[.!\s]*", re.IGNORECASE)),
    ("seek", re.compile(r"(?:find|show me|where (?:is|are)|look for|point out) (?:the |a |an |any |all the )?(.{2,40}?) in (?:this|the|that) (?:picture|image|photo|video)[?.!\s]*", re.IGNORECASE)),
    ("go", re.compile(r"(?:(?:lock|snap|jump|go|point|move)(?: on)?(?: ?to)? |select |pick |take )?(?:the )?(?:number |no\.? ?|#)?(\d{1,3})[.!\s]*", re.IGNORECASE)),
    ("find", re.compile(r"(?:where(?:'s| is)|find|locate|lock on ?to|snap to|point (?:at|to|me to)|show me|go to) (?:the |a |an |my )?(.{2,60}? (?:button|link|field|box|icon|menu|tab|checkbox|setting))(?: on (?:the|my|this) screen)?[?.!\s]*|(?:where(?:'s| is)|find|locate|show me) (?:the |a |an |my )?(.{2,60}?) on (?:the|my|this) screen[?.!\s]*", re.IGNORECASE)),
    ("overhead", re.compile(r"(?:what(?:'s| is)|which (?:planes?|aircraft|flights?) (?:are|is)|show me (?:what(?:'s| is)|the (?:planes|aircraft|flights)))(?: flying| in the (?:air|sky))? ?(?:over(?:head)?|above|around|near)(?! (?:there|it|this|that)\b)(?: (.{2,60}?))?(?: (?:right )?now)?[?.!\s]*", re.IGNORECASE)),
    ("track_flight", re.compile(r"(?:(?:track|follow|find|look up|show(?: me)?|where(?:'s| is)|status of) )(?:the )?(?:flight |plane |aircraft |tail number )?((?!(?:car|bus|van|dog|cat|man|box|one)\b)(?:[A-Z]{2,3}|[A-Z]\d|\d[A-Z]) ?\d{1,4}[A-Z]{0,2}|N\d{1,5}[A-Z]{0,2}|[A-Z0-9]{1,2}-[A-Z0-9]{3,5})(?: (?:right )?now)?[?.!\s]*", re.IGNORECASE)),
    ("follow_one", re.compile(r"(?:lock on ?to|lock on|track|follow|stay (?:on|with)|focus on|keep (?:an eye|your eyes?|your eye) on) (?:to )?(?:the |a )?(.{2,60}?)[?.!\s]*", re.IGNORECASE)),
    ("side_by_side", re.compile(r"(?:compare|put|lay|hold) (?:this|that|it)(?: (?:one|car|picture|photo|dog|plane|thing))? (?:with|to|beside|next to|against) (?:the |an? )?(.{2,60}?)[?.!\s]*", re.IGNORECASE)),
    ("timer_off", re.compile(r"(?:cancel|stop|clear|delete|remove|kill|end) (?:the |my |all (?:the |my )?)?(?:timers?|countdowns?|alarms?)[.!\s]*", re.IGNORECASE)),
    ("timer_left", re.compile(r"(?:how (?:long|much time) (?:is |do i have |have i got )?(?:left|remaining|to go)(?: on (?:the|my) (?:timer|countdown))?|(?:timer|countdown) status|how(?:'s| is) (?:the|my) (?:timer|countdown)(?: doing)?|(?:is|are) (?:a|any|the|my) timers? (?:on|running|set))[?.!\s]*()", re.IGNORECASE)),
    ("timer", re.compile(r"(?:(?:set|start|put on|begin|give me|run|make) (?:an? |the |me an? )?(?:timer|countdown|alarm) (?:for|of|to|at) |(?:timer|countdown)(?: for)? (?=\d|an? |half )|count down (?:from )?|(?:wake|ping|alert|nudge|stop|tell|call) me in )(.{2,120}?)[.!\s]*", re.IGNORECASE)),
    ("remind", re.compile(r"(?:add|put) ((?:this|that|it) (?:to|on|in) (?:my |the )?(?:schedule|calendar|agenda|diary).{0,80})|(?:remind me (?:about|of)|schedule) ((?:this|that|it)\b.{0,80})", re.IGNORECASE)),
    ("remind", re.compile(r"(?:remind me (?:to |about |of |that )?|i have (?:an? |my )?|put on my (?:schedule|calendar|agenda)[:,]?\s*|(?:add|schedule) (?=.{3,200} (?:on|at|for|by|tomorrow|today)\b))(.{3,300})", re.IGNORECASE)),
    ("weather", re.compile(r"(?:what(?:['’]s| is) the weather(?: like)?|how(?:['’]s| is) the weather(?: like)?|the weather|is it (?:raining|snowing|cold|warm|hot)|how (?:cold|warm|hot) is it)(?: now| today| right now)?(?: (?:in|at|over|around) (.{2,60}?))?(?: now| today| right now)?[?.!\s]*", re.IGNORECASE)),
    ("time_in", re.compile(r"(?:what(?:['’]s| is) the time|what time is it|what(?:['’]s| is) the (?:local )?time|the time)(?: now)? (?:in|at) (.{2,60}?)[?.!\s]*|"
                           r"(?:what(?:['’]s| is) the )?time difference (?:to|with|from here to|between (?:here|me|us) and) (.{2,60}?)[?.!\s]*|how many hours (?:ahead|behind) is (.{2,60}?)[?.!\s]*", re.IGNORECASE)),
    ("story", re.compile(r"(?:research|dig|look|go)(?: deeper| further| more)?(?: into)? ((?:this|that|it)(?: (?:news )?(?:story|article|report))?|the (?:story|news|article))(?: further| more| deeper| in depth)?[?.!\s]*|"
                         r"what else (?:is|was|has been|are they)(?: being)? (?:reported|written|said|known|saying|writing)(?: (?:on|about) (this|that|it))?(?: (?:story|article))?[?.!\s]*|what (?:do|are) (?:the )?other(?:s| outlets| papers| sources| sites) (?:say|write|report|saying)(?:ing)?(?: (?:about|on) (this|that|it))?[?.!\s]*|"
                         r"(?:what (?:happens|comes|might happen|could happen|may happen|will happen|is likely to happen|is going to happen|do you (?:predict|expect|think (?:happens|will happen|comes)))(?: next)?|(?:give me |make |show me |what(?:'s| is| are) )?(?:your |a |any )?(?:predictions?|forecast|outlook))(?: (?:for|on|about|in|with) (.{2,80}?))?[?.!\s]*|"
                         r"(?:correlate|connect) (this|that|it)(?: (?:story|article))?(?: (?:with|to) (?:the )?(?:other )?(?:news|articles|stories|reports))?[?.!\s]*|"
                         r"(?:what(?:'s| is| are)|show me|give me|tell me|bring up)?\s*(?:the )?(?:latest|recent|newest)(?: (?:movements?|developments?|events?|reports?|moves))?(?: (?:in|on|about|around|from|with) (.{2,80}?))[?.!\s]*|"
                         r"(?:research|dig into|look into) (?:the )?(?:news|story|latest)(?: (?:on|about|of|in|from) (.{2,80}?))[?.!\s]*", re.IGNORECASE)),
    ("replace", re.compile(r"(?:replace|change|swap|correct) (?:this|that|it)(?: word| line)?(?: here)? (?:with|to|into|for)[:,]?\s+(.{1,300}?)[.!\s]*", re.IGNORECASE | re.DOTALL)),
    ("search_here", re.compile(r"(?:search (?:here|this (?:page|site|map)|the (?:map|page|site|globe)|(?:on |in )?(?:google )?(?:maps|earth)) for|find on (?:the|this) (?:map|globe)|(?:look up|show me) on (?:the|this) (?:map|globe))[:,]?\s+(.{2,120}?)[.!\s]*|"
                               r"(?:go|fly|take me|jump|move) to (.{2,80}?) (?:on|in) (?:the|this|google) ?(?:map|maps|globe|earth)[.!\s]*|search for (.{2,120}?) (?:here|on (?:the|this) (?:map|page|site|globe))[.!\s]*", re.IGNORECASE)),
    ("type", re.compile(r"type(?: in| out)?[:,]?\s+(.{1,2000})", re.IGNORECASE | re.DOTALL)),
    ("press", re.compile(r"(?:press|hit|push)(?: the)? ((?:(?:ctrl|control|alt|shift|win|windows|cmd|command|super|meta)[ +-]+)*(?:KEY))(?: key)?[.!\s]*".replace("KEY", 'enter|return|tab|escape|esc|space|backspace|delete|del|insert|home|end|up|down|left|right|page ?up|page ?down|f\\d{1,2}|[a-z0-9]'), re.IGNORECASE)),
    ("close_window", re.compile(r"close (?:this|that|the) (window|app|program|tab)[.!\s]*", re.IGNORECASE)),
    ("switch", re.compile(r"(?:switch|flip) (?:over )?to (?:the )?(.{2,60}?)(?: window| app)?[.!\s]*|bring (?:the )?(.{2,60}?)(?: window| app)? (?:forward|to the front|up front)[.!\s]*", re.IGNORECASE)),
    ("home", re.compile(r"(?:(?:my )?home is|i live in|i am based in|i'm based in)\s+(?:in )?(.{2,80}?)[.!\s]*", re.IGNORECASE)),
    ("route", re.compile(r"(?:(?:show|give|plot|map|bring up|pull up|find)(?: me)? )?(?:the |a |my )?(?:flight|route|way|trip|journey|path|distance)(?: path| route)?\s+((?:from|between)\s+.{2,140}?)[?.!\s]*|how far is(?: it)?\s+((?:from\s+)?.{2,60}?\s(?:from|to)\s(?!(?:here|me|us|home)\b).{2,80}?)[?.!\s]*", re.IGNORECASE)),
    ("far", re.compile(r"how far(?: away)?(?: is| are| is it| am i| are we)?(?: it| that| this| there)? (?:to |from |away from )?(?!it\b|that\b|this\b|there\b|away\b)(.{2,80}?)(?: (?:from|to) (?:here|me|us|home))?[?.!\s]*", re.IGNORECASE)),
    ("trip", re.compile(r"(?:plan|build|make|create|put together|draw up|work out|organi[sz]e|book)(?: me| us)? ((?:the |my |our |an? )?(?:(?:(?:[\w'-]+ ){0,3}(?:itinerary|trip|journey|holiday|vacation|travels?|visit|weekend))\b.{0,120}?))[?.!\s]*", re.IGNORECASE)),
    ("pages", re.compile(r"((?:open|show|pull up|bring up|find|get|book)(?: me| us)? (?:(?:the|a|my|some|our) )*(?:hotels?|trains?|flights?)(?:(?:,| and|,? and) (?:the |my |a )?(?:hotels?|trains?|flights?))*(?: (?:web ?)?(?:pages?|sites?|tickets?|bookings?))?(?: (?:in|to|for|from) .{2,80}?)?)[?.!\s]*", re.IGNORECASE)),
    ("map", re.compile(r"(?:where(?:'s| is)|show me|show|open|pull up|bring up)\s+(?:a |the )?(?:map of|on (?:a|the) map)\s+(.{2,120}?)[?.!\s]*|(?:where(?:'s| is)|(?:what(?:'s| is)|show me) (?:at )?(?=-?\d{1,2}\.\d))\s*(.{2,80}?)(?: on (?:a|the) map)?[?.!\s]*|(?:map|show me|(?:show|find|put|pull up) (?=.{2,80} on (?:a|the) map))\s*(.{2,80}?)(?: on (?:a|the) map)[?.!\s]*", re.IGNORECASE)),
    ("save_workspace", re.compile(r"(?:save|remember|keep) (?:this|these|these windows|this setup|what is open)(?: windows)? as (?:my |the )?(.{2,40}?)(?: work ?space| set ?up)?[.!\s]*", re.IGNORECASE)),
    ("prepare", re.compile(r"(?:prepare|set up|get (?:me )?ready|open what i need|get (?:my )?things ready|set me up)(?: for| my| me for)?(?: (?:the|my|some))?\s+(.{3,120}?)[.!\s]*", re.IGNORECASE)),
    ("store", re.compile(r"(?:store|keep|put|save|move) (?:your |the |all )*(?:(?:large|big|huge)(?:st|r)? )?(?:files|databases?|data|models|downloads) (?:on|in|to|at) (?:my |the )?([A-Za-z]:[^\n]{0,200}|[/~][^\n]{1,200}|[A-Za-z](?= drive))(?: drive)?[.\s]*", re.IGNORECASE)),
    ("call_it", re.compile(r"(?:(?:no,? |actually,? )(?:this|that|it)(?:'s| is)(?: actually)?(?: an?| the)? |(?:this|that|it)(?:'s| is) (?:called |named |actually (?:an? )?)|call (?:this|that|it) |(?:learn|remember|save) (?:this|that|it) as )(.{2,60}?)|(?:this|that|it)(?:'s| is) (my .{2,60}?)[.!\s]*", re.IGNORECASE)),
    ("look_up", re.compile(r"(?:look up|research|find out (?:all |everything )?about|dig into|tell me (?:all|everything) about|what do you know about|pull up (?:info|information|everything) (?:on|about))\s+(.{2,100}?)[?.!\s]*", re.IGNORECASE)),
    ("ask", re.compile(r"(?:ask|check with|consult) (?:the |a |an |your )?(claude|paid ai|smart(?:er)? ai|free ai|local ai|ollama|council|everyone|all of them|both)\b(?: (?:about|whether|if|for|what this is))?[:,]?\s*(.{0,1200})", re.IGNORECASE | re.DOTALL)),
    ("finished", re.compile(r"(?:i(?:'ve| have)? (?:finished|completed)|i am done with|i'm done with|mark)\s+(?:my |the )?(.{3,120}?)(?: as done| is done)?[.!\s]*", re.IGNORECASE)),
    ("note", re.compile(r"(?:note|write down|take a note|make a note|jot down|add to the (?:story ?board|story|board))(?: that)?[:,]?\s+(.{3,300})", re.IGNORECASE)),
    ("remember", re.compile(r"remember(?: that)?[:,]?\s+(.{3,300})", re.IGNORECASE)),
    ("consult", re.compile(r"(?:ask|take (?:this|it) to|discuss (?:this )?with|consult) (?:the )?consilium(?: (?:about|whether|if|for))?[:,]?\s*(.{0,1500})", re.IGNORECASE | re.DOTALL)),
    ("autonomy", re.compile(r"(?:switch to |go to |set |be (?:an? )?|act as (?:an? )?)(observer|advisor|assistant|operator)(?: mode)?[.!\s]*|(observer|advisor|assistant|operator) mode[.!\s]*", re.IGNORECASE)),
)


@dataclass(frozen=True)
class Command:
    name: str
    text: str = ""


def orders(text: str) -> list[Command]:
    """All that was asked in one sentence, in turn: "open Word and type Dear Sam". Empty when it is one order or none."""
    from .chat import asks_about_text
    parts = spoken.split(called(text)[1], lambda part: understand(part) is not None or asks_about_text(part))
    out, on = [], ""
    for part in parts if len(parts) > 1 else []:
        order = understand(part) or Command("hear", part)
        if order.name == "visit":
            if order.text.startswith(spoken.SEARCH[""].format("")) and on:      # "open YouTube and search for tigers": there, and not on the whole web
                order = Command("visit", spoken.SEARCH[on].format(order.text[len(spoken.SEARCH[""].format("")):]))
            on = next((name for name in spoken.SEARCH if name and order.text == spoken.SITES.get(name)), "")
        out.append(order)
    return out


def ability_called(words: str) -> Optional[str]:
    """Which of the things she can add to herself is meant, if one."""
    words = words.lower().strip()
    return next((a.key for a in CATALOGUE if words in (a.key, a.name.lower()) or re.fullmatch(a.called, words)), None)


_WITHIN = re.compile(r"^(.{2,70}?),? (?:Aurelia|Orelia|Aurellia|Orlia|Arelia)\s*([.,!?]|$)(.*)$", re.IGNORECASE | re.DOTALL)


def called(text: str) -> tuple[bool, str]:
    """Whether Aurelia was addressed by name, and what was said without it."""
    if found := CALLED.match(text):
        return True, text[found.end():].strip()
    if found := _WITHIN.match(text):            # "Thank you, Aurelia." and "Good morning, Aurelia. Brief me."
        return True, " ".join(filter(None, (found[1].strip() + (found[2] if found[2] in ".!?" else ""), found[3].strip())))
    return False, text.strip()


#: Tried last of all: "open the storyboard" and "start research" are orders of their own.
_OPEN = re.compile(r"(?:open|launch|fire up)(?: up)? (?!this\b|that\b|it\b|the (?:story|board|map)|a map|my (?:notes|schedule))(.{2,120}?)[.!\s]*", re.IGNORECASE)


#: "Aurelia, scan the screen" is written down as "Aurelia scanned the screen" at times.
_TOLD = {"opened": "open", "opens": "open", "scanned": "scan", "scans": "scan", "closed": "close", "closes": "close", "finds": "find", "found": "find", "researched": "research", "saved": "save",
         "saves": "save", "replaced": "replace", "replaces": "replace", "clears": "clear", "cleared": "clear", "scrolled": "scroll", "scrolls": "scroll", "zoomed": "zoom", "zooms": "zoom", "takes": "take", "took": "take",
         "types": "type", "typed": "type", "showed": "show", "shows": "show", "snapped": "snap", "snaps": "snap", "read's": "read", "reads": "read", "searched": "search", "searches": "search", "makes": "make", "made": "make",
         "plays": "play", "played": "play", "stops": "stop", "stopped": "stop", "goes": "go", "went": "go", "compares": "compare", "compared": "compare", "clicks": "click", "clicked": "click", "can": "scan"}


def understand(text: str) -> Optional[Command]:
    """The command this is, or None when it is something to think about. What is spoken comes with a full stop: it is tried
    as said first."""
    if (found := _understand(text)) is not None:
        return found
    plain = re.sub(r"^(?:and|now|then|so|okay|ok|alright|great|good|thanks|now then)\b[, ]+", "", text.rstrip(" .!…"), flags=re.IGNORECASE)      # as one goes on talking
    return _understand(plain) if plain and plain != text else None


def straight(text: str) -> str:
    """What was said after her name, with its first word put right where that makes an order of it."""
    first, _, more = text.partition(" ")
    base = _TOLD.get(first.lower())
    return f"{base} {more}" if base and more and understand(text) is None and understand(f"{base} {more}") is not None else text


#: The orders of what plugs into the HUD (aurelia/hud/features): asked before her own. Set by the HUD while it runs.
also: Optional[Callable[[str], Optional[Command]]] = None


def _understand(text: str) -> Optional[Command]:
    text = spoken.numbers(called(text)[1])
    if also is not None and (theirs := also(text)) is not None:
        return theirs
    return hers(text)


def hers(text: str) -> Optional[Command]:
    """The same among her own orders only."""
    if (first := spoken.understand(text)) and first[0] not in ("click_on", "quit", "by_words", "visit", "take_me"):
        return Command(*first)
    for name, pattern in _COMPILED:
        if pattern.fullmatch(text):
            return Command(name, text)
    for name, pattern in _WITH:
        found = pattern.fullmatch(text)
        if found and name in ("get_ability", "drop_ability"):
            if (meant := ability_called(found[1])) is None:
                continue
            return Command(name, meant)
        if found and name == "ask":
            who = {"claude": "paid", "paid ai": "paid", "council": "council", "everyone": "all", "all of them": "all", "both": "all"}.get(re.sub("smart(er)? ai", "paid ai", found[1].lower()), "free")
            return Command(name, f"{who}|{found[2].strip()}")
        if found and name == "store":
            where = found[1].strip()
            return Command(name, f"{where.upper()}:\\Aurelia" if len(where) == 1 else f"{where.rstrip(chr(92))}\\Aurelia" if re.fullmatch(r"[A-Za-z]:\\?", where) else where)
        if found:
            return Command(name, next((part for part in found.groups() if part), "").strip())
    if first:                           # "search the map for" and "open the news" are taken before a page or a button of that name
        return Command(*first)
    if (found := _OPEN.fullmatch(text)) and len(text.split()) <= 8:
        return Command("open_app", found[1].strip())
    return None
