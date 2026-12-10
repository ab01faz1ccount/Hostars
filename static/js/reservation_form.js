// Live price and availability. Every number comes from the server (reservations:quote), so the
// preview follows exactly the same rules as saving the reservation.
document.addEventListener("DOMContentLoaded", () => {
  const summary = document.getElementById("price-summary");
  if (!summary) return;

  const field = (name) => document.getElementById(`id_${name}`);
  const room = field("room"), checkIn = field("check_in"), checkOut = field("check_out"), guests = field("guests_count");
  const idleMessage = summary.innerHTML;
  let lastQuery = "";
  let requestId = 0;

  const showWarnings = (warnings) => warnings.map((text) => `<span class="warn">${text}</span>`).join("");

  const refresh = async () => {
    const params = new URLSearchParams({
      room: room.value, check_in: checkIn.value, check_out: checkOut.value,
      guests: guests.value, exclude: summary.dataset.exclude || "",
    });
    const query = params.toString();
    if (query === lastQuery) return;
    lastQuery = query;
    const current = ++requestId;
    try {
      const response = await fetch(`${summary.dataset.quoteUrl}?${query}`, { headers: { Accept: "application/json" } });
      const data = await response.json();
      if (current !== requestId) return; // a newer request is already running
      if (!data.ready) { summary.innerHTML = idleMessage; return; }
      if (data.error) { summary.innerHTML = showWarnings([data.error]); return; }
      summary.innerHTML =
        `<strong>${data.total}</strong> <span class="muted">برای ${data.nights.toLocaleString("fa-IR")} شب، هر شب ${data.price_per_night}</span>` +
        showWarnings(data.warnings);
    } catch (error) {
      summary.innerHTML = idleMessage;
    }
  };

  // The Jalali picker fills the inputs from script, so also look for changes on a short timer.
  [room, checkIn, checkOut, guests].forEach((el) => ["input", "change"].forEach((name) => el.addEventListener(name, refresh)));
  setInterval(refresh, 500);
  refresh();
});
