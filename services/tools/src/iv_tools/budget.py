"""Run budgets: counters and caps in the Redis hash `budget:<run_id>`.

Counter fields are `tokens`, `pages`, `steps`, `cost_usd`. Caps sit in the same hash as
`cap:<field>`. A field with no cap is not limited. A call that would take a counter past
its cap is refused before it is made (HTTP 409 at the endpoint).
"""

from __future__ import annotations

from typing import Any

from ivcommon.schemas import BudgetExtend, BudgetState

FIELDS: tuple[str, ...] = ("tokens", "pages", "steps", "cost_usd")
_EPS = 1e-9


class BudgetExceeded(Exception):
    def __init__(self, exceeded: list[str]) -> None:
        super().__init__(f"budget_exceeded: {', '.join(exceeded)}")
        self.exceeded = exceeded


def _number(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


class Budgets:
    def __init__(self, redis: Any, ttl_s: int = 604800) -> None:
        self.redis = redis
        self.ttl_s = ttl_s

    @staticmethod
    def key(run_id: str) -> str:
        return f"budget:{run_id}"

    async def _touch(self, run_id: str) -> None:
        if self.ttl_s > 0:
            await self.redis.expire(self.key(run_id), self.ttl_s)

    async def _read(self, run_id: str) -> tuple[dict[str, float], dict[str, float]]:
        raw = await self.redis.hgetall(self.key(run_id))
        used = {name: _number(raw.get(name)) for name in FIELDS}
        caps = {name: _number(raw[f"cap:{name}"]) for name in FIELDS if f"cap:{name}" in raw}
        return used, caps

    async def state(self, run_id: str) -> BudgetState:
        used, caps = await self._read(run_id)
        return BudgetState(
            run_id=run_id,
            tokens=int(used["tokens"]),
            pages=int(used["pages"]),
            steps=int(used["steps"]),
            cost_usd=round(used["cost_usd"], 6),
            caps=caps,
            # A counter that has reached its cap is reported: the next call on it would be refused.
            exceeded=[name for name in FIELDS if name in caps and used[name] >= caps[name] - _EPS],
        )

    async def set_caps(self, run_id: str, caps: BudgetExtend) -> BudgetState:
        """Absolute caps. A value of zero or less removes the cap for that field."""
        values = caps.model_dump()
        mapping = {f"cap:{name}": values[name] for name in FIELDS if values[name] > 0}
        dropped = [f"cap:{name}" for name in FIELDS if values[name] <= 0]
        if mapping:
            await self.redis.hset(self.key(run_id), mapping=mapping)
        if dropped:
            await self.redis.hdel(self.key(run_id), *dropped)
        await self._touch(run_id)
        return await self.state(run_id)

    async def extend(self, run_id: str, by: BudgetExtend) -> BudgetState:
        """Raise the existing caps. A field that has no cap stays unlimited."""
        _, caps = await self._read(run_id)
        for name, amount in by.model_dump().items():
            if name in caps and amount > 0:
                await self.redis.hincrbyfloat(self.key(run_id), f"cap:{name}", float(amount))
        await self._touch(run_id)
        return await self.state(run_id)

    async def check(self, run_id: str, **would_add: float) -> None:
        """Refuse if adding these amounts would take any counter past its cap."""
        if not run_id:
            return
        used, caps = await self._read(run_id)
        over = [name for name, amount in would_add.items() if name in caps and used[name] + amount > caps[name] + _EPS]
        if over:
            raise BudgetExceeded(over)

    async def reserve(self, run_id: str, name: str, amount: int = 1) -> None:
        """Count `amount` on an integer counter, or refuse and leave it unchanged.

        The increment is atomic, so parallel calls cannot both take the last unit.
        """
        if not run_id:
            return
        key = self.key(run_id)
        used = int(await self.redis.hincrby(key, name, amount))
        cap = await self.redis.hget(key, f"cap:{name}")
        if cap is not None and used > _number(cap) + _EPS:
            await self.redis.hincrby(key, name, -amount)
            raise BudgetExceeded([name])
        await self._touch(run_id)

    async def release(self, run_id: str, name: str, amount: int = 1) -> None:
        """Give back a reservation when the call it was for did not happen."""
        if run_id:
            await self.redis.hincrby(self.key(run_id), name, -amount)

    async def add(self, run_id: str, *, tokens: int = 0, cost_usd: float = 0.0) -> None:
        """Record what a finished model call actually used."""
        if not run_id:
            return
        key = self.key(run_id)
        if tokens:
            await self.redis.hincrby(key, "tokens", int(tokens))
        if cost_usd:
            await self.redis.hincrbyfloat(key, "cost_usd", float(cost_usd))
        await self._touch(run_id)
