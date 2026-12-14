"""CFTC Commitments of Traders release calendar (twice weekly from 16 Dec 2026).

Until 11 Dec 2026 the CFTC published once a week: Friday 3:30 pm ET, positions as of the Tuesday before.
From 16 Dec 2026 it publishes twice a week at 3:30 pm ET:
  Wednesday release -> positions as of Monday of the same week
  Friday release    -> positions as of Wednesday of the same week
A federal holiday moves a release to the next business day (marked * on the CFTC page); the positions date stays
the one the original release would have carried.

Analytics on the desks are built on one reading per week (20 years of history are weekly, and every window,
percentile and "weekly change" counts weeks). `last_per_week` keeps the newest report in each Monday-Sunday week, so
the latest reading is always the newest report (Monday's data after the Wednesday release, replaced by Wednesday's
data after the Friday release) and the history stays evenly weekly. Every report is still stored separately.

Source: https://www.cftc.gov/MarketReports/CommitmentsofTraders/ReleaseSchedule/index.htm
"""
from datetime import date, datetime, time as dtime, timedelta
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
RELEASE_TIME = dtime(15, 30)
SEMIWEEKLY_FROM = date(2026, 12, 16)   # first Wednesday release (positions as of Mon 14 Dec 2026)

# Tentative CFTC schedule; * on the CFTC page = moved by a federal holiday. Extend when the CFTC posts 2028.
_SCHED = {
    "2026-12": "04 11 16 18 23 30",
    "2027-01": "04* 06 08 13 15 20 22 27 29",
    "2027-02": "03 05 10 12 17 19 24 26",
    "2027-03": "03 05 10 12 17 19 24 26 31",
    "2027-04": "02 07 09 14 16 21 23 28 30",
    "2027-05": "05 07 12 14 19 21 26 28",
    "2027-06": "02 04 09 11 16 21* 23 25 30",
    "2027-07": "02 07 09 14 16 21 23 28 30",
    "2027-08": "04 06 11 13 18 20 25 27",
    "2027-09": "01 03 08 10 15 17 22 24 29",
    "2027-10": "01 06 08 13 15 20 22 27 29",
    "2027-11": "03 05 10 15* 17 19 24 29*",
    "2027-12": "01 03 08 10 15 17 22 27* 29",
}
RELEASES = sorted(date.fromisoformat(f"{m}-{d.rstrip('*')}") for m, ds in _SCHED.items() for d in ds.split())
DELAYED = {date.fromisoformat(f"{m}-{d.rstrip('*')}") for m, ds in _SCHED.items() for d in ds.split() if d.endswith("*")}
LAST_LISTED = RELEASES[-1]


def asof_for_release(rel):
    """Positions date carried by a release on `rel`."""
    if rel < SEMIWEEKLY_FROM:          # weekly regime: the Tuesday at least 3 days earlier
        d = rel - timedelta(days=3)
        return d - timedelta(days=(d.weekday() - 1) % 7)
    d = rel - timedelta(days=2)        # twice weekly: the Monday or Wednesday at least 2 days earlier
    while d.weekday() not in (0, 2):
        d -= timedelta(days=1)
    return d


def _is_release_day(d):
    if d <= LAST_LISTED:
        return d in RELEASES
    return d.weekday() in (2, 4)       # beyond the posted calendar: plain Wednesday / Friday


def releases_between(a, b):
    """Release dates in [a, b]."""
    out, d = [], a
    while d <= b:
        if _is_release_day(d):
            out.append(d)
        d += timedelta(days=1)
    return out


def last_release(now=None, grace_min=0):
    """Most recent release (date) whose 3:30 pm ET time (+grace) has passed."""
    now = (now or datetime.now(ET)).astimezone(ET)
    for back in range(0, 15):
        d = now.date() - timedelta(days=back)
        if _is_release_day(d):
            t = datetime.combine(d, RELEASE_TIME, ET) + timedelta(minutes=grace_min)
            if now >= t:
                return d
    return None


def next_release(now=None):
    now = (now or datetime.now(ET)).astimezone(ET)
    for fwd in range(0, 15):
        d = now.date() + timedelta(days=fwd)
        if _is_release_day(d) and now < datetime.combine(d, RELEASE_TIME, ET):
            return d
    return None


def expected_asof(now=None, grace_min=0):
    """Positions date the CFTC should have published by `now` (ISO string)."""
    r = last_release(now, grace_min)
    return str(asof_for_release(r)) if r else None


def is_release_day(now=None):
    now = (now or datetime.now(ET)).astimezone(ET)
    return _is_release_day(now.date())


def max_age_days():
    """Largest normal age (days) of the newest positions date, incl. a holiday shift: 7 + 2 spare."""
    return 9


def last_per_week(df, date_col="date", keys=()):
    """Keep the newest report in each Monday-Sunday week (per `keys` group). Returns a new frame in date order."""
    import pandas as pd
    keys = list(keys)
    d = pd.to_datetime(df[date_col])
    t = df.assign(_d=d, _w=d.dt.to_period("W-SUN"))
    t = t.sort_values(keys + ["_d"], kind="mergesort")
    t = t.groupby(keys + ["_w"], sort=False).tail(1)
    return t.drop(columns=["_d", "_w"]).reset_index(drop=True)


if __name__ == "__main__":
    for s in ("2026-12-11 16:00", "2026-12-14 12:00", "2026-12-16 15:00", "2026-12-16 15:31", "2026-12-18 16:00",
              "2027-01-01 12:00", "2027-01-04 16:00", "2027-06-21 16:00", "2027-11-29 16:00", "2028-01-05 16:00"):
        n = datetime.fromisoformat(s).replace(tzinfo=ET)
        print(s, "last release", last_release(n), "-> positions", expected_asof(n), "| next", next_release(n))
