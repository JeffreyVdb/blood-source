"""More examples, for the pages about people: somebody with a full year, somebody who just came, and names
that are hard to show. Example of example.py calls `add` once, after everything of its own is there."""

import random
import time
from concurrent.futures import ThreadPoolExecutor

DAY = 24 * 3600
FINN = ("Finn Arkwright", "finn@example.org")
# Every kind of text that breaks pages: right to left, emoji, no blanks, and markup that must stay text.
EVIL = '<img src=x onerror=alert(1)> "><script>alert(2)</script>'
RTL = "مريم الخطيب 🩸"
LONG_ACCOUNT = "the-society-for-the-study-of-old-valves"
LONG_REPOSITORY = "a-repository-whose-name-is-as-long-as-a-name-may-be-which-is-one-hundred-characters-no-more-and-no-l"
SUBJECTS = ("anchor", "beacon", "compass", "davit", "ensign", "fathom", "gimbal", "halyard", "isobar", "jetty", "keel", "lantern", "mooring", "nautical-chart",
            "oilskin", "pilot", "quay", "rudder", "sextant", "tiller", "undertow", "vane", "windlass", "yawl", "zenith")


def history(example, who, seed, years, busy):
    """Commits on most days of some years up to today, more of them in some months, and with free weeks."""
    dice = random.Random(seed)
    h = example.History()
    today = int(time.time()) // DAY
    for day in range(today - int(years * 365), today + 1):
        weekend = (day + 3) % 7 > 4
        away = (day // 7) % 11 == seed % 11
        mood = busy * (1.5 if (day // 30) % 3 else 0.4) * (0.25 if weekend else 1)
        count = 0 if away or dice.random() > 0.35 + mood / 12 else 1 + int(dice.expovariate(1 / mood))
        for n in range(min(count, 60)):
            h.time = day * DAY + 8 * 3600 + n * 600
            h.commit("main", who, f"Step {h.count + 1}", [("LOG", f"{h.count + 1}\n")], wait=0)
    return h.stream()


def add(w, example):
    assert len(LONG_ACCOUNT) == 39 and len(LONG_REPOSITORY) == 100
    names = {"finn": {"full_name": FINN[0], "description": "Keeps the lights on, and writes down how.", "website": "https://lights.example.org/finn/", "location": "Ostend"},
             "gil": {}, "mariam": {"full_name": RTL, "description": f"{EVIL} مرحبا", "website": "https://valves.example/\"><script>alert(3)</script>", "location": EVIL}}
    def setup_person(item):
        name, about = item
        w.add_person(name)
        if about:
            w.ask(name, "PATCH", "user/settings", about)
        w.sessions[name] = w.sign_in(name)

    with ThreadPoolExecutor(2) as pool:
        for job in [pool.submit(setup_person, item) for item in names.items()]:
            job.result()
    w.post("finn", "agents", {"name": "finch", "full_name": "Finch"})
    w.ask("finn", "POST", "orgs", {"username": "lighthouse", "full_name": "The Lighthouse Keepers", "description": "Lights along the coast, and what turns them.", "visibility": "public"}, 201)
    w.ask("finn", "POST", "orgs", {"username": LONG_ACCOUNT, "full_name": "The Society for the Study of Old Valves and Other Things that Open and Close", "visibility": "private"}, 201)
    for name, role in (("mariam", "writer"), ("finch", "reader"), ("cleo", "reader")):
        w.post("finn", f"organisations/lighthouse/members/{name}", {"role": role}, "PUT")

    def make(owner, name, about, private=False):
        w.ask("finn", "POST", "user/repos" if owner == "finn" else f"orgs/{owner}/repos", {"name": name, "description": about, "private": private}, 201)

    for n, subject in enumerate(SUBJECTS):
        make("finn", subject, f"What there is to know about the {subject.replace('-', ' ')}" if n % 3 else "", n % 4 == 1)
    make("finn", LONG_REPOSITORY, "Its description is long too. " * 12)
    make("finn", "markup", EVIL)
    make("lighthouse", "gone-dark", "Deleted, and could come back")
    w.ask("finn", "DELETE", "repos/lighthouse/gone-dark", None, 204)
    for n in range(8):
        make("finn", f"chart-{n + 1:02}", f"Sheet {n + 1} of the coast", n % 2 == 0)

    repos = (
        ("finn", "logbook", "One line for every day", False, (FINN, 1, 2.4, 6)),
        ("finn", "diary", "Not for others", True, (FINN, 2, 1.2, 3)),
        ("lighthouse", "lamp", "Turns, and is seen from far away", False, (FINN, 3, 1, 9)),
        ("lighthouse", "foghorn", "For when the lamp is not enough", True, (("Finch", "finch@noreply.127.0.0.1"), 4, .5, 4)),
    )
    with ThreadPoolExecutor(4) as pool:
        for job in [pool.submit(lambda r=r: push(w, example, r[0], r[1], r[2], r[3], history(example, *r[4]))) for r in repos]:
            job.result()
    w.ask("finn", "POST", "repos/lighthouse/lamp/labels", {"name": "bulb", "color": "#c08000"}, 201)
    w.ask("finn", "PATCH", "repos/lighthouse/lamp", {"template": True})
    # The first team of the server, so its number is 10. `bo` reads and writes the issues of `foghorn`, and nothing else of it.
    team = w.ask("finn", "POST", "orgs/lighthouse/teams", {"name": "Watch", "description": "Hears when something is wrong", "units_map": {"repo.issues": "write", "repo.projects": "read"}}, 201)
    assert team["id"] == 10, team
    w.ask("finn", "PUT", "teams/10/members/bo", None, 204)
    w.ask("finn", "PUT", "teams/10/repos/lighthouse/foghorn", None, 204)


def push(w, example, owner, name, about, private, commits):
    """As `Example.add`, for an owner whom that does not know."""
    where = "user/repos" if owner == "finn" else f"orgs/{owner}/repos"
    w.ask("finn", "POST", where, {"name": name, "description": about, "private": private}, 201)
    work = w.work / f"{owner}-{name}"
    w.git(None, "init", "-q", "--bare", "-b", "main", work)
    example.subprocess.run(["git", "-C", str(work), "fast-import", "--quiet", "--done"], input=commits, env=w.env(None, GIT_CEILING_DIRECTORIES=str(w.top)), check=True, timeout=120)
    w.git("finn", "push", "-q", w.url(f"{owner}/{name}.git", "finn", "http"), "refs/heads/main:refs/heads/main", cwd=work)
