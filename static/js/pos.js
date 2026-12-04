(() => {
  const state = {
    tab: "pos",
    tables: [],
    orders: [],
    selectedTableId: null,
    search: "",
    statusFilter: "all",
    paymentFilter: "all",
    menuCatalog: { categories: [], items: [], addon_groups: [] },
    dashboard: null,
    paymentTarget: null, // { mode: 'table'|'order', tableId, orderIds, total, title, orderNumbers }
    manualCart: [],
  };

  function todayIso() {
    const d = new Date(Date.now() + 7 * 3600 * 1000);
    return d.toISOString().slice(0, 10);
  }

  function shiftDateIso(days) {
    const d = new Date(Date.now() + 7 * 3600 * 1000 + days * 86400 * 1000);
    return d.toISOString().slice(0, 10);
  }

  function monthStartIso() {
    return `${todayIso().slice(0, 7)}-01`;
  }

  function formatMoney(n) {
    const num = Number(n || 0);
    return Number.isInteger(num)
      ? num.toLocaleString("th-TH")
      : num.toLocaleString("th-TH", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }

  function esc(str) {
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
    setTimeout(() => el.remove(), 3500);
  }

  function openModal(id) {
    document.getElementById(id).classList.add("open");
  }

  function closeModal(id) {
    document.getElementById(id).classList.remove("open");
  }

  async function apiJson(url, options = {}) {
    const res = await fetch(url, {
      headers: { "Content-Type": "application/json", ...(options.headers || {}) },
      ...options,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.detail || "เกิดข้อผิดพลาดในการเชื่อมต่อเซิร์ฟเวอร์");
    }
    return data;
  }

  // ---------- Navigation ----------
  function switchTab(tab) {
    state.tab = tab;
    ["pos", "dashboard", "menu", "qr"].forEach((t) => {
      document.getElementById(`tab-${t}`).style.display = t === tab ? "block" : "none";
    });
    document.querySelectorAll(".pos-nav-btn").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.tab === tab);
    });
    if (window.location.hash !== `#${tab}`) {
      history.replaceState(null, "", `#${tab}`);
    }
    if (tab === "dashboard") loadDashboard();
    if (tab === "menu") loadMenuCatalog();
    if (tab === "qr") loadQrSection();
  }

  // ---------- POS: Tables & Orders ----------
  async function loadPosData() {
    const params = new URLSearchParams();
    if (state.selectedTableId !== null) params.set("table_id", String(state.selectedTableId));
    if (state.statusFilter !== "all") params.set("status", state.statusFilter);
    if (state.paymentFilter !== "all") params.set("payment_status", state.paymentFilter);
    if (state.search.trim()) params.set("search", state.search.trim());

    const [tablesRes, ordersRes] = await Promise.all([
      apiJson("/api/tables"),
      apiJson(`/api/orders?${params.toString()}`),
    ]);

    state.tables = tablesRes.tables || [];
    state.orders = ordersRes.orders || [];
    renderPosKpis();
    renderTablesGrid();
    renderSelectedTablePanel();
    renderOrdersList();
  }

  function renderPosKpis() {
    const available = state.tables.filter((t) => t.status === "available").length;
    const activeCooking = state.tables.filter((t) => t.status === "has_order" || t.status === "cooking").length;
    const awaitingPay = state.tables.filter((t) => t.status === "awaiting_payment").length;
    const unpaidSum = state.tables.reduce((s, t) => s + Number(t.unpaid_total || 0), 0);

    document.getElementById("pos-kpis").innerHTML = `
      <div class="card kpi-card">
        <div class="kpi-label">โต๊ะว่าง</div>
        <div class="kpi-value" style="color:var(--green);">${available} / ${state.tables.length}</div>
      </div>
      <div class="card kpi-card">
        <div class="kpi-label">มีออเดอร์ / กำลังทำ</div>
        <div class="kpi-value" style="color:var(--primary);">${activeCooking} โต๊ะ</div>
      </div>
      <div class="card kpi-card">
        <div class="kpi-label">รอชำระเงิน</div>
        <div class="kpi-value" style="color:var(--purple);">${awaitingPay} โต๊ะ</div>
      </div>
      <div class="card kpi-card">
        <div class="kpi-label">ยอดรอเก็บเงินรวม</div>
        <div class="kpi-value">${formatMoney(unpaidSum)} บาท</div>
      </div>
    `;
  }

  function renderTablesGrid() {
    const grid = document.getElementById("tables-grid");
    grid.innerHTML = state.tables
      .map(
        (t) => `
      <button type="button" class="table-tile status-${esc(t.status)} ${state.selectedTableId === t.id ? "selected" : ""}" data-select-table="${t.id}">
        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:8px;">
          <strong style="font-size:1.05rem;">${esc(t.name)}</strong>
          <span class="badge badge-${esc(t.status)}">${esc(t.status_label)}</span>
        </div>
        <div style="font-size:0.82rem; color:var(--text-muted);">
          ${t.active_order_count > 0 ? `${t.active_order_count} ออเดอร์ค้างชำระ` : "พร้อมรับลูกค้า"}
        </div>
        <div style="font-weight:800; font-size:1rem; margin-top:4px; color:${t.unpaid_total > 0 ? "var(--primary)" : "var(--text-muted)"};">
          ${t.unpaid_total > 0 ? `${formatMoney(t.unpaid_total)} บาท` : "—"}
        </div>
      </button>`
      )
      .join("");
  }

  function renderSelectedTablePanel() {
    const panel = document.getElementById("selected-table-panel");
    if (state.selectedTableId === null) {
      panel.style.display = "none";
      document.getElementById("orders-panel-title").textContent = "รายการออเดอร์ทั้งหมด";
      return;
    }

    const t = state.tables.find((x) => x.id === state.selectedTableId);
    if (!t) {
      panel.style.display = "none";
      return;
    }

    document.getElementById("orders-panel-title").textContent = `ออเดอร์ของ ${t.name}`;
    panel.style.display = "block";

    const activeOrdersHtml = t.active_orders.length
      ? t.active_orders
          .map(
            (o) => `
          <div style="border:1px solid var(--border); border-radius:10px; padding:10px 12px; margin-bottom:8px; background:var(--surface-soft);">
            <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:6px;">
              <strong>${esc(o.order_number)}</strong>
              <span class="badge badge-${esc(o.status)}">${esc(o.status_label)}</span>
            </div>
            <div style="font-size:0.84rem; color:var(--text-muted); margin-bottom:6px;">
              ${o.items.map((it) => `${it.quantity}× ${esc(it.menu_item_name)}`).join(", ")}
            </div>
            <div style="display:flex; justify-content:space-between; align-items:center; gap:6px; flex-wrap:wrap;">
              <strong>${formatMoney(o.total_amount)} บาท</strong>
              <div style="display:flex; gap:6px;">
                ${o.status === "pending" ? `<button class="btn btn-warning btn-sm" data-set-status="${o.id}:cooking">🔥 กำลังทำ</button>` : ""}
                ${o.status === "pending" || o.status === "cooking" ? `<button class="btn btn-success btn-sm" data-set-status="${o.id}:served">✅ เสิร์ฟแล้ว</button>` : ""}
              </div>
            </div>
          </div>`
          )
          .join("")
      : `<div style="color:var(--text-muted); font-size:0.9rem; padding:10px 0;">โต๊ะนี้ว่าง ไม่มีออเดอร์ค้างชำระ</div>`;

    panel.innerHTML = `
      <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px; margin-bottom:12px;">
        <div>
          <h3 style="margin:0; font-size:1.08rem;">รายละเอียด ${esc(t.name)} <span class="badge badge-${esc(t.status)}">${esc(t.status_label)}</span></h3>
        </div>
        <div style="display:flex; gap:8px;">
          <a href="/t/${esc(t.qr_token)}" target="_blank" class="btn btn-outline btn-sm">📱 เปิดหน้า QR โต๊ะ</a>
          <button type="button" class="btn btn-outline btn-sm" data-manual-for-table="${t.id}">+ สั่งให้โต๊ะนี้</button>
        </div>
      </div>
      ${activeOrdersHtml}
      ${
        t.unpaid_total > 0
          ? `<button type="button" class="btn btn-success btn-block" style="margin-top:8px;" data-pay-table="${t.id}">
              💳 รับชำระเงินทั้งหมดของ${esc(t.name)} (${formatMoney(t.unpaid_total)} บาท) &amp; ปิดโต๊ะ
            </button>`
          : ""
      }
    `;
  }

  function renderOrdersList() {
    const list = document.getElementById("orders-list");
    if (!state.orders.length) {
      list.innerHTML = `<div style="text-align:center; padding:32px; color:var(--text-muted);">ไม่พบรายการออเดอร์ตามเงื่อนไขที่เลือก</div>`;
      return;
    }

    list.innerHTML = state.orders
      .map((o) => {
        const canEditStatus = o.status !== "cancelled";
        const isUnpaid = o.payment_status === "unpaid" && o.status !== "cancelled";
        return `
        <div class="card order-card" style="box-shadow:none;">
          <div class="order-card-head">
            <div>
              <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
                <strong style="font-size:1rem;">${esc(o.order_number)}</strong>
                <span class="badge" style="background:var(--surface-soft);">${esc(o.table_name)}</span>
                <span class="badge badge-${esc(o.status)}">${esc(o.status_label)}</span>
                <span class="badge badge-${esc(o.payment_status)}">${esc(o.payment_status_label)}</span>
              </div>
              <div style="font-size:0.78rem; color:var(--text-muted); margin-top:3px;">
                สั่งเมื่อ ${esc(o.created_at)} • ช่องทาง: ${o.source === "qr" ? "QR โต๊ะ" : "POS หน้าร้าน"}
                ${o.paid_at ? ` • ชำระเมื่อ ${esc(o.paid_at)} (${esc(o.payment_method_label)})` : ""}
              </div>
            </div>
            <div style="font-weight:800; font-size:1.1rem; color:var(--primary); white-space:nowrap;">
              ${formatMoney(o.total_amount)} ฿
            </div>
          </div>

          <div class="order-items-box">
            ${o.items
              .map((it) => {
                const adText = (it.addons || [])
                  .map((a) => `${esc(a.name)}${a.price > 0 ? ` (+${formatMoney(a.price)})` : ""}`)
                  .join(", ");
                return `
                <div class="order-item-row">
                  <div>
                    <div><strong>${it.quantity}×</strong> ${esc(it.menu_item_name)} <span style="color:var(--text-muted); font-size:0.8rem;">(@${formatMoney(it.unit_price + it.addons_unit_total)})</span></div>
                    ${adText ? `<div style="font-size:0.79rem; color:var(--text-muted);">+ ${adText}</div>` : ""}
                    ${it.note ? `<div style="font-size:0.79rem; color:var(--primary);">หมายเหตุ: ${esc(it.note)}</div>` : ""}
                  </div>
                  <div style="font-weight:700; white-space:nowrap;">${formatMoney(it.line_total)} ฿</div>
                </div>`;
              })
              .join("")}
          </div>

          ${o.customer_note ? `<div style="font-size:0.84rem; color:var(--primary); margin-bottom:10px;">📝 หมายเหตุออเดอร์: ${esc(o.customer_note)}</div>` : ""}

          <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px;">
            <div style="display:flex; gap:6px; flex-wrap:wrap;">
              ${canEditStatus && o.status === "pending" ? `<button type="button" class="btn btn-warning btn-sm" data-set-status="${o.id}:cooking">🔥 กำลังทำอาหาร</button>` : ""}
              ${canEditStatus && (o.status === "pending" || o.status === "cooking") ? `<button type="button" class="btn btn-success btn-sm" data-set-status="${o.id}:served">✅ เสิร์ฟแล้ว</button>` : ""}
              ${canEditStatus && o.status === "served" && o.payment_status === "unpaid" ? `<button type="button" class="btn btn-outline btn-sm" data-set-status="${o.id}:cooking">↩️ กลับไปกำลังทำ</button>` : ""}
              ${isUnpaid ? `<button type="button" class="btn btn-danger-outline btn-sm" data-set-status="${o.id}:cancelled">✕ ยกเลิก</button>` : ""}
            </div>
            <div style="display:flex; gap:6px;">
              ${isUnpaid ? `<button type="button" class="btn btn-primary btn-sm" data-pay-order="${o.id}">💳 รับชำระเงิน</button>` : ""}
              ${o.payment_id ? `<a href="/receipt/${o.payment_id}" target="_blank" class="btn btn-outline btn-sm">🧾 ใบเสร็จ (${esc(o.receipt_number)})</a>` : ""}
            </div>
          </div>
        </div>`;
      })
      .join("");
  }

  async function updateOrderStatus(orderId, newStatus) {
    if (newStatus === "cancelled" && !confirm("ต้องการยกเลิกออเดอร์นี้ใช่หรือไม่?")) {
      return;
    }
    try {
      await apiJson(`/api/orders/${orderId}/status`, {
        method: "PATCH",
        body: JSON.stringify({ status: newStatus }),
      });
      showToast("อัปเดตสถานะออเดอร์เรียบร้อย", "success");
      await loadPosData();
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  // ---------- Payment ----------
  function openPaymentForTable(tableId) {
    const t = state.tables.find((x) => x.id === tableId);
    if (!t || !t.active_orders.length) return;
    state.paymentTarget = {
      mode: "table",
      tableId: t.id,
      orderIds: t.active_orders.map((o) => o.id),
      total: t.unpaid_total,
      title: `ชำระเงินรวม ${t.name}`,
      orderNumbers: t.active_orders.map((o) => o.order_number),
    };
    showPaymentModal();
  }

  function openPaymentForOrder(orderId) {
    const o = state.orders.find((x) => x.id === orderId);
    if (!o) return;
    state.paymentTarget = {
      mode: "order",
      tableId: o.table_id,
      orderIds: [o.id],
      total: o.total_amount,
      title: `ชำระเงิน ${o.order_number} (${o.table_name})`,
      orderNumbers: [o.order_number],
    };
    showPaymentModal();
  }

  function showPaymentModal() {
    const p = state.paymentTarget;
    if (!p) return;
    document.getElementById("pay-modal-title").textContent = `💳 ${p.title}`;
    document.getElementById("pay-summary-box").innerHTML = `
      <div style="font-size:0.86rem; color:var(--text-muted); margin-bottom:4px;">ออเดอร์: ${esc(p.orderNumbers.join(", "))}</div>
      <div style="display:flex; justify-content:space-between; align-items:center;">
        <span style="font-weight:700;">ยอดที่ต้องชำระ</span>
        <span style="font-size:1.45rem; font-weight:800; color:var(--primary);">${formatMoney(p.total)} บาท</span>
      </div>
    `;
    document.querySelector('input[name="pay-method"][value="cash"]').checked = true;
    document.getElementById("pay-cash-section").style.display = "block";
    document.getElementById("pay-received-input").value = String(p.total);
    document.getElementById("pay-note-input").value = "";
    updateChangeDisplay();
    openModal("payment-modal");
  }

  function updateChangeDisplay() {
    if (!state.paymentTarget) return;
    const received = Number(document.getElementById("pay-received-input").value || 0);
    const change = received - state.paymentTarget.total;
    const el = document.getElementById("pay-change-display");
    if (change < 0) {
      el.style.color = "var(--red)";
      el.textContent = `ขาดอีก ${formatMoney(Math.abs(change))} บาท`;
    } else {
      el.style.color = "var(--green)";
      el.textContent = `${formatMoney(change)} บาท`;
    }
  }

  async function confirmPayment() {
    if (!state.paymentTarget) return;
    const method = document.querySelector('input[name="pay-method"]:checked').value;
    const received = method === "cash" ? Number(document.getElementById("pay-received-input").value || 0) : state.paymentTarget.total;
    const note = document.getElementById("pay-note-input").value.trim();

    if (method === "cash" && received < state.paymentTarget.total) {
      showToast("ยอดเงินสดที่รับมาน้อยกว่ายอดที่ต้องชำระ", "error");
      return;
    }

    const btn = document.getElementById("confirm-payment-btn");
    btn.disabled = true;
    try {
      const res = await apiJson("/api/payments", {
        method: "POST",
        body: JSON.stringify({
          table_id: state.paymentTarget.tableId,
          order_ids: state.paymentTarget.orderIds,
          method,
          received_amount: received,
          note,
        }),
      });
      closeModal("payment-modal");
      showToast(`ชำระเงินสำเร็จ (${res.receipt_number}) • โต๊ะสถานะ: ${res.table_status_label}`, "success");
      await loadPosData();
      if (state.tab === "dashboard") await loadDashboard();
      window.open(`/receipt/${res.payment_id}`, "_blank");
    } catch (err) {
      showToast(err.message, "error");
    } finally {
      btn.disabled = false;
    }
  }

  // ---------- Manual POS Order ----------
  async function openManualOrderModal(preselectTableId = null) {
    if (!state.menuCatalog.items.length) {
      await loadMenuCatalog();
    }
    state.manualCart = [];
    document.getElementById("manual-order-note").value = "";
    const sel = document.getElementById("manual-table-select");
    sel.innerHTML = state.tables
      .map((t) => `<option value="${t.id}">${esc(t.name)} (${esc(t.status_label)})</option>`)
      .join("");
    if (preselectTableId) sel.value = String(preselectTableId);

    const picker = document.getElementById("manual-menu-picker");
    picker.innerHTML = state.menuCatalog.items
      .filter((it) => it.is_available)
      .map(
        (it) => `
      <div style="display:flex; justify-content:space-between; align-items:center; padding:8px 10px; border:1px solid var(--border); border-radius:10px; margin-bottom:7px;">
        <div>
          <div style="font-weight:700; font-size:0.9rem;">${esc(it.image_emoji)} ${esc(it.name)}</div>
          <div style="font-size:0.8rem; color:var(--primary);">${formatMoney(it.price)} บาท</div>
        </div>
        <button type="button" class="btn btn-outline btn-sm" data-manual-add="${it.id}">+ เพิ่ม</button>
      </div>`
      )
      .join("");

    renderManualCart();
    openModal("manual-order-modal");
  }

  function renderManualCart() {
    const list = document.getElementById("manual-cart-list");
    const total = state.manualCart.reduce((s, c) => s + c.price * c.quantity, 0);
    document.getElementById("manual-cart-total").textContent = `${formatMoney(total)} บาท`;

    if (!state.manualCart.length) {
      list.innerHTML = `<div style="color:var(--text-muted); font-size:0.86rem; padding:12px 0;">ยังไม่ได้เลือกรายการอาหาร</div>`;
      return;
    }
    list.innerHTML = state.manualCart
      .map(
        (c, idx) => `
      <div style="background:#fff; border:1px solid var(--border); border-radius:8px; padding:8px; margin-bottom:6px;">
        <div style="display:flex; justify-content:space-between; align-items:center; gap:6px;">
          <strong style="font-size:0.88rem;">${esc(c.name)}</strong>
          <span>${formatMoney(c.price * c.quantity)} ฿</span>
        </div>
        <div style="display:flex; justify-content:space-between; align-items:center; gap:6px; margin-top:6px;">
          <input type="text" class="input" style="padding:4px 8px; font-size:0.78rem;" placeholder="หมายเหตุ" value="${esc(c.note)}" data-manual-note="${idx}" />
          <div class="stepper" style="padding:2px 6px;">
            <button type="button" data-manual-dec="${idx}">−</button>
            <span>${c.quantity}</span>
            <button type="button" data-manual-inc="${idx}">+</button>
          </div>
        </div>
      </div>`
      )
      .join("");
  }

  async function submitManualOrder() {
    if (!state.manualCart.length) {
      showToast("กรุณาเลือกอาหารอย่างน้อย 1 รายการ", "error");
      return;
    }
    const tableId = Number(document.getElementById("manual-table-select").value);
    const note = document.getElementById("manual-order-note").value.trim();
    try {
      const order = await apiJson("/api/orders", {
        method: "POST",
        body: JSON.stringify({
          table_id: tableId,
          customer_note: note,
          items: state.manualCart.map((c) => ({
            menu_item_id: c.menu_item_id,
            quantity: c.quantity,
            addon_ids: [],
            note: c.note || "",
          })),
        }),
      });
      closeModal("manual-order-modal");
      showToast(`สร้างออเดอร์ ${order.order_number} เรียบร้อย`, "success");
      await loadPosData();
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  // ---------- Dashboard & Reports ----------
  async function loadDashboard() {
    const dFrom = document.getElementById("dash-date-from").value || todayIso();
    const dTo = document.getElementById("dash-date-to").value || todayIso();
    const data = await apiJson(`/api/dashboard?date_from=${encodeURIComponent(dFrom)}&date_to=${encodeURIComponent(dTo)}`);
    state.dashboard = data;
    renderDashboard();
  }

  function renderDashboard() {
    const d = state.dashboard;
    if (!d) return;
    const s = d.summary;

    document.getElementById("dash-kpis").innerHTML = `
      <div class="card kpi-card">
        <div class="kpi-label">ยอดขายวันนี้ (${esc(d.today)})</div>
        <div class="kpi-value" style="color:var(--primary);">${formatMoney(s.today_sales)} ฿</div>
      </div>
      <div class="card kpi-card">
        <div class="kpi-label">ยอดขายช่วงที่เลือก</div>
        <div class="kpi-value" style="color:var(--green);">${formatMoney(s.range_sales)} ฿</div>
      </div>
      <div class="card kpi-card">
        <div class="kpi-label">จำนวนออเดอร์ (ช่วงที่เลือก)</div>
        <div class="kpi-value">${s.total_orders} <span style="font-size:0.85rem; font-weight:500; color:var(--text-muted);">(จ่ายแล้ว ${s.paid_orders_count})</span></div>
      </div>
      <div class="card kpi-card">
        <div class="kpi-label">จำนวนรายการอาหารที่ขาย</div>
        <div class="kpi-value">${s.items_sold_count} จาน</div>
      </div>
      <div class="card kpi-card">
        <div class="kpi-label">ออเดอร์ค้างชำระปัจจุบัน</div>
        <div class="kpi-value" style="color:var(--amber);">${s.unpaid_orders_count}</div>
      </div>
      <div class="card kpi-card">
        <div class="kpi-label">ยอดขายสะสมทั้งหมด</div>
        <div class="kpi-value">${formatMoney(s.all_time_sales)} ฿</div>
      </div>
    `;

    // Top 5
    const topWrap = document.getElementById("dash-top-selling");
    if (!d.top_selling.length) {
      topWrap.innerHTML = `<div style="color:var(--text-muted); padding:12px 0;">ยังไม่มีรายการขายที่ชำระเงินในช่วงวันที่นี้</div>`;
    } else {
      const maxQty = Math.max(...d.top_selling.map((x) => x.quantity_sold), 1);
      topWrap.innerHTML = d.top_selling
        .map(
          (item, i) => `
        <div style="margin-bottom:12px;">
          <div style="display:flex; justify-content:space-between; font-size:0.9rem; margin-bottom:4px;">
            <span><strong>#${i + 1} ${esc(item.menu_item_name)}</strong> (${item.quantity_sold} จาน)</span>
            <strong style="color:var(--primary);">${formatMoney(item.revenue)} ฿</strong>
          </div>
          <div class="bar-track"><div class="bar-fill" style="width:${Math.round((item.quantity_sold / maxQty) * 100)}%;"></div></div>
        </div>`
        )
        .join("");
    }

    // Daily Sales
    const dailyWrap = document.getElementById("dash-daily-sales");
    if (!d.daily_sales.length) {
      dailyWrap.innerHTML = `<div style="color:var(--text-muted); padding:12px 0;">ไม่พบยอดชำระเงินในช่วงวันที่นี้</div>`;
    } else {
      const maxRev = Math.max(...d.daily_sales.map((x) => x.total_amount), 1);
      dailyWrap.innerHTML = `
        <table class="data-table">
          <thead>
            <tr>
              <th>วันที่</th>
              <th class="text-right">บิล</th>
              <th class="text-right">เงินสด</th>
              <th class="text-right">โอน/QR</th>
              <th class="text-right">รวม</th>
            </tr>
          </thead>
          <tbody>
            ${d.daily_sales
              .map(
                (day) => `
              <tr>
                <td>
                  <div><strong>${esc(day.date)}</strong></div>
                  <div class="bar-track" style="height:6px; margin-top:4px;"><div class="bar-fill" style="width:${Math.round((day.total_amount / maxRev) * 100)}%;"></div></div>
                </td>
                <td class="text-right">${day.payment_count}</td>
                <td class="text-right">${formatMoney(day.cash_amount)}</td>
                <td class="text-right">${formatMoney(day.transfer_amount)}</td>
                <td class="text-right"><strong>${formatMoney(day.total_amount)} ฿</strong></td>
              </tr>`
              )
              .join("")}
          </tbody>
        </table>`;
    }

    // Menu Sales Report
    document.getElementById("dash-menu-sales").innerHTML = `
      <table class="data-table">
        <thead>
          <tr>
            <th>เมนูอาหาร</th>
            <th>หมวดหมู่</th>
            <th class="text-right">ราคาปัจจุบัน</th>
            <th class="text-right">ขายได้ (รายการ)</th>
            <th class="text-right">รายได้รวม (บาท)</th>
          </tr>
        </thead>
        <tbody>
          ${d.menu_sales
            .map(
              (m) => `
            <tr>
              <td><strong>${esc(m.menu_item_name)}</strong></td>
              <td>${esc(m.category_name)}</td>
              <td class="text-right">${formatMoney(m.current_price)}</td>
              <td class="text-right"><strong>${m.quantity_sold}</strong></td>
              <td class="text-right" style="color:var(--primary); font-weight:700;">${formatMoney(m.revenue)}</td>
            </tr>`
            )
            .join("")}
        </tbody>
      </table>`;

    // Unpaid vs Paid orders
    document.getElementById("dash-unpaid-count").textContent = String(d.unpaid_orders.length);
    document.getElementById("dash-unpaid-table").innerHTML = d.unpaid_orders.length
      ? `<table class="data-table">
          <thead><tr><th>ออเดอร์</th><th>โต๊ะ</th><th>สถานะ</th><th class="text-right">ยอด</th><th></th></tr></thead>
          <tbody>
            ${d.unpaid_orders
              .map(
                (o) => `
              <tr>
                <td><strong>${esc(o.order_number)}</strong><div style="font-size:0.75rem; color:var(--text-muted);">${esc(o.created_at)}</div></td>
                <td>${esc(o.table_name)}</td>
                <td><span class="badge badge-${esc(o.status)}">${esc(o.status_label)}</span></td>
                <td class="text-right"><strong>${formatMoney(o.total_amount)}</strong></td>
                <td class="text-right"><button type="button" class="btn btn-primary btn-sm" data-dash-pay="${o.id}">คิดเงิน</button></td>
              </tr>`
              )
              .join("")}
          </tbody>
        </table>`
      : `<div style="color:var(--text-muted); padding:10px 0;">ไม่มีออเดอร์ค้างชำระ</div>`;

    document.getElementById("dash-paid-count").textContent = String(d.paid_orders.length);
    document.getElementById("dash-paid-table").innerHTML = d.paid_orders.length
      ? `<table class="data-table">
          <thead><tr><th>ออเดอร์</th><th>โต๊ะ</th><th>วิธีชำระ</th><th class="text-right">ยอด</th><th></th></tr></thead>
          <tbody>
            ${d.paid_orders
              .map(
                (o) => `
              <tr>
                <td><strong>${esc(o.order_number)}</strong><div style="font-size:0.75rem; color:var(--text-muted);">${esc(o.paid_at)}</div></td>
                <td>${esc(o.table_name)}</td>
                <td>${esc(o.payment_method_label)}</td>
                <td class="text-right"><strong>${formatMoney(o.total_amount)}</strong></td>
                <td class="text-right">${o.payment_id ? `<a href="/receipt/${o.payment_id}" target="_blank" class="btn btn-outline btn-sm">🧾 ใบเสร็จ</a>` : ""}</td>
              </tr>`
              )
              .join("")}
          </tbody>
        </table>`
      : `<div style="color:var(--text-muted); padding:10px 0;">ยังไม่มีออเดอร์ที่ชำระแล้วในช่วงนี้</div>`;
  }

  // ---------- Menu & Add-on Manager ----------
  async function loadMenuCatalog() {
    state.menuCatalog = await apiJson("/api/menu");
    renderMenuManager();
  }

  function renderMenuManager() {
    const items = state.menuCatalog.items || [];
    const groups = state.menuCatalog.addon_groups || [];

    document.getElementById("manage-menu-table").innerHTML = `
      <table class="data-table">
        <thead>
          <tr>
            <th>เมนู</th>
            <th>หมวดหมู่</th>
            <th class="text-right">ราคา</th>
            <th>สถานะขาย</th>
            <th></th>
          </tr>
        </thead>
        <tbody>
          ${items
            .map(
              (it) => `
            <tr>
              <td>
                <strong>${esc(it.image_emoji)} ${esc(it.name)}</strong>
                ${it.addon_groups.length ? `<div style="font-size:0.75rem; color:var(--text-muted);">Add-on: ${it.addon_groups.map((g) => esc(g.name)).join(", ")}</div>` : ""}
              </td>
              <td>${esc(it.category_name)}</td>
              <td class="text-right">${esc(it.price_prefix)}${formatMoney(it.price)}</td>
              <td>
                <button type="button" class="btn btn-sm ${it.is_available ? "btn-success" : "btn-outline"}" data-toggle-item="${it.id}:${it.is_available ? 0 : 1}">
                  ${it.is_available ? "เปิดขาย" : "หมดชั่วคราว"}
                </button>
              </td>
              <td class="text-right">
                <button type="button" class="btn btn-outline btn-sm" data-edit-item="${it.id}">แก้ไข</button>
              </td>
            </tr>`
            )
            .join("")}
        </tbody>
      </table>`;

    document.getElementById("manage-addons-list").innerHTML = groups
      .map(
        (g) => `
      <div style="border:1px solid var(--border); border-radius:12px; padding:12px; margin-bottom:12px;">
        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:8px;">
          <div>
            <strong>${esc(g.name)}</strong>
            <span class="badge" style="background:var(--surface-soft); margin-left:6px;">${g.selection_type === "single" ? "เลือกได้ 1" : "เลือกได้หลาย"}</span>
          </div>
          <button type="button" class="btn btn-outline btn-sm" data-open-add-addon="${g.id}">+ เพิ่มตัวเลือก</button>
        </div>
        ${
          g.addons.length
            ? g.addons
                .map(
                  (a) => `
              <div style="display:flex; justify-content:space-between; align-items:center; padding:6px 0; border-top:1px dashed var(--border); font-size:0.88rem;">
                <span>${esc(a.name)}</span>
                <div style="display:flex; align-items:center; gap:8px;">
                  <strong style="color:var(--primary);">+${formatMoney(a.price)} ฿</strong>
                  <button type="button" class="btn btn-sm ${a.is_available ? "btn-outline" : "btn-danger-outline"}" data-toggle-addon="${a.id}:${a.is_available ? 0 : 1}">
                    ${a.is_available ? "พร้อม" : "หมด"}
                  </button>
                </div>
              </div>`
                )
                .join("")
            : `<div style="font-size:0.84rem; color:var(--text-muted);">ยังไม่มีตัวเลือกในกลุ่มนี้</div>`
        }
      </div>`
      )
      .join("");
  }

  function openMenuItemModal(itemId = null) {
    const catSelect = document.getElementById("item-cat-select");
    catSelect.innerHTML = state.menuCatalog.categories
      .map((c) => `<option value="${c.id}">${esc(c.name)}</option>`)
      .join("");

    const item = itemId ? state.menuCatalog.items.find((x) => x.id === itemId) : null;
    document.getElementById("menu-item-modal-title").textContent = item ? `แก้ไขเมนู: ${item.name}` : "เพิ่มเมนูอาหาร";
    document.getElementById("edit-item-id").value = item ? String(item.id) : "";
    if (item) catSelect.value = String(item.category_id);
    document.getElementById("item-name-input").value = item ? item.name : "";
    document.getElementById("item-emoji-input").value = item ? item.image_emoji : "🍽️";
    document.getElementById("item-price-input").value = item ? String(item.price) : "";
    document.getElementById("item-prefix-input").value = item ? item.price_prefix : "";
    document.getElementById("item-desc-input").value = item ? item.description : "";

    const attached = new Set(item ? item.addon_group_ids : []);
    document.getElementById("item-modal-group-checks").innerHTML = state.menuCatalog.addon_groups
      .map(
        (g) => `
      <label class="addon-option">
        <span style="display:flex; align-items:center; gap:8px;">
          <input type="checkbox" value="${g.id}" ${attached.has(g.id) ? "checked" : ""} />
          <span>${esc(g.name)}</span>
        </span>
        <span style="font-size:0.78rem; color:var(--text-muted);">${g.selection_type === "single" ? "เลือก 1" : "เลือกหลาย"}</span>
      </label>`
      )
      .join("");

    openModal("menu-item-modal");
  }

  async function saveMenuItem() {
    const editId = document.getElementById("edit-item-id").value;
    const groupIds = Array.from(document.querySelectorAll("#item-modal-group-checks input:checked")).map((el) =>
      Number(el.value)
    );
    const payload = {
      category_id: Number(document.getElementById("item-cat-select").value),
      name: document.getElementById("item-name-input").value.trim(),
      image_emoji: document.getElementById("item-emoji-input").value.trim() || "🍽️",
      price: Number(document.getElementById("item-price-input").value || 0),
      price_prefix: document.getElementById("item-prefix-input").value,
      description: document.getElementById("item-desc-input").value.trim(),
      addon_group_ids: groupIds,
    };

    if (!payload.name) {
      showToast("กรุณากรอกชื่อเมนู", "error");
      return;
    }

    try {
      if (editId) {
        await apiJson(`/api/menu/items/${editId}`, { method: "PATCH", body: JSON.stringify(payload) });
        showToast("แก้ไขเมนูเรียบร้อย", "success");
      } else {
        await apiJson("/api/menu/items", { method: "POST", body: JSON.stringify(payload) });
        showToast("เพิ่มเมนูใหม่เรียบร้อย", "success");
      }
      closeModal("menu-item-modal");
      await loadMenuCatalog();
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  // ---------- QR Codes ----------
  async function loadQrSection() {
    if (!state.tables.length) {
      await loadPosData();
    }
    const info = await apiJson("/api/server-info");
    const mode = document.getElementById("qr-host-mode").value;
    const baseUrl = mode === "lan" ? info.lan_url : info.base_url;
    document.getElementById("qr-url-hint").textContent = `Base URL ที่ฝังใน QR Code: ${baseUrl}`;

    document.getElementById("qr-grid").innerHTML = state.tables
      .map((t) => {
        const target = `${baseUrl}/t/${t.qr_token}`;
        return `
        <div class="card qr-card">
          <div style="font-size:1.15rem; font-weight:800; color:var(--primary);">🌶️ นัวร์เวอร์ ยางเอน</div>
          <div style="font-size:1.3rem; font-weight:800; margin-top:4px;">${esc(t.name)}</div>
          <img src="/api/tables/${t.id}/qr.svg?host_mode=${encodeURIComponent(mode)}" alt="QR ${esc(t.name)}" />
          <div style="font-size:0.78rem; color:var(--text-muted); word-break:break-all; margin-bottom:10px;">${esc(target)}</div>
          <a href="/t/${esc(t.qr_token)}" target="_blank" class="btn btn-outline btn-sm no-print">เปิดหน้าลูกค้า (${esc(t.name)}) →</a>
        </div>`;
      })
      .join("");
  }

  // ---------- Event Wiring ----------
  function initEvents() {
    document.querySelectorAll(".pos-nav-btn").forEach((btn) => {
      btn.addEventListener("click", () => switchTab(btn.dataset.tab));
    });

    document.getElementById("refresh-pos-btn").addEventListener("click", loadPosData);
    document.getElementById("clear-table-filter-btn").addEventListener("click", () => {
      state.selectedTableId = null;
      loadPosData();
    });

    let searchTimer = null;
    document.getElementById("order-search-input").addEventListener("input", (e) => {
      state.search = e.target.value;
      clearTimeout(searchTimer);
      searchTimer = setTimeout(loadPosData, 200);
    });
    document.getElementById("order-status-filter").addEventListener("change", (e) => {
      state.statusFilter = e.target.value;
      loadPosData();
    });
    document.getElementById("order-payment-filter").addEventListener("change", (e) => {
      state.paymentFilter = e.target.value;
      loadPosData();
    });

    document.getElementById("tables-grid").addEventListener("click", (e) => {
      const tile = e.target.closest("[data-select-table]");
      if (!tile) return;
      const tid = Number(tile.dataset.selectTable);
      state.selectedTableId = state.selectedTableId === tid ? null : tid;
      loadPosData();
    });

    document.getElementById("tab-pos").addEventListener("click", (e) => {
      const stBtn = e.target.closest("[data-set-status]");
      if (stBtn) {
        const [oid, st] = stBtn.dataset.setStatus.split(":");
        updateOrderStatus(Number(oid), st);
        return;
      }
      const payTableBtn = e.target.closest("[data-pay-table]");
      if (payTableBtn) {
        openPaymentForTable(Number(payTableBtn.dataset.payTable));
        return;
      }
      const payOrderBtn = e.target.closest("[data-pay-order]");
      if (payOrderBtn) {
        openPaymentForOrder(Number(payOrderBtn.dataset.payOrder));
        return;
      }
      const manualTableBtn = e.target.closest("[data-manual-for-table]");
      if (manualTableBtn) {
        openManualOrderModal(Number(manualTableBtn.dataset.manualForTable));
      }
    });

    // Payment modal events
    document.querySelectorAll('input[name="pay-method"]').forEach((r) => {
      r.addEventListener("change", () => {
        document.getElementById("pay-cash-section").style.display = r.value === "cash" && r.checked ? "block" : "none";
      });
    });
    document.getElementById("pay-received-input").addEventListener("input", updateChangeDisplay);
    document.getElementById("pay-exact-btn").addEventListener("click", () => {
      if (!state.paymentTarget) return;
      document.getElementById("pay-received-input").value = String(state.paymentTarget.total);
      updateChangeDisplay();
    });
    document.querySelectorAll("[data-cash-preset]").forEach((b) => {
      b.addEventListener("click", () => {
        document.getElementById("pay-received-input").value = b.dataset.cashPreset;
        updateChangeDisplay();
      });
    });
    document.getElementById("confirm-payment-btn").addEventListener("click", confirmPayment);

    // Manual order modal events
    document.getElementById("open-manual-order-btn").addEventListener("click", () => openManualOrderModal());
    document.getElementById("manual-menu-picker").addEventListener("click", (e) => {
      const btn = e.target.closest("[data-manual-add]");
      if (!btn) return;
      const item = state.menuCatalog.items.find((x) => x.id === Number(btn.dataset.manualAdd));
      if (!item) return;
      const existing = state.manualCart.find((c) => c.menu_item_id === item.id && !c.note);
      if (existing) existing.quantity += 1;
      else state.manualCart.push({ menu_item_id: item.id, name: item.name, price: item.price, quantity: 1, note: "" });
      renderManualCart();
    });
    document.getElementById("manual-cart-list").addEventListener("click", (e) => {
      const dec = e.target.closest("[data-manual-dec]");
      const inc = e.target.closest("[data-manual-inc]");
      if (dec) {
        const idx = Number(dec.dataset.manualDec);
        if (state.manualCart[idx].quantity > 1) state.manualCart[idx].quantity -= 1;
        else state.manualCart.splice(idx, 1);
        renderManualCart();
      } else if (inc) {
        const idx = Number(inc.dataset.manualInc);
        state.manualCart[idx].quantity += 1;
        renderManualCart();
      }
    });
    document.getElementById("manual-cart-list").addEventListener("input", (e) => {
      const inp = e.target.closest("[data-manual-note]");
      if (!inp) return;
      state.manualCart[Number(inp.dataset.manualNote)].note = inp.value;
    });
    document.getElementById("submit-manual-order-btn").addEventListener("click", submitManualOrder);

    // Dashboard events
    document.getElementById("dash-date-from").value = todayIso();
    document.getElementById("dash-date-to").value = todayIso();
    document.getElementById("dash-apply-btn").addEventListener("click", loadDashboard);
    document.getElementById("dash-preset-today").addEventListener("click", () => {
      document.getElementById("dash-date-from").value = todayIso();
      document.getElementById("dash-date-to").value = todayIso();
      loadDashboard();
    });
    document.getElementById("dash-preset-7d").addEventListener("click", () => {
      document.getElementById("dash-date-from").value = shiftDateIso(-6);
      document.getElementById("dash-date-to").value = todayIso();
      loadDashboard();
    });
    document.getElementById("dash-preset-month").addEventListener("click", () => {
      document.getElementById("dash-date-from").value = monthStartIso();
      document.getElementById("dash-date-to").value = todayIso();
      loadDashboard();
    });
    document.getElementById("tab-dashboard").addEventListener("click", async (e) => {
      const btn = e.target.closest("[data-dash-pay]");
      if (!btn) return;
      const oid = Number(btn.dataset.dashPay);
      if (!state.orders.length) await loadPosData();
      const order = state.dashboard?.unpaid_orders?.find((x) => x.id === oid);
      if (!order) return;
      state.paymentTarget = {
        mode: "order",
        tableId: order.table_id,
        orderIds: [order.id],
        total: order.total_amount,
        title: `ชำระเงิน ${order.order_number} (${order.table_name})`,
        orderNumbers: [order.order_number],
      };
      showPaymentModal();
    });

    // Menu Manager events
    document.getElementById("open-add-item-btn").addEventListener("click", () => openMenuItemModal());
    document.getElementById("save-menu-item-btn").addEventListener("click", saveMenuItem);
    document.getElementById("open-add-cat-btn").addEventListener("click", () => {
      document.getElementById("new-cat-name").value = "";
      openModal("category-modal");
    });
    document.getElementById("save-category-btn").addEventListener("click", async () => {
      const name = document.getElementById("new-cat-name").value.trim();
      if (!name) return;
      try {
        await apiJson("/api/menu/categories", { method: "POST", body: JSON.stringify({ name, sort_order: 50 }) });
        closeModal("category-modal");
        showToast("เพิ่มหมวดหมู่เรียบร้อย", "success");
        await loadMenuCatalog();
      } catch (err) {
        showToast(err.message, "error");
      }
    });

    document.getElementById("open-add-group-btn").addEventListener("click", () => {
      document.getElementById("new-group-name").value = "";
      openModal("addon-group-modal");
    });
    document.getElementById("save-addon-group-btn").addEventListener("click", async () => {
      const name = document.getElementById("new-group-name").value.trim();
      const selection_type = document.getElementById("new-group-type").value;
      if (!name) return;
      try {
        await apiJson("/api/menu/addon-groups", {
          method: "POST",
          body: JSON.stringify({ name, selection_type, is_required: false }),
        });
        closeModal("addon-group-modal");
        showToast("เพิ่มกลุ่ม Add-on เรียบร้อย", "success");
        await loadMenuCatalog();
      } catch (err) {
        showToast(err.message, "error");
      }
    });

    document.getElementById("save-addon-btn").addEventListener("click", async () => {
      const group_id = Number(document.getElementById("addon-target-group-id").value);
      const name = document.getElementById("new-addon-name").value.trim();
      const price = Number(document.getElementById("new-addon-price").value || 0);
      if (!name) return;
      try {
        await apiJson("/api/menu/addons", { method: "POST", body: JSON.stringify({ group_id, name, price }) });
        closeModal("addon-item-modal");
        showToast("เพิ่ม Add-on เรียบร้อย", "success");
        await loadMenuCatalog();
      } catch (err) {
        showToast(err.message, "error");
      }
    });

    document.getElementById("tab-menu").addEventListener("click", async (e) => {
      const toggleItem = e.target.closest("[data-toggle-item]");
      if (toggleItem) {
        const [id, avail] = toggleItem.dataset.toggleItem.split(":");
        await apiJson(`/api/menu/items/${id}`, {
          method: "PATCH",
          body: JSON.stringify({ is_available: avail === "1" }),
        });
        await loadMenuCatalog();
        return;
      }
      const editBtn = e.target.closest("[data-edit-item]");
      if (editBtn) {
        openMenuItemModal(Number(editBtn.dataset.editItem));
        return;
      }
      const addAddonBtn = e.target.closest("[data-open-add-addon]");
      if (addAddonBtn) {
        document.getElementById("addon-target-group-id").value = addAddonBtn.dataset.openAddAddon;
        document.getElementById("new-addon-name").value = "";
        document.getElementById("new-addon-price").value = "0";
        openModal("addon-item-modal");
        return;
      }
      const toggleAddon = e.target.closest("[data-toggle-addon]");
      if (toggleAddon) {
        const [id, avail] = toggleAddon.dataset.toggleAddon.split(":");
        await apiJson(`/api/menu/addons/${id}`, {
          method: "PATCH",
          body: JSON.stringify({ is_available: avail === "1" }),
        });
        await loadMenuCatalog();
      }
    });

    // QR events
    document.getElementById("qr-host-mode").addEventListener("change", loadQrSection);

    // Modals close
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
    const indicator = document.getElementById("sse-indicator");
    const es = new EventSource("/api/events");
    es.onopen = () => {
      indicator.className = "badge badge-available";
      indicator.textContent = "● ออนไลน์เรียลไทม์";
    };
    es.onerror = () => {
      indicator.className = "badge badge-has_order";
      indicator.textContent = "● กำลังเชื่อมต่อใหม่...";
    };
    es.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data);
        if (msg.type === "order_created") {
          showToast(
            `🔔 ออเดอร์ใหม่! ${msg.payload.table_name} (${msg.payload.order_number}) • ${formatMoney(msg.payload.total_amount)} ฿`,
            "info"
          );
          loadPosData();
          if (state.tab === "dashboard") loadDashboard();
        } else if (msg.type === "order_updated" || msg.type === "payment_completed") {
          loadPosData();
          if (state.tab === "dashboard") loadDashboard();
        } else if (msg.type === "menu_updated") {
          if (state.tab === "menu") loadMenuCatalog();
        }
      } catch {
        // ignore
      }
    };
  }

  initEvents();
  loadPosData();
  initSSE();

  const initialHash = window.location.hash.replace("#", "");
  if (["pos", "dashboard", "menu", "qr"].includes(initialHash)) {
    switchTab(initialHash);
  }
})();
