const $ = (id) => document.getElementById(id);
const ALLERGENS = ["dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish", "fish"];
const STEPS = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"];
let token = localStorage.getItem("token");
let signingUp = false;
let orderTimer = null;

// Text from the server always goes in through textContent, never innerHTML
function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function pretty(word) {
  return word.toLowerCase().replaceAll("_", " ");
}

async function api(path, options = {}) {
  const response = await fetch("/api" + path, {
    method: options.method || "GET",
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
    body: options.body ? JSON.stringify(options.body) : undefined,
  });
  if (response.status === 204) return null;
  const data = await response.json();
  if (!response.ok) {
    const detail = Array.isArray(data.detail) ? data.detail.map((d) => d.msg).join(", ") : data.detail;
    throw new Error(detail || "Something went wrong");
  }
  return data;
}

// ---------- login ----------

for (const name of ALLERGENS) {
  const label = el("label");
  const box = el("input");
  box.type = "checkbox";
  box.name = "allergens";
  box.value = name;
  label.append(box, pretty(name));
  $("allergens").append(label);
}

$("auth-switch").onclick = () => {
  signingUp = !signingUp;
  $("signup-fields").hidden = !signingUp;
  $("auth-button").textContent = signingUp ? "Create account" : "Log in";
  $("auth-switch").textContent = signingUp ? "Already have an account? Log in" : "New here? Create an account";
};

async function enter(path, body) {
  $("auth-error").textContent = "";
  try {
    token = (await api(path, { method: "POST", body })).token;
    localStorage.setItem("token", token);
    await showApp();
  } catch (error) {
    $("auth-error").textContent = error.message;
  }
}

$("auth-form").onsubmit = (event) => {
  event.preventDefault();
  const form = new FormData(event.target);
  const body = { email: form.get("email"), password: form.get("password") };
  if (!signingUp) return enter("/login", body);
  for (const key of ["city", "address", "diet"]) body[key] = form.get(key);
  body.budget = Number(form.get("budget"));
  body.allergens = form.getAll("allergens");
  enter("/signup", body);
};

document.querySelectorAll("[data-demo]").forEach((button) => {
  button.onclick = () => enter("/login", { email: `${button.dataset.demo}@twiggy.test`, password: "twiggy-demo" });
});

$("logout").onclick = async () => {
  await api("/logout", { method: "POST" }).catch(() => {});
  localStorage.removeItem("token");
  location.reload();
};

async function showApp() {
  const me = await api("/me");
  const avoid = me.allergens.length ? `no ${me.allergens.map(pretty).join(", ")}` : "no allergies";
  $("profile").textContent = `${me.city} · ${me.diet} · ${avoid} · budget ₹${me.budget}`;
  $("login-page").hidden = true;
  $("app-page").hidden = false;
  $("messages").replaceChildren();
  say("Hi! What would you like to eat? English, Hindi or Hinglish all work.");
  await clearChat();
  showCart(await api("/cart"));
  watchOrder();
  $("chat-input").focus();
}

// ---------- chat ----------

function clearChat() {
  // an old chat that stays is not worth breaking the page for
  return api("/chat/clear", { method: "POST" }).catch(console.warn);
}

function show(node) {
  $("messages").append(node);
  node.scrollIntoView({ block: "end" });
  return node;
}

function say(text, mine) {
  return show(el("div", mine ? "msg me" : "msg", text));
}

const TOOL_TEXT = {
  search_restaurants: (d) => `Searched ${d.city}: ${d.restaurants_found} restaurants match`,
  get_menu: (d) => `Read the menu of ${d.restaurant.name}`,
  add_to_cart: (d) => `Updated the cart: ₹${d.total}`,
  view_cart: (d) => `Checked the cart: ₹${d.total}`,
  preview_order: (d) => `Prepared a preview: ₹${d.cart.total}`,
  place_order: (d) => `Placed order #${d.order_id}`,
  track_order: (d) => `Order #${d.order_id} is ${pretty(d.status)}`,
  cancel_order: (d) => `Cancelled order #${d.order_id}`,
};

function showTool(event) {
  const box = el("details", event.ok ? "tool" : "tool bad");
  box.append(el("summary", "", event.ok ? TOOL_TEXT[event.name](event.data) : `${event.name}: ${event.error}`));
  box.append(el("pre", "", `${event.name}(${JSON.stringify(event.args, null, 2)})`));
  show(box);
  if (!event.ok) return;
  if (["add_to_cart", "view_cart"].includes(event.name)) showCart(event.data);
  if (event.name === "preview_order") showCart(event.data.cart, event.data);
  if (event.name === "place_order") showCart({ items: [], total: 0 });
  if (["place_order", "track_order", "cancel_order"].includes(event.name)) {
    showOrder(event.data);
    watchOrder();
  }
}

$("chat-form").onsubmit = async (event) => {
  event.preventDefault();
  const text = $("chat-input").value.trim();
  const button = event.target.querySelector("button");
  if (!text || button.disabled) return;
  $("chat-input").value = "";
  button.disabled = true;
  say(text, true);
  const waiting = show(el("div", "tool", "Genie is thinking…"));
  try {
    await streamChat(text, (item) => {
      if (item.type === "tool") showTool(item);
      if (item.type === "text" || item.type === "error") say(item.text);
      show(waiting);
    });
  } catch (error) {
    say(error.message);
  }
  waiting.remove();
  button.disabled = false;
  $("chat-input").focus();
};

async function streamChat(message, onEvent) {
  const response = await fetch("/api/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
    body: JSON.stringify({ message }),
  });
  if (!response.ok) throw new Error("Could not reach Genie. Try logging in again.");
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  while (true) {
    const { done, value } = await reader.read();
    if (done) return;
    buffer += value;
    const parts = buffer.split("\n\n");
    buffer = parts.pop();
    for (const part of parts) onEvent(JSON.parse(part.slice("data: ".length)));
  }
}

$("new-chat").onclick = async () => {
  $("messages").replaceChildren();
  say("Fresh start. What would you like?");
  await clearChat();
};

// ---------- cart and order panel ----------

function itemLines(items) {
  return items.map((item) => {
    const line = el("div", "line");
    line.append(el("span", "", `${item.quantity} × ${item.name}`), el("span", "", `₹${item.line_total}`));
    return line;
  });
}

function totalLine(total) {
  const line = el("div", "line total");
  line.append(el("span", "", "Total"), el("span", "", `₹${total}`));
  return line;
}

function showCart(cart, preview) {
  if (!cart.items.length) return $("cart").replaceChildren(el("p", "muted", "Nothing here yet."));
  const nodes = [el("div", "muted", `${cart.restaurant} · about ${cart.eta_minutes} min`), ...itemLines(cart.items), totalLine(cart.total)];
  if (preview) {
    nodes.push(el("p", "muted", `Deliver to: ${preview.address}`));
    preview.warnings.forEach((warning) => nodes.push(el("p", "error", warning)));
    nodes.push(el("p", "muted", 'Not ordered yet. Say "yes" to place it.'));
  }
  $("cart").replaceChildren(...nodes);
}

function showOrder(order) {
  $("order-box").hidden = false;
  const steps = el("ul", "steps");
  const now = STEPS.indexOf(order.status);
  STEPS.forEach((step, i) => steps.append(el("li", i <= now ? "past" : "", pretty(step))));
  const status = order.status === "CANCELLED" ? el("p", "error", "Cancelled") : steps;
  $("order").replaceChildren(
    el("div", "muted", `#${order.order_id} · ${order.restaurant} · ${order.minutes_left} min left`),
    ...itemLines(order.items), totalLine(order.total), status,
  );
}

async function watchOrder() {
  clearTimeout(orderTimer);
  const order = await api("/orders/latest").catch(() => null);
  if (!order) return;
  showOrder(order);
  if (!["DELIVERED", "CANCELLED"].includes(order.status)) orderTimer = setTimeout(watchOrder, 5000);
}

if (token) showApp().catch(() => localStorage.removeItem("token"));
