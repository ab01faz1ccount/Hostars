from django.shortcuts import redirect, render

from accounts.decorators import role_required
from accounts.roles import ADMIN, ALL_ROLES, RECEPTION, user_has_role


@role_required(*ALL_ROLES)
def home(request):
    # Housekeeping staff only work with the housekeeping board.
    if not user_has_role(request.user, ADMIN, RECEPTION):
        return redirect("housekeeping:board")
    # Placeholder: real statistics and charts arrive in the dashboard stage.
    return render(request, "dashboard/home.html")
