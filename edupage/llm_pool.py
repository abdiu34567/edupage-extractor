# edupage/llm_pool.py
import os, time, random
from dataclasses import dataclass
from typing import Callable, List, Optional
from google import genai
import logging

log_pool = logging.getLogger("edupage.llm")


@dataclass
class KeySlot:
    key: str
    next_ready: float = 0.0  # epoch seconds when this key is usable again


class GeminiKeyPool:
    """
    Sequential key rotation + polite throttling.
    - Round-robins across keys
    - After using all keys once, sleeps for cycle_pause_secs (your 5-min nap)
    - On 429/quota errors, cools that key down and tries the next one
    """

    def __init__(
        self,
        keys: List[str],
        per_key_cooldown: float = 60.0,  # seconds after each use or 429
        cycle_pause_secs: float = 300.0,  # sleep after N=keys used once
        jitter: float = 0.15,  # +/-15% jitter on cooldown
    ):
        keys = [k.strip() for k in keys if k and k.strip()]
        if not keys:
            raise ValueError("GeminiKeyPool: no API keys supplied")

        self.slots = [KeySlot(k) for k in keys]
        self.per_key_cooldown = float(per_key_cooldown)
        self.cycle_pause_secs = float(cycle_pause_secs)
        self.jitter = float(jitter)

        self._idx = 0
        self._used_in_cycle = 0
        self._cycle_size = len(self.slots)

    def __len__(self):
        return len(self.slots)

    @classmethod
    def from_env(
        cls,
        env_multi: str = "GEMINI_API_KEYS",  # comma-separated
        env_single: str = "GEMINI_API_KEY",
        **kw,
    ):
        raw = os.getenv(env_multi, "")
        if raw.strip():
            keys = [p.strip() for p in raw.split(",") if p.strip()]
        else:
            k = os.getenv(env_single, "")
            keys = [k] if k.strip() else []
        return cls(keys, **kw)

    def _cooldown(self) -> float:
        base = self.per_key_cooldown
        if self.jitter <= 0:
            return base
        j = base * self.jitter
        return base + random.uniform(-j, j)

    @property
    def keys(self):
        return [s.key for s in self.slots]

    def _sleep_until(self, ts: float) -> None:
        now = time.time()
        if ts > now:
            dt = ts - now
            log_pool.info("pool: sleeping %.1fs (waiting for a key to cool)", dt)
            time.sleep(dt)

    def _next_ready_slot(self) -> KeySlot:
        now = time.time()
        n = len(self.slots)
        for _ in range(n):
            slot = self.slots[self._idx % n]
            self._idx += 1
            if slot.next_ready <= now:
                return slot
        soonest = min(s.next_ready for s in self.slots)
        self._sleep_until(soonest)
        return self._next_ready_slot()

    def call(
        self,
        fn: Callable[[genai.Client], object],
        *,
        max_attempts_per_call: int = 8,
        on_retry: Optional[Callable[[Exception], None]] = None,
    ):
        """
        Execute `fn(client)` with rotated keys and throttling.
        Returns fn's result or raises last error if non-retryable.
        """
        attempts = 0
        while True:
            attempts += 1
            slot = self._next_ready_slot()
            client = genai.Client(api_key=slot.key)

            try:
                res = fn(client)

                # mark cooldown for this key
                cool = self._cooldown()
                slot.next_ready = time.time() + cool
                log_pool.info("pool: used a key → cooling %.1fs", cool)

                self._used_in_cycle += 1
                if self._used_in_cycle >= self._cycle_size:
                    self._used_in_cycle = 0
                    if self.cycle_pause_secs > 0:
                        log_pool.info(
                            "pool: finished a cycle → long sleep %.1fs",
                            self.cycle_pause_secs,
                        )
                        time.sleep(self.cycle_pause_secs)

                return res

            except Exception as e:
                msg = (str(e) or "").lower()
                ratey = (
                    "429" in msg
                    or "rate" in msg
                    or "quota" in msg
                    or "exceed" in msg
                    or "resource has been exhausted" in msg
                )
                if ratey:
                    cool = max(self._cooldown(), 30.0)
                    slot.next_ready = time.time() + cool
                    log_pool.warning(
                        "pool: rate/429 on a key → cooling %.1fs and rotating", cool
                    )
                    if on_retry:
                        try:
                            on_retry(e)
                        except:
                            pass
                    if attempts < max_attempts_per_call:
                        continue
                raise
