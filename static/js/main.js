/**
 * AgroAIoT — Global UI, Telemetry Fetch, Geolocation & Navigation Controller
 */
(function () {
  "use strict";

  const csrfToken = document.querySelector('meta[name="csrf-token"]')?.getAttribute("content") || "";
  const body = document.body;
  let activeAvatarUrl = null;

  /* --------------------------------------------------------------------------
     1. Utilities & Icons
     -------------------------------------------------------------------------- */
  function refreshIcons(root = document) {
    if (window.lucide) {
      window.lucide.createIcons({
        root,
        attrs: { "stroke-width": 1.9 }
      });
    }
  }

  function escapeHtml(value) {
    return String(value).replace(/[&<>"']/g, (char) => ({
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      '"': "&quot;",
      "'": "&#039;"
    }[char]));
  }

  /* --------------------------------------------------------------------------
     2. CSRF-Protected Fetch Wrapper
     -------------------------------------------------------------------------- */
  window.agroFetch = async function (url, options = {}) {
    const headers = new Headers(options.headers || {});
    if (csrfToken && !headers.has("X-CSRFToken")) {
      headers.set("X-CSRFToken", csrfToken);
    }
    return fetch(url, { ...options, headers });
  };

  /* --------------------------------------------------------------------------
     3. Smart Throttled Toast Notifications
     -------------------------------------------------------------------------- */
  window.showToast = function (title, message, type = "info") {
    const container = document.getElementById("toastContainer");
    if (!container) return;

    const frequency = body?.dataset?.notificationFrequency || "immediate";
    if (frequency === "off") return;

    const storageKey = `agro-toast:${type}:${title}:${message}`;
    const intervalMap = {
      immediate: 0,
      "5m": 5 * 60_000,
      "15m": 15 * 60_000,
      "1h": 60 * 60_000
    };
    const interval = intervalMap[frequency] ?? 0;
    const now = Date.now();
    const previous = Number(sessionStorage.getItem(storageKey) || 0);

    if (interval && now - previous < interval) return;
    sessionStorage.setItem(storageKey, String(now));

    const toast = document.createElement("div");
    const variantClass = type === "danger" ? "danger" : type === "warning" ? "warning" : "";
    const iconName = type === "danger" ? "triangle-alert" : type === "warning" ? "alert-triangle" : "info";

    toast.className = `toast ${variantClass}`.trim();
    toast.setAttribute("role", "status");
    toast.innerHTML = `
      <span class="toast-icon" data-lucide="${iconName}"></span>
      <div class="toast-copy">
        <strong>${escapeHtml(title)}</strong>
        <span>${escapeHtml(message)}</span>
      </div>
      <button type="button" class="toast-close" aria-label="Yopish">
        <span data-lucide="x"></span>
      </button>
    `;

    const dismiss = () => {
      toast.style.opacity = "0";
      toast.style.transform = "translateY(8px)";
      toast.style.transition = "opacity 0.2s ease, transform 0.2s ease";
      window.setTimeout(() => toast.remove(), 210);
    };

    toast.querySelector(".toast-close")?.addEventListener("click", dismiss);
    container.appendChild(toast);
    refreshIcons(toast);

    window.setTimeout(dismiss, 6500);
  };

  /* --------------------------------------------------------------------------
     4. Geolocation (Auth Forms & Authenticated Sync)
     -------------------------------------------------------------------------- */
  function fallbackCoordinates() {
    return {
      latitude: Number(body?.dataset?.fallbackLat || 41.2995),
      longitude: Number(body?.dataset?.fallbackLon || 69.2401),
      label: body?.dataset?.fallbackLocation || "Toshkent"
    };
  }

  function setGeoFields(form, latitude, longitude) {
    const latInput = form.querySelector("[data-geo-latitude]");
    const lonInput = form.querySelector("[data-geo-longitude]");
    if (latInput) latInput.value = Number(latitude).toFixed(6);
    if (lonInput) lonInput.value = Number(longitude).toFixed(6);
  }

  function setGeoStatus(form, text, state = "pending") {
    const status = form.querySelector("[data-geo-status]");
    if (!status) return;
    status.dataset.state = state;
    const textNode = status.querySelector("span:last-child");
    if (textNode) textNode.textContent = text;
  }

  function requestBrowserLocation(form) {
    const fallback = fallbackCoordinates();
    setGeoFields(form, fallback.latitude, fallback.longitude);

    if (!navigator.geolocation) {
      setGeoStatus(form, `Geolokatsiya mavjud emas. Standart hudud: ${fallback.label}`, "fallback");
      return;
    }

    setGeoStatus(form, "Hududiy ob-havo lokatsiyasi aniqlanmoqda…", "pending");

    navigator.geolocation.getCurrentPosition(
      (position) => {
        setGeoFields(form, position.coords.latitude, position.coords.longitude);
        setGeoStatus(form, "Lokatsiya muvaffaqiyatli aniqlandi.", "success");
      },
      () => {
        setGeoFields(form, fallback.latitude, fallback.longitude);
        setGeoStatus(form, `Standart hudud ishlatiladi: ${fallback.label}`, "fallback");
      },
      { enableHighAccuracy: false, timeout: 4000, maximumAge: 300000 }
    );
  }

  function initAuthGeolocation() {
    document.querySelectorAll("form[data-geolocation-form]").forEach((form) => {
      requestBrowserLocation(form);
    });
  }

  function syncAuthenticatedLocation() {
    if (!body?.classList.contains("app-page")) return;
    if (!navigator.geolocation) return;
    if (sessionStorage.getItem("agro-location-synced") === "1") return;

    navigator.geolocation.getCurrentPosition(
      async (position) => {
        try {
          const response = await window.agroFetch("/api/location", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              latitude: position.coords.latitude,
              longitude: position.coords.longitude
            })
          });
          if (response.ok) {
            sessionStorage.setItem("agro-location-synced", "1");
          }
        } catch (_) {
          // Profile fallback coordinates remain active
        }
      },
      () => {
        sessionStorage.setItem("agro-location-synced", "1");
      },
      { enableHighAccuracy: false, timeout: 5000, maximumAge: 300000 }
    );
  }

  /* --------------------------------------------------------------------------
     5. Navigation: App Sidebar, Public Mobile Menu & Profile Dropdown
     -------------------------------------------------------------------------- */
  function initSidebar() {
    const toggle = document.querySelector("[data-sidebar-toggle]");
    const closeBtn = document.querySelector("[data-sidebar-close]");
    const sidebar = document.querySelector("[data-sidebar]");
    const overlay = document.querySelector("[data-sidebar-overlay]");
    if (!sidebar) return;

    const close = () => {
      sidebar.classList.remove("is-open");
      overlay?.classList.remove("is-visible");
      toggle?.setAttribute("aria-expanded", "false");
      body.style.overflow = "";
    };

    const open = () => {
      sidebar.classList.add("is-open");
      overlay?.classList.add("is-visible");
      toggle?.setAttribute("aria-expanded", "true");
      body.style.overflow = "hidden";
    };

    toggle?.addEventListener("click", () => {
      sidebar.classList.contains("is-open") ? close() : open();
    });

    closeBtn?.addEventListener("click", close);
    overlay?.addEventListener("click", close);
    sidebar.querySelectorAll(".nav-item").forEach((link) => link.addEventListener("click", close));

    window.addEventListener("resize", () => {
      if (window.innerWidth > 820) close();
    });

    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && sidebar.classList.contains("is-open")) {
        close();
      }
    });
  }

  function initPublicNav() {
    const toggle = document.querySelector("[data-public-nav-toggle]");
    const nav = document.getElementById("publicMainNav");
    if (!toggle || !nav) return;

    const close = () => {
      nav.classList.remove("is-open");
      toggle.setAttribute("aria-expanded", "false");
    };

    toggle.addEventListener("click", (event) => {
      event.stopPropagation();
      const isOpen = nav.classList.toggle("is-open");
      toggle.setAttribute("aria-expanded", String(isOpen));
    });

    nav.querySelectorAll("a").forEach((link) => link.addEventListener("click", close));

    document.addEventListener("click", (event) => {
      if (!nav.contains(event.target) && !toggle.contains(event.target)) {
        close();
      }
    });

    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape") close();
    });
  }

  function initProfileMenu() {
    const widget = document.querySelector("[data-profile-widget]");
    const toggle = document.querySelector("[data-profile-toggle]");
    const menu = document.querySelector("[data-profile-menu]");
    if (!widget || !toggle || !menu) return;

    const close = () => {
      menu.classList.remove("is-open");
      toggle.setAttribute("aria-expanded", "false");
    };

    toggle.addEventListener("click", (event) => {
      event.stopPropagation();
      const isOpen = menu.classList.toggle("is-open");
      toggle.setAttribute("aria-expanded", String(isOpen));
    });

    document.addEventListener("click", (event) => {
      if (!widget.contains(event.target)) close();
    });

    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape") close();
    });
  }

  /* --------------------------------------------------------------------------
     6. Forms, Password Toggles, Flash Alerts & Settings Interactions
     -------------------------------------------------------------------------- */
  function initFlashMessages() {
    document.querySelectorAll("[data-dismiss-flash]").forEach((button) => {
      button.addEventListener("click", () => button.closest(".flash-message")?.remove());
    });

    window.setTimeout(() => {
      document.querySelectorAll(".flash-message").forEach((el) => {
        el.style.opacity = "0";
        el.style.transform = "translateY(-6px)";
        el.style.transition = "opacity 0.2s ease, transform 0.2s ease";
        window.setTimeout(() => el.remove(), 210);
      });
    }, 9000);
  }

  function initPasswordToggles() {
    document.querySelectorAll("[data-password-toggle]").forEach((button) => {
      button.addEventListener("click", () => {
        const input = document.getElementById(button.dataset.target);
        if (!input) return;

        const isVisible = input.type === "text";
        input.type = isVisible ? "password" : "text";
        button.setAttribute("aria-label", isVisible ? "Parolni ko‘rsatish" : "Parolni yashirish");
        button.innerHTML = `<span data-lucide="${isVisible ? "eye" : "eye-off"}"></span>`;
        refreshIcons(button);
      });
    });
  }

  function initFormSubmitStates() {
    document.querySelectorAll("form").forEach((form) => {
      form.addEventListener("submit", () => {
        const submitBtn = form.querySelector('button[type="submit"]');
        if (!submitBtn || submitBtn.disabled) return;

        window.setTimeout(() => {
          submitBtn.disabled = true;
          submitBtn.style.opacity = "0.75";
        }, 0);
      });
    });
  }

  function initSettingsTabs() {
    const tabs = document.querySelectorAll("[data-settings-tab]");
    const panels = document.querySelectorAll("[data-settings-panel]");
    if (!tabs.length || !panels.length) return;

    const activate = (name, updateHash = true) => {
      tabs.forEach((tab) => tab.classList.toggle("active", tab.dataset.settingsTab === name));
      panels.forEach((panel) => {
        panel.hidden = panel.dataset.settingsPanel !== name;
      });
      if (updateHash) history.replaceState(null, "", `#${name}`);
    };

    tabs.forEach((tab) => tab.addEventListener("click", () => activate(tab.dataset.settingsTab)));

    const initialHash = window.location.hash.replace("#", "");
    activate(["profile", "security", "system"].includes(initialHash) ? initialHash : "profile", false);

    window.addEventListener("hashchange", () => {
      const hash = window.location.hash.replace("#", "");
      if (["profile", "security", "system"].includes(hash)) activate(hash, false);
    });
  }

  function initAvatarPreview() {
    const input = document.querySelector("[data-avatar-input]");
    const preview = document.getElementById("avatarPreview");
    if (!input || !preview) return;

    input.addEventListener("change", () => {
      const file = input.files?.[0];
      if (!file || !file.type.startsWith("image/")) return;

      if (activeAvatarUrl) URL.revokeObjectURL(activeAvatarUrl);
      activeAvatarUrl = URL.createObjectURL(file);

      if (preview.tagName === "IMG") {
        preview.src = activeAvatarUrl;
      } else {
        const img = document.createElement("img");
        img.id = "avatarPreview";
        img.alt = "Profil rasmi ko‘rinishi";
        img.className = "avatar avatar-xl";
        img.src = activeAvatarUrl;
        preview.replaceWith(img);
      }
    });
  }

  function initNotificationOptions() {
    document.querySelectorAll(".notification-option input").forEach((input) => {
      input.addEventListener("change", () => {
        document.querySelectorAll(".notification-option").forEach((card) => card.classList.remove("selected"));
        input.closest(".notification-option")?.classList.add("selected");
      });
    });
  }

  function initTwoFactorSetup() {
    const toggle = document.getElementById("twoFactorToggle");
    const panel = document.getElementById("twoFactorSetup");
    if (!toggle || !panel) return;

    const configured = Boolean(window.SETTINGS_2FA_SECRET_READY);
    const refresh = () => {
      panel.hidden = !(toggle.checked || configured);
    };
    toggle.addEventListener("change", refresh);
    refresh();
  }

  /* --------------------------------------------------------------------------
     7. Bootstrap
     -------------------------------------------------------------------------- */
  document.addEventListener("DOMContentLoaded", () => {
    refreshIcons();
    initAuthGeolocation();
    syncAuthenticatedLocation();
    initSidebar();
    initPublicNav();
    initProfileMenu();
    initFlashMessages();
    initPasswordToggles();
    initFormSubmitStates();
    initSettingsTabs();
    initAvatarPreview();
    initNotificationOptions();
    initTwoFactorSetup();
  });
})();