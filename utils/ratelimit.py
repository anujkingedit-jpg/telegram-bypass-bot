"""Per-user anti-spam cooldown with throttled warnings."""

import time


class RateLimiter:
    """In-memory sliding cooldown keyed by user id.

    ``check()`` returns a 3-tuple:
      * allowed          -- the call went through and consumed the slot
      * seconds_to_wait  -- how long the user must wait (0 when allowed)
      * should_warn      -- True once per ``warn_interval`` while blocked, so
                            the bot tells the user to slow down without itself
                            becoming a spam machine.
    """

    def __init__(self, cooldown: float, warn_interval: float = 30.0):
        self.cooldown = max(0.0, cooldown)
        self.warn_interval = warn_interval
        self._last: dict = {}
        self._warned: dict = {}

    def check(self, user_id: int) -> tuple:
        now = time.monotonic()
        last = self._last.get(user_id)
        if last is not None and (now - last) < self.cooldown:
            wait = self.cooldown - (now - last)
            should_warn = (now - self._warned.get(user_id, 0.0)) >= self.warn_interval
            if should_warn:
                self._warned[user_id] = now
            return False, wait, should_warn
        self._last[user_id] = now
        # Opportunistic cleanup so the dict never grows unbounded.
        if len(self._last) > 4096:
            cutoff = now - max(self.cooldown * 2, 60.0)
            self._last = {uid: t for uid, t in self._last.items() if t >= cutoff}
            self._warned = {uid: t for uid, t in self._warned.items() if t >= cutoff}
        return True, 0.0, False
