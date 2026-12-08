from django.shortcuts import redirect, render

from accounts.decorators import role_required
from accounts.roles import ADMIN, ALL_ROLES, RECEPTION, user_has_role

from .services import build_dashboard


@role_required(*ALL_ROLES)
def home(request):
    # Housekeeping staff only work with the housekeeping board.
    if not user_has_role(request.user, ADMIN, RECEPTION):
        return redirect("housekeeping:board")
    # Revenue figures are only calculated and shown for admins.
    stats = build_dashboard(include_revenue=user_has_role(request.user, ADMIN))
    return render(request, "dashboard/home.html", {"d": stats})
