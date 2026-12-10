// Shared behaviour: icons, mobile sidebar, auto-submitting filters.
document.addEventListener("DOMContentLoaded", () => {
  if (window.lucide) window.lucide.createIcons();

  // Jalali date picker for every input marked with data-jdp (see accounts/fields.py).
  if (window.jalaliDatepicker) {
    window.jalaliDatepicker.startWatch({ persianDigits: true, zIndex: 100 });
  }

  const sidebar = document.getElementById("sidebar");
  const backdrop = document.getElementById("sidebar-backdrop");
  const toggle = document.getElementById("menu-toggle");
  const setSidebar = (open) => {
    sidebar.classList.toggle("open", open);
    backdrop.classList.toggle("open", open);
  };
  if (toggle) toggle.addEventListener("click", () => setSidebar(!sidebar.classList.contains("open")));
  if (backdrop) backdrop.addEventListener("click", () => setSidebar(false));

  // Stacked-card tables on small screens: copy each column header onto its cells.
  document.querySelectorAll("table.table-stack").forEach((table) => {
    const labels = [...table.querySelectorAll("thead th")].map((th) => th.textContent.trim());
    table.querySelectorAll("tbody tr").forEach((row) => {
      [...row.children].forEach((cell, index) => {
        if (cell.colSpan !== 1) return;
        cell.dataset.label = labels[index] || "";
        // One wrapper element keeps a cell's text, badges and line breaks together next to its label.
        const wrapper = document.createElement("span");
        wrapper.className = "cell-value";
        wrapper.append(...cell.childNodes);
        cell.append(wrapper);
      });
    });
  });

  // Let people dismiss flash messages.
  document.querySelectorAll(".messages .message").forEach((message) => {
    const close = document.createElement("button");
    close.type = "button";
    close.className = "message-close";
    close.setAttribute("aria-label", message.parentElement.dataset.dismissLabel || "Dismiss message");
    close.textContent = "×";
    close.addEventListener("click", () => message.remove());
    message.append(close);
  });

  document.querySelectorAll("form[data-confirm]").forEach((form) => {
    form.addEventListener("submit", (event) => {
      if (!window.confirm(form.dataset.confirm)) event.preventDefault();
    });
  });

  document.querySelectorAll("[data-autosubmit]").forEach((el) => {
    el.addEventListener("change", () => el.form.submit());
  });
});
