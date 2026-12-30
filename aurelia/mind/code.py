"""Reads code and error messages: what language, what is in it, what is wrong, and where it is explained."""

from __future__ import annotations

import ast
import re
from typing import Optional
from urllib.parse import quote_plus

LANGUAGES = {"py": "Python", "js": "JavaScript", "mjs": "JavaScript", "ts": "TypeScript", "tsx": "TypeScript", "jsx": "JavaScript", "cs": "C#", "cpp": "C++", "h": "C++", "c": "C", "java": "Java", "rs": "Rust",
             "go": "Go", "rb": "Ruby", "php": "PHP", "html": "HTML", "css": "CSS", "sql": "SQL", "sh": "Shell", "ps1": "PowerShell", "kt": "Kotlin", "swift": "Swift", "lua": "Lua"}
_FILE = re.compile(rf"([\w.-]+)\.({'|'.join(LANGUAGES)})\b", re.IGNORECASE)
_PARTS = re.compile(r"^\s*(?:export\s+|public\s+|private\s+|static\s+|async\s+|pub\s+)*(?:(?:def|function|func|fn|class|interface|struct|enum|trait)\s+)([A-Za-z_]\w*)", re.MULTILINE)
ERROR = re.compile(r"\b([A-Z]\w*(?:Error|Exception|Warning)|error(?:\[?[A-Z]{1,3}\d{3,5}\]?)|panic|Segmentation fault|npm ERR!)\s*:?\s*([^\n]{3,200})")
MEANS = {
    "NameError": "A name is used that was never set, or is spelt differently.", "TypeError": "A value is of another kind than what is done with it needs.", "KeyError": "The dictionary has no such key.",
    "IndexError": "The list is shorter than the place asked for.", "AttributeError": "The object has no such part, often because it is None.", "ModuleNotFoundError": "The package is not installed where this Python runs.",
    "ImportError": "The module is there, but what is wanted from it is not.", "ValueError": "The kind is right, the value is not.", "ZeroDivisionError": "Something is divided by zero.", "FileNotFoundError": "There is no such file from where the program was started.",
    "SyntaxError": "The code cannot be read: often a bracket, quote or colon is missing just before.", "IndentationError": "The lines are not indented alike.", "RecursionError": "A function calls itself without an end.",
    "PermissionError": "The program may not touch that file, or another has it open.", "UnboundLocalError": "A variable is used in the function before it is set there.", "ReferenceError": "A name is used that does not exist there.",
    "RangeError": "A number is out of its limits, or a function calls itself without an end.", "NullPointerException": "Something is used that is null.", "TimeoutError": "No answer came in time.", "ConnectionRefusedError": "Nothing listens at that address: is the server running?",
    "Segmentation fault": "The program touched memory that is not its own.", "JSONDecodeError": "The text is not JSON; often it is empty or an error page.",
}


def searchable(kind: str, words: str) -> str:
    """An error in words others would use for it, for a search the person starts by a press: nothing of the person's own goes into it."""
    plain = re.sub(r"['\"][^'\"]{12,}['\"]|0x[0-9a-f]+|(?:[A-Za-z]:)?[\\/][\w\\/.-]+", "", words)
    return " ".join(f"{kind} {plain}".split())[:120]


#: Kinds of error that languages and common packages have. Any other may be named after somebody's project.
_KINDS = frozenset((*MEANS, *"""RuntimeError OSError IOError EOFError LookupError ArithmeticError AssertionError OverflowError FloatingPointError MemoryError NotImplementedError StopIteration UnicodeError UnicodeDecodeError UnicodeEncodeError
    ConnectionError ConnectionResetError ConnectionAbortedError BrokenPipeError ProcessLookupError ChildProcessError FileExistsError IsADirectoryError NotADirectoryError InterruptedError BlockingIOError TabError EnvironmentError BufferError
    OperationalError IntegrityError ProgrammingError InterfaceError DatabaseError DataError InternalError NotSupportedError ImproperlyConfigured DoesNotExist ValidationError HTTPError URLError SSLError SSLCertVerificationError CertificateError
    ReadTimeout ConnectTimeout ReadTimeoutError MaxRetryError NewConnectionError ProxyError TooManyRedirects ParserError EmptyDataError MergeError LinAlgError CalledProcessError TimeoutExpired BadZipFile UnpicklingError PicklingError TemplateNotFound
    TemplateSyntaxError Error EvalError URIError AggregateError InternalServerError DOMException Exception NullReferenceException ArgumentException ArgumentNullException ArgumentOutOfRangeException InvalidOperationException InvalidCastException
    IndexOutOfRangeException FormatException FileNotFoundException DirectoryNotFoundException IOException UnauthorizedAccessException NotImplementedException NotSupportedException ObjectDisposedException StackOverflowException OutOfMemoryException
    DivideByZeroException KeyNotFoundException TypeLoadException SqlException HttpRequestException TaskCanceledException ArrayIndexOutOfBoundsException StringIndexOutOfBoundsException IndexOutOfBoundsException ClassCastException IllegalArgumentException
    IllegalStateException NumberFormatException ConcurrentModificationException UnsupportedOperationException ArithmeticException ClassNotFoundException NoSuchMethodException NoSuchFieldException NoSuchElementException InterruptedException SQLException
    UncheckedIOException StackOverflowError OutOfMemoryError NoClassDefFoundError NoSuchMethodError ExceptionInInitializerError UnsupportedClassVersionError SocketException SocketTimeoutException UnknownHostException ConnectException EOFException
    ParseException DateTimeParseException JsonException XmlException panic""".split()))
_CODES = re.compile(r"(?:error)?[\s\[]*((?:TS|CS|FS|VB|C|E|LNK|MSB|NU|NETSDK)\d{3,5})\]?", re.IGNORECASE)
#: What errors are told in. None of them says anything of whose program it is.
_SAID = frozenset("""abort aborted absolute abstract accept accepted access account active address already ambiguous annotation apply argument arguments array assign assigned assignment async attempt attempted attribute attributes authentication authorized await bad base
    before binary bind block body boolean bound bounds buffer build builtin byte bytes cache call callable called cannot can't cast certificate change changed character characters child circular class client close closed code codec column columns command compile compiler
    configuration configure connect connected connection constant constraint constructor contains content context convert converted copy corrupt could couldn't create cyclic data database date deadlock declaration declare declared decode default defined definition
    delete denied dependency deprecated dereference descriptor deserialize device dictionary dimension dimensions directory disk division does doesn't domain driver duplicate dynamic element elements empty encode encoding end entry enum environment escape exceeded
    except exception executable execute existing exist exists exit expected expecting expired export expression extension extra failed failure fetch find field fields file files float foreign format found frame function generic global handle handler handshake hash header heap host
    identifier ignored illegal implement implementation implicit import imported inconsistent incompatible incorrect indent indentation index indices infinite inherit initialize initialized input insert inside install installed instance instances int integer interface internal
    invalid iterable iterator iteration join key keys keyword label length library limit line link linker list literal load loaded local located lock locked log login long loop lvalue main malformed matching maximum member memory message method methods minimum
    mismatch missing mode model module modules multiple mutable mutex must name named namespace native negative nested network new node none nonetype null number object objects offset open opened operand operands operation operator optional options out output overflow overload
    override package packages parameter parameters parent parse parser parsing password path peer pending permission permitted pointer pool port positional possible prefix primary private process processing promise property protected protocol prototype proxy public query
    queue quote range read reading reason received recursion recursive redefinition redirect reference referenced refused register registered relation relative release remote remove rename render request requested require required requires reserved reset resolve resolved
    resource response return returned returning returns root row rows run runtime schema scope script segment select self send serializable serialize server session set shape shared signature size socket source specified stack state statement static stopped storage stream
    string struct subscript subscriptable super support supported switch symbol syntax system table target template terminated test thread throw timed timeout token tokens trailing transaction trying tuple type types unable unbound undeclared undefined unexpected unhandled
    unicode unique unit unknown unpack unreachable unrecognized unresolved unsigned unsupported unterminated update url usage use used user username using valid validation value values variable variables vector version view virtual void waiting warning while widget wrong write writing written zero""".split())
_SMALL = frozenset("a an and are as at be been but by did for from has have in into is it no not of on only or than that the this to too was were when with without".split())


def common_words(kind: str, words: str) -> str:
    """An error in nothing but the common words of errors, for a look-up nobody asked for. A list of what may go out, and not of
    what may not: a name, a number, an address or a key can look like anything. Empty when it then says too little to be found by."""
    code = _CODES.fullmatch(kind.strip())
    named = code[1].upper() if code else kind if kind in _KINDS else ""
    out = []
    for n, word in enumerate(re.sub(r"(?<!\w)(['\"`‘“]).*?['\"`’”](?!\w)", " ", words).replace("’", "'").split()):
        word = word.strip(".,:;!?()")
        plain = word.lower()
        if (word == plain or n == 0 and word == plain.capitalize() or word in ("NoneType", "None", "JSON", "URL")) and (plain in _SAID or plain in _SMALL):
            out.append(word if word in ("NoneType", "None") else plain)
    while out and out[-1] in _SMALL:
        out.pop()
    if len({word for word in out if word not in _SMALL}) < (2 if named and named not in ("Error", "Exception") else 3):
        return ""
    return " ".join(filter(None, (named, *out)))[:120]


def error_in(text: str) -> Optional[tuple[str, dict[str, str], list[tuple[str, str]]]]:
    """The last error named in this text: its name, what is known of it, and where to read on."""
    found = list(ERROR.finditer(text))
    if not found:
        return None
    kind, words = found[-1][1], " ".join(found[-1][2].split())
    rows = {"Says": words[:200]}
    if kind in MEANS:
        rows["Means"] = MEANS[kind]
    line = re.findall(r'File "([^"]+)", line (\d+)|([\w./\\-]+\.\w{1,4}):(\d+)', text)
    if line:
        name, number = (line[-1][0] or line[-1][2]), (line[-1][1] or line[-1][3])
        rows["At"] = re.split(r"[\\/]", name)[-1] + f", line {number}"
    q = quote_plus(searchable(kind, words))
    return kind, rows, [("Others who had it", f"https://stackoverflow.com/search?q={q}"), ("Search for it", f"https://www.google.com/search?q={q}")]


def outline(title: str, text: str) -> Optional[tuple[str, dict[str, str]]]:
    """A file of code in a window: its name, language, parts, and the first thing wrong with it."""
    file = _FILE.search(title)
    parts = list(dict.fromkeys(_PARTS.findall(text)))
    if not file or not parts and len(text) < 40:
        return None
    language = LANGUAGES[file[2].lower()]
    rows = {"Language": language, "Lines": str(text.count("\n") + 1)}
    if parts:
        rows["In it"] = ", ".join(parts[:8]) + (f" and {len(parts) - 8} more" if len(parts) > 8 else "")
    todo = re.findall(r"(?:TODO|FIXME|XXX)[:\s]+([^\n]{3,90})", text)
    if todo:
        rows["To do"] = todo[0]
    if language == "Python" and text.count("\n") > 2:
        try:
            ast.parse(text)
        except SyntaxError as error:
            rows["Problem"] = f"line {error.lineno}: {error.msg}"
        except ValueError:
            pass
    return file[0], rows
