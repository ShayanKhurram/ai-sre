// Traffic shared by the steady and spike profiles.
import http from "k6/http";
import { check } from "k6";

const BASE_URL = __ENV.BASE_URL || "http://gateway.shop:8000";

function randomSku() {
  const n = 1 + Math.floor(Math.random() * 20);
  return `SKU-${String(n).padStart(3, "0")}`;
}

// One request per iteration.
export function browse() {
  const res =
    Math.random() < 0.3
      ? http.get(`${BASE_URL}/api/products`, { tags: { name: "list" } })
      : http.get(`${BASE_URL}/api/products/${randomSku()}`, { tags: { name: "product" } });
  check(res, { "browse ok": (r) => r.status === 200 });
}

// Two requests per iteration: add to cart, then check out.
export function purchase() {
  const cart = `cart-${__VU}-${__ITER}-${Date.now()}`;
  const params = (name) => ({
    headers: { "Content-Type": "application/json" },
    tags: { name },
  });
  const added = http.post(
    `${BASE_URL}/api/cart/${cart}/items`,
    JSON.stringify({ sku: randomSku(), quantity: 1 }),
    params("add-to-cart"),
  );
  if (!check(added, { "added to cart": (r) => r.status === 201 })) {
    return;
  }
  const paid = http.post(
    `${BASE_URL}/api/checkout`,
    JSON.stringify({ cart_id: cart }),
    params("checkout"),
  );
  check(paid, { "checkout ok": (r) => r.status === 201 });
}

export function arrivals(exec, rate, duration) {
  return {
    executor: "constant-arrival-rate",
    exec,
    rate,
    timeUnit: "1s",
    duration,
    preAllocatedVUs: rate * 2,
    maxVUs: rate * 15,
  };
}
