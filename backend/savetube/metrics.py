"""Scheduler metrics, served on the metrics port by prometheus_client and
refreshed from the rows every tick."""

from prometheus_client import Gauge
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from savetube import cookies
from savetube.config import Settings
from savetube.db.models import CookieProfile, Job, JobKind, JobState

JOBS = Gauge("savetube_jobs", "Job rows by kind and state.", ["kind", "state"])
ACCOUNT_READ = Gauge(
    "savetube_cookie_account_read_timestamp_seconds",
    "When the account of a present profile's current cookie file was read."
    " Absent while the last read failed.",
    ["profile"],
)


async def refresh(sessionmaker: async_sessionmaker, settings: Settings) -> None:
    async with sessionmaker() as session:
        counts = dict(
            (tuple(key), n)
            for *key, n in await session.execute(
                select(Job.kind, Job.state, func.count()).group_by(Job.kind, Job.state)
            )
        )
        reads = await session.execute(
            select(CookieProfile.name, CookieProfile.account_checked_at).where(
                CookieProfile.name.in_(cookies.profiles(settings)),
                CookieProfile.account_digest.is_not(None),
            )
        )
    # Every pair, so a state that empties reads 0 instead of keeping its last count.
    for kind in JobKind:
        for state in JobState:
            JOBS.labels(kind=kind.value, state=state.value).set(counts.get((kind, state), 0))
    ACCOUNT_READ.clear()
    for name, read_at in reads:
        ACCOUNT_READ.labels(profile=name).set(read_at.timestamp())
