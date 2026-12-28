"""Loopback ports for programs that must advertise an address before they listen."""

import socket


def reserve():
    """Let Linux choose, and keep the socket bound across starts and kills.

    sshd, Blood Source and the Go servers bind with SO_REUSEADDR. They can
    listen beside this non-listening socket, but a new bind to port zero or
    an outgoing connection cannot take its port. Set reuse only after bind.
    """
    held = socket.socket()
    held.bind(("127.0.0.1", 0))
    held.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    return held
