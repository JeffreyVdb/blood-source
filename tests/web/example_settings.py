"""People and things for the pages of settings and administration, in a server of example.py.

Everybody here is there for these pages alone, and their repositories are private, so that the other
tests count what they counted before. `dot` has a little of everything. The others have what a page
has to stand: names as long as they can be, words from right to left, and HTML that wants to run.
"""

import json
import subprocess
from concurrent.futures import ThreadPoolExecutor

EVIL = "<img src=x onerror=alert(1)>\"'><script>alert(2)</script>"
RIGHT_TO_LEFT = "نورة بنت عبد الله 🩸"
LONG = "a-very-long-name-that-uses-all-39-chars"
LONG_REPOSITORY = "a-repository-with-a-name-that-goes-on-and-on-" + "until-there-is-no-room-for-any-more-of-it-in-a-name-xyz"
PASSWORD = "six drops of blood"


def join(w, name, **profile):
    """A new account by an invitation, with a session. It is known to the browser tests by its name."""
    invited = ask(w, "ada", "POST", "invitations", {})
    status, text, headers = w.raw("POST", "/api/blood-source/v1/invitation/accept", json.dumps({"code": invited["code"], "name": name, "password": PASSWORD}), Sec_Fetch_Site="same-origin", User_Agent=FIREFOX)
    assert status < 300, (name, status, text)
    w.sessions[name] = headers["Set-Cookie"].split(";")[0].split("=", 1)[1]
    w.tokens[name] = ask(w, name, "POST", f"accounts/{name}/tokens", {"name": "for the tests", "scopes": ["all"], "days": 30})["token"]
    if profile:
        ask(w, name, "PATCH", "/api/v1/user/settings", profile)


FIREFOX = "Mozilla/5.0 (X11; Linux x86_64; rv:140.0) Gecko/20100101 Firefox/140.0"
SAFARI = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.5 Mobile/15E148 Safari/604.1"


def ask(w, who, method, path, body=None):
    """As the browser of `who` asks it. `path` is below our own API unless it begins with a slash."""
    where = path if path.startswith("/") else "/api/blood-source/v1/" + path
    status, text, _ = w.raw(method, where, None if body is None else json.dumps(body), Cookie="blood_source=" + w.sessions[who], Sec_Fetch_Site="same-origin")
    assert status < 400, (method, path, status, text)
    return json.loads(text) if text else None


def key(w, name):
    file = w.work / f"key-{name}"
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", f"{name}@example", "-f", str(file)], check=True, timeout=30)
    return file.with_suffix(".pub").read_text().strip()


def push(w, who, name, branches):
    work = w.work / f"{who}-{name}"
    w.git(None, "init", "-q", "-b", branches[0], work)
    (work / "README").write_text("An example.\n")
    w.git(who, "-C", work, "-c", "user.name=Dot", "-c", "user.email=dot@example.org", "add", "README")
    w.git(who, "-C", work, "-c", "user.name=Dot", "-c", "user.email=dot@example.org", "commit", "-q", "-m", "Begin")
    for branch in branches:
        w.git(who, "-C", work, "push", "-q", w.url(f"{who}/{name}.git", who, "http"), f"HEAD:refs/heads/{branch}")


def add(w):
    people = (
        ("dot", dict(full_name="Dot Vessel", description="Keeps the valves tidy", website="https://example.org/dot", location="Bruges")),
        ("dora", dict(full_name="Dora Blume")),
        ("evil", dict(full_name=EVIL[:100], description=EVIL, location=EVIL[:50])),
        ("noura", dict(full_name=RIGHT_TO_LEFT, description=RIGHT_TO_LEFT)),
        (LONG, dict(full_name="W" * 100, description="W" * 255)),
    )
    with ThreadPoolExecutor(2) as pool:
        for job in [pool.submit(join, w, name, **profile) for name, profile in people]:
            job.result()
    # Another browser of Dot.
    status, text, _ = w.raw("POST", "/api/blood-source/v1/session", json.dumps({"name": "dot", "password": PASSWORD}), Sec_Fetch_Site="same-origin", User_Agent=SAFARI)
    assert status < 300, (status, text)

    ask(w, "dot", "POST", "/api/v1/orgs", {"username": "dot-works", "full_name": "Dot Works", "visibility": "private"})
    for name, about in (("valves", "All valves, by size"), ("spare", "Parts for later"), ("old-plans", ""), ("moving", ""), ("leaving", ""), ("given", ""), ("fading", ""), ("shared", ""), ("trunks", "Two trunks, to choose from"), (LONG_REPOSITORY, EVIL[:200])):
        ask(w, "dot", "POST", "/api/v1/user/repos", {"name": name, "description": about, "private": True})
    ask(w, "dot", "DELETE", "/api/v1/repos/dot/old-plans")
    ask(w, "dot", "POST", "/api/v1/repos/dot/given/transfer", {"new_owner": "dora"})
    push(w, "dot", "trunks", ("main", "next/نص-🩸"))
    for name, role in (("dora", "write"), ("noura", "read"), ("evil", "read"), (LONG, "admin")):
        ask(w, "dot", "PUT", f"/api/v1/repos/dot/{LONG_REPOSITORY}/collaborators/{name}", {"permission": role})
    ask(w, "dot", "PUT", "/api/v1/repos/dot/valves/collaborators/dora", {"permission": "admin"})

    for who, title, writes in (("dot", "Builder", False), ("dora", "Deploys to the pumps, every night and also when somebody asks for it", True)):
        ask(w, who, "POST", "/api/v1/repos/dot/valves/keys", {"title": title, "key": key(w, f"deploy-{who}"), "read_only": not writes})
    off = ask(w, "dot", "GET", "/api/v1/repos/dot/valves/keys")[1]["id"]
    ask(w, "dot", "PATCH", f"repos/dot/valves/keys/{off}", {"is_active": False})
    for pattern, names in (("v*", ["dot", "dora"]), ("/^nightly-[0-9]{4}-[0-9]{2}-[0-9]{2}$/", [])):
        ask(w, "dot", "POST", "/api/v1/repos/dot/valves/tag_protections", {"name_pattern": pattern, "whitelist_usernames": names})

    ask(w, "dot", "POST", "/api/v1/user/emails", {"emails": ["dot@example.org", "dot.vessel+commits@a-rather-long-subdomain.example.org"]})
    ask(w, "dot", "POST", "accounts/dot/keys", {"title": "Laptop", "key": key(w, "dot")})
    ask(w, "dot", "POST", "agents", {"name": "dot-helper", "full_name": "Helper", "description": "Brings the lists up to date every night"})
    ask(w, "dot", "POST", "accounts/dot-helper/tokens", {"name": "nightly", "scopes": ["write:repository"], "days": 90})
    valves = ask(w, "dot", "GET", "/api/v1/repos/dot/valves")["id"]
    ask(w, "dot", "POST", "accounts/dot/tokens", {"name": "backup", "scopes": ["read:repository"], "days": 365, "repositories": [valves]})
    ask(w, "ada", "POST", "invitations", {"email": "new.colleague@example.org", "is_admin": True, "days": 30})
