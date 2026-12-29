"""Narration and timing helpers shared by the game loops.

The host dashboard plays each narration line (an MP3 under
``frontend/public/<slug>/audio/``) and sends ``narration_ack`` over the
WebSocket when it finishes; ``skip_intro`` sets ``room.skip_intro``. Both are
handled in ``shared/routes/ws.py``.
"""

from __future__ import annotations

import asyncio
from typing import Iterable

from .game_state import BaseGameRoom
from .routes.ws import broadcast

# How long to wait for the dashboard to finish playing one line.
NARRATION_ACK_TIMEOUT_SECONDS = 15

Line = tuple[str, str]  # (caption text, sound file)


async def wait_event(event: asyncio.Event, timeout: float | None) -> bool:
    """Wait for ``event`` up to ``timeout`` seconds. Returns whether it was set."""
    if timeout is not None and timeout <= 0:
        return event.is_set()
    try:
        await asyncio.wait_for(event.wait(), timeout=timeout)
        return True
    except asyncio.TimeoutError:
        return False


async def wait_for_connection(room: BaseGameRoom) -> None:
    """Give clients time to navigate from the lobby and reconnect their sockets."""
    await asyncio.sleep(2)
    for _ in range(20):
        if room.connections:
            break
        await asyncio.sleep(0.25)


async def narrate(
    room: BaseGameRoom, text: str, sound: str, *, always_wait: bool = False, **extra
) -> None:
    """Broadcast one narration line and wait for the dashboard to finish playing it.

    With nobody connected there is no one to ack, so the line is skipped at once.
    Games that narrate without first calling ``wait_for_connection`` pass
    ``always_wait=True`` so a dashboard that is mid-navigation still gets time
    to reconnect before the next line.
    """
    room.narration_ack = asyncio.Event()
    await broadcast(room, "intro_narration", {"text": text, "sound": sound, **extra})
    if always_wait or room.connections:
        await wait_event(room.narration_ack, NARRATION_ACK_TIMEOUT_SECONDS)
    room.narration_ack = None


def intro_skipped(room: BaseGameRoom) -> bool:
    return room.skip_intro is not None and room.skip_intro.is_set()


async def narrate_lines(
    room: BaseGameRoom,
    lines: Iterable[Line],
    *,
    skippable: bool = False,
    always_wait: bool = False,
) -> None:
    """Play lines in order; a skippable sequence stops once the host skips the intro."""
    for text, sound in lines:
        if skippable and intro_skipped(room):
            break
        await narrate(room, text, sound, always_wait=always_wait)


async def play_intro(
    room: BaseGameRoom, lines: Iterable[Line], *, always_wait: bool = False
) -> None:
    """Play a skippable intro. ``room.skip_intro`` only exists while it runs."""
    room.skip_intro = asyncio.Event()
    try:
        await narrate_lines(room, lines, skippable=True, always_wait=always_wait)
    finally:
        room.skip_intro = None
