"""
core/geo_services.py v1.0.0

Каталог геосервисов + адаптер ответов в формат ip-api.
Без Qt. Потребители: test_runner (batch/поштучно), mihomo_api.fetch_geo.
Состояние пользователя — Sources/geo_user.json (вне git), каталог — geo_config.json.
"""
import json
import os
import re
import time
import threading
from pathlib import Path
import requests

BASE = Path(__file__).parent.parent
CATALOG = BASE / "Sources" / "geo_config.json"
USER = BASE / "Sources" / "geo_user.json"

PROFILES = {
    "ip-api": {"country": "country", "code": "countryCode", "city": "city",
               "region": "regionName", "org": "org", "asn": "as"},
    "ipinfo": {"country": "country", "code": "country", "city": "city",
               "region": "region", "org": "org", "asn": "org"},
    "ipapi": {"country": "country_name", "code": "country_code", "city": "city",
              "region": "region", "org": "org", "asn": "asn"},
}

ISO_NAMES = {
    "US": "United States", "RU": "Russia", "DE": "Germany", "NL": "Netherlands",
    "FR": "France", "GB": "United Kingdom", "FI": "Finland", "PL": "Poland",
    "UA": "Ukraine", "KZ": "Kazakhstan", "CN": "China", "JP": "Japan",
    "SG": "Singapore", "IN": "India", "BR": "Brazil", "CA": "Canada",
    "AU": "Australia", "SE": "Sweden", "NO": "Norway", "DK": "Denmark",
    "IT": "Italy", "ES": "Spain", "PT": "Portugal", "CH": "Switzerland",
    "AT": "Austria", "BE": "Belgium", "CZ": "Czechia", "RO": "Romania",
    "BG": "Bulgaria", "HU": "Hungary", "GR": "Greece", "TR": "Turkey",
    "IL": "Israel", "AE": "United Arab Emirates", "KR": "South Korea",
    "TW": "Taiwan", "HK": "Hong Kong", "VN": "Vietnam", "TH": "Thailand",
    "MY": "Malaysia", "ID": "Indonesia", "PH": "Philippines", "MX": "Mexico",
    "AR": "Argentina", "CL": "Chile", "CO": "Colombia", "ZA": "South Africa",
    "EG": "Egypt", "NG": "Nigeria", "KE": "Kenya", "NZ": "New Zealand",
    "IE": "Ireland", "LT": "Lithuania", "LV": "Latvia", "EE": "Estonia",
    "MD": "Moldova", "BY": "Belarus", "GE": "Georgia", "AM": "Armenia",
    "AZ": "Azerbaijan", "UZ": "Uzbekistan",
}

_lock = threading.Lock()
_last = {}


def _read(p):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _with_mapping(s, cat):
    s = dict(s)
    profiles = cat.get("profiles", {})
    s["field_mapping"] = (s.get("field_mapping")
                          or profiles.get(s.get("profile"))
                          or PROFILES.get(s.get("profile"), PROFILES["ip-api"]))
    return s


def list_services():
    cat = _read(CATALOG)
    usr = _read(USER)
    return [_with_mapping(s, cat) for s in list(cat.get("services", [])) + list(usr.get("custom", []))]


def get_active_service():
    cat = _read(CATALOG)
    usr = _read(USER)
    name = usr.get("active") or cat.get("active")
    for s in list_services():
        if s.get("name") == name:
            return s
    svcs = list_services()
    return svcs[0] if svcs else {}


def _pace(svc):
    mi = float(svc.get("min_interval") or 0)
    if mi <= 0:
        return
    with _lock:
        wait = _last.get(svc.get("name"), 0) + mi - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        _last[svc.get("name")] = time.monotonic()


def normalize(raw, mapping):
    """Любой ответ сервиса -> формат ip-api (status/country/countryCode/...)."""
    if not isinstance(raw, dict):
        return None
    g = {}
    for our, their in mapping.items():
        v = raw.get(their)
        if v not in (None, ""):
            g[our] = v
    code = g.get("code")
    country = g.get("country")
    if not code and isinstance(country, str) and len(country) == 2:
        code = country
    if code:
        code = str(code).upper()
        if not country or len(str(country)) == 2:
            country = ISO_NAMES.get(code, code)
    if not country:
        return None
    asn = g.get("asn")
    return {
        "status": "success",
        "country": country,
        "countryCode": code,
        "city": g.get("city"),
        "regionName": g.get("region"),
        "org": g.get("org"),
        "as": asn if isinstance(asn, str) else (f"AS{asn}" if asn else None),
    }


def fetch_single(ip, svc=None):
    svc = svc or get_active_service()
    if not svc or not svc.get("single"):
        return None
    _pace(svc)
    url = svc["single"].format(ip=ip)
    params = {}
    auth = svc.get("auth") or {}
    if auth.get("value_env"):
        tok = os.environ.get(auth["value_env"])
        if tok and auth.get("type") == "query_param":
            params[auth.get("param", "token")] = tok
    try:
        r = requests.get(url, params=params, timeout=svc.get("timeout", 5),
                         proxies={"http": None, "https": None})
        if r.status_code != 200:
            return None
        return normalize(r.json(), svc["field_mapping"])
    except Exception:
        return None


def probe(svc=None):
    """Проверка сервиса на probe_ip: для кнопки 'Проверить' и диагностики."""
    cat = _read(CATALOG)
    svc = svc or get_active_service()
    ip = cat.get("probe_ip", "8.8.8.8")
    if not svc or not svc.get("single"):
        return {"ok": False, "error": "нет активного сервиса"}
    _pace(svc)
    try:
        r = requests.get(svc["single"].format(ip=ip), timeout=svc.get("timeout", 5),
                         proxies={"http": None, "https": None})
        geo = normalize(r.json(), svc["field_mapping"]) if r.status_code == 200 else None
        return {"ok": bool(geo), "http": r.status_code, "geo": geo,
                "service": svc.get("name"), "profile": svc.get("profile")}
    except Exception as e:
        return {"ok": False, "http": None, "error": str(e), "service": svc.get("name")}
