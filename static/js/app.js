// Shared behaviour: icons, mobile sidebar, auto-submitting filters.
document.addEventListener("DOMContentLoaded", () => {
  if (window.lucide) window.lucide.createIcons();

  const sidebar = document.getElementById("sidebar");
  const backdrop = document.getElementById("sidebar-backdrop");
  const toggle = document.getElementById("menu-toggle");
  const setSidebar = (open) => {
    sidebar.classList.toggle("open", open);
    backdrop.classList.toggle("open", open);
  };
  if (toggle) toggle.addEventListener("click", () => setSidebar(!sidebar.classList.contains("open")));
  if (backdrop) backdrop.addEventListener("click", () => setSidebar(false));

  document.querySelectorAll("form[data-confirm]").forEach((form) => {
    form.addEventListener("submit", (event) => {
      if (!window.confirm(form.dataset.confirm)) event.preventDefault();
    });
  });

  document.querySelectorAll("[data-autosubmit]").forEach((el) => {
    el.addEventListener("change", () => el.form.submit());
  });
});
