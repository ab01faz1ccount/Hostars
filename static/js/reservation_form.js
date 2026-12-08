// Live price estimate. The server recalculates the total on save; this is only a preview.
document.addEventListener("DOMContentLoaded", () => {
  const dataNode = document.getElementById("room-data");
  const summary = document.getElementById("price-summary");
  if (!dataNode || !summary) return;

  const rooms = JSON.parse(dataNode.textContent);
  const field = (name) => document.getElementById(`id_${name}`);
  const room = field("room"), checkIn = field("check_in"), checkOut = field("check_out"), guests = field("guests_count");

  const render = () => {
    const info = rooms[room.value];
    const nights = (new Date(checkOut.value) - new Date(checkIn.value)) / 86400000;
    if (!info || !checkIn.value || !checkOut.value || !(nights > 0)) {
      summary.innerHTML = '<span class="muted">Choose a room and dates to see the price.</span>';
      return;
    }
    const total = (parseFloat(info.price) * nights).toFixed(2);
    let html = `<strong>${total}</strong> <span class="muted">for ${nights} night${nights === 1 ? "" : "s"} at ${info.price}/night</span>`;
    if (parseInt(guests.value, 10) > info.capacity) {
      html += `<span class="warn">This room holds at most ${info.capacity} guest${info.capacity === 1 ? "" : "s"}.</span>`;
    }
    summary.innerHTML = html;
  };

  [room, checkIn, checkOut, guests].forEach((el) => el.addEventListener("input", render));
  render();
});
