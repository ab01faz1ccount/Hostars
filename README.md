# HosTars

A Persian (right-to-left) hotel operations dashboard built with Django. Reception and housekeeping staff manage rooms, reservations, guests, cleaning and event venues from one server-rendered web app. Dates are shown and entered in the Jalali (Solar Hijri) calendar, prices are in Toman, and everything the interface shows comes from the database.

> **Educational portfolio project.** HosTars demonstrates Django architecture, business-rule validation and a polished UI. It is **not** a production-ready hotel ERP (see [Limitations](#limitations)).

![Dashboard](docs/screenshots/02-dashboard.png)

## Features

- **Live dashboard**: occupancy, available/occupied/cleaning rooms, active reservations, today's check-ins and check-outs, occupancy and arrivals/departures charts, monthly revenue by Jalali month (admins only), recent reservations and next events. Every number is calculated from the database on each request.
- **Visual room overview**: rooms as interactive cards grouped by floor, filtered by floor and status, with a side drawer showing the current guest. Green is available, red is occupied, orange is cleaning, gray is maintenance or out of service.
- **Reservations**: full CRUD, search, status and Jalali date filters, a live price and availability check while you type, and a controlled lifecycle (confirm, check in, check out, cancel).
- **Guests** with contact details, search and a reservation history with totals.
- **Housekeeping** board: rooms to clean (guests arriving today first), maintenance list, status changes and an activity log.
- **Events and venues**: bookable halls and meeting rooms with conflict prevention and an event lifecycle.
- **Roles**: Admin, Reception and Housekeeping with server-side access control.
- **Persian interface**: fully translated, right to left, Persian digits, Jalali calendar with a date picker, Toman prices, Tehran time.
- **Responsive** layout for desktop, tablet and mobile; tables become stacked cards on small screens.

| Room overview | New reservation (live price) |
|---|---|
| ![Rooms](docs/screenshots/03-rooms-floor-view-drawer.png) | ![Reservation form](docs/screenshots/04-new-reservation.png) |

| Jalali date picker | Housekeeping |
|---|---|
| ![Date picker](docs/screenshots/05-jalali-date-picker.png) | ![Housekeeping](docs/screenshots/07-housekeeping.png) |

<details>
<summary>More screenshots (login, reservations, events, mobile)</summary>

![Login](docs/screenshots/01-login.png)
![Reservations](docs/screenshots/06-reservations.png)
![Events](docs/screenshots/08-events.png)

<img src="docs/screenshots/09-mobile-dashboard.png" width="260"> <img src="docs/screenshots/10-mobile-rooms.png" width="260"> <img src="docs/screenshots/11-mobile-reservations.png" width="260">

</details>

## Technology stack

- Python 3.10+ and Django 5.2 (function-based views, ModelForms, Django ORM, Django templates, built-in authentication)
- [jdatetime](https://pypi.org/project/jdatetime/) for the Jalali calendar
- SQLite
- HTML5, CSS3 and vanilla JavaScript
- Chart.js (charts), Lucide (icons), a Jalali date picker and the Vazirmatn font. **All are bundled in `static/vendor/`**, so the app works without any CDN or internet access (see `static/vendor/README.md` for versions and licenses).
- Pillow for room type photos

No REST API, front-end framework, task queue or container setup. The app is deliberately a traditional server-rendered Django project.

## Installation

```bash
git clone <your-repository-url>
cd HosTars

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
python manage.py seed_demo_data      # Persian room types, 22 rooms, guests, reservations, venues, events
```

`seed_demo_data` only runs when `DEBUG` is `True` and is safe to run more than once. To start over, delete `db.sqlite3` and repeat the steps above.

| Username | Role | Password |
|---|---|---|
| `admin_demo` | Admin | `hostars-demo-123` |
| `reception_demo` | Reception | `hostars-demo-123` |
| `housekeeping_demo` | Housekeeping | `hostars-demo-123` |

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

## Persian interface, Jalali dates and Toman

- **Language and layout**: `LANGUAGE_CODE = "fa"`, every template, message, form label and model choice is Persian, and the layout is right to left. Django's own messages (form errors, admin) use its Persian translation.
- **Persian digits**: the bundled Vazirmatn *Farsi-Digits* font shows `0-9` as Persian digits everywhere (text, inputs, charts) while the stored and submitted values stay normal numbers.
- **Jalali dates**: all dates are stored as normal Gregorian dates and converted with `jdatetime` only for display and input (`accounts/persian.py`). Inputs use a Jalali date picker; typing `۱۴۰۵/۰۹/۱۸`, `1405-9-18` or an ISO date all work. Event times are entered as a Jalali date plus a time.
- **Revenue** is grouped by Jalali month.
- **Toman**: prices are whole Toman, shown as `1٬900٬000 تومان`.
- **Time zone**: `Asia/Tehran`, so "today" and clock times follow Tehran time.
- **Demo data** uses Persian names for room types, guests, venues and events.

## Roles and permissions

Roles are Django groups, created by a migration. Create staff accounts in the admin site (the *مدیریت کاربران* link in the sidebar for staff users) and add them to a role group.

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
- Reservation totals are calculated on the server from the room price and number of nights. The live preview in the form asks the server (`reservations:quote`), so it can never disagree with the saved result.
- Check-in needs a confirmed reservation, the right date and a ready room. Check-out sends the room to cleaning and writes a housekeeping log entry in the same transaction.
- Check-in and check-out record the real moment they happen. Statistics use these moments: a guest who arrived today still counts as a check-in even if they left again, an early check-out counts as a departure today and frees the room in the occupancy chart, and the booked dates and price are left unchanged.
- Events cannot overlap in the same venue, attendees cannot exceed venue capacity and inactive venues cannot take new events.
- Records with history are protected: rooms, guests, room types and venues cannot be deleted while reservations or events refer to them.
- Only admins can create reservations or events in the past.

## Architecture

```
config/          settings, root URLs, end-to-end, consistency and Persian tests
accounts/        login/logout, roles, role_required decorator, Persian/Jalali helpers, date fields, template filters
rooms/           RoomType, Room, floor overview, room management
reservations/    Reservation, availability rules and lifecycle (services.py), live quote endpoint
guests/          Guest and reservation history
housekeeping/    status changes, HousekeepingLog, cleaning board
events/          Venue, Event, conflict rules (services.py)
dashboard/       statistics (services.py), charts, demo data command
templates/ static/ (css, js, vendor) docs/ scripts/
```

Decisions worth knowing:

- **Function-based views only.** Views handle HTTP; forms validate input; `services.py` holds business rules where they deserve separation (reservations, events, housekeeping, dashboard statistics).
- **Room occupancy is derived, not stored.** `Room.status` is the operational status (ready, cleaning, maintenance, out of service). Occupied means a checked-in reservation exists, so there is one source of truth.
- **Conflict checks run twice**: in the form for friendly messages and again inside a transaction in the service before saving.
- **Every status change goes through one function** (`housekeeping.services.set_room_status`) so it is always logged.
- **Fresh data everywhere.** Pages read live data on every request and are sent with no-cache headers, so a browser never shows a stale copy after an action (for example with the Back button).
- **Constant query counts.** Views use `select_related`, `prefetch_related` and `annotate`; tests assert that query counts do not grow with data size.

### Dashboard definitions

- **Occupancy %** = occupied rooms divided by rooms that can be sold (maintenance and out-of-service rooms are excluded).
- **Active reservations** = pending, confirmed or checked-in reservations that have not ended.
- **Check-ins today** = every reservation that is not cancelled and starts today; **arrived** counts those already checked in or out. **Check-outs today** = guests who left today (real time) plus guests still due to leave today.
- **Revenue** = total price of confirmed, checked-in and checked-out reservations, attributed to the Jalali month of arrival. There is no payment tracking.
- **Occupancy chart** = nights covered by confirmed, checked-in or checked-out stays (up to the real departure for guests who left); the six nights ahead are a forecast.

## Testing

```bash
python manage.py test
```

The suite (229 tests) focuses on business logic and access control:

- reservation creation, price calculation, overlap prevention, cancellation and lifecycle
- room capacity validation and bookable-room rules
- venue booking conflicts and event lifecycle
- authentication, role-based access and open-redirect protection
- housekeeping status changes and logging
- dashboard numbers, chart data and revenue visibility
- one end-to-end workflow: book, check in, check out, clean, review the stay
- cross-role consistency: every action (check-in, early check-out, cleaning, room status, booking changes, guest rename, events) is checked on the dashboard, room overview, housekeeping board and detail pages
- Jalali helpers and fields, Toman formatting, Tehran time, the live quote endpoint
- a guard that every page is Persian, right to left, free of English text and free of external requests
- query counts that stay constant as data grows

### Live check in a real browser (optional)

`scripts/live_walkthrough.py` signs in as three roles at once, runs a complete guest stay through the real interface (book, confirm, check in, early check-out, clean, maintenance, events, browser Back button) and verifies after each step that the dashboard, room overview and housekeeping board follow. See the file header for how to run it (needs `pip install playwright`).

## Photos

No photographs are bundled with the repository. Upload your own room photos under **انواع اتاق** (they appear on room detail pages). Rooms without a photo show a neutral placeholder.

## Limitations

- SQLite is used for simplicity. Booking conflict checks run in a transaction, but row locking only has an effect on databases such as PostgreSQL.
- No online payments, external booking platforms, multi-hotel support, accounting, password reset or email sending.
- Not configured for production deployment (no static file serving setup, HTTPS redirect or monitoring).
- The interface is Persian only.
- Prices are whole Toman; there is no multi-currency support.

## License

Add the license of your choice before publishing.
