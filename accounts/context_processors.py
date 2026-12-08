from .roles import ADMIN, HOUSEKEEPING, RECEPTION, user_has_role


def roles(request):
    """Expose role flags to templates, e.g. to hide sidebar links the user cannot use."""
    user = request.user
    return {
        "is_admin": user_has_role(user, ADMIN),
        "is_reception": user_has_role(user, RECEPTION),
        "is_housekeeping": user_has_role(user, HOUSEKEEPING),
    }
