(() => {
  // 1. Order per-item pricing helpers
  const uniformInput = document.getElementById("uniform-price-input");
  const uniformBtn = document.getElementById("apply-uniform-price-btn");
  const itemInputs = Array.from(document.querySelectorAll(".item-selling-input"));
  const liveTotalEl = document.getElementById("order-live-total");
  const liveProfitEl = document.getElementById("order-live-profit");

  function formatEuros(val) {
    if (Number.isInteger(val)) return `${val} €`;
    return `${val.toFixed(2).replace(".", ",")} €`;
  }

  function recalcOrderTotals() {
    if (!liveTotalEl || itemInputs.length === 0) return;
    let total = 0;
    for (const inp of itemInputs) {
      const unit = parseFloat((inp.value || "0").replace(",", ".")) || 0;
      const qty = parseInt(inp.dataset.qty || "1", 10) || 1;
      total += unit * qty;
    }
    liveTotalEl.textContent = formatEuros(Math.round(total * 100) / 100);
    if (liveProfitEl) {
      const buyingCents = parseInt(liveProfitEl.dataset.buyingCents || "0", 10) || 0;
      const profit = total - buyingCents / 100;
      liveProfitEl.textContent = formatEuros(Math.round(profit * 100) / 100);
    }
  }

  if (uniformBtn && uniformInput) {
    uniformBtn.addEventListener("click", () => {
      const val = (uniformInput.value || "").trim();
      if (!val) return;
      for (const inp of itemInputs) {
        inp.value = val;
      }
      recalcOrderTotals();
    });
  }

  for (const inp of itemInputs) {
    inp.addEventListener("input", recalcOrderTotals);
  }

  // 2. Direct sale panel & auto-fill price
  const toggleDirectBtn = document.getElementById("toggle-direct-sale-btn");
  const directPanel = document.getElementById("direct-sale-panel");
  const dsPerfume = document.getElementById("ds-perfume");
  const dsPrice = document.getElementById("ds-price");

  toggleDirectBtn?.addEventListener("click", () => {
    if (!directPanel) return;
    const isHidden = directPanel.style.display === "none";
    directPanel.style.display = isHidden ? "flex" : "none";
  });

  dsPerfume?.addEventListener("change", () => {
    const opt = dsPerfume.options[dsPerfume.selectedIndex];
    if (opt && opt.dataset.defaultPrice && dsPrice) {
      dsPrice.value = opt.dataset.defaultPrice;
    }
  });

  // 3. Perfume form x2 buying price helper
  const doubleBtn = document.getElementById("double-price-btn");
  const buyInput = document.getElementById("buying_price_euros");
  const sellInput = document.getElementById("selling_price_euros");
  doubleBtn?.addEventListener("click", () => {
    if (!buyInput || !sellInput) return;
    const buy = parseFloat((buyInput.value || "0").replace(",", ".")) || 0;
    const doubled = Math.round(buy * 200) / 100;
    sellInput.value = Number.isInteger(doubled) ? String(doubled) : doubled.toFixed(2);
  });

  // 4. Quick stock +1 / -1 adjustments
  document.addEventListener("click", async (e) => {
    const btn = e.target.closest(".js-stock-adjust");
    if (!btn) return;
    const pid = btn.dataset.id;
    const delta = btn.dataset.delta;
    const row = document.querySelector(`[data-perfume-row="${pid}"]`);
    btn.disabled = true;
    try {
      const form = new FormData();
      form.set("delta", delta);
      const resp = await fetch(`/admin/parfums/${pid}/stock`, {
        method: "POST",
        headers: { "X-Requested-With": "fetch" },
        body: form,
      });
      const data = await resp.json();
      if (!resp.ok) {
        alert(data.detail || "Impossible de modifier le stock.");
        return;
      }
      if (row) {
        const badge = row.querySelector("[data-stock-badge]");
        const detail = row.querySelector("[data-stock-detail]");
        const avail = Number(data.available_quantity);
        if (badge) {
          if (avail <= 0) {
            badge.className = "badge badge-err";
            badge.textContent = "Rupture (0 disp.)";
          } else if (avail === 1) {
            badge.className = "badge badge-warn";
            badge.textContent = "1 disponible";
          } else {
            badge.className = "badge badge-ok";
            badge.textContent = `${avail} disponibles`;
          }
        }
        if (detail) {
          detail.textContent =
            `Stock réel : ${data.stock_quantity}` +
            (data.reserved_quantity > 0 ? ` (${data.reserved_quantity} réservé)` : "");
        }
      }
    } catch {
      alert("Erreur réseau.");
    } finally {
      btn.disabled = false;
    }
  });

  // 5. PWA Service Worker & Web Push notifications
  const pushCard = document.getElementById("push-card");
  const enablePushBtn = document.getElementById("enable-push-btn");
  const testPushBtn = document.getElementById("test-push-btn");
  const pushStatusText = document.getElementById("push-status-text");

  function urlBase64ToUint8Array(base64String) {
    const padding = "=".repeat((4 - (base64String.length % 4)) % 4);
    const base64 = (base64String + padding).replace(/-/g, "+").replace(/_/g, "/");
    const rawData = atob(base64);
    const outputArray = new Uint8Array(rawData.length);
    for (let i = 0; i < rawData.length; ++i) {
      outputArray[i] = rawData.charCodeAt(i);
    }
    return outputArray;
  }

  async function initPushUI() {
    if (!pushCard || !enablePushBtn) return;
    if (!("serviceWorker" in navigator) || !("PushManager" in window)) {
      enablePushBtn.disabled = true;
      if (pushStatusText) {
        pushStatusText.textContent =
          "Les alertes push ne sont pas supportées par ce navigateur. Sur iPhone, ajoutez d'abord le site à l'écran d'accueil.";
      }
      return;
    }

    try {
      const reg = await navigator.serviceWorker.register("/sw.js", { scope: "/" });
      const sub = await reg.pushManager.getSubscription();
      if (sub) {
        enablePushBtn.textContent = "Alertes activées sur cet appareil";
        enablePushBtn.classList.remove("btn-primary");
        enablePushBtn.classList.add("btn-soft");
      }
    } catch {
      // Ignore registration check failure
    }
  }

  enablePushBtn?.addEventListener("click", async () => {
    if (!("serviceWorker" in navigator) || !("PushManager" in window)) return;
    enablePushBtn.disabled = true;
    try {
      const permission = await Notification.requestPermission();
      if (permission !== "granted") {
        alert("Autorisez les notifications dans les réglages du navigateur.");
        return;
      }
      const reg = await navigator.serviceWorker.register("/sw.js", { scope: "/" });
      await navigator.serviceWorker.ready;
      const vapidKey = pushCard?.dataset.vapidKey;
      const sub = await reg.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey: urlBase64ToUint8Array(vapidKey),
      });
      const resp = await fetch("/admin/push/subscribe", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(sub.toJSON()),
      });
      if (resp.ok) {
        enablePushBtn.textContent = "Alertes activées sur cet appareil";
        enablePushBtn.classList.remove("btn-primary");
        enablePushBtn.classList.add("btn-soft");
        if (pushStatusText) {
          pushStatusText.textContent = "Cet appareil recevra désormais les alertes de nouvelles commandes.";
        }
      }
    } catch (err) {
      alert("Impossible d'activer les notifications sur cet appareil.");
    } finally {
      enablePushBtn.disabled = false;
    }
  });

  testPushBtn?.addEventListener("click", async () => {
    testPushBtn.disabled = true;
    try {
      const resp = await fetch("/admin/push/test", { method: "POST" });
      const data = await resp.json();
      if (data.sent > 0) {
        alert(`Notification de test envoyée à ${data.sent} appareil(s).`);
      } else {
        alert("Aucun appareil abonné ou envoi impossible. Cliquez d'abord sur Activer les alertes.");
      }
    } catch {
      alert("Erreur lors de l'envoi du test.");
    } finally {
      testPushBtn.disabled = false;
    }
  });

  initPushUI();
})();
