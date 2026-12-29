"""Read the project's Blood Source API with the same environment as blood-source."""

import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


class NoRedirect(urllib.request.HTTPRedirectHandler):
    # Never forward a token to a redirect target.
    def redirect_request(self, *args):
        return None


def read(path, *, missing=False, **query):
    server = os.getenv("BLOOD_SOURCE_URL", "").rstrip("/")
    repo = os.getenv("BLOOD_SOURCE_REPOSITORY", "jeff/blood-source")
    if not server.startswith(("https://", "http://127.0.0.1:")) or not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
        sys.exit("error: set BLOOD_SOURCE_URL to https://source.vandenborne.co and use OWNER/NAME for BLOOD_SOURCE_REPOSITORY")
    url = f"{server}/api/v1/repos/{repo}/{path}"
    if query:
        url += "?" + urllib.parse.urlencode(query)
    token = os.getenv("BLOOD_SOURCE_TOKEN")
    try:
        if not token and (file := os.getenv("BLOOD_SOURCE_TOKEN_FILE")):
            with Path(file).open() as stream:
                token = stream.readline().strip()
        headers = {"Authorization": f"token {token}"} if token else {}
        request = urllib.request.Request(url, headers=headers)
        with urllib.request.build_opener(NoRedirect).open(request, timeout=90) as response:
            return response.read()
    except urllib.error.HTTPError as error:
        if missing and error.code == 404:
            return None
        sys.exit(f"error: Blood Source returned HTTP {error.code} for {path}. Check the server, repository and token.")
    except OSError as error:
        sys.exit(f"error: could not read {path}: {error}")


def pages(path, key, **query):
    page, seen = 1, 0
    while True:
        answer = json.loads(read(path, limit=50, page=page, **query))
        items = answer[key]
        yield from items
        seen += len(items)
        if seen >= answer["total_count"]:
            return
        if not items:
            sys.exit(f"error: incomplete page from {path}")
        page += 1
