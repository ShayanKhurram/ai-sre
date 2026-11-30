CREATE TABLE stock (
  sku         text PRIMARY KEY,
  name        text NOT NULL,
  price_cents integer NOT NULL CHECK (price_cents > 0),
  available   integer NOT NULL
);

INSERT INTO stock (sku, name, price_cents, available)
SELECT 'SKU-' || lpad(n::text, 3, '0'), 'Product ' || n, 500 + (n * 137) % 4500, 10000
FROM generate_series(1, 20) AS n;

CREATE TABLE cart_items (
  cart_id    text NOT NULL,
  sku        text NOT NULL REFERENCES stock (sku),
  quantity   integer NOT NULL CHECK (quantity > 0),
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (cart_id, sku)
);

CREATE TABLE orders (
  id          bigserial PRIMARY KEY,
  status      text NOT NULL,
  total_cents integer NOT NULL,
  created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX orders_created_at ON orders (created_at);

CREATE TABLE order_items (
  order_id         bigint NOT NULL REFERENCES orders (id) ON DELETE CASCADE,
  sku              text NOT NULL,
  quantity         integer NOT NULL,
  unit_price_cents integer NOT NULL,
  PRIMARY KEY (order_id, sku)
);
