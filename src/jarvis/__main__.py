"""Entry point.

jarvis                   dashboard window + voice assistant in the tray (the normal way to run it)
jarvis --hidden          same, but start in the tray with the window hidden (used at login)
jarvis --text            type instead of talk, replies printed (add --speak to also hear them)
jarvis --install-startup start Jarvis automatically at Windows login
jarvis --login gmail     connect a service (gmail, eclass); the login goes to Windows Credential Manager
"""

import argparse
import logging

from .config import LOGS


def main():
    ap = argparse.ArgumentParser(prog="jarvis")
    ap.add_argument("--text", action="store_true", help="typed conversation in the terminal")
    ap.add_argument("--speak", action="store_true", help="with --text, also speak replies")
    ap.add_argument("--hidden", action="store_true", help="start in the tray without showing the dashboard")
    ap.add_argument("--install-startup", action="store_true", help="start Jarvis at Windows login")
    ap.add_argument("--uninstall-startup", action="store_true")
    ap.add_argument("--login", metavar="SERVICE", help="connect gmail or eclass")
    ap.add_argument("--logout", metavar="SERVICE", help="forget a stored login")
    args = ap.parse_args()

    logging.basicConfig(level=logging.INFO, filename=LOGS / "jarvis.log", encoding="utf-8",
                        format="%(asctime)s %(name)s %(levelname)s %(message)s")

    if args.login or args.logout:
        from . import accounts
        print(accounts.login(args.login) if args.login else accounts.logout(args.logout))
    elif args.install_startup or args.uninstall_startup:
        from .tray import install_startup
        print(install_startup(remove=args.uninstall_startup))
    elif args.text:
        text_mode(args.speak)
    else:
        from .app import run
        run(hidden=args.hidden)


def text_mode(speak: bool):
    from .brain import Brain
    from .tools.daily import SCHED

    mouth = None
    if speak:
        from .mouth import Mouth
        mouth = Mouth()

    def out(s: str):
        print(f"Jarvis: {s}")
        if mouth:
            mouth.say(s)

    SCHED.on_fire = out
    SCHED.start()
    brain = Brain()
    brain.warm_up()
    print("Type to talk to Jarvis. Ctrl+C to quit.")
    while True:
        try:
            text = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if text:
            out(brain.handle(text, say=out))


if __name__ == "__main__":
    main()
