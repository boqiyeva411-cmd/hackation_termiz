function createLineChart(id, rows, key, label, suffix = "", bounds = {}) {
  const canvas = document.getElementById(id);
  if (!canvas || !window.Chart) return null;

  const ctx = canvas.getContext("2d");
  const labels = rows.map((row) => new Date(row.created_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }));
  const values = rows.map((row) => Number(row[key]));
  const gradient = ctx.createLinearGradient(0, 0, 0, 320);
  gradient.addColorStop(0, "rgba(45, 172, 112, .23)");
  gradient.addColorStop(.65, "rgba(45, 172, 112, .055)");
  gradient.addColorStop(1, "rgba(45, 172, 112, 0)");

  return new Chart(canvas, {
    type: "line",
    data: {
      labels,
      datasets: [{
        label,
        data: values,
        borderColor: "#2eac70",
        backgroundColor: gradient,
        borderWidth: 2.4,
        tension: .45,
        fill: true,
        pointRadius: 0,
        pointHoverRadius: 4,
        pointHoverBackgroundColor: "#fff",
        pointHoverBorderColor: "#2eac70",
        pointHoverBorderWidth: 2
      }]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { intersect: false, mode: "index" },
      animation: { duration: 420, easing: "easeOutQuart" },
      plugins: {
        legend: { display: false },
        tooltip: {
          displayColors: false,
          backgroundColor: "rgba(8,27,19,.94)",
          padding: 9,
          callbacks: { label: (ctx) => ` ${label}: ${ctx.parsed.y}${suffix}` }
        }
      },
      scales: {
        y: {
          min: bounds.min, max: bounds.max,
          border: { display: false },
          grid: { color: "rgba(112, 137, 124, .10)" },
          ticks: { color: "#8c9b94", font: { size: 8 }, callback: (value) => `${value}${suffix}` }
        },
        x: {
          border: { display: false }, grid: { display: false },
          ticks: { color: "#97a49e", font: { size: 8 }, maxTicksLimit: 9 }
        }
      }
    }
  });
}

document.addEventListener("DOMContentLoaded", () => {
  const rows = window.AGRO_DATA || [];
  const charts = [
    createLineChart("analyticsSoil", rows, "soil_moisture", "Tuproq namligi", "%", { min: 0, max: 100 }),
    createLineChart("analyticsTemp", rows, "temperature", "Harorat", "°C", { min: 15, max: 40 }),
    createLineChart("analyticsHumidity", rows, "humidity", "Havo namligi", "%", { min: 0, max: 100 })
  ].filter(Boolean);

  const buttons = document.querySelectorAll(".filter-btn[data-range]");
  buttons.forEach((button) => {
    button.addEventListener("click", async () => {
      buttons.forEach((b) => b.classList.remove("active"));
      button.classList.add("active");
      const limit = Number(button.dataset.range || 24);

      try {
        const response = await window.agroFetch(`/api/readings?limit=${limit}`, { method: "GET" });
        if (!response.ok) throw new Error("O‘lchovlarni yuklab bo‘lmadi");
        const updated = await response.json();
        charts.forEach((chart) => {
          const label = chart.data.datasets[0].label;
          const key = label === "Tuproq namligi" ? "soil_moisture" : label === "Harorat" ? "temperature" : "humidity";
          chart.data.labels = updated.map((row) => new Date(row.created_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }));
          chart.data.datasets[0].data = updated.map((row) => Number(row[key]));
          chart.update();
        });
        window.showToast?.("Tahlil yangilandi", `${limit} ta o‘lchov yuklandi.`, "info");
      } catch (_) {
        window.showToast?.("Tahlil xatosi", "Ma’lumotlarni yangilab bo‘lmadi.", "danger");
      }
    });
  });
});
