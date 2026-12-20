"""Start the gateway. It will not listen on the network without HTTPS.

    python -m gateway.serve                                   # this computer only, plain HTTP
    python -m gateway.serve --host 0.0.0.0 --tls-cert cert.pem --tls-key key.pem

Why: sign-in sends a password. On plain HTTP anyone on the same network can read it.
Giving a certificate also turns on the Secure cookie flag and the HSTS header.
See docs/https.md for making a certificate and for putting a reverse proxy in front.
"""
import argparse
import os
import sys
from pathlib import Path

LOOPBACK = {"127.0.0.1", "localhost", "::1"}


def plan(host, port, cert, key, allow_insecure=False):
    """Decide how to start. Exits with a clear message if the setup is unsafe or incomplete."""
    if bool(cert) != bool(key):
        sys.exit("Give both --tls-cert and --tls-key, or neither.")
    tls = bool(cert)
    if tls:
        for label, f in (("certificate", cert), ("key", key)):
            if not Path(f).is_file():
                sys.exit(f"The TLS {label} file was not found: {f}")
    if not tls and host not in LOOPBACK and not allow_insecure:
        sys.exit("Refusing to listen on the network without HTTPS: passwords would travel in the clear.\n"
                 "Add --tls-cert and --tls-key (see docs/https.md), or use --host 127.0.0.1.")
    return {"host": host, "port": port, "ssl_certfile": cert or None, "ssl_keyfile": key or None,
            "cookie_secure": tls}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Run Sovereign.")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--tls-cert")
    ap.add_argument("--tls-key")
    ap.add_argument("--allow-insecure-network", action="store_true",
                    help="serve plain HTTP to the network anyway (only behind a TLS reverse proxy)")
    a = ap.parse_args(argv)
    cfg = plan(a.host, a.port, a.tls_cert, a.tls_key, a.allow_insecure_network)
    if cfg["cookie_secure"]:
        os.environ["COOKIE_SECURE"] = "1"          # read when gateway.main is imported, below
    if a.allow_insecure_network and not cfg["cookie_secure"] and a.host not in LOOPBACK:
        print("WARNING: serving plain HTTP to the network. Only do this behind a TLS proxy, and set "
              "COOKIE_SECURE=1 so the cookie is HTTPS-only.", file=sys.stderr)
    import uvicorn
    uvicorn.run("gateway.main:app", host=cfg["host"], port=cfg["port"],
                ssl_certfile=cfg["ssl_certfile"], ssl_keyfile=cfg["ssl_keyfile"])


if __name__ == "__main__":
    main()
