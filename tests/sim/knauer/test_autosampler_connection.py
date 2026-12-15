"""Test the connection handling of the Knauer autosampler without hardware."""

import asyncio
import time

from flowchem.devices.knauer.knauer_autosampler import ASEthernetDevice


async def test_minimum_gap_between_connections(monkeypatch):
    opened = []

    async def open_connection(*args):
        opened.append(time.monotonic())
        return None, None

    monkeypatch.setattr(asyncio, "open_connection", open_connection)
    device = ASEthernetDevice("127.0.0.1")

    device._last_close_time = time.monotonic()
    closed = device._last_close_time
    await device._open_connection_with_retry()
    # Small tolerance for the resolution of the Windows clock.
    assert opened[0] - closed >= ASEthernetDevice.MIN_CONNECT_GAP_S - 0.02

    device._last_close_time = time.monotonic() - 1
    start = time.monotonic()
    await device._open_connection_with_retry()
    assert opened[1] - start < 0.1
