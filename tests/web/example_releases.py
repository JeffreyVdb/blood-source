"""Releases and topics for the example server: the latest, an older one, a trial and a draft.

They are in vera/pulse, which is private, so that the other tests count what they counted before. `bo` may read it.
"""

import json
import urllib.parse

from web import example_settings

NOTES = """## What is new

- The pump holds its pressure when a valve sticks, see `src/beat.blood`.
- `pulse --dry-run` says what it would do.

### Before you upgrade

Close the main valve. **Version 1 reads the old settings only once.**
"""

RELEASES = [
    ({"tag_name": "v0.9.0", "body": "The last one before version 1. Please try it."}, []),
    ({"tag_name": "v1.0.0", "name": "First heartbeat", "body": NOTES}, [("pulse-linux-x64.tar.gz", 4_300_000), ("pulse-linux-arm64.tar.gz", 4_100_000), ("SHA256SUMS", 190)]),
    ({"tag_name": "v1.1.0-rc.1", "target_commitish": "main", "name": "Second heartbeat, to try out", "body": "Two pumps instead of one.", "prerelease": True, "hide_archive_links": True}, [("pulse-linux-x64.tar.gz", 4_400_000)]),
    ({"tag_name": "v1.1.0", "target_commitish": "main", "name": "Second heartbeat", "body": "Still to write.", "draft": True}, [("pulse-linux-x64.tar.gz", 4_400_000)]),
]


def upload(w, who, repository, release, name, size):
    path = f"/api/v1/repos/{repository}/releases/{release}/assets?name={urllib.parse.quote(name)}"
    status, text, _ = w.raw("POST", path, bytes(size), Authorization="Bearer " + w.tokens[who], Content_Type="application/octet-stream")
    assert status == 201, text
    return json.loads(text)


def add(w, example):
    example_settings.join(w, "vera", full_name="Vera Vein")
    h = example.History()
    vera = ("Vera Vein", "vera@example.com")
    h.commit("main", vera, "Begin with a beat", [("README.md", "# Pulse\n\nAn example.\n"), ("src/beat.blood", example.source("beat", 3))])
    h.tag("v0.9.0", vera, "The last one before version 1\n")
    h.commit("main", vera, "Beat without a pause", [("src/beat.blood", example.source("beat", 5))])
    h.tag("v1.0.0", vera, "The first heartbeat\n")
    h.commit("main", vera, "Beat twice", [("src/beat.blood", example.source("beat", 7))])
    h.tag("unreleased", vera, "Only a tag\n")
    w.add("vera", "pulse", "Beats once a second", True, h.stream())
    w.ask("vera", "PUT", "repos/vera/pulse/collaborators/bo", {"permission": "read"}, 204)
    for release, files in RELEASES:
        made = w.ask("vera", "POST", "repos/vera/pulse/releases", release, 201)
        for name, size in files:
            upload(w, "vera", "vera/pulse", made["id"], name, size)
    w.ask("vera", "PUT", "repos/vera/pulse/topics", {"topics": ["pumps", "embedded", "c.x-1"]}, 204)
