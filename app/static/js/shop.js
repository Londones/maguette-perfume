(() => {
  const CART_KEY = "maguette_cart_v1";

  const initialScript = document.getElementById("initial-perfumes-data");
  let perfumes = initialScript ? JSON.parse(initialScript.textContent || "[]") : [];
  let cart = loadCart();

  let activeBrand = "";
  let searchQuery = "";
  let genderFilter = "";
  let inStockOnly = false;
  let sortBy = "available";

  const gridEl = document.getElementById("catalog-grid");
  const resultsCountEl = document.getElementById("results-count");
  const searchInput = document.getElementById("search-input");
  const brandChips = document.getElementById("brand-chips");
  const genderSelect = document.getElementById("gender-filter");
  const sortSelect = document.getElementById("sort-select");
  const inStockCheck = document.getElementById("in-stock-only");

  const headerCartCount = document.getElementById("header-cart-count");
  const stickyBar = document.getElementById("sticky-cart-bar");
  const stickyLabel = document.getElementById("sticky-cart-label");

  const backdrop = document.getElementById("backdrop");
  const cartDrawer = document.getElementById("cart-drawer");
  const cartItemsList = document.getElementById("cart-items-list");
  const cartEmptyState = document.getElementById("cart-empty-state");
  const checkoutForm = document.getElementById("checkout-form");
  const checkoutError = document.getElementById("checkout-error");
  const checkoutSubmitBtn = document.getElementById("checkout-submit-btn");

  const detailModal = document.getElementById("detail-modal");
  const modalBrand = document.getElementById("modal-brand");
  const modalImg = document.getElementById("modal-img");
  const modalTitle = document.getElementById("modal-title");
  const modalBadge = document.getElementById("modal-badge");
  const modalMeta = document.getElementById("modal-meta");
  const modalDesc = document.getElementById("modal-desc");
  const modalAddBtn = document.getElementById("modal-add-btn");
  const toastEl = document.getElementById("shop-toast");
  let toastTimer = null;

  function showToast(text) {
    if (!toastEl) return;
    toastEl.textContent = text;
    toastEl.classList.add("visible");
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
      toastEl.classList.remove("visible");
    }, 1800);
  }

  function pulseCartBadge() {
    if (!headerCartCount) return;
    headerCartCount.classList.remove("pulse");
    void headerCartCount.offsetWidth;
    headerCartCount.classList.add("pulse");
  }

  function loadCart() {
    try {
      const raw = localStorage.getItem(CART_KEY);
      const parsed = raw ? JSON.parse(raw) : [];
      return Array.isArray(parsed) ? parsed : [];
    } catch {
      return [];
    }
  }

  function saveCart() {
    try {
      localStorage.setItem(CART_KEY, JSON.stringify(cart));
    } catch {
      // Ignore storage quota errors
    }
  }

  function getPerfumeById(id) {
    return perfumes.find((p) => Number(p.id) === Number(id));
  }

  function syncCartWithStock() {
    cart = cart
      .map((item) => {
        const p = getPerfumeById(item.perfume_id);
        if (!p || p.available_quantity <= 0) return null;
        return {
          perfume_id: p.id,
          quantity: Math.min(Number(item.quantity) || 1, p.available_quantity),
        };
      })
      .filter(Boolean);
    saveCart();
  }

  function totalCartCount() {
    return cart.reduce((acc, item) => acc + item.quantity, 0);
  }

  function resolveImageUrl(rawUrl) {
    const u = rawUrl || "/static/images/icon-512.png";
    if (u.startsWith("/static/images/perfumes/") && !u.includes("?")) {
      return `${u}?v=2`;
    }
    return u;
  }

  function escapeHtml(str) {
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function stockBadgeHtml(avail) {
    if (avail <= 0) {
      return '<span class="badge badge-err">Rupture de stock</span>';
    }
    if (avail === 1) {
      return '<span class="badge badge-warn">Dernier exemplaire</span>';
    }
    return `<span class="badge badge-ok">En stock (${avail})</span>`;
  }

  function filteredPerfumes() {
    const q = searchQuery.trim().toLowerCase();
    const list = perfumes.filter((p) => {
      if (activeBrand && p.brand !== activeBrand) return false;
      if (genderFilter && p.gender !== genderFilter) return false;
      if (inStockOnly && p.available_quantity <= 0) return false;
      if (q) {
        const hay = `${p.name} ${p.brand} ${p.concentration} ${p.description}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    list.sort((a, b) => {
      if (sortBy === "available") {
        const aIn = a.available_quantity > 0 ? 0 : 1;
        const bIn = b.available_quantity > 0 ? 0 : 1;
        if (aIn !== bIn) return aIn - bIn;
      }
      if (sortBy === "name") {
        return a.name.localeCompare(b.name, "fr");
      }
      const brandCmp = a.brand.localeCompare(b.brand, "fr");
      if (brandCmp !== 0) return brandCmp;
      return a.name.localeCompare(b.name, "fr");
    });

    return list;
  }

  function renderCatalog(animate = true) {
    const list = filteredPerfumes();
    resultsCountEl.textContent = `${list.length} parfum${list.length > 1 ? "s" : ""}`;

    if (list.length === 0) {
      gridEl.innerHTML =
        '<div class="card" style="grid-column:1 / -1; text-align:center; color:var(--ink-muted);">Aucun parfum ne correspond à votre recherche.</div>';
      return;
    }

    gridEl.innerHTML = list
      .map((p, idx) => {
        const inCart = cart.find((c) => Number(c.perfume_id) === Number(p.id));
        const inCartQty = inCart ? inCart.quantity : 0;
        const maxReached = inCartQty >= p.available_quantity;
        const oosClass = p.available_quantity <= 0 ? "is-oos" : "";
        const animClass = animate ? "animate-in" : "";
        const delayStyle = animate ? `style="animation-delay:${Math.min(idx * 25, 220)}ms"` : "";
        const imgUrl = escapeHtml(resolveImageUrl(p.image_url));

        let btnHtml = "";
        if (p.available_quantity <= 0) {
          btnHtml = '<button type="button" class="btn btn-secondary btn-block btn-sm" disabled>Indisponible</button>';
        } else if (maxReached) {
          btnHtml = `<button type="button" class="btn btn-primary btn-block btn-sm" data-add-id="${p.id}" disabled>Dans le panier (${inCartQty})</button>`;
        } else if (inCartQty > 0) {
          btnHtml = `<button type="button" class="btn btn-primary btn-block btn-sm" data-add-id="${p.id}">Ajouter (${inCartQty} au panier)</button>`;
        } else {
          btnHtml = `<button type="button" class="btn btn-soft btn-block btn-sm" data-add-id="${p.id}">Ajouter au panier</button>`;
        }

        return `
          <article class="perfume-card ${oosClass} ${animClass}" ${delayStyle} data-id="${p.id}">
            <div class="perfume-media" data-detail-id="${p.id}">
              <img src="${imgUrl}" alt="${escapeHtml(p.name)} — ${escapeHtml(p.brand)}" loading="lazy">
              ${stockBadgeHtml(p.available_quantity)}
            </div>
            <div class="perfume-body">
              <div class="perfume-brand">${escapeHtml(p.brand)}</div>
              <h2 class="perfume-name" data-detail-id="${p.id}">${escapeHtml(p.name)}</h2>
              <div class="perfume-meta">${escapeHtml(p.concentration)} &middot; ${p.volume_ml} ml</div>
              <div class="perfume-actions">${btnHtml}</div>
            </div>
          </article>
        `;
      })
      .join("");
  }

  function renderCart() {
    const count = totalCartCount();
    headerCartCount.textContent = String(count);
    stickyLabel.textContent = `Votre panier (${count} article${count > 1 ? "s" : ""})`;
    stickyBar.classList.toggle("visible", count > 0);

    if (cart.length === 0) {
      cartItemsList.innerHTML = "";
      cartEmptyState.style.display = "block";
      checkoutForm.style.display = "none";
      return;
    }

    cartEmptyState.style.display = "none";
    checkoutForm.style.display = "flex";

    cartItemsList.innerHTML = cart
      .map((item) => {
        const p = getPerfumeById(item.perfume_id);
        if (!p) return "";
        const imgUrl = escapeHtml(resolveImageUrl(p.image_url));
        return `
          <div class="cart-item">
            <img src="${imgUrl}" alt="${escapeHtml(p.name)}">
            <div class="cart-item-info">
              <div class="cart-item-title">${escapeHtml(p.name)}</div>
              <div class="cart-item-sub">${escapeHtml(p.brand)} &middot; ${p.volume_ml} ml</div>
              <div class="cart-item-sub">${p.available_quantity} disponible(s)</div>
            </div>
            <div class="qty-stepper">
              <button type="button" data-qty-minus="${p.id}" aria-label="Diminuer">-</button>
              <span>${item.quantity}</span>
              <button type="button" data-qty-plus="${p.id}" aria-label="Augmenter" ${item.quantity >= p.available_quantity ? "disabled" : ""}>+</button>
            </div>
          </div>
        `;
      })
      .join("");
  }

  function addToCart(perfumeId) {
    const p = getPerfumeById(perfumeId);
    if (!p || p.available_quantity <= 0) return;
    const existing = cart.find((c) => Number(c.perfume_id) === Number(perfumeId));
    if (existing) {
      if (existing.quantity < p.available_quantity) {
        existing.quantity += 1;
      }
    } else {
      cart.push({ perfume_id: p.id, quantity: 1 });
    }
    saveCart();
    renderCart();
    renderCatalog(false);
    pulseCartBadge();
    showToast(`${p.name} ajouté au panier`);
  }

  function updateQty(perfumeId, delta) {
    const p = getPerfumeById(perfumeId);
    const idx = cart.findIndex((c) => Number(c.perfume_id) === Number(perfumeId));
    if (idx === -1) return;
    const next = cart[idx].quantity + delta;
    if (next <= 0) {
      cart.splice(idx, 1);
    } else if (p && next <= p.available_quantity) {
      cart[idx].quantity = next;
    }
    saveCart();
    renderCart();
    renderCatalog(false);
  }

  function openCart() {
    refreshPerfumes();
    backdrop.classList.add("open");
    cartDrawer.classList.add("open");
    cartDrawer.setAttribute("aria-hidden", "false");
  }

  function closeCart() {
    cartDrawer.classList.remove("open");
    cartDrawer.setAttribute("aria-hidden", "true");
    if (!detailModal.classList.contains("open")) {
      backdrop.classList.remove("open");
    }
  }

  function openDetail(perfumeId) {
    const p = getPerfumeById(perfumeId);
    if (!p) return;
    modalBrand.textContent = p.brand;
    modalImg.src = resolveImageUrl(p.image_url);
    modalImg.alt = `${p.name} — ${p.brand}`;
    modalTitle.textContent = p.name;
    modalMeta.textContent = `${p.concentration} · ${p.volume_ml} ml`;
    modalDesc.textContent = p.description || "";

    if (p.available_quantity <= 0) {
      modalBadge.className = "badge badge-err";
      modalBadge.textContent = "Rupture de stock";
      modalAddBtn.disabled = true;
      modalAddBtn.textContent = "Indisponible";
    } else {
      modalBadge.className = p.available_quantity === 1 ? "badge badge-warn" : "badge badge-ok";
      modalBadge.textContent =
        p.available_quantity === 1 ? "Dernier exemplaire" : `En stock (${p.available_quantity})`;
      modalAddBtn.disabled = false;
      modalAddBtn.textContent = "Ajouter au panier";
      modalAddBtn.dataset.addId = String(p.id);
    }

    backdrop.classList.add("open");
    detailModal.classList.add("open");
    detailModal.setAttribute("aria-hidden", "false");
  }

  function closeDetail() {
    detailModal.classList.remove("open");
    detailModal.setAttribute("aria-hidden", "true");
    if (!cartDrawer.classList.contains("open")) {
      backdrop.classList.remove("open");
    }
  }

  async function refreshPerfumes() {
    try {
      const resp = await fetch("/api/perfumes", { cache: "no-store" });
      if (!resp.ok) return;
      const data = await resp.json();
      if (Array.isArray(data.perfumes)) {
        perfumes = data.perfumes;
        syncCartWithStock();
        renderCatalog();
        renderCart();
      }
    } catch {
      // Offline / transient network error
    }
  }

  // Event wiring
  searchInput?.addEventListener("input", (e) => {
    searchQuery = e.target.value;
    renderCatalog();
  });

  brandChips?.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-brand]");
    if (!btn) return;
    activeBrand = btn.dataset.brand || "";
    brandChips.querySelectorAll(".chip").forEach((c) => c.classList.remove("active"));
    btn.classList.add("active");
    renderCatalog();
  });

  genderSelect?.addEventListener("change", (e) => {
    genderFilter = e.target.value;
    renderCatalog();
  });

  sortSelect?.addEventListener("change", (e) => {
    sortBy = e.target.value;
    renderCatalog();
  });

  inStockCheck?.addEventListener("change", (e) => {
    inStockOnly = e.target.checked;
    renderCatalog();
  });

  gridEl?.addEventListener("click", (e) => {
    const addBtn = e.target.closest("[data-add-id]");
    if (addBtn) {
      addToCart(Number(addBtn.dataset.addId));
      return;
    }
    const detailTrigger = e.target.closest("[data-detail-id]");
    if (detailTrigger) {
      openDetail(Number(detailTrigger.dataset.detailId));
    }
  });

  cartItemsList?.addEventListener("click", (e) => {
    const minus = e.target.closest("[data-qty-minus]");
    if (minus) {
      updateQty(Number(minus.dataset.qtyMinus), -1);
      return;
    }
    const plus = e.target.closest("[data-qty-plus]");
    if (plus) {
      updateQty(Number(plus.dataset.qtyPlus), 1);
    }
  });

  modalAddBtn?.addEventListener("click", () => {
    const id = Number(modalAddBtn.dataset.addId);
    if (id) {
      addToCart(id);
      closeDetail();
      openCart();
    }
  });

  document.getElementById("open-cart-btn")?.addEventListener("click", openCart);
  document.getElementById("sticky-open-cart-btn")?.addEventListener("click", openCart);
  document.getElementById("close-cart-btn")?.addEventListener("click", closeCart);
  document.getElementById("close-modal-btn")?.addEventListener("click", closeDetail);
  backdrop?.addEventListener("click", () => {
    closeCart();
    closeDetail();
  });

  checkoutForm?.addEventListener("submit", async (e) => {
    e.preventDefault();
    checkoutError.style.display = "none";

    const name = document.getElementById("customer_name").value.trim();
    const phone = document.getElementById("customer_phone").value.trim();
    const note = document.getElementById("customer_note").value.trim();

    if (cart.length === 0) return;

    checkoutSubmitBtn.disabled = true;
    checkoutSubmitBtn.textContent = "Enregistrement en cours...";

    try {
      const resp = await fetch("/api/orders", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          customer_name: name,
          customer_phone: phone,
          customer_note: note,
          items: cart,
        }),
      });
      const data = await resp.json();
      if (!resp.ok) {
        checkoutError.textContent = data.detail || "Impossible d'enregistrer votre réservation.";
        checkoutError.style.display = "block";
        await refreshPerfumes();
        return;
      }
      cart = [];
      saveCart();
      window.location.href = data.redirect_url;
    } catch {
      checkoutError.textContent = "Erreur de connexion. Merci de réessayer.";
      checkoutError.style.display = "block";
    } finally {
      checkoutSubmitBtn.disabled = false;
      checkoutSubmitBtn.textContent = "Confirmer ma réservation";
    }
  });

  syncCartWithStock();
  renderCatalog();
  renderCart();
})();
