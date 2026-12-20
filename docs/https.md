# HTTPS

Signing in sends a password. On plain HTTP anyone on the same network can read it, so
Sovereign will not listen on the network without HTTPS (`python -m gateway.serve` refuses).
Plain HTTP is fine only on the computer itself (`127.0.0.1`).

## Option 1: Sovereign serves HTTPS itself

Make a certificate. Git for Windows ships `openssl`; any OpenSSL works. In PowerShell:

    & "C:\Program Files\Git\usr\bin\openssl.exe" req -x509 -newkey rsa:2048 -nodes `
      -keyout key.pem -out cert.pem -days 365 -subj "/CN=localhost" `
      -addext "subjectAltName=DNS:localhost,IP:127.0.0.1"

For other computers to connect, list the name or address they will type, for example
`-addext "subjectAltName=DNS:sovereign.council.local,IP:192.168.1.20"`.

Run it:

    python -m gateway.serve --host 0.0.0.0 --port 8443 --tls-cert cert.pem --tls-key key.pem

Giving a certificate also turns on the `Secure` cookie flag and the HSTS header.

A self-signed certificate makes browsers show a warning. For testing, continue past it. For
real use, the institution's IT team should issue a certificate from an internal authority that
staff computers already trust. Do not tell staff to click through warnings.

**Never commit `key.pem`.** Add `*.pem` to `.gitignore`. Anyone holding the key can impersonate
the server. Keep it readable only by the account that runs Sovereign.

## Option 2: a reverse proxy in front (not tested by the author)

Run Sovereign on `127.0.0.1` and let a proxy handle TLS. Set `COOKIE_SECURE=1` so the cookie is
HTTPS-only. A Caddy example (untested here; check the Caddy documentation):

    sovereign.council.local {
        tls internal
        reverse_proxy 127.0.0.1:8000
    }

`tls internal` uses Caddy's own certificate authority, which staff computers must be set to trust.

## Headers added to every response

| Header | Purpose |
|---|---|
| `Content-Security-Policy` | Only this site's own resources; the page cannot be framed |
| `X-Frame-Options: DENY` | Same, for older browsers |
| `X-Content-Type-Options: nosniff` | Stops browsers guessing file types |
| `Referrer-Policy: no-referrer` | No address leaks to other sites |
| `Cache-Control: no-store` | Answers contain restored personal details; never cache them |
| `Strict-Transport-Security` | HTTPS only, sent only when served over HTTPS (24 hours) |

The CSP still allows inline script and style because the page is a single file. Moving them to
separate files would let the policy drop `'unsafe-inline'`.

HSTS tells a browser to refuse plain HTTP for that host name for 24 hours. Raise the value only
once HTTPS is permanent.

## Not covered

Certificate renewal, key storage, a Docker image and a hardened deployment. Terminating TLS at a
proxy hides client addresses from Sovereign unless the proxy forwards them.
