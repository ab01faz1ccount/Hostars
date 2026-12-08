from django.shortcuts import render

from accounts.decorators import role_required
from accounts.roles import ALL_ROLES


@role_required(*ALL_ROLES)
def home(request):
    # Placeholder: real statistics and charts arrive in the dashboard stage.
    return render(request, "dashboard/home.html")
