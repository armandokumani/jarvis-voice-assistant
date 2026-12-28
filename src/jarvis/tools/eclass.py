"""eClass (Open eClass 4 at eclass.unipi.gr), read-only: logs in with the stored username and password."""

import httpx

from .. import accounts

BASE = "https://eclass.unipi.gr"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Jarvis/0.1"}


def session(user: str, password: str) -> httpx.Client:
    """A logged-in client. Raises PermissionError if eClass rejects the login."""
    c = httpx.Client(base_url=BASE, headers=UA, follow_redirects=True, timeout=20)
    c.get("/main/login_form.php")
    r = c.post("/?login_page=1", data={"uname": user, "pass": password, "submit": "Είσοδος"})
    if "logout" not in r.text:
        c.close()
        raise PermissionError("eClass didn't accept that username and password")
    return c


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
