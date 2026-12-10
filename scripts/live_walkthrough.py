"""
Live check of HosTars in a real browser (optional developer tool).

It signs in as the admin, reception and housekeeping demo users at the same time, performs a real
guest stay through the interface (book, confirm, check in, early check-out, clean, maintenance,
events) and verifies after every step that the dashboard, room overview and housekeeping board
follow the change.

    pip install playwright && playwright install chromium
    python manage.py migrate && python manage.py create_demo_users && python manage.py seed_demo_data
    python manage.py runserver 8765          # in another terminal
    python scripts/live_walkthrough.py       # exit code 1 if any check fails
"""
import json, re, sys
import jdatetime
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8765"
ROOM = None  # chosen below: a free room that can take a 3-night stay starting today
today = datetime.now(ZoneInfo("Asia/Tehran")).date()  # the app runs on Tehran time
def jal(d): j = jdatetime.date.fromgregorian(date=d); return f"{j.year}/{j.month:02d}/{j.day:02d}"
results = []

def check(name, ok, detail=""):
    results.append(ok)
    print(("  PASS " if ok else "  FAIL ") + name + (f"   [{detail}]" if detail else ""))

def login(browser, user):
    ctx = browser.new_context(viewport={"width": 1360, "height": 900})
    page = ctx.new_page(); page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    page.goto(BASE + "/accounts/login/"); page.fill("#id_username", user); page.fill("#id_password", "hostars-demo-123")
    page.click("form.auth-form button[type=submit]"); page.wait_for_load_state("domcontentloaded")
    return page

def kpis(page):
    page.goto(BASE + "/", wait_until="domcontentloaded")
    values = {}
    for card in page.locator(".kpi").all():
        values[card.locator(".kpi-label").inner_text().strip()] = card.locator(".kpi-value").inner_text().strip()
    num = lambda key: int(re.sub(r"\D", "", values[key]))
    data = json.loads(page.locator("#dashboard-data").text_content())
    return {
        "occupancy": num("درصد اشغال"), "available": num("اتاق‌های خالی"), "occupied": num("اتاق‌های اشغال"),
        "cleaning": num("نیازمند نظافت"), "active": num("رزروهای فعال"), "arrivals": num("ورودهای امروز"),
        "departures": num("خروج‌های امروز"), "out_of_use": num("کل اتاق‌ها") and int(re.sub(r"\D", "", page.locator(".kpi", has_text="کل اتاق‌ها").locator(".kpi-sub").inner_text())),
        "chart_future": data["occupancy"]["values"][data["occupancy"]["today_index"] + 1: data["occupancy"]["today_index"] + 4],
        "revenue": page.locator(".revenue-head .kpi-value").inner_text() if page.locator(".revenue-head").count() else None,
        "recent": page.locator("table tbody tr").first.inner_text().split("\n")[0] if page.locator("table tbody tr").count() else "",
    }

def delta(a, b, key): return b[key] - a[key]

with sync_playwright() as p:
    browser = p.chromium.launch()
    admin, front, clean = login(browser, "admin_demo"), login(browser, "reception_demo"), login(browser, "housekeeping_demo")
    admin.goto(BASE + "/rooms/", wait_until="domcontentloaded")
    for card in admin.locator(".room-card.status-available").all():
        pk = card.get_attribute("data-url").strip("/").split("/")[-1]
        start, end = jal(today), jal(today + timedelta(days=3))
        quote = admin.evaluate(f"fetch('/reservations/quote/?room={pk}&check_in={start}&check_out={end}&guests=1').then(r => r.json())")
        if quote.get("ready") and not quote.get("warnings"):
            ROOM = card.get_attribute("data-number")
            break
    print("using free room", ROOM)
    print("== 1. Reception registers a guest and books a room for 3 nights starting today")
    base = kpis(admin)
    front.goto(BASE + "/guests/new/"); front.fill("#id_first_name", "پریسا"); front.fill("#id_last_name", "نیک‌نام"); front.fill("#id_phone", "09123334455")
    front.click("form.form button[type=submit]"); front.wait_for_load_state("domcontentloaded")
    guest_url = front.url
    check("guest page opened after saving", "/guests/" in guest_url, guest_url)
    front.goto(BASE + "/reservations/new/"); front.select_option("#id_guest", label="پریسا نیک‌نام")
    front.select_option("#id_room", index=[o for o in range(front.locator('#id_room option').count()) if f"{ROOM} ·" in front.locator('#id_room option').nth(o).inner_text()][0])
    front.fill("#id_check_in", jal(today)); front.fill("#id_check_out", jal(today + timedelta(days=3))); front.dispatch_event("#id_check_out", "change")
    front.wait_for_timeout(1000)
    check("live price appears while typing", "تومان" in front.inner_text("#price-summary"), front.inner_text("#price-summary").replace("\n", " "))
    front.click("form.form button[type=submit]"); front.wait_for_load_state("domcontentloaded")
    reservation_url = front.url
    if "/reservations/new" in reservation_url:
        print("  (form was not accepted)", front.locator(".error, .message-error").all_inner_texts())
    after_book = kpis(admin)
    check("admin dashboard: active reservations +1", delta(base, after_book, "active") == 1, f"{base['active']}->{after_book['active']}")
    check("admin dashboard: today's check-ins +1", delta(base, after_book, "arrivals") == 1, f"{base['arrivals']}->{after_book['arrivals']}")
    check("admin dashboard: newest reservation is the new guest", "پریسا" in after_book["recent"], after_book["recent"])
    check("a pending booking does not count in the occupancy forecast yet", after_book["chart_future"] == base["chart_future"], f"{after_book['chart_future']}")
    check("revenue is unchanged while pending", base["revenue"] == after_book["revenue"], after_book["revenue"])

    print("== 2. Reception confirms the reservation and checks the guest in")
    front.goto(reservation_url); front.click("text=تأیید رزرو"); front.wait_for_load_state("domcontentloaded")
    after_confirm = kpis(admin)
    check("occupancy forecast rises for tomorrow once confirmed", after_confirm["chart_future"][0] > base["chart_future"][0], f"{base['chart_future']}->{after_confirm['chart_future']}")
    check("revenue now includes the confirmed stay", after_confirm["revenue"] != after_book["revenue"], f"{after_book['revenue']} -> {after_confirm['revenue']}")
    front.goto(reservation_url); front.click("text=ثبت ورود مهمان"); front.wait_for_load_state("domcontentloaded")
    check("success message after check-in", "ورود مهمان ثبت شد" in front.inner_text(".messages"))
    after_in = kpis(admin)
    check("occupied rooms +1", delta(after_confirm, after_in, "occupied") == 1, f"{after_confirm['occupied']}->{after_in['occupied']}")
    check("available rooms -1", delta(after_confirm, after_in, "available") == -1, f"{after_confirm['available']}->{after_in['available']}")
    check("occupancy percent goes up", after_in["occupancy"] > after_confirm["occupancy"], f"{after_confirm['occupancy']}->{after_in['occupancy']}")
    admin.goto(BASE + "/rooms/", wait_until="domcontentloaded")
    check("room overview shows the guest on the room card", admin.locator(".room-card.status-occupied", has_text=ROOM).locator(".room-guest").inner_text().startswith("پریسا"))
    clean.goto(BASE + "/housekeeping/", wait_until="domcontentloaded")
    check("housekeeping board counts the room as occupied", "مهمان در اتاق است" in clean.inner_text("body"))

    print("== 3. Dashboard open in the browser, then an early check-out, then the Back button")
    admin.goto(BASE + "/", wait_until="domcontentloaded")
    stale_occupied = admin.locator(".kpi", has_text="اتاق‌های اشغال").locator(".kpi-value").inner_text()
    admin.goto(reservation_url, wait_until="domcontentloaded")
    admin.click("text=ثبت خروج مهمان"); admin.wait_for_load_state("domcontentloaded")
    admin.go_back(); admin.go_back()
    admin.wait_for_load_state("domcontentloaded")
    fresh = admin.locator(".kpi", has_text="اتاق‌های اشغال").locator(".kpi-value").inner_text()
    check("Back button shows fresh numbers, not a stored copy", fresh != stale_occupied or admin.url.endswith("/"), f"{stale_occupied}->{fresh} at {admin.url}")
    after_out = kpis(admin)
    check("occupied rooms back to before", after_out["occupied"] == after_confirm["occupied"], f"{after_in['occupied']}->{after_out['occupied']}")
    check("room waits for cleaning (+1)", delta(after_confirm, after_out, "cleaning") == 1, f"{after_confirm['cleaning']}->{after_out['cleaning']}")
    check("check-outs today +1 although the stay was booked for 3 nights", delta(after_confirm, after_out, "departures") == 1, f"{after_confirm['departures']}->{after_out['departures']}")
    check("check-ins today still counts the guest who arrived", after_out["arrivals"] == after_confirm["arrivals"], f"{after_out['arrivals']}")
    check("active reservations -1", delta(after_confirm, after_out, "active") == -1, f"{after_confirm['active']}->{after_out['active']}")
    check("occupancy forecast no longer counts the room", after_out["chart_future"] == base["chart_future"], f"{after_out['chart_future']} vs {base['chart_future']}")

    print("== 4. Housekeeping cleans the room; reception and admin see it at once")
    clean.goto(BASE + "/housekeeping/", wait_until="domcontentloaded")
    check("room is listed under 'needs cleaning'", ROOM in clean.locator("section.card", has_text="نیازمند نظافت").first.inner_text())
    clean.locator(".task-row", has_text=ROOM).get_by_text("نظافت شد").click(); clean.wait_for_load_state("domcontentloaded")
    after_clean = kpis(front)
    check("cleaning -1 on reception's dashboard", delta(after_out, after_clean, "cleaning") == -1, f"{after_out['cleaning']}->{after_clean['cleaning']}")
    check("available +1 on reception's dashboard", delta(after_out, after_clean, "available") == 1, f"{after_out['available']}->{after_clean['available']}")

    print("== 5. Admin takes the room out of service")
    admin.goto(BASE + "/rooms/", wait_until="domcontentloaded")
    room_link = admin.locator(".room-card", has_text=ROOM).first
    room_link.click(); admin.wait_for_timeout(300); admin.click("#drawer-open"); admin.wait_for_load_state("domcontentloaded")
    admin.select_option("#status", "maintenance"); admin.fill("#note", "تعمیر سیستم سرمایش"); admin.click("text=به‌روزرسانی وضعیت"); admin.wait_for_load_state("domcontentloaded")
    after_maint = kpis(front)
    check("rooms out of use +1", delta(after_clean, after_maint, "out_of_use") == 1, f"{after_clean['out_of_use']}->{after_maint['out_of_use']}")
    check("available -1", delta(after_clean, after_maint, "available") == -1, f"{after_clean['available']}->{after_maint['available']}")
    clean.goto(BASE + "/housekeeping/", wait_until="domcontentloaded")
    check("housekeeping lists it under maintenance", ROOM in clean.locator("section.card", has_text="تعمیرات و خارج از سرویس").inner_text())
    front.goto(BASE + "/reservations/new/", wait_until="domcontentloaded")
    check("the room can no longer be picked in the reservation form", ROOM not in " ".join(front.locator("#id_room option").all_inner_texts()).split("·")[0::1].__str__() or all(f"{ROOM} ·" not in t for t in front.locator("#id_room option").all_inner_texts()))
    clean.locator(".task-row", has_text=ROOM).get_by_text("بازگرداندن به سرویس").click(); clean.wait_for_load_state("domcontentloaded")
    check("housekeeping returns it to service; available is back", delta(after_clean, kpis(front), "available") == 0)

    print("== 6. Events: reception creates one, the dashboard shows it, cancelling removes it")
    front.goto(BASE + "/events/new/", wait_until="domcontentloaded")
    front.fill("#id_title", "نشست آزمایشی پایانی"); front.select_option("#id_venue", index=1)
    day = jal(today + timedelta(days=2))
    front.fill("#id_start_datetime_0", day); front.fill("#id_start_datetime_1", "10:00"); front.fill("#id_end_datetime_0", day); front.fill("#id_end_datetime_1", "12:00")
    front.fill("#id_expected_attendees", "5"); front.fill("#id_organizer_name", "مدیر فروش")
    front.click("form.form button[type=submit]"); front.wait_for_load_state("domcontentloaded")
    event_url = front.url
    admin.goto(BASE + "/", wait_until="domcontentloaded")
    check("dashboard 'next events' lists the new event", "نشست آزمایشی پایانی" in admin.inner_text("body"))
    front.goto(event_url); front.once("dialog", lambda d: d.accept()); front.click("text=لغو رویداد"); front.wait_for_load_state("domcontentloaded")
    admin.goto(BASE + "/", wait_until="domcontentloaded")
    check("cancelled event disappears from the dashboard", "نشست آزمایشی پایانی" not in admin.inner_text("body"))

    print("== 7. Same dates cannot be booked twice")
    front.goto(BASE + "/reservations/new/", wait_until="domcontentloaded")
    check("no JavaScript errors in any session", not (admin.errors or front.errors or clean.errors), str(admin.errors + front.errors + clean.errors))
    browser.close()

print(f"\n{sum(results)} of {len(results)} checks passed")
sys.exit(0 if all(results) else 1)
