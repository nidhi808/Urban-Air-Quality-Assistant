"""Lightweight per-provider circuit breaker to skip failing/429 upstream APIs during cooldown."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Dict


@dataclass
class ProviderState:
    failures: int = 0
    cooldown_until: float = 0.0


class CircuitBreakerRegistry:
    def __init__(self, failure_threshold: int = 3, cooldown_seconds: int = 120) -> None:
        self.failure_threshold = failure_threshold
        self.cooldown_seconds = cooldown_seconds
        self._states: Dict[str, ProviderState] = {}

    def allow(self, provider: str) -> bool:
        st = self._states.get(provider)
        if not st:
            return True
        if st.cooldown_until > time.time():
            return False
        return True

    def record_success(self, provider: str) -> None:
        self._states[provider] = ProviderState(failures=0, cooldown_until=0.0)

    def record_failure(self, provider: str, immediate_trip: bool = False) -> None:
        st = self._states.setdefault(provider, ProviderState())
        st.failures += 1
        if immediate_trip or st.failures >= self.failure_threshold:
            st.cooldown_until = time.time() + self.cooldown_seconds

    def snapshot(self) -> Dict[str, str]:
        now = time.time()
        return {
            name: ("open_cooldown" if st.cooldown_until > now else "closed_healthy")
            for name, st in self._states.items()
        }


CIRCUITS = CircuitBreakerRegistry()
