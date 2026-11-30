"""The send sandbox (item 317; sql/072):  while it is on, a send reaches only the listed addresses.

hail-dev holds RBI's real contact list (item 83), so its permission list no longer keeps a rehearsal to
the developer's test addresses.  The switch and the list live in settings, are changed on the admin page's
Email tab, and are logged to settings_history.  It is on by default on both machines;  production turns it
off as the last step before the first real send (docs/deploy.md §11).

Where it holds, the same shape as the permission list (item 189):  run_send and the drip step narrow the
address list to the sandbox before Constant Contact is asked about anyone;  deliver.py looks again before
the calls;  and the trigger sent_emails_sandbox refuses the row whatever the code does.
"""

from hailsys.queries.emailaddr import ADDRESS

MAX_ADDRESSES = 50

_GET_SQL = "SELECT send_sandbox, sandbox_addresses FROM settings WHERE id = 1"

_SET_SQL = """
UPDATE settings SET send_sandbox = %(on)s, sandbox_addresses = %(addresses)s
WHERE id = 1
"""


class SandboxError(ValueError):
    """A sandbox change refused, with words for the admin page."""


def state(conn):
    """{'on': bool, 'addresses': [lowercased addresses]}."""
    row = conn.execute(_GET_SQL).fetchone()
    return {"on": row["send_sandbox"],
            "addresses": [a.strip().lower() for a in row["sandbox_addresses"]]}


def allowed(conn):
    """The set of addresses a send may reach while the sandbox is on, or None when it is off."""
    s = state(conn)
    return set(s["addresses"]) if s["on"] else None


def narrow(allowed_emails, sandboxed):
    """An address list (a set, or None for everyone on the send list) narrowed to the sandbox.
    sandboxed is allowed()'s answer:  None leaves the list as it was."""
    if sandboxed is None:
        return allowed_emails
    return set(sandboxed) if allowed_emails is None else set(allowed_emails) & sandboxed


def outside(conn, email):
    """True when the sandbox is on and email is not one of its addresses."""
    sandboxed = allowed(conn)
    return sandboxed is not None and (email or "").strip().lower() not in sandboxed


def parse_addresses(text):
    """The typed list as lowercased addresses, each once, in the order typed.  Split on spaces, commas
    and semicolons, as the do-not-contact form is.  SandboxError for a piece that is not an address or
    more than MAX_ADDRESSES:  this is a short list of test addresses, not a recipient list."""
    out = []
    for piece in (text or "").replace(",", " ").replace(";", " ").split():
        piece = piece.lower()
        if not ADDRESS.fullmatch(piece):
            raise SandboxError(f"{piece} is not an email address.")
        if piece not in out:
            out.append(piece)
    if len(out) > MAX_ADDRESSES:
        raise SandboxError(f"At most {MAX_ADDRESSES} sandbox addresses.")
    return out


def save(conn, emp_id, *, on, addresses):
    """Set the switch and the list, logged to settings_history by the trigger (sql/072)."""
    conn.execute("SELECT set_config('app.current_emp_id', %s, true)", (str(emp_id),))
    conn.execute(_SET_SQL, {"on": bool(on), "addresses": list(addresses)})
