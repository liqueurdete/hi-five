"""Read one public event page's structured facts (one request, admin-triggered only).
Standard library only. Never stores the source's description text or images."""
import ipaddress
import json
import os
import re
import socket
import urllib.parse
import urllib.request
import urllib.robotparser
from datetime import datetime, timezone

from .db import MYT, load_states

MAX_URL_LEN = 500
MAX_BYTES = 2 * 1024 * 1024
TIMEOUT = 10
UA = "HiFiveMalaysia-LinkImport/1.0"

STATE_ALIASES = {
    "kuala lumpur": "WP Kuala Lumpur", "kl": "WP Kuala Lumpur",
    "penang": "Pulau Pinang", "george town": "Pulau Pinang",
    "malacca": "Melaka", "putrajaya": "WP Putrajaya", "labuan": "WP Labuan",
    "johor bahru": "Johor", "shah alam": "Selangor", "petaling jaya": "Selangor",
    "subang": "Selangor",
}


class ImportError_(Exception):
    """Short, friendly, translatable reason (the message is an i18n key)."""


def _nice_source_name(host: str) -> str:
    host = host.lower().removeprefix("www.")
    nice = {"luma.com": "Luma", "lu.ma": "Luma", "ticket2u.com.my": "Ticket2u"}
    return nice.get(host, host)


def _check_url(url: str):
    if not url.lower().startswith(("http://", "https://")):
        raise ImportError_("import_error_scheme")
    if len(url) > MAX_URL_LEN:
        raise ImportError_("import_error_url_too_long")
    p = urllib.parse.urlparse(url)
    if not p.hostname:
        raise ImportError_("import_error_bad_url")
    try:
        infos = socket.getaddrinfo(p.hostname, None)
    except OSError:
        raise ImportError_("import_error_bad_url")
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast
                or ip.is_reserved or ip.is_unspecified):
            raise ImportError_("import_error_private")


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    max_redirections = 3

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_OPENER = urllib.request.build_opener(_SafeRedirectHandler)


def _open(url: str, max_bytes: int, headers: dict | None = None):
    """GET with our UA (plus any extra headers) via the safe opener; returns the
    open response. The caller must close it. Raises urllib.error.HTTPError on 4xx/5xx."""
    req = urllib.request.Request(url, headers={"User-Agent": UA, **(headers or {})})
    return _OPENER.open(req, timeout=TIMEOUT)


def _check_robots(url: str):
    """RFC 9309: 2xx -> obey; 4xx (incl. 401/403/404) -> allowed; 5xx/network -> refuse."""
    p = urllib.parse.urlparse(url)
    robots_url = f"{p.scheme}://{p.netloc}/robots.txt"
    try:
        with _open(robots_url, 512 * 1024) as resp:
            status, body = resp.status, resp.read(512 * 1024 + 1)
    except urllib.error.HTTPError as ex:
        if 400 <= ex.code < 500:
            return  # 4xx: crawl allowed
        raise ImportError_("import_error_robots")  # 5xx
    except ImportError_:
        raise
    except (OSError, ValueError):
        raise ImportError_("import_error_robots")  # timeout / network error
    if len(body) > 512 * 1024:
        raise ImportError_("import_error_robots")
    if 500 <= status < 600:
        raise ImportError_("import_error_robots")
    if 200 <= status < 300:
        rp = urllib.robotparser.RobotFileParser()
        rp.parse(body.decode("utf-8", errors="replace").splitlines())
        if not rp.can_fetch(UA, url):
            raise ImportError_("import_error_robots")


def _fetch(url: str) -> tuple[str, str]:
    """Return (final_url, body_text). Checks robots.txt, size, content type."""
    _check_url(url)
    _check_robots(url)
    try:
        with _open(url, MAX_BYTES) as resp:
            ctype = (resp.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            if ctype not in ("text/html", "application/json"):
                raise ImportError_("import_error_content_type")
            body = resp.read(MAX_BYTES + 1)
            if len(body) > MAX_BYTES:
                raise ImportError_("import_error_too_big")
            return resp.geturl(), body.decode("utf-8", errors="replace")
    except ImportError_:
        raise
    except (OSError, ValueError):
        raise ImportError_("import_error_fetch")


def _json_ld(text: str) -> list:
    out = []
    for m in re.finditer(
            r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
            text, re.S | re.I):
        try:
            data = json.loads(m.group(1))
        except (json.JSONDecodeError, ValueError):
            continue
        objs = data if isinstance(data, list) else [data]
        for o in objs:
            if isinstance(o, dict):
                out.extend(o.get("@graph", []) if isinstance(o.get("@graph"), list) else [o])
    return out


def _first_event(objs: list) -> dict | None:
    for o in objs:
        types = o.get("@type")
        types = types if isinstance(types, list) else [types]
        for t in types:
            if isinstance(t, str) and t.lower().endswith("event"):
                return o
    return None


def _parse_date(s):
    if not isinstance(s, str):
        return None
    s = s.strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        try:
            dt = datetime.strptime(s[:19], "%Y-%m-%dT%H:%M:%S")
        except ValueError:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=MYT)
    return dt.astimezone(timezone.utc)


def _state_from(text: str) -> str:
    t = (text or "").lower()
    states = load_states()
    for alias, state in STATE_ALIASES.items():
        if alias in t:
            return state
    for state in states:
        if state.lower() in t:
            return state
    return ""


def _lowest_price(offers) -> int | None:
    if isinstance(offers, list):
        prices = [o.get("price") for o in offers if isinstance(o, dict)]
        nums = []
        for p in prices:
            try:
                nums.append(float(str(p)))
            except (TypeError, ValueError):
                pass
        return int(min(nums)) if nums else None
    if isinstance(offers, dict):
        try:
            return int(float(str(offers.get("price"))))
        except (TypeError, ValueError):
            return None
    return None


def _from_eventbrite(url: str) -> dict:
    m = re.search(r"(\d+)\s*/?\s*$", urllib.parse.urlparse(url).path)
    if not m:
        raise ImportError_("import_error_bad_url")
    token = os.environ.get("EVENTBRITE_TOKEN", "").strip()
    if not token:
        raise ImportError_("import_error_no_eb_token")
    api = f"https://www.eventbriteapi.com/v3/events/{m.group(1)}/?expand=venue,ticket_availability"
    try:
        with _open(api, MAX_BYTES, headers={"Authorization": f"Bearer {token}"}) as resp:
            data = json.loads(resp.read(MAX_BYTES + 1).decode("utf-8"))
    except ImportError_:
        raise
    except Exception:
        raise ImportError_("import_error_fetch")
    venue = data.get("venue") or {}
    addr = venue.get("address") or {}
    price = None
    tp = ((data.get("ticket_availability") or {}).get("minimum_ticket_price") or {})
    try:
        price = int(tp["major_value"]) if tp.get("major_value") is not None else None
    except (TypeError, ValueError):
        price = None
    if data.get("is_free"):
        price = 0
    region = addr.get("region") or ""
    city = addr.get("city") or ""
    state = _state_from(region) or _state_from(city)
    warnings = []
    if not state:
        warnings.append("import_warn_unknown_state")
    lat, lng = venue.get("latitude"), venue.get("longitude")
    try:
        lat, lng = (float(lat), float(lng)) if lat and lng else (None, None)
    except (TypeError, ValueError):
        lat = lng = None
    start = _parse_date(data.get("start", {}).get("utc") if isinstance(data.get("start"), dict) else None)
    end = _parse_date(data.get("end", {}).get("utc") if isinstance(data.get("end"), dict) else None)
    return {
        "title": (data.get("name") or {}).get("text") or "",
        "start_at": start, "end_at": end,
        "venue_name": venue.get("name") or "", "state": state,
        "district": addr.get("city") or "", "lat": lat, "lng": lng,
        "mode": "online" if data.get("online_event") else "onsite",
        "price_rm": price, "source_url": data.get("url") or url,
        "source_name": "Eventbrite", "warnings": warnings,
    }


def _from_html(url: str, text: str) -> dict:
    final_url, warnings = url, []
    try:
        m = re.search(r'<meta[^>]+property=["\']og:url["\'][^>]+content=["\']([^"\']+)',
                      text, re.I)
        if m:
            final_url = m.group(1)
        tm = re.search(r'<meta[^>]+property=["\']og:title["\'][^>]+content=["\']([^"\']+)',
                       text, re.I) or re.search(r"<title>(.*?)</title>", text, re.I | re.S)
        title = (tm.group(1).strip() if tm else "")[:200]
    except Exception:
        title = ""

    objs = _json_ld(text)
    ev = _first_event(objs)
    if not ev:
        return {"title": title, "start_at": None, "end_at": None, "venue_name": "",
                "state": "", "district": "", "lat": None, "lng": None, "mode": "onsite",
                "price_rm": None, "source_url": final_url,
                "source_name": _nice_source_name(urllib.parse.urlparse(final_url).hostname or ""),
                "warnings": ["import_warn_no_data"]}

    loc = ev.get("location")
    locs = loc if isinstance(loc, list) else [loc]
    loc = next((l for l in locs if isinstance(l, dict)), None)
    mode = "onsite"
    addr_text = ""
    venue_name = ""
    lat = lng = None
    if loc:
        types = loc.get("@type")
        types = types if isinstance(types, list) else [types]
        if any(isinstance(t, str) and t.lower() == "virtuallocation" for t in types):
            mode = "online"
        venue_name = str(loc.get("name") or "")
        addr = loc.get("address")
        if isinstance(addr, str):
            addr_text = addr
        elif isinstance(addr, dict):
            addr_text = str(addr.get("addressRegion") or addr.get("addressLocality") or "")
        geo = loc.get("geo") or {}
        try:
            lat = float(geo["latitude"]) if geo.get("latitude") is not None else None
            lng = float(geo["longitude"]) if geo.get("longitude") is not None else None
        except (TypeError, ValueError, KeyError):
            lat = lng = None
    att = str(ev.get("eventAttendanceMode") or "")
    if "Online" in att:
        mode = "online"

    state = _state_from(addr_text) or _state_from(venue_name)
    if not state:
        state = _state_from(title)
        warnings.append("import_warn_unknown_state")

    price = _lowest_price(ev.get("offers"))
    if ev.get("isAccessibleForFree") is True:
        price = 0
    return {
        "title": str(ev.get("name") or title)[:200],
        "start_at": _parse_date(ev.get("startDate")),
        "end_at": _parse_date(ev.get("endDate")),
        "venue_name": venue_name, "state": state,
        "district": addr_text[:100], "lat": lat, "lng": lng,
        "mode": mode, "price_rm": price,
        "source_url": str(ev.get("url") or final_url)[:500],
        "source_name": _nice_source_name(urllib.parse.urlparse(url).hostname or ""),
        "warnings": warnings,
    }


def _fill_state_centre(d: dict):
    if d["lat"] is None or d["lng"] is None:
        centre = load_states().get(d["state"])
        if centre:
            d["lat"], d["lng"] = centre[0], centre[1]


def fetch_event(url: str) -> dict:
    """Fetch ONE public event page and return its structured facts."""
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    if "eventbrite." in host:
        d = _from_eventbrite(url)
    else:
        _, text = _fetch(url)
        d = _from_html(url, text)
    if d["start_at"] is None and "import_warn_no_data" not in d["warnings"]:
        d["warnings"].append("import_warn_no_dates")
    if d["start_at"] is not None and d["start_at"] < datetime.now(MYT):
        d["warnings"].append("import_warn_past")
    _fill_state_centre(d)
    d["start_at"] = d["start_at"].astimezone(MYT) if d["start_at"] else None
    d["end_at"] = d["end_at"].astimezone(MYT) if d["end_at"] else None
    return d
