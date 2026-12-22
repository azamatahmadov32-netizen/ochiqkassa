"use strict";
/* OchiqKassa — veb-interfeys (kutubxonasiz, oddiy JavaScript) */

const $ = (s, r = document) => r.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const money = (n) => Math.round(Number(n) || 0).toString().replace(/\B(?=(\d{3})+(?!\d))/g, " ");
const qtyFmt = (n) => String(Math.round(n * 1000) / 1000);
const INT_UNITS = ["dona", "qop", "quti", "pachka", "rulon"];
const todayStr = () => new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10);

const state = { token: sessionStorage.getItem("ok_token"), user: null, shift: null, settings: {}, tab: "pos",
  cart: { items: [], discount: 0, customer: null } };

/* ---------- tarmoq ---------- */
async function api(method, path, body) {
  const res = await fetch("/api/" + path, {
    method,
    headers: { "Content-Type": "application/json", ...(state.token ? { "X-Token": state.token } : {}) },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const ctype = res.headers.get("Content-Type") || "";
  const data = ctype.includes("json") ? await res.json() : await res.text();
  if (!res.ok) {
    if (res.status === 401 && state.token) { sessionStorage.removeItem("ok_token"); state.token = null; boot(); }
    throw new Error((data && data.error) || "Xatolik");
  }
  return data;
}
const guard = (fn) => async (...a) => {
  try { return await fn(...a); }
  catch (e) { if (e instanceof TypeError) console.error(e); else toast(e.message, true); }   // TypeError = ko'rinish almashib ketgan, foydalanuvchiga ko'rsatilmaydi
};

let toastTimer;
function toast(msg, isErr) {
  const t = $("#toast"); t.textContent = msg; t.className = "show" + (isErr ? " err" : "");
  clearTimeout(toastTimer); toastTimer = setTimeout(() => (t.className = ""), 3200);
}

/* ---------- modal ---------- */
function modal(title, html, { actions = [], onMount, wide } = {}) {
  const root = $("#modal-root");
  const back = document.createElement("div");
  back.className = "back";
  back.innerHTML = `<div class="dlg" role="dialog" aria-modal="true" aria-label="${esc(title)}" ${wide ? 'style="width:min(820px,100%)"' : ""}>
    <h2>${esc(title)}</h2><div class="body">${html}</div><div class="actions"></div></div>`;
  root.appendChild(back);
  const close = () => { back.remove(); };
  back.addEventListener("keydown", (e) => { if (e.key === "Escape") close(); });
  back.addEventListener("mousedown", (e) => { if (e.target === back) close(); });
  const bar = $(".actions", back);
  for (const a of actions) {
    const b = document.createElement("button");
    b.textContent = a.label; if (a.cls) b.className = a.cls;
    b.addEventListener("click", async () => {
      b.disabled = true;
      try { const r = a.run ? await a.run(back, close) : undefined; if (r !== false && !a.keepOpen) close(); }
      catch (e) { toast(e.message, true); }
      finally { b.disabled = false; }
    });
    bar.appendChild(b);
  }
  if (onMount) onMount(back, close);
  const first = back.querySelector("input,select,textarea") || back.querySelector("button");
  if (first) first.focus();
  return { el: back, close };
}
const field = (id, label, extra = "") => `<label for="${id}">${esc(label)}</label><input id="${id}" ${extra}>`;
const val = (root, id) => $("#" + id, root).value;
const numVal = (root, id) => Number(String(val(root, id)).replace(/\s/g, "").replace(",", ".")) || 0;
const cancel = { label: "Bekor qilish" };

/* ---------- yuklash ---------- */
async function boot() {
  try { state.settings = await api("GET", "settings"); } catch (e) { return fatal(e); }
  document.title = state.settings.shop_name + " — kassa";
  if (state.settings.needs_setup) return renderSetup();
  if (!state.token) return renderLogin();
  try { const me = await api("GET", "me"); state.user = me.user; state.shift = me.shift; }
  catch { return renderLogin(); }
  renderShell();
}
function fatal(e) { $("#app").innerHTML = `<div class="center"><div class="card"><h2>Server bilan aloqa yo'q</h2><p class="muted">${esc(e.message)}</p></div></div>`; }

/* ---------- sozlash va kirish ---------- */
function renderSetup() {
  $("#app").innerHTML = `<div class="center"><form class="card" id="f">
    <h1>OchiqKassa</h1><p class="muted">Birinchi ishga tushirish. Ma'lumotlar shu kompyuterda saqlanadi.</p>
    ${field("shop", "Do'kon nomi", 'required value="Mening do\'konim"')}
    ${field("name", "Sizning ismingiz (administrator)", 'required value="Administrator"')}
    ${field("pin", "4 xonali PIN-kod", 'required inputmode="numeric" maxlength="4" pattern="[0-9]{4}" autocomplete="off"')}
    <label style="display:flex;gap:8px;align-items:center;color:var(--ink)"><input id="demo" type="checkbox" checked style="width:auto;min-height:0"> Sinab ko'rish uchun namuna mahsulotlarni yuklash</label>
    <button class="primary big" style="width:100%;margin-top:14px">Boshlash</button></form></div>`;
  $("#f").addEventListener("submit", guard(async (e) => {
    e.preventDefault();
    await api("POST", "setup", { shop_name: $("#shop").value, admin_name: $("#name").value, pin: $("#pin").value, demo: $("#demo").checked });
    await doLogin($("#pin").value);
  }));
}

function renderLogin() {
  let pin = "";
  $("#app").innerHTML = `<div class="center"><div class="card"><h1>${esc(state.settings.shop_name)}</h1>
    <p class="muted" style="margin:0">PIN-kodingizni kiriting</p><div class="pindots" aria-hidden="true"><i></i><i></i><i></i><i></i></div>
    <div class="pinpad">${[1,2,3,4,5,6,7,8,9,"⌫",0,"OK"].map((k) => `<button data-k="${k}" aria-label="${k}">${k}</button>`).join("")}</div></div></div>`;
  const paint = () => document.querySelectorAll(".pindots i").forEach((d, i) => d.classList.toggle("on", i < pin.length));
  const press = guard(async (k) => {
    if (k === "⌫") pin = pin.slice(0, -1);
    else if (k === "OK") { if (pin.length === 4) await doLogin(pin); }
    else if (/^\d$/.test(k) && pin.length < 4) { pin += k; }
    paint();
    if (pin.length === 4 && k !== "OK") { const p = pin; pin = ""; paint(); await doLogin(p); }
  });
  document.querySelectorAll(".pinpad button").forEach((b) => b.addEventListener("click", () => press(b.dataset.k)));
  window.onkeydown = (e) => { if (/^\d$/.test(e.key)) press(e.key); else if (e.key === "Backspace") press("⌫"); };
}
async function doLogin(pin) {
  const r = await api("POST", "login", { pin });
  state.token = r.token; sessionStorage.setItem("ok_token", r.token);
  window.onkeydown = null; state.tab = "pos"; state.cart = { items: [], discount: 0, customer: null };
  await boot();
}

/* ---------- ramka ---------- */
function renderShell() {
  const admin = state.user.role === "admin";
  const tabs = [["pos", "Kassa (F1)"], ["debts", "Nasiya"], ["history", "Cheklar"], ["shift", "Smena"]];
  if (admin) tabs.push(["products", "Mahsulotlar"], ["report", "Hisobot"], ["settings", "Sozlamalar"]);
  $("#app").innerHTML = `<div class="shell"><nav class="topbar"><span class="brand">${esc(state.settings.shop_name)}</span>
    ${tabs.map(([k, l]) => `<button data-tab="${k}" class="${state.tab === k ? "active" : ""}">${l}</button>`).join("")}
    <span class="grow"></span><span class="muted" style="white-space:nowrap">${esc(state.user.name)} · ${state.shift ? '<span class="pill ok">smena ochiq</span>' : '<span class="pill warn">smena yopiq</span>'}</span>
    <button id="logout">Chiqish</button></nav><main class="content" id="view"></main></div>`;
  document.querySelectorAll("[data-tab]").forEach((b) => b.addEventListener("click", () => { state.tab = b.dataset.tab; renderShell(); }));
  $("#logout").addEventListener("click", guard(async () => { await api("POST", "logout"); sessionStorage.removeItem("ok_token"); state.token = null; renderLogin(); }));
  const views = { pos: viewPos, debts: viewDebts, history: viewHistory, shift: viewShift, products: viewProducts, report: viewReport, settings: viewSettings };
  window.onkeydown = null;
  (views[state.tab] || viewPos)($("#view"));
}
const refreshMe = async () => { const me = await api("GET", "me"); state.shift = me.shift; };

/* ---------- KASSA ---------- */
const cartTotals = () => {
  const sub = state.cart.items.reduce((s, i) => s + Math.round(i.qty * i.price), 0);
  const disc = Math.min(state.cart.discount || 0, sub);
  return { sub, disc, total: sub - disc };
};

function viewPos(view) {
  view.innerHTML = `<div class="pos">
    <section class="left">
      <div class="row"><input id="q" class="grow" placeholder="Shtrix-kodni skanerlang yoki nomini yozing (F2)" autocomplete="off" aria-label="Qidiruv">
        <button id="holdbtn" title="Chekni chetga qo'yish (F4)">Ojidaniya (F4)</button></div>
      <div id="results" class="results card" hidden></div>
      <h3 class="muted" style="font-size:.9rem">Tez tugmalar</h3>
      <div id="quick" class="quick"></div>
    </section>
    <section class="right card" style="display:flex;flex-direction:column;gap:8px">
      <div class="row"><h2 class="grow" style="margin:0">Chek</h2><button id="clear" class="danger">Tozalash</button></div>
      <div id="cart" class="cart"></div>
      <div class="row"><button id="cust" class="grow"></button><button id="disc">Chegirma</button></div>
      <div class="total" id="total"></div>
      <button class="primary big" id="pay">To'lov (F9)</button>
    </section></div>`;
  const q = $("#q", view);
  const showResults = guard(async () => {
    const text = q.value.trim(); const box = $("#results", view);
    if (!text) { box.hidden = true; return; }
    let mult = 1, term = text;
    const m = text.match(/^(\d+(?:[.,]\d+)?)\s*[*xх]\s*(.+)$/i);   // "3*barcode"
    if (m) { mult = Number(m[1].replace(",", ".")); term = m[2]; }
    const list = await api("GET", "products?q=" + encodeURIComponent(term));
    box.hidden = false;
    box.innerHTML = list.length ? list.map((p) => `<button class="tile" style="width:100%;margin-bottom:6px" data-id="${p.id}"><span class="row"><b class="grow">${esc(p.name)}</b><b>${money(p.price)}</b></span><small>${esc(p.category)} · qoldiq ${qtyFmt(p.stock)} ${esc(p.unit)}</small></button>`).join("") : '<span class="muted">Hech narsa topilmadi</span>';
    box.querySelectorAll("[data-id]").forEach((b) => b.addEventListener("click", () => { addProduct(list.find((p) => p.id == b.dataset.id), mult); q.value = ""; box.hidden = true; q.focus(); }));
    return { list, mult };
  });
  q.addEventListener("input", showResults);
  q.addEventListener("keydown", guard(async (e) => {
    if (e.key !== "Enter") return;
    e.preventDefault();
    const r = await showResults();
    if (r && r.list.length === 1) { addProduct(r.list[0], r.mult); q.value = ""; $("#results", view).hidden = true; }
    else if (r && !r.list.length) toast("Bunday mahsulot topilmadi", true);
  }));
  api("GET", "products?quick=1&limit=60").then((list) => {
    const box = $("#quick", view); if (!box) return;
    box.innerHTML = list.map((p) => `<button class="tile" data-id="${p.id}"><b>${esc(p.name)}</b><small>${money(p.price)} / ${esc(p.unit)}</small></button>`).join("") || '<span class="muted">Mahsulotni tahrirlab «tez tugma» qiling</span>';
    box.querySelectorAll("[data-id]").forEach((b) => b.addEventListener("click", () => addProduct(list.find((p) => p.id == b.dataset.id), 1)));
  }).catch(() => {});
  $("#clear", view).addEventListener("click", () => { state.cart = { items: [], discount: 0, customer: null }; paintCart(); });
  $("#cust", view).addEventListener("click", pickCustomer);
  $("#disc", view).addEventListener("click", askDiscount);
  $("#pay", view).addEventListener("click", openPay);
  $("#holdbtn", view).addEventListener("click", holdMenu);
  window.onkeydown = (e) => {
    if ($("#modal-root").children.length) return;
    const map = { F1: () => q.focus(), F2: () => q.focus(), F4: holdMenu, F9: openPay, F6: askDiscount, F7: pickCustomer };
    if (map[e.key]) { e.preventDefault(); map[e.key](); }
  };
  paintCart(); q.focus();
}

const addProduct = guard(async (p, mult = 1) => {
  if (!state.shift) { toast("Avval smenani oching («Smena» bo'limi)", true); return; }
  if (p.stock <= 0) { toast(`«${p.name}» qolmagan`, true); return; }
  let qty = mult;
  if (!INT_UNITS.includes(p.unit)) {          // kg, metr, litr: og'irlik yoki summa so'raymiz
    qty = await askWeight(p); if (!qty) return;
  }
  const ex = state.cart.items.find((i) => i.product_id === p.id);
  const newQty = (ex ? ex.qty : 0) + qty;
  if (newQty > p.stock + 1e-9) { toast(`Qoldiq yetmaydi: ${qtyFmt(p.stock)} ${p.unit}`, true); return; }
  if (ex) ex.qty = newQty;
  else state.cart.items.push({ product_id: p.id, name: p.name, unit: p.unit, price: p.price, qty, stock: p.stock, orig: p.price });
  paintCart();
});
function askWeight(p) {
  return new Promise((resolve) => {
    const m = modal(`${p.name} — ${money(p.price)} so'm / ${p.unit}`, `${field("w", `Miqdor (${p.unit})`, 'inputmode="decimal" autocomplete="off"')}
      <p class="muted">Yoki summani kiriting:</p>${field("s", "Summa (so'm)", 'inputmode="numeric" autocomplete="off"')}`, {
      actions: [{ ...cancel, run: () => resolve(0) }, { label: "Qo'shish", cls: "primary", run: (r) => {
        let w = numVal(r, "w"); const s = numVal(r, "s");
        if (!w && s && p.price) w = Math.round((s / p.price) * 1000) / 1000;
        if (w <= 0) { toast("Miqdorni kiriting", true); return false; }
        resolve(w);
      } }],
      onMount: (r) => r.addEventListener("keydown", (e) => { if (e.key === "Enter") $(".primary", r).click(); }),
    });
    m.el.addEventListener("mousedown", (e) => { if (e.target === m.el) resolve(0); });
  });
}
function paintCart() {
  const box = $("#cart"); if (!box) return;
  const { sub, disc, total } = cartTotals();
  box.innerHTML = state.cart.items.length ? state.cart.items.map((it, i) => `<div class="line" data-i="${i}">
      <div><b>${esc(it.name)}</b><div class="muted" style="font-size:.85rem">${money(it.price)} × ${qtyFmt(it.qty)} ${esc(it.unit)}${it.price !== it.orig ? ' <span class="pill warn">narx o\'zgargan</span>' : ""}</div></div>
      <div class="qty"><button data-a="minus" aria-label="Kamaytirish">−</button><input data-a="qty" value="${qtyFmt(it.qty)}" inputmode="decimal" aria-label="Miqdor"><button data-a="plus" aria-label="Ko'paytirish">+</button></div>
      <div class="row"><b class="num">${money(Math.round(it.qty * it.price))}</b>${state.user.can_edit_price ? '<button data-a="price" title="Narxni o\'zgartirish" aria-label="Narxni o\'zgartirish">✎</button>' : ""}<button data-a="del" class="danger" aria-label="O'chirish">✕</button></div></div>`).join("") : '<p class="muted" style="text-align:center;margin-top:40px">Chek bo\'sh. Tovarni skanerlang yoki tugmani bosing.</p>';
  box.querySelectorAll(".line").forEach((ln) => {
    const it = state.cart.items[ln.dataset.i];
    const step = INT_UNITS.includes(it.unit) ? 1 : 0.1;
    const setQty = (n) => { if (!(n > 0)) { state.cart.items.splice(ln.dataset.i, 1); } else if (n > it.stock + 1e-9) { toast(`Qoldiq yetmaydi: ${qtyFmt(it.stock)} ${it.unit}`, true); } else if (INT_UNITS.includes(it.unit) && n % 1) { toast("Butun son kiriting", true); } else it.qty = n; paintCart(); };
    ln.querySelector('[data-a="minus"]').addEventListener("click", () => setQty(Math.round((it.qty - step) * 1000) / 1000));
    ln.querySelector('[data-a="plus"]').addEventListener("click", () => setQty(Math.round((it.qty + step) * 1000) / 1000));
    ln.querySelector('[data-a="del"]').addEventListener("click", () => setQty(0));
    ln.querySelector('[data-a="qty"]').addEventListener("change", (e) => setQty(Number(String(e.target.value).replace(",", "."))));
    const pb = ln.querySelector('[data-a="price"]');
    if (pb) pb.addEventListener("click", () => modal("Narxni o'zgartirish", field("np", "Yangi narx (so'm)", `inputmode="numeric" value="${it.price}"`), {
      actions: [cancel, { label: "Saqlash", cls: "primary", run: (r) => { it.price = Math.round(numVal(r, "np")); paintCart(); } }] }));
  });
  $("#total").innerHTML = (disc ? `<div class="muted" style="font-size:1rem">Jami ${money(sub)} − chegirma ${money(disc)}</div>` : "") + money(total) + " so'm";
  $("#cust").textContent = state.cart.customer ? `Mijoz: ${state.cart.customer.name}` : "Mijoz (F7)";
  $("#disc").textContent = disc ? `Chegirma: ${money(disc)}` : "Chegirma (F6)";
  $("#pay").disabled = !state.cart.items.length;
}
function askDiscount() {
  modal("Chegirma", field("d", "Chegirma summasi (so'm)", `inputmode="numeric" value="${state.cart.discount || ""}"`), {
    actions: [cancel, { label: "Qo'llash", cls: "primary", run: (r) => { state.cart.discount = Math.max(0, Math.round(numVal(r, "d"))); paintCart(); } }],
    onMount: (r) => r.addEventListener("keydown", (e) => { if (e.key === "Enter") $(".primary", r).click(); }) });
}
async function pickCustomer() {
  const m = modal("Mijozni tanlang", `<input id="cq" placeholder="Ism yoki telefon" autocomplete="off"><div id="cl" style="margin-top:8px"></div>
    <details style="margin-top:10px"><summary>Yangi mijoz qo'shish</summary>${field("nn", "Ismi")}${field("np", "Telefon")}${state.user.role === "admin" ? field("nd", "Daftardagi eski qarzi (so'm)", 'inputmode="numeric"') : ""}</details>`, {
    actions: [{ label: "Mijozsiz", run: () => { state.cart.customer = null; paintCart(); } },
      { label: "Qo'shish va tanlash", run: guard(async (r) => { if (!val(r, "nn").trim()) return false;
        const c = await api("POST", "customers", { name: val(r, "nn"), phone: val(r, "np"), opening_debt: r.querySelector("#nd") ? numVal(r, "nd") : 0 });
        state.cart.customer = { id: c.id, name: val(r, "nn") }; paintCart(); }) }, { label: "Yopish" }],
    onMount: (r, close) => {
      const paint = guard(async () => {
        const list = await api("GET", "customers?q=" + encodeURIComponent(val(r, "cq")));
        $("#cl", r).innerHTML = list.slice(0, 30).map((c) => `<button data-id="${c.id}" style="width:100%;margin-bottom:6px;text-align:left" class="row"><span class="grow">${esc(c.name)} <span class="muted">${esc(c.phone)}</span></span>${c.debt ? `<span class="pill bad">qarz ${money(c.debt)}</span>` : ""}</button>`).join("") || '<span class="muted">Topilmadi</span>';
        $("#cl", r).querySelectorAll("[data-id]").forEach((b) => b.addEventListener("click", () => { const c = list.find((x) => x.id == b.dataset.id); state.cart.customer = { id: c.id, name: c.name }; paintCart(); close(); }));
      });
      $("#cq", r).addEventListener("input", paint); paint();
    } });
}
const holdMenu = guard(async () => {
  const holds = await api("GET", "holds");
  modal("Ojidaniyadagi cheklar", (holds.length ? `<table><tbody>${holds.map((h) => `<tr><td>№${h.id} ${esc(h.label)}<div class="muted" style="font-size:.8rem">${esc(h.user)} · ${esc(h.created_at.slice(11, 16))} · ${h.count} ta tovar</div></td><td class="num"><button data-take="${h.id}">Qaytarish</button></td></tr>`).join("")}</tbody></table>` : '<p class="muted">Ojidaniyada chek yo\'q.</p>'), {
    actions: [{ label: "Joriy chekni chetga qo'yish", cls: "primary", run: guard(async () => {
      if (!state.cart.items.length) { toast("Chek bo'sh", true); return false; }
      await api("POST", "holds", { cart: state.cart, label: state.cart.customer ? state.cart.customer.name : "" });
      state.cart = { items: [], discount: 0, customer: null }; paintCart(); toast("Chek chetga qo'yildi"); }) }, { label: "Yopish" }],
    onMount: (r, close) => r.querySelectorAll("[data-take]").forEach((b) => b.addEventListener("click", guard(async () => {
      if (state.cart.items.length && !confirm("Joriy chek o'chiriladi. Davom etasizmi?")) return;
      state.cart = await api("POST", `holds/${b.dataset.take}/take`); paintCart(); close(); }))) });
});

function openPay() {
  const { total } = cartTotals();
  if (!total && !state.cart.items.length) return;
  if (!state.shift) { toast("Avval smenani oching", true); return; }
  const m = modal(`To'lov: ${money(total)} so'm`, `<div class="row wrap" id="quickpay"></div>
    ${field("cash", "Naqd", 'inputmode="numeric" autocomplete="off"')}${field("card", "Karta", 'inputmode="numeric" autocomplete="off"')}
    ${state.cart.customer ? field("debt", `Nasiya (${state.cart.customer.name})`, 'inputmode="numeric" autocomplete="off"') : '<p class="muted">Nasiyaga sotish uchun avval mijozni tanlang (F7).</p>'}
    <h2 id="chg" style="margin-top:14px"></h2>`, {
    actions: [cancel, { label: "To'lovni qabul qilish", cls: "primary", keepOpen: true, run: guard(async (r, close) => {
      const payments = { cash: numVal(r, "cash"), card: numVal(r, "card"), debt: r.querySelector("#debt") ? numVal(r, "debt") : 0 };
      const rec = await api("POST", "sales", { items: state.cart.items.map((i) => ({ product_id: i.product_id, qty: i.qty, ...(i.price !== i.orig ? { price: i.price } : {}) })),
        payments, discount: cartTotals().disc, customer_id: state.cart.customer ? state.cart.customer.id : null });
      close(); state.cart = { items: [], discount: 0, customer: null }; paintCart(); showReceipt(rec, true); }) }],
  });
  const r = m.el;
  const paint = () => {
    const c = numVal(r, "cash"), k = numVal(r, "card"), d = r.querySelector("#debt") ? numVal(r, "debt") : 0;
    const rest = total - k - d - c;
    $("#chg", r).innerHTML = rest > 0 ? `<span class="bad">Yetmayapti: ${money(rest)}</span>` : `Qaytim: <span class="ok">${money(-rest)}</span>`;
  };
  const qp = $("#quickpay", r);
  const presets = [["Naqd — aniq summa", () => { $("#cash", r).value = total; $("#card", r).value = ""; }], ["Karta — hammasi", () => { $("#card", r).value = total; $("#cash", r).value = ""; }]];
  if (state.cart.customer) presets.push(["Nasiya — hammasi", () => { $("#debt", r).value = total; $("#cash", r).value = ""; $("#card", r).value = ""; }]);
  for (const [l, f] of presets) { const b = document.createElement("button"); b.textContent = l; b.addEventListener("click", () => { f(); paint(); }); qp.appendChild(b); }
  [5000, 10000, 20000, 50000, 100000].forEach((n) => { if (n >= total) { const b = document.createElement("button"); b.textContent = money(n); b.addEventListener("click", () => { $("#cash", r).value = n; paint(); }); qp.appendChild(b); } });
  r.addEventListener("input", paint);
  r.addEventListener("keydown", (e) => { if (e.key === "Enter") $(".primary", r).click(); });
  $("#cash", r).value = total; paint(); $("#cash", r).select();
}

/* ---------- chek ---------- */
function receiptHtml(rec) {
  const row = (a, b) => `<div class="r"><span>${esc(a)}</span><span>${esc(b)}</span></div>`;
  return `<div class="c"><b>${esc(state.settings.shop_name)}</b><br>${rec.kind === "return" ? "VOZVRAT" : "SOTUV CHEKI"} №${rec.id}<br>${esc(rec.created_at)}</div><hr>
    ${rec.items.map((i) => `<div>${esc(i.name)}</div>${row(`${qtyFmt(i.qty)} ${i.unit} × ${money(i.price)}`, money(i.line_total))}`).join("")}<hr>
    ${rec.discount ? row("Chegirma", "-" + money(rec.discount)) : ""}${row("JAMI", money(rec.total))}
    ${rec.paid_cash ? row("Naqd", money(rec.paid_cash)) : ""}${rec.paid_card ? row("Karta", money(rec.paid_card)) : ""}${rec.paid_debt ? row("Nasiya", money(rec.paid_debt)) : ""}
    ${rec.change ? row("Qaytim", money(rec.change)) : ""}${rec.customer_name ? `<hr>${row("Mijoz", rec.customer_name)}${rec.paid_debt ? row("Jami qarzi", money(rec.customer_debt)) : ""}` : ""}
    <hr><div class="c">Kassir: ${esc(rec.cashier)}<br>${esc(state.settings.receipt_footer)}</div>`;
}
function printReceipt(rec) {
  const pa = $("#print-area"); pa.className = "w" + state.settings.receipt_width; pa.innerHTML = receiptHtml(rec);
  window.print();
}
function showReceipt(rec, justSold) {
  modal(justSold ? "Sotuv bajarildi" : `Chek №${rec.id}`, `${justSold && rec.change ? `<h1 class="ok">Qaytim: ${money(rec.change)} so'm</h1>` : ""}<div class="card" style="font-family:monospace;font-size:.9rem">${receiptHtml(rec)}</div>`, {
    actions: [...(!justSold && state.user.can_return && rec.kind === "sale" ? [{ label: "Vozvrat", cls: "danger", keepOpen: true, run: () => returnDialog(rec) }] : []),
      { label: "Chop etish", keepOpen: true, run: () => printReceipt(rec) }, { label: "Yopish", cls: "primary" }] });
}
function returnDialog(rec) {
  modal(`Vozvrat — chek №${rec.id}`, `<table><tbody>${rec.items.map((i) => `<tr><td>${esc(i.name)}<div class="muted">sotilgan ${qtyFmt(i.qty)} ${esc(i.unit)}</div></td><td><input data-item="${i.id}" inputmode="decimal" placeholder="0" style="width:90px"></td></tr>`).join("")}</tbody></table>
    ${rec.customer_name && rec.paid_debt ? `<label for="rt">Pulni qanday qaytarish</label><select id="rt"><option value="cash">Naqd qaytarish</option><option value="debt">Mijoz qarzidan ayirish</option></select>` : ""}`, {
    actions: [cancel, { label: "Vozvratni bajarish", cls: "danger", run: guard(async (r) => {
      const items = [...r.querySelectorAll("[data-item]")].map((e) => ({ sale_item_id: Number(e.dataset.item), qty: Number(e.value.replace(",", ".")) || 0 })).filter((x) => x.qty > 0);
      const out = await api("POST", `sales/${rec.id}/return`, { items, refund_to: r.querySelector("#rt") ? val(r, "rt") : "cash" });
      toast(`Qaytarildi: ${money(out.total)} so'm`); document.querySelectorAll("#modal-root .back").forEach((b) => b.remove()); showReceipt(out, false); if (state.tab === "history") viewHistory($("#view")); }) }] });
}

/* ---------- NASIYA ---------- */
async function viewDebts(view) {
  view.innerHTML = `<div class="row wrap"><input id="dq" class="grow" placeholder="Mijozni qidirish"><label style="display:flex;gap:6px;align-items:center;margin:0"><input id="only" type="checkbox" checked style="width:auto;min-height:0"> Faqat qarzdorlar</label><button id="newc" class="primary">+ Yangi mijoz</button></div><div class="card" style="margin-top:12px"><div id="dl"></div></div>`;
  const paint = guard(async () => {
    const list = await api("GET", `customers?q=${encodeURIComponent($("#dq").value)}&debtors=${$("#only").checked ? 1 : 0}`);
    const sum = list.reduce((s, c) => s + c.debt, 0);
    $("#dl").innerHTML = `<table><thead><tr><th>Mijoz</th><th>Telefon</th><th class="num">Qarz</th><th></th></tr></thead><tbody>${list.map((c) => `<tr><td>${esc(c.name)}</td><td>${esc(c.phone)}</td><td class="num ${c.debt ? "bad" : ""}">${money(c.debt)}</td><td class="num"><button data-id="${c.id}">Tarix / to'lov</button></td></tr>`).join("") || '<tr><td colspan="4" class="muted">Mijoz yo\'q</td></tr>'}</tbody><tfoot><tr><th colspan="2">Jami qarz</th><th class="num">${money(sum)}</th><th></th></tr></tfoot></table>`;
    $("#dl").querySelectorAll("[data-id]").forEach((b) => b.addEventListener("click", () => customerDialog(Number(b.dataset.id), paint)));
  });
  $("#dq").addEventListener("input", paint); $("#only").addEventListener("change", paint);
  $("#newc").addEventListener("click", () => modal("Yangi mijoz", `${field("n", "Ismi")}${field("p", "Telefon")}${state.user.role === "admin" ? field("d", "Daftardagi eski qarzi (so'm)", 'inputmode="numeric"') + field("l", "Qarz limiti (0 = cheklanmagan)", 'inputmode="numeric"') : ""}`, {
    actions: [cancel, { label: "Saqlash", cls: "primary", run: guard(async (r) => { await api("POST", "customers", { name: val(r, "n"), phone: val(r, "p"), opening_debt: r.querySelector("#d") ? numVal(r, "d") : 0, debt_limit: r.querySelector("#l") ? numVal(r, "l") : 0 }); paint(); }) }] }));
  paint();
}
const kindName = { opening: "Boshlang'ich qarz", sale: "Nasiyaga savdo", payment: "To'lov", return: "Vozvrat" };
const customerDialog = guard(async (id, after) => {
  const c = await api("GET", `customers/${id}`);
  modal(`${c.name} — qarz: ${money(c.debt)} so'm`, `<table><thead><tr><th>Sana</th><th>Amal</th><th class="num">Summa</th><th class="num">Qoldiq</th></tr></thead><tbody>${c.entries.map((e) => `<tr><td>${esc(e.created_at.slice(0, 16))}</td><td>${kindName[e.kind]}${e.sale_id ? ` №${e.sale_id}` : ""}${e.method ? ` (${e.method === "cash" ? "naqd" : "karta"})` : ""}</td><td class="num ${e.amount > 0 ? "bad" : "ok"}">${e.amount > 0 ? "+" : ""}${money(e.amount)}</td><td class="num">${money(e.balance_after)}</td></tr>`).join("")}</tbody></table>
    ${c.debt ? `<div class="row" style="margin-top:12px"><input id="amt" class="grow" inputmode="numeric" placeholder="To'lov summasi" value="${c.debt}"><select id="mth" style="width:110px"><option value="cash">Naqd</option><option value="card">Karta</option></select></div>` : ""}`, {
    wide: true, actions: [{ label: "Yopish" }, ...(c.debt ? [{ label: "To'lovni qabul qilish", cls: "primary", run: guard(async (r) => { await api("POST", `customers/${id}/pay`, { amount: numVal(r, "amt"), method: val(r, "mth") }); toast("To'lov qabul qilindi"); after(); }) }] : [])] });
});

/* ---------- CHEKLAR ---------- */
async function viewHistory(view) {
  view.innerHTML = `<div class="row wrap"><input id="f" type="date" value="${todayStr()}" style="width:170px"><input id="t" type="date" value="${todayStr()}" style="width:170px"><button id="go">Ko'rsatish</button><span class="muted">${state.user.role === "admin" ? "" : "Kassir faqat joriy smenadagi cheklarni ko'radi"}</span></div><div class="card" style="margin-top:12px" id="hl"></div>`;
  const paint = guard(async () => {
    const list = await api("GET", `sales?from=${$("#f").value}&to=${$("#t").value}`);
    $("#hl").innerHTML = `<table><thead><tr><th>№</th><th>Vaqt</th><th>Tur</th><th>Kassir</th><th>Mijoz</th><th class="num">Summa</th><th></th></tr></thead><tbody>${list.map((s) => `<tr><td>${s.id}</td><td>${esc(s.created_at.slice(5, 16))}</td><td>${s.kind === "return" ? '<span class="pill warn">vozvrat</span>' : "sotuv"}</td><td>${esc(s.cashier)}</td><td>${esc(s.customer_name || "")}</td><td class="num">${money(s.total)}</td><td class="num"><button data-id="${s.id}">Ochish</button></td></tr>`).join("") || '<tr><td colspan="7" class="muted">Cheklar yo\'q</td></tr>'}</tbody></table>`;
    $("#hl").querySelectorAll("[data-id]").forEach((b) => b.addEventListener("click", guard(async () => showReceipt(await api("GET", `sales/${b.dataset.id}`), false))));
  });
  $("#go").addEventListener("click", paint); paint();
}

/* ---------- SMENA ---------- */
async function viewShift(view) {
  await refreshMe();
  if (!view.isConnected) return;
  if (!state.shift) {
    view.innerHTML = `<div class="card" style="max-width:420px"><h2>Smenani ochish</h2><p class="muted">Kassadagi pulni sanab kiriting.</p>${field("oc", "Kassadagi naqd pul (so'm)", 'inputmode="numeric" value="0"')}<button class="primary big" id="open" style="width:100%;margin-top:12px">Smenani ochish</button></div>${state.user.role === "admin" ? '<div id="old"></div>' : ""}`;
    $("#open").addEventListener("click", guard(async () => { await api("POST", "shift/open", { opening_cash: numVal(document, "oc") }); await refreshMe(); renderShell(); toast("Smena ochildi"); }));
    if (state.user.role === "admin") { const sh = await api("GET", "shifts"); if (!view.isConnected) return; $("#old").innerHTML = `<div class="card" style="margin-top:12px"><h3>Oxirgi smenalar</h3><table><thead><tr><th>Kassir</th><th>Ochildi</th><th>Yopildi</th><th class="num">Kamomad / ortiqcha</th></tr></thead><tbody>${sh.map((s) => `<tr><td>${esc(s.cashier)}</td><td>${esc(s.opened_at.slice(5, 16))}</td><td>${esc((s.closed_at || "ochiq").slice(5, 16))}</td><td class="num ${s.difference < 0 ? "bad" : ""}">${s.status === "closed" ? (s.difference > 0 ? "+" : "") + money(s.difference) : "—"}</td></tr>`).join("")}</tbody></table></div>`; }
    return;
  }
  const s = await api("GET", "shift/summary");
  if (!view.isConnected) return;
  view.innerHTML = `<div class="grid"><div class="card stat"><span class="muted">Smena boshida</span><b>${money(s.shift.opening_cash)}</b></div>
    <div class="card stat"><span class="muted">Naqd savdo</span><b>${money(s.cash_sales)}</b></div><div class="card stat"><span class="muted">Karta</span><b>${money(s.card_sales)}</b></div>
    <div class="card stat"><span class="muted">Nasiya</span><b>${money(s.debt_sales)}</b></div><div class="card stat"><span class="muted">Qarz to'lovlari (naqd)</span><b>${money(s.debt_payments_cash)}</b></div>
    <div class="card stat"><span class="muted">Kirim / chiqim</span><b>+${money(s.cash_in)} / −${money(s.cash_out)}</b></div>
    <div class="card stat"><span class="muted">Vozvrat (naqd)</span><b>${money(s.cash_returns)}</b></div><div class="card stat" style="border-color:var(--brand)"><span class="muted">Kassada bo'lishi kerak</span><b>${money(s.expected_cash)}</b></div></div>
    <div class="row wrap" style="margin-top:12px"><button id="cin">+ Kassaga kirim</button><button id="cout">− Kassadan chiqim</button><button id="close" class="danger">Smenani yopish</button></div>`;
  const moveDlg = (kind) => modal(kind === "in" ? "Kassaga kirim" : "Kassadan chiqim", `${field("a", "Summa (so'm)", 'inputmode="numeric"')}${field("r", "Sababi")}${kind === "out" ? '<label style="display:flex;gap:8px;align-items:center;color:var(--ink)"><input id="ex" type="checkbox" style="width:auto;min-height:0"> Bu xarajat (foydadan ayiriladi)</label>' : ""}`, {
    actions: [cancel, { label: "Saqlash", cls: "primary", run: guard(async (r) => { await api("POST", "shift/cash", { kind, amount: numVal(r, "a"), reason: val(r, "r"), is_expense: r.querySelector("#ex") ? r.querySelector("#ex").checked : false }); viewShift($("#view")); }) }] });
  $("#cin").addEventListener("click", () => moveDlg("in")); $("#cout").addEventListener("click", () => moveDlg("out"));
  $("#close").addEventListener("click", () => modal("Smenani yopish", `<p>Kassada bo'lishi kerak: <b>${money(s.expected_cash)} so'm</b></p>${field("cc", "Sanalgan naqd pul (so'm)", 'inputmode="numeric"')}`, {
    actions: [cancel, { label: "Yopish", cls: "danger", run: guard(async (r) => {
      const res = await api("POST", "shift/close", { counted_cash: numVal(r, "cc") });
      await refreshMe(); renderShell();
      modal("Smena yopildi", res.difference === 0 ? '<h2 class="ok">Kassa to\'g\'ri chiqdi ✓</h2>' : `<h2 class="${res.difference < 0 ? "bad" : "warn"}">${res.difference < 0 ? "Kamomad" : "Ortiqcha"}: ${money(Math.abs(res.difference))} so'm</h2>`, { actions: [{ label: "OK", cls: "primary" }] }); }) }] }));
}

/* ---------- MAHSULOTLAR (admin) ---------- */
async function viewProducts(view) {
  view.innerHTML = `<div class="row wrap"><input id="pq" class="grow" placeholder="Qidirish"><select id="pf" style="width:170px"><option value="">Hammasi</option><option value="low">Kam qolgan</option><option value="out">Tugagan</option></select>
    <button id="padd" class="primary">+ Mahsulot</button><button id="prec">Kirim</button><button id="pexp">Excel (CSV) chiqarish</button><button id="pimp">CSV yuklash</button><input id="pfile" type="file" accept=".csv,text/csv" hidden></div><div class="card" style="margin-top:12px" id="pl"></div>`;
  const paint = guard(async () => {
    const f = $("#pf").value;
    const list = await api("GET", `products?q=${encodeURIComponent($("#pq").value)}&limit=300&all=1${f === "low" ? "&low=1" : ""}${f === "out" ? "&out=1" : ""}`);
    $("#pl").innerHTML = `<table><thead><tr><th>Nomi</th><th>Kategoriya</th><th class="num">Kelish</th><th class="num">Sotish</th><th class="num">Ustama</th><th class="num">Qoldiq</th><th></th></tr></thead><tbody>${list.map((p) => `<tr style="${p.active ? "" : "opacity:.5"}"><td>${esc(p.name)}<div class="muted" style="font-size:.8rem">${esc(p.barcode || "")}</div></td><td>${esc(p.category)}</td><td class="num">${money(p.cost)}</td><td class="num">${money(p.price)}</td><td class="num">${p.cost ? Math.round(((p.price - p.cost) / p.cost) * 100) + "%" : "—"}</td><td class="num">${p.stock <= 0 ? '<span class="pill bad">tugagan</span>' : p.min_stock && p.stock <= p.min_stock ? `<span class="pill warn">${qtyFmt(p.stock)} ${esc(p.unit)}</span>` : `${qtyFmt(p.stock)} ${esc(p.unit)}`}</td><td class="num"><button data-id="${p.id}">Tahrir</button></td></tr>`).join("")}</tbody></table>`;
    $("#pl").querySelectorAll("[data-id]").forEach((b) => b.addEventListener("click", () => productDialog(list.find((p) => p.id == b.dataset.id), paint)));
  });
  $("#pq").addEventListener("input", paint); $("#pf").addEventListener("change", paint);
  $("#padd").addEventListener("click", () => productDialog(null, paint));
  $("#prec").addEventListener("click", () => receiveDialog(paint));
  $("#pexp").addEventListener("click", guard(async () => {
    const res = await fetch("/api/products/export", { headers: { "X-Token": state.token } });
    const url = URL.createObjectURL(await res.blob()); const a = document.createElement("a"); a.href = url; a.download = "mahsulotlar.csv"; a.click(); URL.revokeObjectURL(url); }));
  $("#pimp").addEventListener("click", () => $("#pfile").click());
  $("#pfile").addEventListener("change", guard(async (e) => {
    const f = e.target.files[0]; if (!f) return;
    const res = await fetch("/api/products/import", { method: "POST", headers: { "X-Token": state.token, "Content-Type": "text/csv" }, body: await f.arrayBuffer() });
    const out = await res.json(); if (!res.ok) throw new Error(out.error);
    modal("Import natijasi", `<p>Qo'shildi: <b>${out.added}</b>, yangilandi: <b>${out.updated}</b></p>${out.errors.length ? `<p class="bad">Xatolar:</p><ul>${out.errors.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}`, { actions: [{ label: "OK", cls: "primary" }] });
    e.target.value = ""; paint(); }));
  paint();
}
function productDialog(p, after) {
  const v = p || { name: "", barcode: "", category: "", unit: "dona", cost: 0, price: 0, stock: 0, min_stock: 0, quick: 0, active: 1 };
  modal(p ? "Mahsulotni tahrirlash" : "Yangi mahsulot", `${field("n", "Nomi", `value="${esc(v.name)}"`)}${field("b", "Shtrix-kod", `value="${esc(v.barcode || "")}"`)}${field("c", "Kategoriya", `value="${esc(v.category)}"`)}
    <label for="u">Birlik</label><select id="u">${["dona", "kg", "litr", "metr", "m2", "m3", "qop", "quti", "pachka", "rulon"].map((u) => `<option ${u === v.unit ? "selected" : ""}>${u}</option>`).join("")}</select>
    <div class="row"><div class="grow">${field("co", "Kelish narxi", `inputmode="numeric" value="${v.cost}"`)}</div><div class="grow">${field("pr", "Sotish narxi", `inputmode="numeric" value="${v.price}"`)}</div></div>
    <div class="row"><div class="grow">${p ? '<label>Qoldiq</label><input disabled value="' + qtyFmt(v.stock) + ' (kirim/hisobdan chiqarish orqali)">' : field("st", "Boshlang'ich qoldiq", 'inputmode="decimal" value="0"')}</div><div class="grow">${field("ms", "Minimal qoldiq", `inputmode="decimal" value="${v.min_stock}"`)}</div></div>
    <label style="display:flex;gap:8px;align-items:center;color:var(--ink)"><input id="qk" type="checkbox" ${v.quick ? "checked" : ""} style="width:auto;min-height:0"> Tez tugmalarda ko'rsatish</label>
    ${p ? `<label style="display:flex;gap:8px;align-items:center;color:var(--ink)"><input id="ac" type="checkbox" ${v.active ? "checked" : ""} style="width:auto;min-height:0"> Sotuvda</label>` : ""}`, {
    actions: [cancel, ...(p ? [{ label: "Hisobdan chiqarish", run: () => writeOffDialog(p, after) }] : []), { label: "Saqlash", cls: "primary", run: guard(async (r) => {
      const body = { name: val(r, "n"), barcode: val(r, "b"), category: val(r, "c"), unit: val(r, "u"), cost: numVal(r, "co"), price: numVal(r, "pr"), min_stock: numVal(r, "ms"), quick: r.querySelector("#qk").checked };
      if (p) { body.active = r.querySelector("#ac").checked; await api("PUT", `products/${p.id}`, body); } else { body.stock = numVal(r, "st"); await api("POST", "products", body); }
      after(); toast("Saqlandi"); }) }] });
}
function writeOffDialog(p, after) {
  modal(`Hisobdan chiqarish: ${p.name}`, `${field("q", `Miqdor (${p.unit}), qoldiq ${qtyFmt(p.stock)}`, 'inputmode="decimal"')}${field("nt", "Sababi (buzilgan, muddati o'tgan...)")}`, {
    actions: [cancel, { label: "Chiqarish", cls: "danger", run: guard(async (r) => { await api("POST", "products/writeoff", { product_id: p.id, qty: numVal(r, "q"), note: val(r, "nt") }); after(); }) }] });
}
function receiveDialog(after) {
  const rows = [];
  const m = modal("Kirim (ta'minotchidan kelgan tovar)", `${field("sup", "Ta'minotchi (ixtiyoriy)")}<label for="sq">Tovar qo'shish</label><input id="sq" placeholder="Nomi yoki shtrix-kod" autocomplete="off"><div id="sr"></div><table style="margin-top:8px"><tbody id="rw"></tbody></table>`, {
    wide: true, actions: [cancel, { label: "Kirimni saqlash", cls: "primary", run: guard(async (r) => {
      const items = rows.map((x) => ({ product_id: x.p.id, qty: numVal(x.tr, "rq"), cost: numVal(x.tr, "rc") })).filter((i) => i.qty > 0);
      await api("POST", "products/receive", { items, supplier: val(r, "sup") }); after(); toast("Kirim saqlandi"); }) }] });
  const r = m.el;
  $("#sq", r).addEventListener("input", guard(async () => {
    const t = val(r, "sq").trim(); if (!t) { $("#sr", r).innerHTML = ""; return; }
    const list = await api("GET", "products?limit=6&q=" + encodeURIComponent(t));
    $("#sr", r).innerHTML = list.map((p) => `<button data-id="${p.id}" style="margin:4px 4px 0 0">${esc(p.name)}</button>`).join("");
    $("#sr", r).querySelectorAll("[data-id]").forEach((b) => b.addEventListener("click", () => {
      const p = list.find((x) => x.id == b.dataset.id); if (rows.find((x) => x.p.id === p.id)) return;
      const tr = document.createElement("tr");
      tr.innerHTML = `<td>${esc(p.name)}</td><td><input id="rq" inputmode="decimal" placeholder="Miqdor" style="width:90px"></td><td><input id="rc" inputmode="numeric" value="${p.cost}" style="width:110px" aria-label="Kelish narxi"></td>`;
      $("#rw", r).appendChild(tr); rows.push({ p, tr }); $("#rq", tr).focus(); $("#sq", r).value = ""; $("#sr", r).innerHTML = ""; }));
  }));
}

/* ---------- HISOBOT (admin) ---------- */
async function viewReport(view) {
  const rng = (d) => { const e = new Date(); const s = new Date(e.getTime() - d * 86400000); const f = (x) => new Date(x - x.getTimezoneOffset() * 60000).toISOString().slice(0, 10); return [f(s), f(e)]; };
  view.innerHTML = `<div class="row wrap"><button data-d="0">Bugun</button><button data-d="1">Kecha</button><button data-d="7">Hafta</button><button data-d="30">Oy</button><input id="rf" type="date" value="${todayStr()}" style="width:160px"><input id="rt" type="date" value="${todayStr()}" style="width:160px"><button id="rgo">Ko'rsatish</button></div><div id="rep" style="margin-top:12px"></div>`;
  const paint = guard(async () => {
    const r = await api("GET", `report?from=${$("#rf").value}&to=${$("#rt").value}`);
    const maxDay = Math.max(1, ...r.by_day.map((d) => d.revenue)), maxHr = Math.max(1, ...r.by_hour.map((d) => d.revenue));
    $("#rep").innerHTML = `<div class="grid">${[["Tushum", r.revenue], ["Yalpi foyda", r.gross_profit], ["Xarajatlar", r.expenses], ["Sof foyda", r.net_profit], ["Cheklar soni", r.checks], ["Naqd", r.cash], ["Karta", r.card], ["Nasiya", r.debt]].map(([l, v]) => `<div class="card stat"><span class="muted">${l}</span><b>${l === "Cheklar soni" ? v : money(v)}</b></div>`).join("")}</div>
      <div class="grid" style="margin-top:12px"><div class="card stat"><span class="muted">Mijozlarning jami qarzi</span><b>${money(r.total_debt)}</b></div><div class="card stat"><span class="muted">Ombor qiymati (kelish narxida)</span><b>${money(r.stock_value_cost)}</b></div></div>
      <div class="grid" style="margin-top:12px"><div class="card"><h3>Kunlar bo'yicha tushum</h3><div class="bars" style="margin-bottom:22px">${r.by_day.map((d) => `<div style="height:${Math.max(2, (d.revenue / maxDay) * 100)}%" title="${esc(d.day)}: ${money(d.revenue)}"><span>${esc(d.day.slice(8))}</span></div>`).join("") || '<span class="muted">Ma\'lumot yo\'q</span>'}</div></div>
      <div class="card"><h3>Soatlar bo'yicha tushum</h3><div class="bars" style="margin-bottom:22px">${r.by_hour.map((d) => `<div style="height:${Math.max(2, (d.revenue / maxHr) * 100)}%" title="${esc(d.hour)}:00 — ${money(d.revenue)} (${d.checks} chek)"><span>${esc(d.hour)}</span></div>`).join("") || '<span class="muted">Ma\'lumot yo\'q</span>'}</div></div></div>
      <div class="card" style="margin-top:12px"><h3>Eng ko'p sotilgan tovarlar</h3><table><thead><tr><th>Tovar</th><th class="num">Miqdor</th><th class="num">Tushum</th><th class="num">Foyda</th></tr></thead><tbody>${r.top_products.map((t) => `<tr><td>${esc(t.name)}</td><td class="num">${qtyFmt(t.qty)} ${esc(t.unit)}</td><td class="num">${money(t.revenue)}</td><td class="num">${money(t.profit)}</td></tr>`).join("") || '<tr><td colspan="4" class="muted">Ma\'lumot yo\'q</td></tr>'}</tbody></table></div>`;
  });
  view.querySelectorAll("[data-d]").forEach((b) => b.addEventListener("click", () => { const d = Number(b.dataset.d); const [f, t] = d === 1 ? (() => { const x = rng(1)[0]; return [x, x]; })() : rng(d); $("#rf").value = f; $("#rt").value = t; paint(); }));
  $("#rgo").addEventListener("click", paint); paint();
}

/* ---------- SOZLAMALAR (admin) ---------- */
async function viewSettings(view) {
  const users = await api("GET", "users");
  if (!view.isConnected) return;
  view.innerHTML = `<div class="grid" style="align-items:start"><div class="card"><h3>Do'kon va chek</h3>${field("sn", "Do'kon nomi", `value="${esc(state.settings.shop_name)}"`)}
    <label for="rw">Chek printeri kengligi</label><select id="rw"><option value="58" ${state.settings.receipt_width === 58 ? "selected" : ""}>58 mm</option><option value="80" ${state.settings.receipt_width === 80 ? "selected" : ""}>80 mm</option></select>
    ${field("rf", "Chek pastki yozuvi", `value="${esc(state.settings.receipt_footer)}"`)}<button class="primary" id="ssave" style="margin-top:12px">Saqlash</button></div>
    <div class="card"><h3>Xodimlar</h3><table><tbody>${users.map((u) => `<tr style="${u.active ? "" : "opacity:.5"}"><td>${esc(u.name)}<div class="muted" style="font-size:.8rem">${u.role === "admin" ? "administrator" : "kassir"}${u.can_return ? " · vozvrat" : ""}${u.can_edit_price ? " · narx" : ""}</div></td><td class="num"><button data-id="${u.id}">Tahrir</button></td></tr>`).join("")}</tbody></table><button id="uadd" class="primary" style="margin-top:10px">+ Xodim</button></div></div>`;
  $("#ssave").addEventListener("click", guard(async () => { state.settings = await api("PUT", "settings", { shop_name: val(document, "sn"), receipt_width: Number(val(document, "rw")), receipt_footer: val(document, "rf") }); toast("Saqlandi"); renderShell(); }));
  const userDlg = (u) => modal(u ? "Xodimni tahrirlash" : "Yangi xodim", `${field("un", "Ismi", `value="${esc(u ? u.name : "")}"`)}${field("up", u ? "Yangi PIN-kod (o'zgartirmasangiz, bo'sh qoldiring)" : "4 xonali PIN-kod", 'inputmode="numeric" maxlength="4" autocomplete="off"')}
    ${u ? "" : '<label for="ur">Rol</label><select id="ur"><option value="cashier">Kassir</option><option value="admin">Administrator</option></select>'}
    <label style="display:flex;gap:8px;align-items:center;color:var(--ink)"><input id="ucr" type="checkbox" ${u && u.can_return ? "checked" : ""} style="width:auto;min-height:0"> Vozvrat qila oladi</label>
    <label style="display:flex;gap:8px;align-items:center;color:var(--ink)"><input id="uce" type="checkbox" ${u && u.can_edit_price ? "checked" : ""} style="width:auto;min-height:0"> Narxni o'zgartira oladi</label>
    ${u ? `<label style="display:flex;gap:8px;align-items:center;color:var(--ink)"><input id="uac" type="checkbox" ${u.active ? "checked" : ""} style="width:auto;min-height:0"> Faol</label>` : ""}`, {
    actions: [cancel, { label: "Saqlash", cls: "primary", run: guard(async (r) => {
      const common = { name: val(r, "un"), can_return: r.querySelector("#ucr").checked, can_edit_price: r.querySelector("#uce").checked };
      if (u) await api("PUT", `users/${u.id}`, { ...common, pin: val(r, "up") || undefined, active: r.querySelector("#uac").checked });
      else await api("POST", "users", { ...common, pin: val(r, "up"), role: val(r, "ur") });
      viewSettings($("#view")); }) }] });
  $("#uadd").addEventListener("click", () => userDlg(null));
  view.querySelectorAll("[data-id]").forEach((b) => b.addEventListener("click", () => userDlg(users.find((u) => u.id == b.dataset.id))));
}

boot();
