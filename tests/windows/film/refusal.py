"""Why the encyclopedia refuses her on some computers: the same question by each way she can ask it, and what the refusal says.
Run by the film workflow with "[scout] [refusal]". A handful of questions, far apart."""

import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from aurelia.mind.fetch import agent  # noqa: E402

import httpx  # noqa: E402

URL = "https://www.wikidata.org/w/api.php?action=wbsearchentities&search=Scandlines&language=en&uselang=en&type=item&limit=15&format=json"
PAGE = "https://en.wikipedia.org/api/rest_v1/page/summary/Scandlines"


def show(way, status, headers, body):
    told = {key: value for key, value in headers.items() if key.lower() in ("server", "x-cache", "retry-after", "x-request-id", "content-type", "x-analytics")}
    print(f"\n{way}: {status} {told}\n   {' '.join(body[:900].decode(errors='replace').split())}", flush=True)


print(sys.platform, agent(URL), "httpx", httpx.__version__)
for url in (URL, PAGE):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=agent(url)), timeout=20) as reply:
            show("urllib", reply.status, dict(reply.headers), reply.read(900))
    except urllib.error.HTTPError as error:
        show("urllib", error.code, dict(error.headers), error.read(900))
    time.sleep(3)
    with httpx.Client(headers=agent(url), timeout=20) as client:
        reply = client.get(url)
        print("   sent:", dict(reply.request.headers), reply.http_version)
        show("httpx", reply.status_code, dict(reply.headers), reply.content)
    time.sleep(3)
