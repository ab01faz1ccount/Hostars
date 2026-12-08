// Room overview: clicking a card opens a side drawer filled from the card's data attributes.
document.addEventListener("DOMContentLoaded", () => {
  const drawer = document.getElementById("room-drawer");
  if (!drawer) return;

  const backdrop = document.getElementById("drawer-backdrop");
  const $ = (id) => document.getElementById(id);
  let lastCard = null;

  const setRow = (rowId, valueId, text) => {
    $(rowId).hidden = !text;
    $(valueId).textContent = text || "";
  };

  const open = (card) => {
    const d = card.dataset;
    lastCard = card;
    $("drawer-title").textContent = `Room ${d.number}`;
    $("drawer-type").textContent = d.type;
    const status = $("drawer-status");
    status.textContent = d.status;
    status.className = `badge status-${d.state}`;
    $("drawer-capacity").textContent = `${d.capacity} guest${d.capacity === "1" ? "" : "s"}`;
    $("drawer-price").textContent = d.price;
    setRow("drawer-guest-row", "drawer-guest", d.guest);
    setRow("drawer-stay-row", "drawer-stay", d.guest ? `${d.checkin} to ${d.checkout}` : "");
    $("drawer-open").href = d.url;
    const edit = $("drawer-edit");
    edit.hidden = !d.editUrl;
    if (d.editUrl) edit.href = d.editUrl;

    drawer.classList.add("open");
    backdrop.classList.add("open");
    drawer.setAttribute("aria-hidden", "false");
    $("drawer-close").focus();
  };

  const close = () => {
    drawer.classList.remove("open");
    backdrop.classList.remove("open");
    drawer.setAttribute("aria-hidden", "true");
    if (lastCard) lastCard.focus();
  };

  document.querySelectorAll(".room-card").forEach((card) => card.addEventListener("click", () => open(card)));
  $("drawer-close").addEventListener("click", close);
  backdrop.addEventListener("click", close);
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && drawer.classList.contains("open")) close();
  });
});
