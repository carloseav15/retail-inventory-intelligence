import pytest

from app.limits import DAY, HOUR, LimitReached, UsageLimiter


class Clock:
    now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_each_visitor_has_an_hourly_limit():
    clock = Clock()
    limiter = UsageLimiter(per_visitor_hour=2, per_day=100, clock=clock)
    limiter.count("ana")
    limiter.count("ana")
    with pytest.raises(LimitReached, match="hourly"):
        limiter.count("ana")
    limiter.count("ben")

    clock.now += HOUR
    limiter.count("ana")


def test_daily_limit_is_shared_by_everyone():
    clock = Clock()
    limiter = UsageLimiter(per_visitor_hour=100, per_day=2, clock=clock)
    limiter.count("ana")
    limiter.count("ben")
    with pytest.raises(LimitReached, match="daily"):
        limiter.count("cleo")

    clock.now += DAY
    limiter.count("cleo")
