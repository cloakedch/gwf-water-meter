"""Incremental export of the archive into Home Assistant's hourly statistics."""

from datetime import UTC, datetime
from math import isclose

from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.db_schema import Statistics, StatisticsMeta
from homeassistant.components.recorder.models import StatisticMeanType
from homeassistant.components.recorder.statistics import async_add_external_statistics
from homeassistant.components.recorder.tasks import SynchronizeTask
from homeassistant.helpers.recorder import session_scope
from sqlalchemy import func, select

from .const import DOMAIN, WATER_CONSUMPTION_ID, WATER_COST_ID
from .model import HOUR

SERIES = {
    WATER_CONSUMPTION_ID: ("Water consumption", "m³", "volume"),
    WATER_COST_ID: ("GWF corrected water cost", "CHF", None),
}


def series_query(*columns):
    return (
        select(*columns)
        .select_from(Statistics)
        .join(StatisticsMeta, Statistics.metadata_id == StatisticsMeta.id)
        .where(StatisticsMeta.statistic_id.in_(SERIES))
    )


def stored_rows(hass, start, stop):
    query = series_query(
        StatisticsMeta.statistic_id,
        Statistics.start_ts,
        Statistics.state,
        Statistics.sum,
    ).where(Statistics.start_ts >= start / 1000, Statistics.start_ts < stop / 1000)
    with session_scope(hass=hass, read_only=True) as session:
        return {
            (key, round(ts * 1000)): (state, total)
            for key, ts, state, total in session.execute(query)
        }


def missing_ranges(hass, first, stop):
    """Read only timestamps to detect an empty, truncated or partly restored Recorder."""
    baseline = first - HOUR
    query = (
        series_query(Statistics.start_ts)
        .where(
            Statistics.start_ts >= baseline / 1000, Statistics.start_ts < stop / 1000
        )
        .group_by(Statistics.start_ts)
        .having(func.count() == len(SERIES))
        .order_by(Statistics.start_ts)
    )
    expected = baseline
    missing = []
    with session_scope(hass=hass, read_only=True) as session:
        for ts in session.scalars(query):
            hour = round(ts * 1000)
            if hour > expected:
                missing.append((max(first, expected), max(first + HOUR, hour)))
            expected = hour + HOUR
    if expected < stop:
        missing.append((max(first, expected), stop))
    return missing


def matching(row, state, total):
    if (
        row is None
        or row[1] is None
        or not isclose(row[1], total, rel_tol=0, abs_tol=1e-8)
    ):
        return False
    return row[0] == state or (
        row[0] is not None
        and state is not None
        and isclose(row[0], state, rel_tol=0, abs_tol=1e-8)
    )


async def sync_batch(hass, batch, *, repair=True):
    """Return differing hours and optionally write and verify just those rows."""
    recorder = get_instance(hass)
    start, stop = batch[0][0], batch[-1][0] + HOUR

    async def read():
        return await recorder.async_add_executor_job(stored_rows, hass, start, stop)

    existing = await read()
    changed = {}
    for key, (name, unit, unit_class) in SERIES.items():
        data = []
        for hour, volume, total, cost in batch:
            state, value = (
                (volume, total) if key == WATER_CONSUMPTION_ID else (None, cost)
            )
            if matching(existing.get((key, hour)), state, value):
                continue
            changed[key, hour] = state, value
            data.append(
                {
                    "start": datetime.fromtimestamp(hour / 1000, UTC),
                    "sum": value,
                    "state": state,
                }
            )
        if data and repair:
            async_add_external_statistics(
                hass,
                {
                    "statistic_id": key,
                    "source": DOMAIN,
                    "name": name,
                    "unit_of_measurement": unit,
                    "unit_class": unit_class,
                    "has_sum": True,
                    "mean_type": StatisticMeanType.NONE,
                },
                data,
            )
    if changed and repair:
        # A worker can already have dequeued the final import while its SQL
        # transaction is still open. Always put a barrier behind our imports.
        committed = hass.loop.create_future()
        recorder.queue_task(SynchronizeTask(committed))
        await committed
        written = await read()
        for key, values in changed.items():
            if not matching(written.get(key), *values):
                raise RuntimeError(
                    f"Recorder did not persist {key[0]} for UTC hour {key[1]}"
                )
    return {hour for _, hour in changed}


def latest_consumption_hour(hass):
    with session_scope(hass=hass, read_only=True) as session:
        return session.scalar(
            series_query(func.max(Statistics.start_ts)).where(
                StatisticsMeta.statistic_id == WATER_CONSUMPTION_ID
            )
        )
