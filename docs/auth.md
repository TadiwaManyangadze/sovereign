# Accounts and sign-in

Everything except the page itself and `/healthz` needs a session.

| Role | Can do |
|---|---|
| `staff` | Ask the model, see the live preview |
| `dpo` (data protection officer) | Everything staff can, plus check the audit ledger |

There is no signup page and no password-reset email. An administrator runs, on the server:

    python -m gateway.users add clerk1 --role staff
    python -m gateway.users add officer1 --role dpo
    python -m gateway.users passwd clerk1
    python -m gateway.users disable clerk1        (also: enable, unlock, list)

## What it does

- Passwords: scrypt (N=2^15, r=8, p=3), random salt, constant-time comparison, 10 to 256
  characters, common and repetitive passwords refused. About 0.3 s per sign-in.
- Sessions: a random 256-bit token in an `HttpOnly`, `SameSite=Strict` cookie. Only the
  SHA-256 of the token is stored, so a stolen database cannot be replayed. Idle timeout
  30 minutes, absolute limit 8 hours, real server-side logout. Changing a password or
  disabling an account ends that user's sessions at once.
- Lockout: 5 wrong passwords lock the account for 15 minutes. Unknown usernames and wrong
  passwords return the same message and take the same time.
- Cross-site requests: every POST must carry `X-Requested-With: sovereign`, which a
  third-party page cannot add without our consent, on top of `SameSite=Strict`.
- Audit log: sign-ins, failed sign-ins (with the reason), sign-outs and every request now
  record the user name. Passwords and unknown or mistyped usernames are never written.

## What it does not do

- **HTTPS is required outside a test machine.** On plain HTTP, anyone on the network can read
  the password as it is typed. Serve the app over TLS (a reverse proxy) and set
  `COOKIE_SECURE=1`, otherwise the cookie is also sent unencrypted.
- No two-factor authentication and no self-service password reset.
- Lockout can be used to lock a colleague out for 15 minutes (a known trade-off). There is no
  per-IP rate limiting.
- Account changes made with `gateway.users` are not in the audit log: the tool runs outside the
  server process and two writers would break the hash chain. Protect the server and the
  `auth/` folder with ordinary operating-system permissions.
- One server process only (the audit chain and the SQLite files assume it).
- Sessions and accounts live in `auth/users.db`. It is ignored by Git. Back it up.