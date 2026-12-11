"""Shared route helpers: role guards, safe redirects, ID-list parsing."""
import json
from functools import wraps
from urllib.parse import urlparse
from flask import abort, request, url_for
from flask_login import current_user


def require(check):
    """Decorator: require a User method (e.g. 'can_edit') to be truthy, else 403."""
    def deco(fn):
        @wraps(fn)
        def wrapper(*a, **kw):
            if not current_user.is_authenticated or not getattr(current_user, check)():
                abort(403)
            return fn(*a, **kw)
        return wrapper
    return deco


def safe_next(default_endpoint="dashboard.index"):
    """Return the ?next= target only if it is a same-site relative path."""
    nxt = request.args.get("next", "")
    p = urlparse(nxt)
    if nxt.startswith("/") and not nxt.startswith("//") and not p.netloc and not p.scheme and "\\" not in nxt:
        return nxt
    return url_for(default_endpoint)


def parse_ids(values):
    out = []
    for v in values:
        try:
            out.append(int(v))
        except (TypeError, ValueError):
            continue
    return out


def load_ids(text):
    try:
        v = json.loads(text or "[]")
        return [int(x) for x in v] if isinstance(v, list) else []
    except (ValueError, TypeError):
        return []
