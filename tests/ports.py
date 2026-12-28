"""Ports for servers that have to know their port before they start."""

import random
import socket
from pathlib import Path

RANGE = Path("/proc/sys/net/ipv4/ip_local_port_range")
given = set()


def free_port():
    """A free port of 127.0.0.1 that nothing takes by chance before its server starts.

    One that the system chooses for port 0 is from the range that every connection of another test takes its own from.
    So this one lies below that range, and is given only once in this process.
    """
    first = int(RANGE.read_text().split()[0]) if RANGE.exists() else 32768
    # Some machines let connections use nearly everything. There is no better place then.
    places = range(10_000, first) if first > 11_000 else range(10_000, 60_000)
    for port in random.sample(places, 200):
        if port in given:
            continue
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
            except OSError:
                continue
        given.add(port)
        return port
    raise AssertionError("no port is free")
