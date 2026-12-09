#!/usr/bin/env python3
"""Shared helpers for the account pool.

Phase 1 (2026-12-09): session preservation + fixed fingerprint + honest health checks.

Rules this module enforces (all verified on the host 2026-12-09):
- ONE fixed device fingerprint per account: a real bundled Camoufox macOS
  preset, picked deterministically by slot and stored in
  profile-jp-N/fingerprint.json (mode 600). The device identity (UA / screen /
  WebGL) NEVER changes between launches.
- Locale + timezone follow the ACTUAL current exit country (resolved via
  ip-api.com through the slot proxy at launch time). Exit IPs rotate across
  countries inside the provider pool -- slot 2 measured KR (exit IP
  redacted) on 2026-12-09 while its node label still says Japan. Hard-coding ja-JP /
  Asia/Tokyo against a KR exit would reproduce exactly the
  language/timezone/IP mismatch this module exists to fix.
- Health checks NEVER use ifconfig.me / google.com/generate_204 /
  ipwho.is for life-or-death decisions: all three return empty/000/rate-limit
  through a working proxy (measured). Health = muse.ai returns 200 through
  the slot proxy; GeoIP = ip-api.com (one call gives exit IP + country +
  timezone).
- Session truth = the hatch_sess cookie in the profile's cookies.sqlite
  (read-only query on a COPY of the file, never on the live DB) and/or the
  muse.ai page showing the logged-in chat shell. A post-code error page is
  NOT proof of login failure -- re-verify the session before declaring
  failure (see reverify_session_after_error in login_jp3_merged.py).

No credentials, subscription links, proxy passwords or one-time codes are
stored or logged by this module. Node/proxy parameters stay in the existing
per-slot dial scripts and sing-box configs; this module never duplicates them.
"""
import json, os, shutil, sqlite3, subprocess, tempfile, time
from datetime import datetime, timezone

STUDIO_HOME = os.environ.get("VIDEO_PROMPT_STUDIO_HOME", os.path.expanduser("~/video-prompt-studio"))
FB = os.path.join(STUDIO_HOME, "fingerprint-browser")
JAPAN = os.path.join(FB, "account-pool/japan")
BASE = JAPAN

# Account emails are NOT stored here and must never be committed: set
# them via POOL_SLOT_1_EMAIL / POOL_SLOT_2_EMAIL / POOL_SLOT_3_EMAIL,
# or pass the email explicitly to send_code.
SLOT_EMAIL = {
    1: os.environ.get("POOL_SLOT_1_EMAIL", ""),
    2: os.environ.get("POOL_SLOT_2_EMAIL", ""),
    3: os.environ.get("POOL_SLOT_3_EMAIL", ""),
}

# Exit country -> (BCP-47 locale, IANA timezone). Keep small: only countries
# this subscription actually exits from get added. Default is Japan.
GEO_MAP = {
    "JP": ("ja-JP", "Asia/Tokyo"),
    "KR": ("ko-KR", "Asia/Seoul"),
    "US": ("en-US", "America/New_York"),
    "GB": ("en-GB", "Europe/London"),
    "SG": ("en-SG", "Asia/Singapore"),
    "HK": ("zh-HK", "Asia/Hong_Kong"),
    "TW": ("zh-TW", "Asia/Taipei"),
}
DEFAULT_GEO = ("ja-JP", "Asia/Tokyo", "JP")

PRESETS_V150 = os.path.join(FB, "venv/lib/python3.12/site-packages/camoufox/fingerprint-presets-v150.json")


def slot_port(slot):
    return 18200 + int(slot)


def profile_dir(slot):
    return os.path.join(JAPAN, f"profile-jp-{slot}")


def fingerprint_path(slot):
    return os.path.join(profile_dir(slot), "fingerprint.json")


def _pick_preset(slot):
    """Deterministically pick one bundled macOS preset for this slot."""
    with open(PRESETS_V150, encoding="utf-8") as f:
        bundle = json.load(f)
    mac = bundle["presets"]["macos"]
    # Stable order by UA so the pick does not depend on file order.
    mac = sorted(mac, key=lambda p: p["navigator"]["userAgent"])
    idx = ((int(slot) - 1) * 13 + 5) % len(mac)
    return mac[idx]


def load_or_create_fingerprint(slot):
    """Load the account's fixed fingerprint preset, creating it once if needed.

    Returns the preset dict. File is created mode 600; it contains only a
    public device fingerprint (UA/screen/WebGL), no credentials.
    """
    path = fingerprint_path(slot)
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)["preset"]
    preset = _pick_preset(slot)
    doc = {
        "slot": int(slot),
        "os": "macos",
        "created": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "note": ("Fixed device fingerprint for this account. Same preset on "
                 "every launch; locale/timezone are NOT stored here -- they "
                 "follow the actual exit country at launch (see GEO_MAP)."),
        "preset": preset,
    }
    os.makedirs(profile_dir(slot), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=2)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)
    return preset


def exit_geo(port, timeout=15):
    """Resolve the slot proxy's CURRENT exit IP/country/timezone via ip-api.com.

    Returns (ip, country_code, timezone) or (None, None, None) on failure.
    Single call, no ifconfig.me / generate_204 / ipwho.is.
    """
    try:
        r = subprocess.run(
            ["curl", "-s", "--max-time", str(timeout), "-x",
             f"http://127.0.0.1:{port}",
             "http://ip-api.com/json/?fields=status,query,countryCode,timezone"],
            capture_output=True, text=True, timeout=timeout + 5)
        d = json.loads(r.stdout.strip())
        if d.get("status") == "success":
            return d.get("query"), d.get("countryCode"), d.get("timezone")
    except Exception:
        pass
    return None, None, None


def health_check(port, timeout=15):
    """Honest slot health: muse.ai must return 200 through the slot proxy.

    Returns (ok, info dict). ip-api.com gives exit IP + country + timezone.
    generate_204 / ifconfig.me are deliberately NOT used: they return
    empty/000 through a working proxy (measured 2026-12-09).
    """
    info = {"port": port}
    try:
        r = subprocess.run(
            ["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}",
             "--max-time", str(timeout), "-x", f"http://127.0.0.1:{port}",
             "https://muse.ai/"],
            capture_output=True, text=True, timeout=timeout + 5)
        info["muse_ai_http"] = r.stdout.strip()
    except Exception as e:
        info["muse_ai_http"] = f"error: {e}"
    ip, cc, tz = exit_geo(port, timeout=timeout)
    info.update({"exit_ip": ip, "exit_country": cc, "exit_timezone": tz})
    ok = info["muse_ai_http"] == "200" and bool(ip)
    return ok, info


def geo_for_launch(port):
    """Locale/timezone for a browser launch, from the ACTUAL exit country."""
    ip, cc, tz = exit_geo(port)
    if cc and cc in GEO_MAP:
        locale, timezone_id = GEO_MAP[cc]
        return locale, timezone_id, cc, ip
    locale, timezone_id, cc_default = DEFAULT_GEO
    return locale, timezone_id, cc, ip


def camoufox_kwargs(slot):
    """Kwargs for Camoufox(...) for this account: fixed device fingerprint +
    locale/timezone matching the current exit country.

    Returns (kwargs dict, meta dict). Callers must still pass headless /
    proxy / persistent_context / user_data_dir themselves, or use the
    returned dict as a base.
    """
    port = slot_port(slot)
    preset = load_or_create_fingerprint(slot)
    locale, timezone_id, country, exit_ip = geo_for_launch(port)
    kwargs = {
        "os": "macos",
        "locale": locale,
        "fingerprint_preset": preset,
        "geoip": True,
    }
    # timezone_id is a Playwright context option; geoip also derives it from
    # the exit IP. Passing both: explicit value wins if the launcher forwards
    # it, geoip covers it if not. Verified by the in-page self-check.
    kwargs["timezone_id"] = timezone_id
    meta = {"slot": int(slot), "locale": locale, "timezone_id": timezone_id,
            "exit_country": country, "exit_ip": exit_ip,
            "preset_ua": preset["navigator"]["userAgent"]}
    return kwargs, meta


# ---- session truth: hatch_sess cookie (read-only, on a COPY of the DB) ----

def session_cookie(slot):
    """Read the profile's hatch_sess cookie from a COPY of cookies.sqlite.

    Returns {"exists": bool, "expiry": "YYYY-MM-DD HH:MM UTC" | None,
    "expired": bool} -- never touches the live DB (Firefox holds it open)
    and never logs the cookie value.
    """
    src = os.path.join(profile_dir(slot), "cookies.sqlite")
    out = {"exists": False, "expiry": None, "expired": None}
    if not os.path.exists(src):
        return out
    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(prefix="cookies-jp-", suffix=".sqlite")
        os.close(fd)
        shutil.copyfile(src, tmp)
        con = sqlite3.connect(f"file:{tmp}?mode=ro", uri=True, timeout=5)
        row = con.execute(
            "SELECT expiry FROM moz_cookies WHERE name='hatch_sess' "
            "AND host='.muse.ai' LIMIT 1").fetchone()
        con.close()
        if row:
            out["exists"] = True
            exp = datetime.fromtimestamp(row[0] / 1000, tz=timezone.utc)
            out["expiry"] = exp.strftime("%Y-%m-%d %H:%M UTC")
            out["expired"] = exp <= datetime.now(timezone.utc)
    except Exception:
        pass
    finally:
        if tmp:
            try:
                os.remove(tmp)
            except Exception:
                pass
    return out


# ---- page-state helpers ----

def looks_logged_in(body):
    """Logged-in chat shell markers. Deliberately NOT 'no login words' --
    the error page also lacks them (that bug misjudged account 3, 2026-12-08).
    """
    if not body:
        return False
    return ("ログアウト" in body) or ("Hey " in body) or (
        "チャット" in body and "ログインまたはアカウントを作成" not in body)


FINGERPRINT_SELFCHECK_JS = """() => {
  const tz = Intl.DateTimeFormat().resolvedOptions().timeZone;
  let webgl = null;
  try {
    const c = document.createElement('canvas');
    const gl = c.getContext('webgl') || c.getContext('experimental-webgl');
    if (gl) {
      const ext = gl.getExtension('WEBGL_debug_renderer_info');
      webgl = ext ? gl.getParameter(ext.UNMASKED_RENDERER_WEBGL) : 'masked';
    }
  } catch (e) { webgl = 'error:' + e; }
  return {
    userAgent: navigator.userAgent,
    platform: navigator.platform,
    language: navigator.language,
    languages: navigator.languages,
    timezone: tz,
    hardwareConcurrency: navigator.hardwareConcurrency,
    screen: screen.width + 'x' + screen.height + '@' + window.devicePixelRatio,
    webgl: webgl,
    url: location.href,
  };
}"""


def fingerprint_selfcheck(page, expected):
    """Evaluate the in-page identity and compare with what launch intended.

    expected: {"locale": "ja-JP", "timezone_id": "Asia/Tokyo",
               "exit_country": "JP", "preset_ua": "..."}.
    Returns (ok, report dict). ok requires language, timezone and UA to match.
    """
    try:
        v = page.evaluate(FINGERPRINT_SELFCHECK_JS)
    except Exception as e:
        return False, {"error": str(e)}
    # The preset UA's Firefox version is rewritten to the installed browser
    # version at launch (by design: the claimed version must not disagree
    # with the browser actually running). Compare modulo the version numbers.
    import re as _re
    def _norm_ua(ua):
        return _re.sub(r"(rv:|Firefox/)\d+\.0", r"\g<1>VER", ua or "")
    lang_ok = v.get("language") == expected.get("locale")
    tz_ok = v.get("timezone") == expected.get("timezone_id")
    ua_ok = _norm_ua(v.get("userAgent")) == _norm_ua(expected.get("preset_ua"))
    v.update({"language_ok": lang_ok, "timezone_ok": tz_ok, "ua_ok": ua_ok,
              "expected_locale": expected.get("locale"),
              "expected_timezone": expected.get("timezone_id"),
              "expected_ua": expected.get("preset_ua")})
    return bool(lang_ok and tz_ok and ua_ok), v
