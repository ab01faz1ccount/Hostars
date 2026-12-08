# StayFlow

A lightweight hotel operations dashboard built with Django. Reception and housekeeping staff manage rooms, reservations, guests, cleaning and event venues from one server-rendered web app.

> **Educational portfolio project.** StayFlow demonstrates Django architecture, business-rule validation and a polished UI. It is **not** a production-ready hotel ERP (see [Limitations](#limitations)).

![Dashboard](docs/screenshots/02-dashboard.png)

## Features

- **Dashboard** with live numbers calculated from the database: occupancy, available/occupied/cleaning rooms, active reservations, today's check-ins and check-outs, occupancy and arrivals/departures charts, monthly revenue (admins only), recent reservations and next events.
- **Visual room overview**: rooms as interactive cards grouped by floor, filtered by floor and status, with a side drawer showing the current guest. Green is available, red is occupied, orange is cleaning, gray is maintenance or out of service.
- **Reservations** with full CRUD, search, status and date filters, live price preview and a controlled lifecycle (confirm, check in, check out, cancel).
- **Guests** with contact details, search and a reservation history with totals.
- **Housekeeping** board: rooms to clean (guests arriving today first), maintenance list, status changes and an activity log.
- **Events and venues**: bookable halls and meeting rooms with conflict prevention and an event lifecycle.
- **Roles**: Admin, Reception and Housekeeping with server-side access control.
- **Responsive** layout for desktop, tablet and mobile; tables become stacked cards on small screens.
- **Optional right-to-left mode**: switch to Persian (EN/FA in the top bar) for a mirrored layout and a translated app shell. See [Persian and RTL support](#persian-and-rtl-support).

| Room overview | New reservation |
|---|---|
| ![Rooms](docs/screenshots/03-rooms-floor-view-drawer.png) | ![Reservation form](docs/screenshots/04-new-reservation.png) |

| Housekeeping | Events |
|---|---|
| ![Housekeeping](docs/screenshots/06-housekeeping.png) | ![Events](docs/screenshots/07-events.png) |

<details>
<summary>More screenshots (login, reservations, mobile)</summary>

![Login](docs/screenshots/01-login.png)
![Reservations](docs/screenshots/05-reservations.png)

<img src="docs/screenshots/08-mobile-dashboard.png" width="260"> <img src="docs/screenshots/09-mobile-rooms.png" width="260"> <img src="docs/screenshots/10-mobile-reservations.png" width="260">

</details>

## Technology stack

- Python 3.10+ and Django 5.2 (function-based views, ModelForms, Django ORM, Django templates, built-in authentication)
- SQLite
- HTML5, CSS3 and vanilla JavaScript
- [Chart.js](https://www.chartjs.org/) for charts and [Lucide](https://lucide.dev/) for icons, both loaded from a CDN
- Pillow for room type photos

No REST API, front-end framework, task queue or container setup. The app is deliberately a traditional server-rendered Django project.

## Installation

```bash
git clone <your-repository-url>
cd stayflow

python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### Database setup

SQLite needs no server. Create the tables with:

```bash
python manage.py migrate
```

### Demo data (optional but recommended)

```bash
python manage.py create_demo_users   # one account per role
python manage.py seed_demo_data      # room types, 22 rooms, guests, reservations, venues, events
```

`seed_demo_data` only runs when `DEBUG` is `True` and is safe to run more than once. To start over, delete `db.sqlite3` and repeat the steps above.

| Username | Role | Password |
|---|---|---|
| `admin_demo` | Admin | `stayflow-demo-123` |
| `reception_demo` | Reception | `stayflow-demo-123` |
| `housekeeping_demo` | Housekeeping | `stayflow-demo-123` |

These accounts are for local demos only. Never create them on a real deployment.

### Run

```bash
python manage.py runserver
```

Open http://127.0.0.1:8000 and sign in.

### Configuration

Settings are read from environment variables (see `.env.example`). Nothing secret is stored in the repository.

| Variable | Default | Purpose |
|---|---|---|
| `DJANGO_SECRET_KEY` | insecure development key | Required when `DJANGO_DEBUG` is not `True` (the app refuses to start otherwise) |
| `DJANGO_DEBUG` | `True` | Debug mode |
| `DJANGO_ALLOWED_HOSTS` | `localhost,127.0.0.1` | Comma-separated host names |

## Roles and permissions

Roles are Django groups, created by a migration. Create staff accounts in the admin site (the *User management* link in the sidebar for staff users) and add them to a role group.

| Area | Admin | Reception | Housekeeping |
|---|---|---|---|
| Dashboard | yes, with revenue | yes | redirected to housekeeping |
| Rooms and room types | view and manage | view only | no |
| Reservations | full, may back-date | create, edit, check in/out, cancel | no |
| Guests | full, may delete | create and edit | no |
| Housekeeping | yes | yes | yes |
| Events | full | create, edit, confirm, cancel | no |
| Venues | manage | view only | no |

Superusers are treated as admins. Users without a role receive a 403 page.

## Key rules

- A room cannot have overlapping pending, confirmed or checked-in reservations. Stays are half-open, so a guest leaving on the 10th does not conflict with one arriving on the 10th. Cancelled and checked-out reservations never block a room.
- Check-out must be after check-in, guest count cannot exceed room capacity and rooms under maintenance or out of service cannot be booked.
- Reservation totals are calculated on the server from the room price and number of nights.
- Check-in needs a confirmed reservation, the right date and a ready room. Check-out sends the room to cleaning and writes a housekeeping log entry in the same transaction.
- Events cannot overlap in the same venue, attendees cannot exceed venue capacity and inactive venues cannot take new events.
- Records with history are protected: rooms, guests, room types and venues cannot be deleted while reservations or events refer to them.
- Only admins can create reservations or events in the past.

## Architecture

```
config/          settings, root URLs, end-to-end workflow and RTL tests
accounts/        login/logout, role helpers, role_required decorator
rooms/           RoomType, Room, floor overview, room management
reservations/    Reservation, availability rules and lifecycle (services.py)
guests/          Guest and reservation history
housekeeping/    status changes, HousekeepingLog, cleaning board
events/          Venue, Event, conflict rules (services.py)
dashboard/       statistics (services.py) and charts
templates/ static/ locale/ docs/
```

Decisions worth knowing:

- **Function-based views only.** Views handle HTTP; forms validate input; `services.py` holds business rules where they deserve separation (reservations, events, housekeeping, dashboard statistics).
- **Room occupancy is derived, not stored.** `Room.status` is the operational status (ready, cleaning, maintenance, out of service). Occupied means a checked-in reservation exists, so there is one source of truth.
- **Conflict checks run twice**: in the form for friendly messages and again inside a transaction in the service before saving.
- **Every status change goes through one function** (`housekeeping.services.set_room_status`) so it is always logged.
- **Constant query counts.** Views use `select_related`, `prefetch_related` and `annotate`; tests assert that query counts do not grow with data size.

### Dashboard definitions

- **Occupancy %** = occupied rooms divided by rooms that can be sold (maintenance and out-of-service rooms are excluded).
- **Active reservations** = pending, confirmed or checked-in reservations that have not ended.
- **Revenue** = total price of confirmed, checked-in and checked-out reservations, attributed to the arrival month. There is no payment tracking.
- **Occupancy chart** = nights covered by confirmed, checked-in or checked-out stays; the six nights ahead are a forecast.

## Testing

```bash
python manage.py test
```

The suite (195 tests) focuses on business logic and access control:

- reservation creation, price calculation, overlap prevention, cancellation and lifecycle
- room capacity validation and bookable-room rules
- venue booking conflicts and event lifecycle
- authentication, role-based access and open-redirect protection
- housekeeping status changes and logging
- dashboard numbers, chart data and revenue visibility
- one end-to-end workflow: book, check in, check out, clean, review the stay
- RTL mode: direction, language switching, translated shell, catalog completeness and unchanged access control
- query counts that stay constant as data grows

Visual components are checked manually and are not covered by automated tests.

## Persian and RTL support

The language switcher in the top bar (and on the login page) toggles between English and Persian. Persian switches the whole layout to right-to-left: the sidebar moves to the right, the room drawer slides in from the left, charts mirror, and Vazirmatn is used as the font. The choice is stored in a cookie, and a browser that prefers Persian gets it automatically.

![RTL login](docs/screenshots/11-rtl-login.png)
![RTL dashboard](docs/screenshots/12-rtl-dashboard.png)

**What is translated today:** the app shell only (navigation, role names, login page, sign-out message and error pages), plus Django's own messages such as form errors and month names. Page content (headings, buttons, table headers, status labels) is still English, so the Persian mode is a foundation rather than a finished localisation. Dates use Persian month names but the Gregorian calendar; there is no Jalali calendar.

**How it is built:** standard Django internationalisation (`LocaleMiddleware`, `LANGUAGES`, the `set_language` view). The stylesheet uses CSS logical properties so most spacing mirrors automatically, with a small `[dir="rtl"]` section for fonts, shadows, the slide-in panels and directional icons.

**Translating more of the interface:**

1. Wrap strings in `{% trans "..." %}` (templates) or `gettext` / `gettext_lazy` (Python).
2. Run `python manage.py makemessages -l fa`, add the Persian text to `locale/fa/LC_MESSAGES/django.po`, then run `python manage.py compilemessages`. These commands need GNU gettext installed. The compiled `django.mo` file is committed so the current translations work without it.
3. A test checks that every `{% trans %}` string in the templates has a Persian translation.

## Photos

No photographs are bundled with the repository. Upload your own room photos under **Room types** (they appear on room detail pages). Rooms without a photo show a neutral placeholder.

## Limitations

- SQLite is used for simplicity. Booking conflict checks run in a transaction, but row locking only has an effect on databases such as PostgreSQL.
- No online payments, external booking platforms, multi-hotel support, accounting, password reset or email sending.
- Not configured for production deployment (no static file serving setup, HTTPS redirect or monitoring).
- Charts and icons need an internet connection because they load from a CDN.
- Timestamps use UTC (`TIME_ZONE` in `config/settings.py`).
- The interface is in English; Persian covers only the app shell (see above).

## License

Add the license of your choice before publishing.
