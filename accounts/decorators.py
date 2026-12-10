from functools import wraps

from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.utils.cache import add_never_cache_headers

from .roles import user_has_role


def role_required(*roles):
    """
    Restrict a view to users holding at least one of the given roles.

    Anonymous users are sent to the login page; authenticated users without
    a matching role receive a 403 response.
    """

    def decorator(view_func):
        @wraps(view_func)
        def wrapper(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path())
            if not user_has_role(request.user, *roles):
                raise PermissionDenied
            response = view_func(request, *args, **kwargs)
            # Pages show live data and change after every action, so browsers must not
            # reuse a stored copy (for example when pressing the back button).
            add_never_cache_headers(response)
            return response

        return wrapper

    return decorator
