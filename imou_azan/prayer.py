"""Offline prayer-time calculation (standard astronomical method, no internet needed).

Times are calculated in UTC and converted to the device's local time zone,
so the box only needs its clock and time zone set correctly.
"""
import datetime as dt
import math

PRAYERS = ["Fajr", "Dhuhr", "Asr", "Maghrib", "Isha"]

# Twilight angles (degrees) per calculation method. isha_min = minutes after Maghrib.
METHODS = {
    "Karachi": {"name": "University of Islamic Sciences, Karachi", "fajr": 18, "isha": 18},
    "MWL": {"name": "Muslim World League", "fajr": 18, "isha": 17},
    "ISNA": {"name": "Islamic Society of North America", "fajr": 15, "isha": 15},
    "Egypt": {"name": "Egyptian General Authority of Survey", "fajr": 19.5, "isha": 17.5},
    "Makkah": {"name": "Umm al-Qura, Makkah", "fajr": 18.5, "isha_min": 90},
    "Dubai": {"name": "Dubai (UAE)", "fajr": 18.2, "isha": 18.2},
    "Gulf": {"name": "Gulf Region", "fajr": 19.5, "isha_min": 90},
    "Kuwait": {"name": "Kuwait", "fajr": 18, "isha": 17.5},
    "Qatar": {"name": "Qatar", "fajr": 18, "isha_min": 90},
    "Indonesia": {"name": "Kemenag (Indonesia)", "fajr": 20, "isha": 18},
    "Malaysia": {"name": "JAKIM (Malaysia)", "fajr": 20, "isha": 18},
    "Singapore": {"name": "MUIS (Singapore)", "fajr": 20, "isha": 18},
    "Turkey": {"name": "Diyanet (Turkey)", "fajr": 18, "isha": 17},
    "France": {"name": "UOIF (France)", "fajr": 12, "isha": 12},
    "Russia": {"name": "Spiritual Administration of Muslims of Russia", "fajr": 16, "isha": 15},
    "Tehran": {"name": "Institute of Geophysics, Tehran", "fajr": 17.7, "isha": 14, "maghrib": 4.5},
    "Jafari": {"name": "Shia Ithna-Ashari (Jafari)", "fajr": 16, "isha": 14, "maghrib": 4},
}


def _dsin(d): return math.sin(math.radians(d))
def _dcos(d): return math.cos(math.radians(d))
def _dtan(d): return math.tan(math.radians(d))
def _darcsin(x): return math.degrees(math.asin(x))
def _darccos(x): return math.degrees(math.acos(x))
def _darctan2(y, x): return math.degrees(math.atan2(y, x))
def _darccot(x): return math.degrees(math.atan(1.0 / x))
def _fix(a, b): a = a - b * math.floor(a / b); return a + b if a < 0 else a


def _julian(y, m, d):
    if m <= 2:
        y -= 1
        m += 12
    a = math.floor(y / 100)
    b = 2 - a + math.floor(a / 4)
    return math.floor(365.25 * (y + 4716)) + math.floor(30.6001 * (m + 1)) + d + b - 1524.5


def _sun(jd):
    d = jd - 2451545.0
    g = _fix(357.529 + 0.98560028 * d, 360)
    q = _fix(280.459 + 0.98564736 * d, 360)
    lam = _fix(q + 1.915 * _dsin(g) + 0.020 * _dsin(2 * g), 360)
    e = 23.439 - 0.00000036 * d
    ra = _darctan2(_dcos(e) * _dsin(lam), _dcos(lam)) / 15
    eqt = q / 15 - _fix(ra, 24)
    decl = _darcsin(_dsin(e) * _dsin(lam))
    return decl, eqt


class _Calc:
    def __init__(self, lat, lng, day):
        self.lat, self.lng = lat, lng
        self.jdate = _julian(day.year, day.month, day.day) - lng / (15 * 24.0)

    def mid_day(self, t):
        return _fix(12 - _sun(self.jdate + t)[1], 24)

    def angle_time(self, angle, t, ccw=False):
        decl = _sun(self.jdate + t)[0]
        noon = self.mid_day(t)
        x = (-_dsin(angle) - _dsin(decl) * _dsin(self.lat)) / (_dcos(decl) * _dcos(self.lat))
        if x < -1 or x > 1:
            return float("nan")
        h = _darccos(x) / 15.0
        return noon + (-h if ccw else h)

    def asr_time(self, factor, t):
        decl = _sun(self.jdate + t)[0]
        angle = -_darccot(factor + _dtan(abs(self.lat - decl)))
        return self.angle_time(angle, t)


def calculate(day, lat, lng, method="Karachi", asr_school="Hanafi"):
    """Return {prayer: aware local datetime} plus Sunrise for `day` (a date)."""
    m = METHODS.get(method, METHODS["MWL"])
    c = _Calc(lat, lng, day)
    # initial guesses (hours) -> day portions, one refinement pass like the reference algorithm
    guess = {"Fajr": 5, "Sunrise": 6, "Dhuhr": 12, "Asr": 13, "Sunset": 18, "Maghrib": 18, "Isha": 18}
    p = {k: v / 24.0 for k, v in guess.items()}
    factor = 2 if str(asr_school).lower().startswith("hanafi") else 1
    t = {
        "Fajr": c.angle_time(m["fajr"], p["Fajr"], ccw=True),
        "Sunrise": c.angle_time(0.833, p["Sunrise"], ccw=True),
        "Dhuhr": c.mid_day(p["Dhuhr"]),
        "Asr": c.asr_time(factor, p["Asr"]),
        "Sunset": c.angle_time(0.833, p["Sunset"]),
        "Maghrib": c.angle_time(m["maghrib"], p["Maghrib"]) if "maghrib" in m else None,
        "Isha": c.angle_time(m["isha"], p["Isha"]) if "isha" in m else None,
    }
    if t["Maghrib"] is None:
        t["Maghrib"] = t["Sunset"]
    if t["Isha"] is None:
        t["Isha"] = t["Maghrib"] + m["isha_min"] / 60.0

    # convert from local solar time to UTC hours
    for k in t:
        t[k] = t[k] - lng / 15.0

    # high-latitude safety (angle-based), keeps Fajr/Isha sensible when twilight never ends
    night = _fix(t["Sunrise"] - t["Sunset"], 24)
    def adjust(val, base, angle, ccw):
        portion = angle / 60.0 * night
        if math.isnan(val):
            return base + (-portion if ccw else portion)
        diff = _fix(base - val, 24) if ccw else _fix(val - base, 24)
        if diff > portion:
            return base + (-portion if ccw else portion)
        return val
    t["Fajr"] = adjust(t["Fajr"], t["Sunrise"], m["fajr"], True)
    if "isha" in m:
        t["Isha"] = adjust(t["Isha"], t["Sunset"], m["isha"], False)
    if "maghrib" in m:
        t["Maghrib"] = adjust(t["Maghrib"], t["Sunset"], m["maghrib"], False)

    base = dt.datetime(day.year, day.month, day.day, tzinfo=dt.timezone.utc)
    out = {}
    for k in ["Fajr", "Sunrise", "Dhuhr", "Asr", "Maghrib", "Isha"]:
        minutes = math.floor(t[k] * 60 + 0.5)  # round to nearest minute
        out[k] = (base + dt.timedelta(minutes=minutes)).astimezone()
    return out


def schedule_for(day, cfg):
    """Apply the user's per-prayer settings (enabled, offset, fixed time) to the calculated times."""
    loc = cfg["location"]
    calc = calculate(day, float(loc["lat"]), float(loc["lng"]), cfg.get("method", "Karachi"), cfg.get("asr", "Hanafi"))
    result = []
    for name in PRAYERS:
        pc = cfg.get("prayers", {}).get(name, {})
        when = calc[name]
        fixed = (pc.get("fixed") or "").strip()
        if fixed:
            hh, mm = [int(x) for x in fixed.split(":")[:2]]
            when = dt.datetime(day.year, day.month, day.day, hh, mm).astimezone()
        else:
            when = when + dt.timedelta(minutes=int(pc.get("offset", 0) or 0))
        result.append({"prayer": name, "time": when, "enabled": bool(pc.get("enabled", True)),
                       "calculated": calc[name], "fixed": bool(fixed)})
    return result, calc["Sunrise"]
