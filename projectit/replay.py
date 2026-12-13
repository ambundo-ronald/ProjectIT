"""Changes sent again by a phone that was offline are applied once.

The app keeps changes made without a connection and sends them when it is back (mobile/src/data/offline.js). If a
change reached the server but the answer was lost, the phone sends it again. Each queued change carries a random
`client_id`; an endpoint marked @idempotent records it with the result, and a repeat gets the first result back
instead of a second comment, photo, reading or purchase.
"""
import functools
import hashlib
import json

import frappe
from frappe.utils import add_days, now_datetime

DOCTYPE = "Techy Offline Request"
KEEP_DAYS = 30


def _key(method, client_id):
    raw = f"{frappe.session.user}\n{method}\n{client_id}".encode()
    return hashlib.sha256(raw).hexdigest()[:40]


def idempotent(fn):
    method = f"{fn.__module__}.{fn.__name__}"

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        # Read from the request: frappe drops arguments that are not in the function's signature.
        client_id = str((getattr(frappe.local, "form_dict", None) or {}).get("client_id") or "").strip()
        if not client_id or len(client_id) > 64 or frappe.session.user == "Guest":
            return fn(*args, **kwargs)
        doc = frappe.new_doc(DOCTYPE)
        doc.name = _key(method, client_id)
        doc.update({"user": frappe.session.user, "method": method, "result": ""})
        try:
            # A second request with the same id waits here until the first commits, then fails as a duplicate.
            doc.db_insert()
        except frappe.DuplicateEntryError:
            stored = frappe.db.get_value(DOCTYPE, doc.name, "result")
            return json.loads(stored) if stored else None
        result = fn(*args, **kwargs)
        frappe.db.set_value(DOCTYPE, doc.name, "result", frappe.as_json(result), update_modified=False)
        return result

    return wrapper


def clear_old():
    """Daily: forget ids old enough that no phone will send them again."""
    frappe.db.delete(DOCTYPE, {"creation": ["<", add_days(now_datetime(), -KEEP_DAYS)]})
