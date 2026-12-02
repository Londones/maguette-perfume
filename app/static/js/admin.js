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
      const qtyInputId = inp.dataset.qtyInput;
      const qtyInputEl = qtyInputId ? document.getElementById(qtyInputId) : null;
      const qty = qtyInputEl
        ? Math.max(0, parseInt(qtyInputEl.value || "0", 10) || 0)
        : (parseInt(inp.dataset.qty || "1", 10) || 1);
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
  for (const qInp of document.querySelectorAll(".item-qty-input")) {
    qInp.addEventListener("input", recalcOrderTotals);
  }

  // 2. Manual multi-perfume order & add-item auto-fill price
  const toggleDirectBtn = document.getElementById("toggle-direct-sale-btn");
  const directPanel = document.getElementById("direct-sale-panel");
  const manualRowsContainer = document.getElementById("manual-order-rows");
  const addManualRowBtn = document.getElementById("add-manual-row-btn");
  const manualTotalEl = document.getElementById("manual-order-total");
  const manualStatusSelect = document.getElementById("ds-status");
  const manualMethodWrap = document.getElementById("manual-payment-method-wrap");
  const manualPaidWrap = document.getElementById("manual-paid-euros-wrap");
  const manualPaidInput = document.getElementById("ds-paid-euros");
  const manualAutoExpireWrap = document.getElementById("manual-auto-expire-wrap");
  const manualAutoExpireInput = document.getElementById("ds-auto-expire");
  const addItemPerfume = document.getElementById("add-item-perfume");
  const addItemPrice = document.getElementById("add-item-price");

  toggleDirectBtn?.addEventListener("click", () => {
    if (!directPanel) return;
    const isHidden = directPanel.style.display === "none";
    directPanel.style.display = isHidden ? "flex" : "none";
  });

  function updateManualRowButtons() {
    if (!manualRowsContainer) return;
    const rows = manualRowsContainer.querySelectorAll(".manual-order-row");
    rows.forEach((row) => {
      const btn = row.querySelector(".remove-manual-row-btn");
      if (btn) btn.style.display = rows.length > 1 ? "inline-flex" : "none";
    });
  }

  function syncManualRowPaidMax(row) {
    const qtyInput = row.querySelector(".manual-qty-input");
    const paidQtyInput = row.querySelector(".manual-paid-qty-input");
    if (!qtyInput || !paidQtyInput) return;
    const maxQty = Math.max(1, parseInt(qtyInput.value || "1", 10) || 1);
    paidQtyInput.max = String(maxQty);
    const curPaid = parseInt(paidQtyInput.value || "0", 10) || 0;
    if (curPaid > maxQty) paidQtyInput.value = String(maxQty);
    if (curPaid < 0) paidQtyInput.value = "0";
  }

  function recomputeManualPaidFromItems(force = false) {
    if (!manualRowsContainer || !manualPaidInput || !manualStatusSelect) return;
    if (manualStatusSelect.value !== "partial") return;
    let paidSum = 0;
    let anyPaidSelected = false;
    manualRowsContainer.querySelectorAll(".manual-order-row").forEach((row) => {
      const paidQty = Math.max(
        0,
        parseInt(row.querySelector(".manual-paid-qty-input")?.value || "0", 10) || 0
      );
      const price =
        parseFloat((row.querySelector(".manual-price-input")?.value || "0").replace(",", ".")) || 0;
      if (paidQty > 0) {
        anyPaidSelected = true;
        if (price >= 0) paidSum += paidQty * price;
      }
    });
    if (anyPaidSelected || force) {
      const rounded = Math.round(paidSum * 100) / 100;
      manualPaidInput.value =
        anyPaidSelected
          ? Number.isInteger(rounded)
            ? String(rounded)
            : rounded.toFixed(2)
          : "";
    }
  }

  function recomputeManualOrderTotal() {
    if (!manualRowsContainer || !manualTotalEl) return;
    let total = 0;
    manualRowsContainer.querySelectorAll(".manual-order-row").forEach((row) => {
      const qty = parseInt(row.querySelector(".manual-qty-input")?.value || "0", 10) || 0;
      const price = parseFloat((row.querySelector(".manual-price-input")?.value || "0").replace(",", ".")) || 0;
      if (qty > 0 && price >= 0) total += qty * price;
    });
    manualTotalEl.textContent = `${total.toFixed(2).replace(".", ",")} €`;
  }

  function updateManualPaymentVisibility() {
    if (!manualStatusSelect) return;
    const st = manualStatusSelect.value;
    if (manualMethodWrap) {
      manualMethodWrap.style.display = st === "pending" ? "none" : "flex";
    }
    if (manualPaidWrap) {
      manualPaidWrap.style.display = st === "partial" ? "flex" : "none";
    }
    if (manualAutoExpireWrap) {
      manualAutoExpireWrap.style.display = st === "pending" ? "flex" : "none";
    }
    if (st !== "pending" && manualAutoExpireInput) {
      manualAutoExpireInput.checked = false;
    }
    if (manualRowsContainer) {
      manualRowsContainer.querySelectorAll(".manual-order-row").forEach((row) => {
        const paidWrap = row.querySelector(".manual-paid-qty-wrap");
        const paidQtyInput = row.querySelector(".manual-paid-qty-input");
        if (paidWrap) paidWrap.style.display = st === "partial" ? "flex" : "none";
        if (st !== "partial" && paidQtyInput) paidQtyInput.value = "0";
        syncManualRowPaidMax(row);
      });
    }
    if (st !== "partial" && manualPaidInput) {
      manualPaidInput.value = "";
    }
  }

  addManualRowBtn?.addEventListener("click", () => {
    if (!manualRowsContainer) return;
    const firstRow = manualRowsContainer.querySelector(".manual-order-row");
    if (!firstRow) return;
    const clone = firstRow.cloneNode(true);
    const select = clone.querySelector(".manual-perfume-select");
    const qty = clone.querySelector(".manual-qty-input");
    const price = clone.querySelector(".manual-price-input");
    const paidQty = clone.querySelector(".manual-paid-qty-input");
    if (select) select.value = "";
    if (qty) qty.value = "1";
    if (price) price.value = "";
    if (paidQty) {
      paidQty.value = "0";
      paidQty.max = "1";
    }
    manualRowsContainer.appendChild(clone);
    updateManualRowButtons();
    updateManualPaymentVisibility();
    recomputeManualOrderTotal();
  });

  manualRowsContainer?.addEventListener("change", (ev) => {
    const select = ev.target.closest?.(".manual-perfume-select");
    if (select) {
      const row = select.closest(".manual-order-row");
      const priceInput = row?.querySelector(".manual-price-input");
      const opt = select.options[select.selectedIndex];
      if (opt && opt.dataset.defaultPrice && priceInput) {
        priceInput.value = opt.dataset.defaultPrice;
      }
      recomputeManualOrderTotal();
      recomputeManualPaidFromItems();
      return;
    }
    if (ev.target.closest?.(".manual-paid-qty-input")) {
      const row = ev.target.closest(".manual-order-row");
      if (row) syncManualRowPaidMax(row);
      recomputeManualPaidFromItems(true);
    }
  });

  manualRowsContainer?.addEventListener("input", (ev) => {
    const row = ev.target.closest?.(".manual-order-row");
    if (ev.target.closest?.(".manual-qty-input")) {
      if (row) syncManualRowPaidMax(row);
      recomputeManualOrderTotal();
      recomputeManualPaidFromItems();
    } else if (ev.target.closest?.(".manual-price-input")) {
      recomputeManualOrderTotal();
      recomputeManualPaidFromItems();
    } else if (ev.target.closest?.(".manual-paid-qty-input")) {
      if (row) syncManualRowPaidMax(row);
      recomputeManualPaidFromItems(true);
    }
  });

  manualRowsContainer?.addEventListener("click", (ev) => {
    const removeBtn = ev.target.closest?.(".remove-manual-row-btn");
    if (!removeBtn || !manualRowsContainer) return;
    const rows = manualRowsContainer.querySelectorAll(".manual-order-row");
    if (rows.length <= 1) return;
    removeBtn.closest(".manual-order-row")?.remove();
    updateManualRowButtons();
    recomputeManualOrderTotal();
    recomputeManualPaidFromItems(true);
  });

  manualStatusSelect?.addEventListener("change", updateManualPaymentVisibility);
  updateManualRowButtons();
  updateManualPaymentVisibility();
  recomputeManualOrderTotal();

  addItemPerfume?.addEventListener("change", () => {
    const opt = addItemPerfume.options[addItemPerfume.selectedIndex];
    if (opt && opt.dataset.defaultPrice && addItemPrice) {
      addItemPrice.value = opt.dataset.defaultPrice;
    }
  });

  // 2b. Partial payment perfume selector -> auto-compute amount
  const payItemInputs = Array.from(document.querySelectorAll(".pay-item-qty"));
  const payAmountInput = document.getElementById("pay_amount_euros");
  if (payItemInputs.length > 0 && payAmountInput) {
    const updatePayAmountFromItems = () => {
      let sum = 0;
      let anySelected = false;
      for (const inp of payItemInputs) {
        const qty = Math.max(0, parseInt(inp.value || "0", 10) || 0);
        if (qty > 0) {
          anySelected = true;
          const unit = parseFloat((inp.dataset.unitEuros || "0").replace(",", ".")) || 0;
          sum += qty * unit;
        }
      }
      if (anySelected) {
        const rounded = Math.round(sum * 100) / 100;
        payAmountInput.value = Number.isInteger(rounded) ? String(rounded) : rounded.toFixed(2);
      }
    };
    for (const inp of payItemInputs) {
      inp.addEventListener("input", updatePayAmountFromItems);
      inp.addEventListener("change", updatePayAmountFromItems);
    }
  }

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
        await fetch("/admin/push/subscribe", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(sub.toJSON()),
        }).catch(() => {});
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
      let sub = await reg.pushManager.getSubscription();
      if (sub) {
        const resp = await fetch("/admin/push/subscribe", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(sub.toJSON()),
        });
        if (!resp.ok) {
          throw new Error("Subscribe HTTP error");
        }
      } else {
        sub = await reg.pushManager.subscribe({
          userVisibleOnly: true,
          applicationServerKey: urlBase64ToUint8Array(vapidKey),
        });
        const resp = await fetch("/admin/push/subscribe", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(sub.toJSON()),
        });
        if (!resp.ok) {
          throw new Error("Subscribe HTTP error");
        }
      }
      enablePushBtn.textContent = "Alertes activées sur cet appareil";
      enablePushBtn.classList.remove("btn-primary");
      enablePushBtn.classList.add("btn-soft");
      if (pushStatusText) {
        pushStatusText.textContent = "Cet appareil recevra désormais les alertes de nouvelles commandes.";
      }
    } catch (err) {
      // If an old subscription had a mismatched VAPID key, unsubscribe and retry once
      try {
        const reg = await navigator.serviceWorker.getRegistration("/");
        const oldSub = reg ? await reg.pushManager.getSubscription() : null;
        if (oldSub) {
          await oldSub.unsubscribe();
          const vapidKey = pushCard?.dataset.vapidKey;
          const freshSub = await reg.pushManager.subscribe({
            userVisibleOnly: true,
            applicationServerKey: urlBase64ToUint8Array(vapidKey),
          });
          const resp = await fetch("/admin/push/subscribe", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(freshSub.toJSON()),
          });
          if (resp.ok) {
            enablePushBtn.textContent = "Alertes activées sur cet appareil";
            enablePushBtn.classList.remove("btn-primary");
            enablePushBtn.classList.add("btn-soft");
            return;
          }
        }
      } catch {
        // Fall through to alert
      }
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
      } else if (data.count === 0) {
        alert("Aucun appareil abonné. Cliquez d'abord sur Activer les alertes.");
      } else {
        const detail = Array.isArray(data.errors) && data.errors.length ? `\nDétail : ${data.errors[0]}` : "";
        alert(`L'envoi de la notification a échoué.${detail}`);
      }
    } catch {
      alert("Erreur lors de l'envoi du test.");
    } finally {
      testPushBtn.disabled = false;
    }
  });

  // 6. Dashboard Analytics Charts
  function initDashboardCharts() {
    const dataEl = document.getElementById("dashboard-analytics-data");
    if (!dataEl || typeof window.Chart === "undefined") return;

    let analytics;
    try {
      analytics = JSON.parse(dataEl.textContent || "{}");
    } catch {
      return;
    }

    Chart.defaults.font.family = '"DM Sans", -apple-system, BlinkMacSystemFont, sans-serif';
    Chart.defaults.color = "#6E6169";

    const dailyCtx = document.getElementById("chart-daily-revenue");
    if (dailyCtx && Array.isArray(analytics.daily_revenue) && analytics.daily_revenue.length > 0) {
      new Chart(dailyCtx, {
        type: "line",
        data: {
          labels: analytics.daily_revenue.map((d) => d.label),
          datasets: [
            {
              label: "CA du jour (€)",
              data: analytics.daily_revenue.map((d) => d.revenue_euros),
              borderColor: "#5B3758",
              backgroundColor: "rgba(91, 55, 88, 0.14)",
              borderWidth: 2.5,
              fill: true,
              tension: 0.35,
              pointRadius: analytics.daily_revenue.length === 1 ? 5 : 3.5,
              pointHoverRadius: 6,
              pointBackgroundColor: "#5B3758",
              pointBorderColor: "#FFFFFF",
              pointBorderWidth: 1.5,
            },
            {
              label: "CA cumulé (€)",
              data: analytics.daily_revenue.map((d) => d.cumulative_euros),
              borderColor: "#2F6B4F",
              backgroundColor: "transparent",
              borderWidth: 2,
              borderDash: [5, 4],
              fill: false,
              tension: 0.35,
              pointRadius: analytics.daily_revenue.length === 1 ? 5 : 3,
              pointHoverRadius: 5,
              pointBackgroundColor: "#2F6B4F",
              pointBorderColor: "#FFFFFF",
              pointBorderWidth: 1.5,
            },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          interaction: { mode: "index", intersect: false },
          plugins: {
            legend: { position: "bottom", labels: { boxWidth: 12, usePointStyle: true } },
            tooltip: {
              callbacks: {
                title: (items) => {
                  const idx = items[0]?.dataIndex ?? 0;
                  const row = analytics.daily_revenue[idx];
                  return row ? row.date_fr : "";
                },
                afterTitle: (items) => {
                  const idx = items[0]?.dataIndex ?? 0;
                  const row = analytics.daily_revenue[idx];
                  if (!row) return "";
                  return row.payments_count > 0
                    ? `${row.payments_count} encaissement(s)`
                    : "Aucun encaissement";
                },
                label: (ctx) => `${ctx.dataset.label} : ${ctx.parsed.y} €`,
              },
            },
          },
          scales: {
            x: { grid: { display: false } },
            y: {
              beginAtZero: true,
              grid: { color: "#EFE8DF" },
              ticks: { callback: (v) => `${v} €` },
            },
          },
        },
      });
    }

    const topCtx = document.getElementById("chart-top-sold");
    if (topCtx && Array.isArray(analytics.top_sold) && analytics.top_sold.length > 0) {
      const palette = [
        "#5B3758",
        "#8B6A88",
        "#2F6B4F",
        "#C98A2E",
        "#A36D7E",
        "#6D7F91",
        "#B59E84",
        "#472945",
      ];
      new Chart(topCtx, {
        type: "doughnut",
        data: {
          labels: analytics.top_sold.map((t) => `${t.label} (${t.quantity})`),
          datasets: [
            {
              data: analytics.top_sold.map((t) => t.quantity),
              backgroundColor: palette.slice(0, analytics.top_sold.length),
              borderColor: "#FFFFFF",
              borderWidth: 2,
            },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          cutout: "58%",
          plugins: {
            legend: { position: "bottom", labels: { boxWidth: 11, padding: 10, font: { size: 11 } } },
            tooltip: {
              callbacks: {
                label: (ctx) => {
                  const row = analytics.top_sold[ctx.dataIndex];
                  return `${row.brand} : ${row.quantity} flacon(s) (${row.revenue_euros} €)`;
                },
              },
            },
          },
        },
      });
    }

    const stockCtx = document.getElementById("chart-stock-brand");
    if (stockCtx && Array.isArray(analytics.stock_by_brand) && analytics.stock_by_brand.length > 0) {
      new Chart(stockCtx, {
        type: "bar",
        data: {
          labels: analytics.stock_by_brand.map((b) => b.brand),
          datasets: [
            {
              label: "Disponible",
              data: analytics.stock_by_brand.map((b) => b.available),
              backgroundColor: "#5B3758",
              borderRadius: 4,
            },
            {
              label: "Réservé",
              data: analytics.stock_by_brand.map((b) => b.reserved),
              backgroundColor: "#C98A2E",
              borderRadius: 4,
            },
          ],
        },
        options: {
          indexAxis: "y",
          responsive: true,
          maintainAspectRatio: false,
          plugins: {
            legend: { position: "bottom", labels: { boxWidth: 12, usePointStyle: true } },
          },
          scales: {
            x: {
              stacked: true,
              beginAtZero: true,
              ticks: { stepSize: 1, precision: 0 },
              grid: { color: "#EFE8DF" },
            },
            y: {
              stacked: true,
              grid: { display: false },
              ticks: { font: { size: 11 } },
            },
          },
        },
      });
    }
  }

  initPushUI();
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initDashboardCharts);
  } else {
    initDashboardCharts();
  }
})();
