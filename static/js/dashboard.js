/**
 * AgroAIoT — Live Telemetry, Chart.js, AI Agronomist, Demo Stress-Test & Camera
 */
(function () {
  "use strict";

  let moistureChart = null;
  let lastSensorStatus = document.getElementById("soilMoistureStatus")?.dataset?.status || null;
  let liveHistory = Array.isArray(window.AGRO_DATA) ? [...window.AGRO_DATA] : [];
  let isDemoActive = false;
  let cameraStream = null;

  /* --------------------------------------------------------------------------
     1. Helpers
     -------------------------------------------------------------------------- */
  function escapeHtml(value) {
    return String(value ?? "").replace(/[&<>"']/g, (char) => ({
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      '"': "&quot;",
      "'": "&#039;"
    }[char]));
  }

  function refreshIcons(root = document) {
    if (window.lucide) {
      window.lucide.createIcons({
        root,
        attrs: { "stroke-width": 1.9 }
      });
    }
  }

  function formatMetric(value, decimals = 1) {
    if (value === null || value === undefined || value === "" || Number.isNaN(Number(value))) {
      return "--";
    }
    const num = Number(value);
    return decimals === 0 ? String(Math.round(num)) : num.toFixed(decimals);
  }

  function formatTimeLabel(rawTimestamp) {
    if (!rawTimestamp) return "--:--";
    const parsed = new Date(rawTimestamp);
    if (Number.isNaN(parsed.getTime())) {
      const match = String(rawTimestamp).match(/(\d{2}:\d{2})/);
      return match ? match[1] : String(rawTimestamp).slice(-5);
    }
    return parsed.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  }

  function uzStatus(status) {
    const key = String(status || "NORMAL").toUpperCase();
    return {
      DRY: "QURUQ",
      NORMAL: "ME’YORIDA",
      WET: "NAM"
    }[key] || key;
  }

  /* --------------------------------------------------------------------------
     2. Soil Moisture Trend Chart (Chart.js)
     -------------------------------------------------------------------------- */
  function buildChartData(rows) {
    const safeRows = Array.isArray(rows) ? rows : [];
    return {
      labels: safeRows.map((row) => formatTimeLabel(row.created_at)),
      values: safeRows.map((row) => Number(row.soil_moisture) || 0)
    };
  }

  function createMoistureChart(rows) {
    const canvas = document.getElementById("moistureChart");
    const wrap = document.getElementById("moistureChartWrap");
    if (!canvas || !window.Chart) return;

    const ctx = canvas.getContext("2d");
    const chartData = buildChartData(rows);

    const gradient = ctx.createLinearGradient(0, 0, 0, 270);
    gradient.addColorStop(0, "rgba(31, 143, 93, 0.28)");
    gradient.addColorStop(0.75, "rgba(31, 143, 93, 0.05)");
    gradient.addColorStop(1, "rgba(31, 143, 93, 0)");

    moistureChart = new Chart(canvas, {
      type: "line",
      data: {
        labels: chartData.labels,
        datasets: [
          {
            label: "Tuproq namligi",
            data: chartData.values,
            borderColor: "#1f8f5d",
            backgroundColor: gradient,
            borderWidth: 2.5,
            tension: 0.42,
            fill: true,
            pointRadius: 0,
            pointHoverRadius: 5,
            pointHoverBackgroundColor: "#ffffff",
            pointHoverBorderColor: "#1f8f5d",
            pointHoverBorderWidth: 2.5
          }
        ]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: { intersect: false, mode: "index" },
        animation: { duration: 400, easing: "easeOutQuart" },
        plugins: {
          legend: { display: false },
          tooltip: {
            displayColors: false,
            backgroundColor: "rgba(9, 31, 23, 0.95)",
            padding: 11,
            titleFont: { family: "JetBrains Mono, monospace", size: 11 },
            bodyFont: { family: "Plus Jakarta Sans, sans-serif", size: 13, weight: "600" },
            callbacks: {
              label: (context) => `Tuproq namligi: ${context.parsed.y}%`
            }
          }
        },
        scales: {
          y: {
            min: 0,
            max: 100,
            border: { display: false },
            grid: { color: "rgba(112, 137, 124, 0.12)" },
            ticks: {
              color: "#6e8279",
              font: { family: "JetBrains Mono, monospace", size: 11 },
              callback: (val) => `${val}%`
            }
          },
          x: {
            border: { display: false },
            grid: { display: false },
            ticks: {
              color: "#7c8f86",
              maxTicksLimit: 7,
              font: { family: "JetBrains Mono, monospace", size: 11 }
            }
          }
        }
      }
    });

    wrap?.classList.remove("chart-loading");
  }

  function updateChart(rows) {
    if (!moistureChart) {
      createMoistureChart(rows);
      return;
    }
    const data = buildChartData(rows);
    moistureChart.data.labels = data.labels;
    moistureChart.data.datasets[0].data = data.values;
    moistureChart.update("none");
  }

  /* --------------------------------------------------------------------------
     3. KPI Metrics, Condition Gauge, Weather & Disease Forecast Updaters
     -------------------------------------------------------------------------- */
  function setMetric(elementId, value, suffix, decimals = 1) {
    const element = document.getElementById(elementId);
    if (!element) return;
    element.innerHTML = `${formatMetric(value, decimals)}<small>${suffix}</small>`;
  }

  function updateCondition(reading) {
    const value = Number(reading.soil_moisture) || 0;
    const status = String(reading.status || "NORMAL").toLowerCase();
    const ring = document.getElementById("conditionRing");
    const statusBadge = document.getElementById("soilMoistureStatus");
    const valueElement = document.getElementById("conditionValue");

    if (ring) {
      ring.classList.remove("dry", "normal", "wet");
      ring.classList.add(status);
      const percent = Math.max(4, Math.min(100, value));
      const fill = status === "dry" ? "#df4d5a" : status === "wet" ? "#3b7be3" : "#269f66";
      const rest = status === "dry" ? "#fae4e6" : status === "wet" ? "#e3eaf5" : "#e4eee8";
      ring.style.background = `conic-gradient(${fill} 0 ${percent}%, ${rest} ${percent}% 100%)`;
    }

    if (valueElement) {
      valueElement.textContent = `${formatMetric(value)}%`;
    }

    if (statusBadge) {
      statusBadge.textContent = uzStatus(reading.status);
      statusBadge.dataset.status = String(reading.status || "NORMAL").toUpperCase();
      statusBadge.className = `status-pill ${status}`;
    }
  }

  function updateWeather(weather) {
    if (!weather) return;

    const temperature = document.getElementById("weatherTemperature");
    const condition = document.getElementById("weatherCondition");
    const radiation = document.getElementById("weatherRadiation");
    const cloud = document.getElementById("weatherCloud");
    const weatherSource = document.getElementById("weatherSource");

    if (temperature) {
      temperature.innerHTML = `${formatMetric(weather.temperature_2m)}<small>°C</small>`;
    }
    if (condition) {
      condition.textContent = weather.description || "Ma’lumot yo‘q";
    }
    if (radiation) {
      radiation.textContent =
        weather.shortwave_radiation == null ? "--" : `${formatMetric(weather.shortwave_radiation)} W/m²`;
    }
    if (cloud) {
      cloud.textContent = weather.cloud_cover == null ? "--" : `${formatMetric(weather.cloud_cover)}%`;
    }
    if (weatherSource) {
      weatherSource.textContent = weather.source === "open-meteo" ? "Open-Meteo Live" : "Standart rejim";
    }
  }

  function updateDiseaseRisk(risk, forecast) {
    if (!risk) return;

    const percent = document.getElementById("diseaseRiskPercent");
    const title = document.getElementById("diseaseRiskTitle");
    const recommendation = document.getElementById("diseaseRiskRecommendation");
    const daysContainer = document.getElementById("riskDays");

    if (percent) percent.textContent = `${risk.risk_percent ?? 0}%`;
    if (title) title.textContent = risk.title || "Kasallik xavfi";
    if (recommendation) recommendation.textContent = risk.recommendation || "";

    if (daysContainer && Array.isArray(forecast)) {
      daysContainer.innerHTML = forecast
        .map(
          (day) => `
          <div class="risk-day">
            <span>${escapeHtml(day.day)}</span>
            <strong class="mono-num">${escapeHtml(day.percent)}%</strong>
            <small>${escapeHtml(day.label)}</small>
          </div>`
        )
        .join("");
    }
  }

  function updateDashboard(reading, history, weather, risk, forecast) {
    if (!reading) return;

    setMetric("soilMoistureValue", reading.soil_moisture, "%", 1);
    setMetric("temperatureValue", reading.air_temp ?? reading.temperature, "°C", 1);
    setMetric("humidityValue", reading.air_humidity ?? reading.humidity, "%", 1);
    setMetric("waterLevelValue", reading.water_level, "%", 0);
    setMetric("soilTemperatureValue", reading.soil_temp ?? reading.soil_temperature, "°C", 1);
    setMetric("lightValue", reading.light, " lx", 0);

    updateCondition(reading);
    updateWeather(weather);
    updateDiseaseRisk(risk, forecast);

    const lastUpdate = document.getElementById("lastUpdate");
    if (lastUpdate) {
      lastUpdate.textContent = reading.created_at || new Date().toLocaleTimeString();
    }

    const nextStatus = String(reading.status || "NORMAL").toUpperCase();
    if (lastSensorStatus && nextStatus !== lastSensorStatus && ["DRY", "WET"].includes(nextStatus)) {
      const type = nextStatus === "DRY" ? "danger" : "warning";
      const title = nextStatus === "DRY" ? "Tuproq namligi juda past!" : "Tuproq namligi me’yordan yuqori";
      const message = `SM-001 datchigi: namlik ${formatMetric(reading.soil_moisture)}%.`;
      window.showToast?.(title, message, type);
    } else if (lastSensorStatus && nextStatus === "NORMAL" && ["DRY", "WET"].includes(lastSensorStatus)) {
      window.showToast?.(
        "Datchik holati me’yorida",
        `Tuproq namligi ${formatMetric(reading.soil_moisture)}% ga qaytdi.`,
        "info"
      );
    }
    lastSensorStatus = nextStatus;

    const liveReading = {
      ...reading,
      created_at: reading.created_at || new Date().toISOString()
    };
    const baseHistory = liveHistory.length ? liveHistory : Array.isArray(history) ? history : [];
    liveHistory = [...baseHistory, liveReading].slice(-24);
    updateChart(liveHistory);
  }

  /* --------------------------------------------------------------------------
     4. Live Polling & AI Agronomist Refresh
     -------------------------------------------------------------------------- */
  async function pollMonitoring(force = false) {
    if (isDemoActive && !force) return;

    try {
      const response = await window.agroFetch("/api/monitoring", { method: "GET" });
      if (!response.ok) throw new Error("Kuzatuv so‘rovi bajarilmadi");
      const payload = await response.json();
      updateDashboard(
        payload.latest,
        payload.history,
        payload.weather,
        payload.disease_risk,
        payload.disease_forecast
      );
    } catch (_) {
      window.showToast?.(
        "Telemetriya uzildi",
        "Datchik va ob-havo ma’lumotlarini yangilashda xatolik yuz berdi.",
        "warning"
      );
    }
  }

  async function refreshAI() {
    const button = document.getElementById("refreshAi");
    const result = document.getElementById("aiResult");
    if (!button || !result) return;

    button.disabled = true;
    button.innerHTML = `<span data-lucide="loader-circle"></span><span>Tahlil qilinmoqda…</span>`;
    refreshIcons(button);

    result.classList.add("is-loading");
    result.innerHTML = `<p class="ai-text">Datchik ko‘rsatkichlari va mikroiqlim konteksti AI tomonidan tahlil qilinmoqda…</p>`;

    try {
      const monitoringResponse = await window.agroFetch("/api/monitoring", { method: "GET" });
      if (!monitoringResponse.ok) throw new Error("Joriy sensor ma’lumotlarini olish imkoni bo‘lmadi");
      const monitoring = await monitoringResponse.json();

      const response = await window.agroFetch("/api/ai", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(monitoring.latest || {})
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.message || "AI xatosi");

      const safeText = escapeHtml(data.recommendation);
      const sourceLabel =
        data.source === "gemini"
          ? "Gemini AI"
          : data.source === "setup"
          ? "Ekin tanlanmagan"
          : "Lokal tahlil";

      result.innerHTML = `<p class="ai-text">${safeText}</p><span class="source-badge">${sourceLabel}</span>`;
      window.showToast?.(
        "AI tavsiyasi yangilandi",
        data.source === "gemini" ? "Gemini AI tahlili tayyor." : "Lokal agronomik qoidalar qo‘llanildi.",
        "info"
      );
    } catch (_) {
      result.innerHTML = `<p class="ai-text">AI xizmati vaqtincha javob bermadi. Birozdan so‘ng qayta urinib ko‘ring.</p>`;
      window.showToast?.("AI xatosi", "Tavsiya olishda xatolik yuz berdi.", "danger");
    } finally {
      result.classList.remove("is-loading");
      button.disabled = false;
      button.innerHTML = `<span data-lucide="sparkles"></span><span>AI’ni yangilash</span>`;
      refreshIcons(button);
    }
  }

  /* --------------------------------------------------------------------------
     5. Demo Stress-Test & Greenhouse Live Camera
     -------------------------------------------------------------------------- */
  function initDemoControls() {
    const simulate = document.getElementById("simulateDanger");
    const resetDemo = document.getElementById("resetDemo");
    const demoStatus = document.getElementById("demoStatus");
    if (!simulate) return;

    simulate.addEventListener("click", async () => {
      simulate.disabled = true;
      simulate.innerHTML = `<span data-lucide="loader-circle"></span><span>Simulyatsiya...</span>`;
      refreshIcons(simulate);

      try {
        const response = await window.agroFetch("/api/demo-danger", { method: "POST" });
        const payload = await response.json();
        if (!response.ok) throw new Error(payload.message || "Demo xatosi");

        isDemoActive = true;
        updateDashboard(payload.latest, liveHistory, payload.weather, payload.disease_risk, payload.disease_forecast);

        if (demoStatus) {
          demoStatus.textContent = "Demo xavfli ko‘rsatkichlar faol (bazaga yozilmaydi).";
        }
        if (resetDemo) resetDemo.hidden = false;

        window.showToast?.(
          "Demo stress-test faol",
          "Xavfli mikroiqlim holati vaqtincha simulyatsiya qilindi.",
          "warning"
        );
      } catch (_) {
        window.showToast?.("Demo ishlamadi", "Simulyatsiya so‘rovida xatolik yuz berdi.", "danger");
      } finally {
        simulate.disabled = false;
        simulate.innerHTML = `<span data-lucide="flask-conical"></span><span>Xavfli holatni sinash</span>`;
        refreshIcons(simulate);
      }
    });

    resetDemo?.addEventListener("click", async () => {
      isDemoActive = false;
      resetDemo.hidden = true;
      if (demoStatus) demoStatus.textContent = "Real telemetriya qayta tiklanmoqda…";
      await pollMonitoring(true);
      if (demoStatus) demoStatus.textContent = "Real datchik / hududiy ko‘rsatkichlar tiklandi.";
    });
  }

  function initCameraControls() {
    const video = document.getElementById("greenhouseVideo");
    const placeholder = document.getElementById("cameraPlaceholder");
    const status = document.getElementById("cameraStatus");
    const startBtn = document.getElementById("startCamera");
    const stopBtn = document.getElementById("stopCamera");
    if (!video || !startBtn || !stopBtn) return;

    const stopStream = () => {
      if (cameraStream) {
        cameraStream.getTracks().forEach((track) => track.stop());
        cameraStream = null;
      }
      video.srcObject = null;
      placeholder?.classList.remove("hidden");
      if (status) status.textContent = "Kamera o‘chirilgan";
      startBtn.disabled = false;
      stopBtn.disabled = true;
    };

    startBtn.addEventListener("click", async () => {
      if (!navigator.mediaDevices?.getUserMedia) {
        if (status) status.textContent = "Brauzer kamerani qo‘llab-quvvatlamaydi";
        window.showToast?.("Kamera mavjud emas", "Qurilmada kamera API topilmadi.", "warning");
        return;
      }

      try {
        cameraStream = await navigator.mediaDevices.getUserMedia({
          video: { facingMode: "environment" },
          audio: false
        });
        video.srcObject = cameraStream;
        placeholder?.classList.add("hidden");
        if (status) status.textContent = "Kamera faol (jonli oqim)";
        startBtn.disabled = true;
        stopBtn.disabled = false;
      } catch (_) {
        if (status) status.textContent = "Kamera ruxsati berilmadi yoki band";
        window.showToast?.(
          "Kamera ishga tushmadi",
          "Brauzer manzil satridan kamera ruxsatini tekshiring.",
          "warning"
        );
      }
    });

    stopBtn.addEventListener("click", stopStream);
    window.addEventListener("beforeunload", stopStream);
  }

  /* --------------------------------------------------------------------------
     6. Bootstrap
     -------------------------------------------------------------------------- */
  document.addEventListener("DOMContentLoaded", () => {
    createMoistureChart(window.AGRO_DATA || []);
    document.getElementById("refreshAi")?.addEventListener("click", refreshAI);

    initDemoControls();
    initCameraControls();

    window.setTimeout(() => pollMonitoring(false), 1200);
    window.setInterval(() => pollMonitoring(false), 10_000);
  });
})();