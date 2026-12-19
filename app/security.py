from functools import wraps

from flask import abort
from flask_login import current_user, login_required


def citizen_required(view):
    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if current_user.get_id().startswith("a:"):
            abort(403)
        return view(*args, **kwargs)
    return wrapped


def admin_required(view):
    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if not current_user.get_id().startswith("a:"):
            abort(403)
        return view(*args, **kwargs)
    return wrapped
