"""Email address helpers shared by the uploads (item 316).

RBI's contact export puts several addresses in one cell ("a@x.com; b@y.com"), and a whole-cell test
rejects them all.  split_addresses() returns each address on its own, but only when the cell is nothing
but whole addresses:  anything else comes back whole, for the caller to reject and a person to fix,
because guessing where a run-together address ends ("a@x.comb@y.com") can make a believable wrong one.
"""

import re

# The same test as the permission and DNC uploads and the send page's address list.
ADDRESS = re.compile(r"[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+")

_SEPARATORS = re.compile(r"[\s,;&]+")

# "Pat Jones <a@x.com>":  a name with the address in angle brackets.
_NAMED = re.compile(r"[^<>@]*<\s*(" + ADDRESS.pattern + r")\s*>")


def split_addresses(cell):
    """The addresses in one cell, as a list.  [] for a blank cell.  A cell that is not wholly
    addresses comes back as a one-item list of the stripped cell, which the caller tests."""
    text = (cell or "").strip()
    if not text:
        return []
    named = _NAMED.fullmatch(text)
    if named:
        return [named.group(1)]
    pieces = [p for p in _SEPARATORS.split(text) if p]
    if all(ADDRESS.fullmatch(p) for p in pieces):
        return pieces
    return [text]