import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
# The HUD is drawn without a display in tests.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
FIXTURES = ROOT / "wire" / "scene" / "v1" / "fixtures"


@pytest.fixture(autouse=True)
def no_internet(monkeypatch):
    """A test talks to this computer only: nothing is looked up or fetched for real, on any thread."""
    here = {"localhost", "127.0.0.1", "::1", "aurelia", "testserver"}
    send, open_ = httpx.HTTPTransport.handle_request, urllib.request.OpenerDirector.open

    def handle_request(self, request):
        if request.url.host not in here:
            raise httpx.ConnectError(f"no internet in a test: {request.url.host}", request=request)
        return send(self, request)

    def open_url(self, fullurl, data=None, timeout=20):
        url = fullurl if isinstance(fullurl, str) else fullurl.full_url
        if url.startswith("http") and urllib.parse.urlsplit(url).hostname not in here:
            raise urllib.error.URLError("no internet in a test")
        return open_(self, fullurl, data, timeout)
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", handle_request)
    monkeypatch.setattr(urllib.request.OpenerDirector, "open", open_url)
