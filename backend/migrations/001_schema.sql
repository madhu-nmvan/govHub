CREATE TABLE IF NOT EXISTS govhub_users (
    username text PRIMARY KEY,
    name text NOT NULL,
    password text NOT NULL,
    role text NOT NULL
);

CREATE TABLE IF NOT EXISTS govhub_items (
    pk text NOT NULL,
    sk text NOT NULL,
    entity_type text NOT NULL,
    payload jsonb NOT NULL,
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (pk, sk)
);

CREATE INDEX IF NOT EXISTS govhub_items_entity_type_idx
    ON govhub_items (entity_type);

CREATE INDEX IF NOT EXISTS govhub_items_payload_idx
    ON govhub_items USING gin (payload);
