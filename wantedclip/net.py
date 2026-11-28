"""How the app makes its own secure (HTTPS) connections.

Python 3.13 made its default certificate check stricter: it also refuses a certificate whose fine print is incomplete (for example one without an
"Authority Key Identifier"). School and work networks and some antivirus programs look inside secure connections and sign them with a certificate
of their own, and those are often exactly like that, so a call failed with "certificate verify failed: Missing Authority Key Identifier"
(the AI, Twitch, the phone alerts ...) while the browser on the same computer had no problem.

relaxed_context() is what the app's own connections use. It keeps everything that matters: the certificate must still come from an authority the
computer trusts (the computer's own list, the same one the browser uses) and it must still be for the site that was asked for. Only the extra
fine-print check is left out. It is given to each connection one by one; nothing about Python's own defaults is changed."""
from __future__ import annotations

import ssl


def relaxed_context(*args, **kwargs) -> ssl.SSLContext:
    """Python's usual secure context (the computer's trusted certificates, the chain and the site's name checked) without the extra-strict fine-print check."""
    ctx = ssl.create_default_context(*args, **kwargs)
    strict = getattr(ssl, "VERIFY_X509_STRICT", 0)
    if strict:
        ctx.verify_flags &= ~strict
    return ctx
