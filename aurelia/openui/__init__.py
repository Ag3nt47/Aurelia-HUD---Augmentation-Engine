"""OpenUI Lang for Aurelia: a model writes a small program, and it opens as live windows.

Most callers need three things: ``scene_prompt`` for the model's instructions, ``SceneStream``
to turn its answer into scene messages while it arrives, and ``merge_statements`` when it
answers with a change to an earlier program. The rest is the language itself, for any library.
"""

from .catalog import Library
from .library import LIBRARY, scene_prompt
from .merge import merge_statements
from .parser import ParseResult, StreamParser, parse
from .prompt import system_prompt
from .rules import check_field
from .runtime import Session
from .scene import SceneStream, to_scene
from .serialize import serialize

__all__ = ["LIBRARY", "Library", "ParseResult", "SceneStream", "Session", "StreamParser", "check_field",
           "merge_statements", "parse", "scene_prompt", "serialize", "system_prompt", "to_scene"]
