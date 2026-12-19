"""Administrator tool for accounts. Run it on the server; there is no web signup.

    python -m gateway.users add clerk1 --role staff
    python -m gateway.users add officer1 --role dpo
    python -m gateway.users passwd clerk1
    python -m gateway.users disable clerk1      (also: enable, unlock)
    python -m gateway.users list

The password is asked for twice and never echoed. Use --password-stdin only in scripts.
Account changes are NOT written to the audit log (this tool runs outside the server
process, and two writers would break the hash chain); protect the server with ordinary
operating-system access control.
"""
import argparse
import getpass
import os
import sys
import time

from gateway.auth import ROLES, UserStore


def _password(args):
    if args.password_stdin:
        return sys.stdin.readline().rstrip("\r\n")
    first = getpass.getpass("Password: ")
    if first != getpass.getpass("Repeat password: "):
        sys.exit("The passwords do not match.")
    return first


def main(argv=None):
    ap = argparse.ArgumentParser(description="Manage Sovereign accounts.")
    ap.add_argument("--db", default=os.getenv("AUTH_DB", "auth/users.db"))
    sub = ap.add_subparsers(dest="cmd", required=True)
    add = sub.add_parser("add")
    add.add_argument("username")
    add.add_argument("--role", choices=ROLES, default="staff")
    add.add_argument("--password-stdin", action="store_true")
    pw = sub.add_parser("passwd")
    pw.add_argument("username")
    pw.add_argument("--password-stdin", action="store_true")
    for name in ("disable", "enable", "unlock"):
        sub.add_parser(name).add_argument("username")
    sub.add_parser("list")
    a = ap.parse_args(argv)
    store = UserStore(a.db)
    try:
        if a.cmd == "add":
            store.create(a.username, _password(a), a.role)
            print(f"Created {a.role} account '{a.username.strip().lower()}'.")
        elif a.cmd == "passwd":
            store.set_password(a.username, _password(a))
            print("Password changed. Existing sessions for this user were ended.")
        elif a.cmd == "disable":
            store.set_disabled(a.username, True)
            print("Account disabled and signed out.")
        elif a.cmd == "enable":
            store.set_disabled(a.username, False)
            print("Account enabled.")
        elif a.cmd == "unlock":
            store.unlock(a.username)
            print("Account unlocked.")
        else:
            rows = store.list_users()
            if not rows:
                print("No accounts yet.")
            for r in rows:
                state = "disabled" if r["disabled"] else ("locked" if r["locked_until"] > time.time() else "active")
                print(f"{r['username']:<20} {r['role']:<6} {state}")
    except ValueError as e:
        sys.exit(str(e))
    return 0


if __name__ == "__main__":
    sys.exit(main())
