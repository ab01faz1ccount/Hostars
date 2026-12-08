# StayFlow

A lightweight hotel operations dashboard built with Django: rooms, reservations, guests, housekeeping, and event venues.

> Educational portfolio project. It is not a production-ready hotel ERP.

**Status:** under development (stage 8: dashboard and charts).

## Quick start

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Full documentation is added in the final stage.

## Roles

| Role | Purpose |
|------|---------|
| Admin | Full access, including room, venue and user management |
| Reception | Reservations, guests, check-in/out, events |
| Housekeeping | Cleaning and room status only |

Roles are Django groups created by a migration. Create demo accounts for local development with:

```bash
python manage.py create_demo_users
```

## Demo data

```bash
python manage.py seed_demo_data   # room types, rooms on 3 floors, a few guests and stays (DEBUG only)
```

The command is safe to run more than once. It will be extended as new modules are added.

## Dashboard definitions

All dashboard numbers are calculated from database records on every request.

- **Occupancy %** = occupied rooms / rooms that can be sold (rooms under maintenance or out of service are excluded).
- **Active reservations** = pending, confirmed or checked-in reservations that have not ended.
- **Revenue** = total price of confirmed, checked-in and checked-out reservations, attributed to the arrival month. Revenue is visible to admins only. There is no payment tracking or accounting.
- **Occupancy chart** = nights covered by confirmed, checked-in or checked-out stays; the six nights ahead are a forecast.

Charts use Chart.js and icons use Lucide, both loaded from a CDN, so the pages need an internet connection.
