"""Logins for connected services, kept in Windows Credential Manager (never in config.toml or git).

Set them with `jarvis --login gmail` / `jarvis --login eclass`; remove with `--logout`.
"""

import getpass

import keyring

SERVICES = {
    "gmail": "Gmail address, and an app password (myaccount.google.com/apppasswords, needs 2-step verification)",
    "eclass": "eClass (eclass.unipi.gr) username and password",
}


def get(service: str) -> tuple[str, str] | None:
    user = keyring.get_password(f"jarvis-{service}", "username")
    secret = keyring.get_password(f"jarvis-{service}", "password")
    return (user, secret) if user and secret else None


def login(service: str) -> str:
    """Interactive: ask for the login, check it really works, then store it."""
    if service not in SERVICES:
        return f"Unknown service {service}. Choose one of: {', '.join(SERVICES)}."
    print(f"{service}: {SERVICES[service]}")
    user = input("Username / address: ").strip()
    secret = getpass.getpass("Password (not shown): ")
    if service == "gmail":
        secret = secret.replace(" ", "")  # Google shows app passwords in groups of four
    print("Checking...")
    if service == "gmail":
        from .tools.mail import check_login
    else:
        from .tools.eclass import check_login
    error = check_login(user, secret)
    if error:
        return f"Login failed, nothing saved: {error}"
    keyring.set_password(f"jarvis-{service}", "username", user)
    keyring.set_password(f"jarvis-{service}", "password", secret)
    return f"Saved. Jarvis can now read your {service} (read-only). Restart Jarvis to pick it up."


def logout(service: str) -> str:
    for key in ("username", "password"):
        try:
            keyring.delete_password(f"jarvis-{service}", key)
        except keyring.errors.PasswordDeleteError:
            pass
    return f"Removed the {service} login."
