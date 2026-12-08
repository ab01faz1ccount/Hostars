"""
Role definitions and helpers.

Roles are plain Django groups. A superuser is always treated as an admin.
"""
ADMIN = "Admin"
RECEPTION = "Reception"
HOUSEKEEPING = "Housekeeping"

ALL_ROLES = (ADMIN, RECEPTION, HOUSEKEEPING)


def get_user_roles(user):
    """Return the set of role names for a user, cached on the user object for the request."""
    if not user.is_authenticated:
        return set()
    if not hasattr(user, "_role_names"):
        roles = set(user.groups.filter(name__in=ALL_ROLES).values_list("name", flat=True))
        if user.is_superuser:
            roles.add(ADMIN)
        user._role_names = roles
    return user._role_names


def user_has_role(user, *roles):
    return bool(get_user_roles(user) & set(roles))
