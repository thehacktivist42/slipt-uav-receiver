"""metar_qc.py -- parse and quality-control Delhi airport (VIDP) METAR reports.

Input : IEM ASOS/METAR export (CSV text, one report per row, times in UTC),
        e.g. "Weather Files/22-23.txt".
Output: one row per report with
        time_utc, vis_m (as reported), vis_mid_m (mid-step), b_obs_km (extinction),
        T_C, Td_C, RH (fraction), wx (present-weather groups), sun_elev_deg,
        and a list of the QC reasons that exclude it ("" = usable).

Everything is computed from the raw METAR text, not from the IEM convenience
columns: the IEM 'relh' column disagrees with its own temperature/dew point in
15 of 22 673 reports (e.g. T = Td = 9 C listed as 93.45 %).

Conventions and sources
-----------------------
* Visibility group: 4 digits in metres after the wind group (ICAO Annex 3).
  Reported values are ROUNDED DOWN to the reporting step: 50 m below 800 m,
  100 m from 800 m to 5 km, 1 km from 5 km to 10 km (Annex 3, App. 3,
  4.2.4.1). The best point estimate of the true value is therefore the middle
  of the step, V + step/2.
* Extinction from visibility: the meteorological optical range (MOR) uses a
  5 % transmission threshold, MOR = ln(20)/sigma = 2.996/sigma (WMO CIMO
  Guide, Part I, Ch. 9, 9.1). Hence b_obs = ln(20) / V.
* Aeronautical visibility is the greater of the black-object distance (= MOR
  by day) and the distance at which ~1000 cd lights are seen against an unlit
  background (WMO/ICAO definition). At night the second can exceed MOR, so
  only daytime reports are used as MOR (sun elevation >= SUN_MIN_DEG).
* RH from integer METAR T/Td with the Magnus form over water,
  e_s(T) = 6.1094 exp(17.625 T / (T + 243.04)) hPa (Alduchov & Eskridge 1996).
"""
import csv
import math
import re
from datetime import datetime, timezone

# VIDP (IGI Airport) aerodrome reference point: 28 deg 34' 07" N, 77 deg 06' 44" E
LAT_DEG = 28.0 + 34.0 / 60 + 7.0 / 3600
LON_DEG = 77.0 + 6.0 / 60 + 44.0 / 3600

LN20 = math.log(20.0)        # 5 % threshold of the MOR definition
SUN_MIN_DEG = 5.0            # daytime = sun at least 5 deg above the horizon
RH_MAX = 0.95                # above this, droplet (fog) regime: excluded

# Present-weather groups that make visibility unrelated to dry/humid smog:
# any fog descriptor (FG, MIFG, BCFG, PRFG, VCFG, FZFG), any precipitation,
# thunderstorm, and dust/sand (coarse particles, not PM2.5).
_EXCLUDE_WX = ("FG", "DZ", "RA", "SN", "SG", "PL", "GR", "GS", "UP",
               "TS", "DU", "SA", "SS", "DS", "PO", "SQ", "FC", "VA")
# Haze (HZ), mist (BR) and smoke (FU) are kept: they are the smog regime.

_WIND = re.compile(r"^(\d{3}|VRB)\d{2,3}(G\d{2,3})?KT$")
_VARDIR = re.compile(r"^\d{3}V\d{3}$")
_VIS = re.compile(r"^\d{4}$")
_TEMP = re.compile(r"^(M?\d{2})/(M?\d{2})$")
_WX = re.compile(r"^(\+|-|VC)?(MI|BC|PR|DR|BL|SH|TS|FZ)?"
                 r"((DZ|RA|SN|SG|PL|GR|GS|UP|BR|FG|FU|VA|DU|SA|HZ|PO|SQ|FC|SS|DS)+)?$")
_TREND = {"NOSIG", "BECMG", "TEMPO", "RMK"}


def vis_step(v_m):
    """Reporting step (m) of the ICAO visibility scale at the reported value."""
    if v_m < 800:
        return 50.0
    if v_m < 5000:
        return 100.0
    return 1000.0


def rh_from_t_td(t_c, td_c):
    """Relative humidity (fraction) from temperature and dew point in deg C."""
    es = lambda x: math.exp(17.625 * x / (x + 243.04))
    return es(td_c) / es(t_c)


def sun_elevation_deg(t_utc, lat=LAT_DEG, lon=LON_DEG):
    """Solar elevation angle (deg) -- NOAA general solar position equations.

    Accuracy ~0.5 deg, ample for a 5 deg day/night threshold.
    """
    doy = t_utc.timetuple().tm_yday
    hour = t_utc.hour + t_utc.minute / 60.0 + t_utc.second / 3600.0
    g = 2.0 * math.pi / 365.0 * (doy - 1 + (hour - 12.0) / 24.0)
    eqtime = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g)
                       - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
    decl = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g)
            - 0.006758 * math.cos(2 * g) + 0.000907 * math.sin(2 * g)
            - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    tst = hour * 60.0 + eqtime + 4.0 * lon          # true solar time, minutes
    ha = math.radians(tst / 4.0 - 180.0)             # hour angle
    la = math.radians(lat)
    cz = math.sin(la) * math.sin(decl) + math.cos(la) * math.cos(decl) * math.cos(ha)
    return 90.0 - math.degrees(math.acos(max(-1.0, min(1.0, cz))))


def parse_metar(text):
    """Return (vis_m, T_C, Td_C, [wx groups]) from the body of one METAR.

    The body ends at the first trend/remark keyword, so forecast weather in
    TEMPO/BECMG groups is not mistaken for present weather.  Missing items
    are returned as None.
    """
    toks = text.split()
    body = []
    for t in toks:
        if t in _TREND:
            break
        body.append(t)
    vis = t_c = td_c = None
    wx = []
    iw = next((k for k, t in enumerate(body) if _WIND.match(t)), None)
    if iw is not None:
        j = iw + 1
        if j < len(body) and _VARDIR.match(body[j]):
            j += 1
        if j < len(body) and _VIS.match(body[j]):
            vis = int(body[j])
        start = j + 1
    else:
        start = 0
    for t in body[start:]:
        m = _TEMP.match(t)
        if m:
            c = [(-1 if s.startswith("M") else 1) * int(s.lstrip("M")) for s in m.groups()]
            t_c, td_c = c
            continue
        if t.startswith("R") and "/" in t:          # runway visual range group
            continue
        if _WX.match(t) and t not in ("", "-", "+", "VC") and t.strip("+-") != "":
            # cloud groups (FEW/SCT/BKN/OVC/NSC/...) do not match _WX
            if re.match(r"^(FEW|SCT|BKN|OVC|NSC|NCD|SKC|CLR|VV|CAVOK)", t):
                continue
            wx.append(t)
    return vis, t_c, td_c, wx


def qc_reasons(vis, rh, wx, sun):
    """List of reasons why a report cannot be used as a daytime smog MOR."""
    r = []
    if vis is None:
        r.append("no_vis")
    elif vis >= 9999:
        r.append("vis_censored_10km")           # '9999' only means >= 10 km
    if rh is None:
        r.append("no_rh")
    elif rh > RH_MAX:
        r.append("rh_gt_0.95")
    if any(any(code in g for code in _EXCLUDE_WX) for g in wx):
        r.append("wx_excluded")
    if sun < SUN_MIN_DEG:
        r.append("night")
    return r


def load_metar(path):
    """Parse one IEM export file into a list of dicts (one per report)."""
    out = []
    with open(path, newline="") as f:
        for row in csv.DictReader(f):
            if row.get("station") != "VIDP":
                continue
            t = datetime.strptime(row["valid"], "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
            vis, t_c, td_c, wx = parse_metar(row["metar"])
            rh = rh_from_t_td(t_c, td_c) if t_c is not None and td_c is not None else None
            sun = sun_elevation_deg(t)
            if vis is not None and vis < 9999:
                vmid = vis + vis_step(vis) / 2.0
                b = LN20 / (vmid / 1000.0)
                b_raw = LN20 / (max(vis, 1) / 1000.0)
            else:
                vmid = b = b_raw = None
            out.append(dict(time_utc=t, vis_m=vis, vis_mid_m=vmid, b_obs_km=b,
                            b_obs_unrounded_km=b_raw, T_C=t_c, Td_C=td_c, RH=rh,
                            wx=" ".join(wx), wx_iem=row.get("wxcodes", ""),
                            sun_elev_deg=sun,
                            reasons=";".join(qc_reasons(vis, rh, wx, sun)),
                            metar=row["metar"]))
    return out
