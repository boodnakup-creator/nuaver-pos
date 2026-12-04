(() => {
  const tableToken = document.body.dataset.tableToken;
  const CART_KEY = `nuaver_cart_${tableToken}`;

  const state = {
    table: null,
    categories: [],
    items: [],
    activeOrders: [],
    unpaidTotal: 0,
    selectedCategoryId: "all",
    search: "",
    cart: loadCart(),
    modalItem: null,
    modalQty: 1,
  };

  function loadCart() {
    try {
      const raw = localStorage.getItem(CART_KEY);
      return raw ? JSON.parse(raw) : [];
    } catch {
      return [];
    }
  }

  function saveCart() {
    localStorage.setItem(CART_KEY, JSON.stringify(state.cart));
    renderCartBar();
  }

  function formatMoney(n) {
    const num = Number(n || 0);
    return Number.isInteger(num) ? num.toLocaleString("th-TH") : num.toLocaleString("th-TH", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function showToast(message, type = "info") {
    const wrap = document.getElementById("toast-container");
    const el = document.createElement("div");
    el.className = `toast toast-${type}`;
    el.textContent = message;
    wrap.appendChild(el);
    setTimeout(() => el.remove(), 3200);
  }

  function openModal(id) {
    document.getElementById(id).classList.add("open");
  }

  function closeModal(id) {
    document.getElementById(id).classList.remove("open");
  }

  async function fetchContext() {
    const res = await fetch(`/api/customer/table/${encodeURIComponent(tableToken)}`);
    if (!res.ok) {
      document.getElementById("table-badge").textContent = "ไม่พบโต๊ะ";
      document.getElementById("menu-list").innerHTML =
        `<div class="card" style="padding:24px; text-align:center;">ไม่พบข้อมูลโต๊ะสำหรับ QR Code นี้</div>`;
      return;
    }
    const data = await res.json();
    state.table = data.table;
    state.categories = data.menu.categories || [];
    state.items = data.menu.items || [];
    state.activeOrders = data.active_orders || [];
    state.unpaidTotal = data.unpaid_total || 0;

    document.getElementById("store-subtitle").textContent = data.store.subtitle;
    document.getElementById("table-badge").textContent = `🪑 ${state.table.name}`;
    document.getElementById("cart-table-name").textContent = state.table.name;
    document.getElementById("active-orders-count").textContent = String(state.activeOrders.length);
    document.getElementById("cust-unpaid-total").textContent = `${formatMoney(state.unpaidTotal)} บาท`;

    renderCategories();
    renderMenu();
    renderActiveOrders();
    renderCartBar();
  }

  function renderCategories() {
    const strip = document.getElementById("category-strip");
    const chips = [
      `<button type="button" class="cat-chip ${state.selectedCategoryId === "all" ? "active" : ""}" data-cat="all">ทั้งหมด</button>`,
      ...state.categories.map(
        (c) =>
          `<button type="button" class="cat-chip ${String(state.selectedCategoryId) === String(c.id) ? "active" : ""}" data-cat="${c.id}">${escapeHtml(c.name)}</button>`
      ),
    ];
    strip.innerHTML = chips.join("");
  }

  function renderMenu() {
    const list = document.getElementById("menu-list");
    const q = state.search.trim().toLowerCase();
    const filtered = state.items.filter((it) => {
      if (state.selectedCategoryId !== "all" && String(it.category_id) !== String(state.selectedCategoryId)) {
        return false;
      }
      if (q) {
        const hay = `${it.name} ${it.description} ${it.category_name}`.toLowerCase();
        return hay.includes(q);
      }
      return true;
    });

    if (!filtered.length) {
      list.innerHTML = `<div class="card" style="padding:24px; text-align:center; color:var(--text-muted);">ไม่พบเมนูที่ค้นหา</div>`;
      return;
    }

    list.innerHTML = filtered
      .map(
        (it) => `
      <div class="card menu-card">
        <div class="menu-emoji">${escapeHtml(it.image_emoji)}</div>
        <div class="menu-info">
          <div class="menu-title">${escapeHtml(it.name)}</div>
          <div class="menu-desc">${escapeHtml(it.description || it.category_name)}</div>
          <div class="menu-bottom">
            <div class="menu-price">${escapeHtml(it.price_prefix)}${formatMoney(it.price)} บาท</div>
            <button type="button" class="btn btn-primary btn-sm" data-add-item="${it.id}">+ เลือก</button>
          </div>
        </div>
      </div>`
      )
      .join("");
  }

  function openItemModal(itemId) {
    const item = state.items.find((x) => x.id === itemId);
    if (!item) return;
    state.modalItem = item;
    state.modalQty = 1;

    document.getElementById("item-modal-title").textContent = `${item.image_emoji} ${item.name}`;
    document.getElementById("item-modal-desc").textContent =
      `${item.description ? item.description + " • " : ""}ราคา ${item.price_prefix}${formatMoney(item.price)} บาท`;
    document.getElementById("item-note-input").value = "";
    document.getElementById("item-qty-value").textContent = "1";

    const groupsWrap = document.getElementById("item-addon-groups");
    if (!item.addon_groups || !item.addon_groups.length) {
      groupsWrap.innerHTML = "";
    } else {
      groupsWrap.innerHTML = item.addon_groups
        .map((g) => {
          const inputType = g.selection_type === "single" ? "radio" : "checkbox";
          const hint = g.selection_type === "single" ? "เลือกได้ 1 อย่าง" : "เลือกได้หลายอย่าง";
          const optionsHtml = g.addons
            .map(
              (a, idx) => `
            <label class="addon-option">
              <span style="display:flex; align-items:center; gap:8px;">
                <input type="${inputType}" name="addon-group-${g.id}" value="${a.id}" data-price="${a.price}" data-name="${escapeHtml(a.name)}" ${
                g.selection_type === "single" && idx === 0 && g.is_required ? "checked" : ""
              } />
                <span>${escapeHtml(a.name)}</span>
              </span>
              <span style="font-weight:700; color:${a.price > 0 ? "var(--primary)" : "var(--text-muted)"};">
                ${a.price > 0 ? `+${formatMoney(a.price)} บาท` : "ฟรี"}
              </span>
            </label>`
            )
            .join("");
          return `
            <div style="margin-bottom:14px;">
              <div style="font-weight:700; font-size:0.92rem; margin-bottom:6px;">
                ${escapeHtml(g.name)} <span style="font-weight:400; color:var(--text-muted); font-size:0.8rem;">(${hint})</span>
              </div>
              ${optionsHtml}
            </div>`;
        })
        .join("");
    }

    updateItemModalTotal();
    openModal("item-modal");
  }

  function getModalSelectedAddons() {
    const checked = document.querySelectorAll("#item-addon-groups input:checked");
    return Array.from(checked).map((el) => ({
      id: Number(el.value),
      name: el.dataset.name,
      price: Number(el.dataset.price || 0),
    }));
  }

  function updateItemModalTotal() {
    if (!state.modalItem) return;
    const addons = getModalSelectedAddons();
    const addonsSum = addons.reduce((acc, a) => acc + a.price, 0);
    const total = (state.modalItem.price + addonsSum) * state.modalQty;
    document.getElementById("item-modal-price").textContent = formatMoney(total);
  }

  function addCurrentModalItemToCart() {
    if (!state.modalItem) return;
    const addons = getModalSelectedAddons();
    const note = document.getElementById("item-note-input").value.trim();
    const addonKey = addons
      .map((a) => a.id)
      .sort((a, b) => a - b)
      .join(",");
    const signature = `${state.modalItem.id}|${addonKey}|${note}`;

    const existing = state.cart.find((c) => c.signature === signature);
    if (existing) {
      existing.quantity += state.modalQty;
    } else {
      state.cart.push({
        signature,
        menu_item_id: state.modalItem.id,
        name: state.modalItem.name,
        unit_price: state.modalItem.price,
        addons,
        note,
        quantity: state.modalQty,
      });
    }
    saveCart();
    closeModal("item-modal");
    showToast(`เพิ่ม "${state.modalItem.name}" ลงตะกร้าแล้ว`, "success");
  }

  function calcCartTotals() {
    let count = 0;
    let total = 0;
    for (const c of state.cart) {
      const addonsUnit = (c.addons || []).reduce((s, a) => s + Number(a.price || 0), 0);
      count += c.quantity;
      total += (c.unit_price + addonsUnit) * c.quantity;
    }
    return { count, total };
  }

  function renderCartBar() {
    const { count, total } = calcCartTotals();
    const bar = document.getElementById("cart-bar-wrap");
    if (count > 0) {
      bar.style.display = "block";
      document.getElementById("cart-count").textContent = String(count);
      document.getElementById("cart-total").textContent = `${formatMoney(total)} บาท`;
    } else {
      bar.style.display = "none";
    }
  }

  function renderCartModal() {
    const list = document.getElementById("cart-items-list");
    const { total } = calcCartTotals();
    document.getElementById("cart-summary-total").textContent = `${formatMoney(total)} บาท`;

    if (!state.cart.length) {
      list.innerHTML = `<div style="text-align:center; padding:24px; color:var(--text-muted);">ยังไม่มีรายการในตะกร้า</div>`;
      document.getElementById("submit-order-btn").disabled = true;
      return;
    }

    document.getElementById("submit-order-btn").disabled = false;
    list.innerHTML = state.cart
      .map((c, idx) => {
        const addonsUnit = (c.addons || []).reduce((s, a) => s + Number(a.price || 0), 0);
        const unitTotal = c.unit_price + addonsUnit;
        const lineTotal = unitTotal * c.quantity;
        const addonText = (c.addons || [])
          .map((a) => `${escapeHtml(a.name)}${a.price > 0 ? ` (+${formatMoney(a.price)})` : ""}`)
          .join(", ");
        return `
          <div style="border:1px solid var(--border); border-radius:12px; padding:12px; margin-bottom:10px;">
            <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:8px;">
              <div>
                <div style="font-weight:700;">${escapeHtml(c.name)}</div>
                ${addonText ? `<div style="font-size:0.8rem; color:var(--text-muted);">+ ${addonText}</div>` : ""}
                ${c.note ? `<div style="font-size:0.8rem; color:var(--primary);">หมายเหตุ: ${escapeHtml(c.note)}</div>` : ""}
              </div>
              <div style="font-weight:800; color:var(--primary); white-space:nowrap;">${formatMoney(lineTotal)} บาท</div>
            </div>
            <div style="display:flex; justify-content:space-between; align-items:center; margin-top:10px;">
              <button type="button" class="btn btn-danger-outline btn-sm" data-cart-remove="${idx}">🗑️ ลบ</button>
              <div class="stepper">
                <button type="button" data-cart-dec="${idx}">−</button>
                <span style="min-width:22px; text-align:center; font-weight:700;">${c.quantity}</span>
                <button type="button" data-cart-inc="${idx}">+</button>
              </div>
            </div>
          </div>`;
      })
      .join("");
  }

  function renderActiveOrders() {
    const container = document.getElementById("cust-orders-list");
    if (!state.activeOrders.length) {
      container.innerHTML = `
        <div class="card" style="padding:28px; text-align:center; color:var(--text-muted);">
          ยังไม่มีออเดอร์ที่สั่งในรอบนี้<br/>เลือกเมนูอร่อยๆ แล้วกดส่งออเดอร์ได้เลย
        </div>`;
      return;
    }

    container.innerHTML = state.activeOrders
      .map(
        (o) => `
      <div class="card order-card">
        <div class="order-card-head">
          <div>
            <div style="font-weight:800;">${escapeHtml(o.order_number)}</div>
            <div style="font-size:0.78rem; color:var(--text-muted);">สั่งเมื่อ ${escapeHtml(o.created_at)}</div>
          </div>
          <span class="badge badge-${escapeHtml(o.status)}">${escapeHtml(o.status_label)}</span>
        </div>
        <div class="order-items-box">
          ${o.items
            .map((it) => {
              const adText = (it.addons || []).map((a) => escapeHtml(a.name)).join(", ");
              return `
              <div class="order-item-row">
                <div>
                  <div><strong>${it.quantity}×</strong> ${escapeHtml(it.menu_item_name)}</div>
                  ${adText ? `<div style="font-size:0.78rem; color:var(--text-muted);">+ ${adText}</div>` : ""}
                  ${it.note ? `<div style="font-size:0.78rem; color:var(--primary);">หมายเหตุ: ${escapeHtml(it.note)}</div>` : ""}
                </div>
                <div style="font-weight:700; white-space:nowrap;">${formatMoney(it.line_total)}.-</div>
              </div>`;
            })
            .join("")}
        </div>
        ${o.customer_note ? `<div style="font-size:0.82rem; color:var(--text-muted); margin-bottom:6px;">หมายเหตุออเดอร์: ${escapeHtml(o.customer_note)}</div>` : ""}
        <div style="display:flex; justify-content:space-between; font-weight:800;">
          <span>รวม</span>
          <span style="color:var(--primary);">${formatMoney(o.total_amount)} บาท</span>
        </div>
      </div>`
      )
      .join("");
  }

  async function submitOrder() {
    if (!state.cart.length) return;
    const btn = document.getElementById("submit-order-btn");
    btn.disabled = true;
    btn.textContent = "กำลังส่งออเดอร์...";

    try {
      const payload = {
        table_token: tableToken,
        customer_note: document.getElementById("order-customer-note").value.trim(),
        items: state.cart.map((c) => ({
          menu_item_id: c.menu_item_id,
          quantity: c.quantity,
          addon_ids: (c.addons || []).map((a) => a.id),
          note: c.note || "",
        })),
      };
      const res = await fetch("/api/customer/orders", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.detail || "ส่งออเดอร์ไม่สำเร็จ");
      }

      state.cart = [];
      saveCart();
      document.getElementById("order-customer-note").value = "";
      closeModal("cart-modal");
      showToast(`ส่งออเดอร์ ${data.order_number} เข้าครัวแล้ว!`, "success");
      await fetchContext();
      switchTab("orders");
    } catch (err) {
      showToast(err.message || "เกิดข้อผิดพลาดในการส่งออเดอร์", "error");
    } finally {
      btn.disabled = false;
      btn.textContent = "✅ ยืนยันส่งออเดอร์";
    }
  }

  function switchTab(tab) {
    const isMenu = tab === "menu";
    document.getElementById("view-menu").style.display = isMenu ? "block" : "none";
    document.getElementById("view-orders").style.display = isMenu ? "none" : "block";
    document.getElementById("tab-menu-btn").classList.toggle("active", isMenu);
    document.getElementById("tab-orders-btn").classList.toggle("active", !isMenu);
  }

  function initEvents() {
    document.getElementById("tab-menu-btn").addEventListener("click", () => switchTab("menu"));
    document.getElementById("tab-orders-btn").addEventListener("click", () => {
      switchTab("orders");
      fetchContext();
    });
    document.getElementById("refresh-orders-btn").addEventListener("click", fetchContext);

    document.getElementById("menu-search").addEventListener("input", (e) => {
      state.search = e.target.value;
      renderMenu();
    });

    document.getElementById("category-strip").addEventListener("click", (e) => {
      const btn = e.target.closest("[data-cat]");
      if (!btn) return;
      state.selectedCategoryId = btn.dataset.cat;
      renderCategories();
      renderMenu();
    });

    document.getElementById("menu-list").addEventListener("click", (e) => {
      const btn = e.target.closest("[data-add-item]");
      if (!btn) return;
      openItemModal(Number(btn.dataset.addItem));
    });

    document.getElementById("item-addon-groups").addEventListener("change", updateItemModalTotal);

    document.querySelectorAll("[data-quick-note]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const input = document.getElementById("item-note-input");
        const val = btn.dataset.quickNote;
        const parts = input.value
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean);
        if (!parts.includes(val)) {
          parts.push(val);
          input.value = parts.join(", ");
        }
      });
    });

    document.getElementById("item-qty-minus").addEventListener("click", () => {
      if (state.modalQty > 1) {
        state.modalQty -= 1;
        document.getElementById("item-qty-value").textContent = String(state.modalQty);
        updateItemModalTotal();
      }
    });
    document.getElementById("item-qty-plus").addEventListener("click", () => {
      if (state.modalQty < 99) {
        state.modalQty += 1;
        document.getElementById("item-qty-value").textContent = String(state.modalQty);
        updateItemModalTotal();
      }
    });

    document.getElementById("add-to-cart-confirm").addEventListener("click", addCurrentModalItemToCart);

    document.getElementById("open-cart-btn").addEventListener("click", () => {
      renderCartModal();
      openModal("cart-modal");
    });

    document.getElementById("cart-items-list").addEventListener("click", (e) => {
      const dec = e.target.closest("[data-cart-dec]");
      const inc = e.target.closest("[data-cart-inc]");
      const rem = e.target.closest("[data-cart-remove]");
      if (dec) {
        const idx = Number(dec.dataset.cartDec);
        if (state.cart[idx].quantity > 1) {
          state.cart[idx].quantity -= 1;
        } else {
          state.cart.splice(idx, 1);
        }
        saveCart();
        renderCartModal();
      } else if (inc) {
        const idx = Number(inc.dataset.cartInc);
        state.cart[idx].quantity += 1;
        saveCart();
        renderCartModal();
      } else if (rem) {
        const idx = Number(rem.dataset.cartRemove);
        state.cart.splice(idx, 1);
        saveCart();
        renderCartModal();
      }
    });

    document.getElementById("submit-order-btn").addEventListener("click", submitOrder);

    document.querySelectorAll("[data-close-modal]").forEach((btn) => {
      btn.addEventListener("click", () => closeModal(btn.dataset.closeModal));
    });
    document.querySelectorAll(".modal-backdrop").forEach((backdrop) => {
      backdrop.addEventListener("click", (e) => {
        if (e.target === backdrop) backdrop.classList.remove("open");
      });
    });
  }

  function initSSE() {
    if (!window.EventSource) return;
    const es = new EventSource("/api/events");
    es.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data);
        if (msg.type === "menu_updated") {
          fetchContext();
        } else if (
          (msg.type === "order_updated" || msg.type === "payment_completed" || msg.type === "order_created") &&
          state.table &&
          msg.payload?.table_id === state.table.id
        ) {
          fetchContext();
        }
      } catch {
        // ignore parse errors
      }
    };
  }

  initEvents();
  fetchContext();
  initSSE();
})();
