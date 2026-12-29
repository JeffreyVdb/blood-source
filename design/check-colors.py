#!/usr/bin/env python3
"""Checks the colours of DESIGN.md for typical vision and for the three kinds of dichromacy.

Simulation: Machado, Oliveira and Fernandes 2009, severity 1.0, on linear RGB. Contrast is WCAG 2 on the
colours as given; differences are distances in OKLab after simulation. Exits with 1 when a pair fails.
"""
import pathlib, re, sys

SIM = {
    "typical": ((1, 0, 0), (0, 1, 0), (0, 0, 1)),
    "protan": ((.152286, 1.052583, -.204868), (.114503, .786281, .099216), (-.003882, -.048116, 1.051998)),
    "deutan": ((.367322, .860646, -.227968), (.280085, .672501, .047413), (-.011820, .042940, .968881)),
    "tritan": ((1.255528, -.076749, -.178779), (-.078411, .930809, .147602), (.004733, .691367, .303900)),
}
front = (pathlib.Path(__file__).parent.parent / "DESIGN.md").read_text().split("---")[1]
C = dict(re.findall(r'^  ([a-z0-9-]+): "(#[0-9a-f]{6})"', front, re.M))

def see(name, sim):
    v = [int(C[name][i:i + 2], 16) / 255 for i in (1, 3, 5)]
    v = [x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4 for x in v]
    return [min(1, max(0, sum(a * b for a, b in zip(row, v)))) for row in SIM[sim]]

def contrast(a, b):
    x, y = sorted((.2126 * r + .7152 * g + .0722 * u for r, g, u in (see(a, "typical"), see(b, "typical"))), reverse=True)
    return (x + .05) / (y + .05)

def oklab(v):
    r, g, b = v
    l, m, s = (x ** (1 / 3) for x in (.4122214708 * r + .5363325363 * g + .0514459088 * b,
                                     .2119034982 * r + .6806995451 * g + .1073969566 * b,
                                     .0883024619 * r + .2817188376 * g + .6299787005 * b))
    return (.2104542553 * l + .793617785 * m - .0040720468 * s, 1.9779984951 * l - 2.428592205 * m + .4505937099 * s,
            .0259040371 * l + .7827717662 * m - .808675766 * s)

def apart(a, b, sim):
    return sum((x - y) ** 2 for x, y in zip(oklab(see(a, sim)), oklab(see(b, sim)))) ** .5

READ = [("clot", g, 7) for g in ("serum", "paper", "added", "removed", "added-word", "removed-word", "plasma")] + [
    ("bruise", g, 4.5) for g in ("serum", "paper", "added", "removed")] + [
    ("scarlet", "serum", 4.5), ("scarlet", "paper", 4.5), ("pass", "serum", 4.5), ("pass", "paper", 4.5),
    *((s, g, 4.5) for s in ("syn-keyword", "syn-type", "syn-string", "syn-comment") for g in ("paper", "added", "removed")),
    ("bone", "scarlet", 4.5), ("blush", "scarlet", 4.5), ("blush", "clot", 7), ("coral", "clot", 4.5), ("nucleus", "blush", 4.5)]
TELL = [("added", "removed", .08), ("added", "paper", .07), ("removed", "paper", .08), ("added-word", "removed-word", .15),
        ("added-word", "added", .07), ("removed-word", "removed", .07), ("pass", "scarlet", .1), ("pass", "clot", .2),
        ("pass", "nucleus", .1), ("plasma", "clot", .4), ("coral", "clot", .3), ("syn-type", "syn-keyword", .15), ("syn-type", "syn-string", .15), ("syn-type", "syn-comment", .08)]
# The heat map: five steps of one colour on Clot. Size tells them apart too, so the distances may be small.
READ += [("flow-1", "clot", 3)]
TELL += [(f"flow-{n}", f"flow-{n + 1}", .05) for n in range(1, 5)] + [("flow-5", "blush", .07)]
# Dark roles live beside their light counterparts in the shared tokens.
tokens = (pathlib.Path(__file__).parent.parent / "ui/tokens.css").read_text()
for role, value in re.findall(r"--([a-z-]+):light-dark\([^,]+,(#[0-9a-f]{6})\)", tokens):
    C["dark-" + role] = value
READ += [("dark-" + ink, "dark-" + ground, 4.5)
         for ink in ("ink", "muted", "syn-keyword", "syn-type", "syn-string", "syn-comment")
         for ground in ("sheet", "added", "removed", "added-word", "removed-word")]
READ += [("dark-" + ink, "dark-" + ground, 4.5)
         for ink in ("ink", "muted", "act", "pass", "release") for ground in ("ground", "sheet", "hover")]
READ += [("clot", "dark-act", 4.5), ("dark-edge", "dark-sheet", 3)]
TELL += [("dark-added", "dark-removed", .08), ("dark-added-word", "dark-removed-word", .1),
         ("dark-added", "dark-sheet", .07), ("dark-removed", "dark-sheet", .07)]
bad = 0
for a, b, need in READ:
    got = contrast(a, b); bad += got < need
    print(f"{'ok ' if got >= need else 'BAD'} {a} on {b}: {got:.2f}, needs {need}")
for a, b, need in TELL:
    got = {s: apart(a, b, s) for s in SIM}; low = min(got.values()); bad += low < need
    print(f"{'ok ' if low >= need else 'BAD'} {a} / {b}: " + ", ".join(f"{s} {v:.3f}" for s, v in got.items()) + f", needs {need}")
sys.exit(bad > 0)
