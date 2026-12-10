// Dashboard charts (Chart.js is loaded from a CDN). All data comes from the server-rendered JSON.
document.addEventListener("DOMContentLoaded", () => {
  const dataNode = document.getElementById("dashboard-data");
  if (!dataNode) return;
  const data = JSON.parse(dataNode.textContent);

  const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  const accent = css("--accent"), brass = css("--brass"), muted = css("--muted"), border = css("--border");

  if (!window.Chart) {
    document.querySelectorAll(".chart-wrap").forEach((box) => {
      box.innerHTML = '<div class="chart-fallback">نمودارها بارگذاری نشدند. صفحه را دوباره باز کنید.</div>';
    });
    return;
  }

  // The page is right to left: time runs from right to left and the value axis sits on the right edge.
  const rtl = true;
  Chart.defaults.locale = "fa-IR";

  Chart.defaults.font.family = css("--font-body");
  Chart.defaults.color = muted;
  const baseOptions = {
    responsive: true,
    maintainAspectRatio: false,
    plugins: { legend: { display: false } },
    scales: {
      x: { grid: { display: false }, reverse: rtl },
      y: { beginAtZero: true, grid: { color: border }, border: { display: false }, position: rtl ? "right" : "left" },
    },
  };
  const draw = (id, config) => {
    const canvas = document.getElementById(id);
    if (canvas) new Chart(canvas, config);
  };

  // Past nights and today are solid; forecast nights are lighter.
  const occ = data.occupancy;
  draw("chart-occupancy", {
    type: "bar",
    data: {
      labels: occ.labels,
      datasets: [{
        data: occ.values,
        borderRadius: 4,
        backgroundColor: occ.values.map((_, i) => (i < occ.today_index ? accent : i === occ.today_index ? brass : accent + "66")),
      }],
    },
    options: {
      ...baseOptions,
      scales: { ...baseOptions.scales, y: { ...baseOptions.scales.y, max: 100, ticks: { callback: (v) => v.toLocaleString("fa-IR") + "٪" } } },
      plugins: { legend: { display: false }, tooltip: { callbacks: { label: (ctx) => `${ctx.parsed.y.toLocaleString("fa-IR")}٪ اشغال` } } },
    },
  });

  draw("chart-flow", {
    type: "bar",
    data: {
      labels: data.flow.labels,
      datasets: [
        { label: "ورود", data: data.flow.arrivals, backgroundColor: accent, borderRadius: 4 },
        { label: "خروج", data: data.flow.departures, backgroundColor: brass, borderRadius: 4 },
      ],
    },
    options: {
      ...baseOptions,
      plugins: { legend: { display: true, position: "bottom", rtl, labels: { boxWidth: 10, boxHeight: 10 } } },
      scales: { ...baseOptions.scales, y: { ...baseOptions.scales.y, ticks: { precision: 0 } } },
    },
  });

  if (data.revenue) {
    const last = data.revenue.values.length - 1;
    draw("chart-revenue", {
      type: "bar",
      data: {
        labels: data.revenue.labels,
        datasets: [{
          data: data.revenue.values,
          borderRadius: 4,
          backgroundColor: data.revenue.values.map((_, i) => (i === last ? brass : accent)),
        }],
      },
      options: baseOptions,
    });
  }
});
