"""eClass (Open eClass 4 at eclass.unipi.gr), read-only: logs in with the stored username and password.

Student accounts sign in through the university's CAS (sso.unipi.gr), not eClass's own form, so both are tried."""

import re

import httpx

from .. import accounts

BASE = "https://eclass.unipi.gr"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Jarvis/0.1"}


def _cas(c: httpx.Client, user: str, password: str) -> httpx.Response:
    page = c.get("/modules/auth/cas.php")  # redirects to sso.unipi.gr/login?service=...
    execution = re.search(r'name="execution" value="([^"]+)"', page.text)
    if not execution:
        return page
    return c.post(page.url, data={"username": user, "password": password, "execution": execution[1],
                                  "_eventId": "submit", "geolocation": ""})


def session(user: str, password: str) -> httpx.Client:
    """A logged-in client. Raises PermissionError if eClass rejects the login."""
    c = httpx.Client(base_url=BASE, headers=UA, follow_redirects=True, timeout=20)
    c.get("/main/login_form.php")
    r = c.post("/?login_page=1", data={"uname": user, "pass": password, "submit": "Είσοδος"})
    if "logout" not in r.text:
        r = _cas(c, user, password)
    if "logout" not in r.text:
        c.close()
        raise PermissionError(_why(r))
    return c


def _why(r: httpx.Response) -> str:
    """What the last page said, so a failed login can be fixed."""
    if "sso.unipi.gr" in str(r.url):
        msg = re.search(r'class="[^"]*(?:error|alert|banner)[^"]*"[^>]*>(.*?)</', r.text, re.S)
        text = re.sub(r"\s+", " ", re.sub("<[^>]+>", "", msg[1])).strip() if msg else f"HTTP {r.status_code}"
        return f"the university login (sso.unipi.gr) said: {text}"
    title = re.search(r"<title>(.*?)</title>", r.text, re.S)
    return f"signed in, but eClass showed {r.url} ({title[1].strip() if title else 'no title'}) instead of your courses"


def check_login(user: str, password: str) -> str | None:
    try:
        session(user, password).close()
        return None
    except PermissionError as e:
        return str(e)
    except httpx.HTTPError as e:
        return f"Couldn't reach eClass: {e}"


def connected() -> httpx.Client | None:
    creds = accounts.get("eclass")
    return session(*creds) if creds else None
