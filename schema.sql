-- Relay is a self-contained, mock-only demonstration. Never reset other schemas.
CREATE SCHEMA IF NOT EXISTS relay;
SET LOCAL search_path TO relay, pg_catalog;
CREATE TABLE IF NOT EXISTS technicians (
    id integer PRIMARY KEY,
    name text NOT NULL
);
CREATE TABLE IF NOT EXISTS customers (
    id integer PRIMARY KEY,
    name text NOT NULL,
    appliance text NOT NULL,
    do_not_call boolean NOT NULL DEFAULT false
);
CREATE TABLE IF NOT EXISTS visits (
    id integer PRIMARY KEY,
    customer_id integer NOT NULL UNIQUE REFERENCES customers,
    service_date date NOT NULL,
    technician_id integer REFERENCES technicians,
    slot time CHECK (slot IN ('09:00', '11:00', '14:00', '16:00')),
    status text NOT NULL CHECK (status IN ('pending','invalid','confirmed','cancelled',
        'rescheduled','review','no_answer','dnc','waiting')),
    reason text NOT NULL,
    awaiting text CHECK (awaiting IN ('1','3')),
    details jsonb,
    CHECK ((technician_id IS NULL) = (slot IS NULL)),
    UNIQUE (service_date, technician_id, slot)
);
CREATE TABLE IF NOT EXISTS waiting_list (
    position integer PRIMARY KEY,
    customer_id integer NOT NULL UNIQUE REFERENCES customers
);
CREATE TABLE IF NOT EXISTS call_responses (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    visit_id integer NOT NULL REFERENCES visits,
    received_at timestamptz NOT NULL DEFAULT now(),
    response_key text NOT NULL,
    status text NOT NULL,
    document_id uuid NOT NULL UNIQUE,
    -- Durable outbox. Cleared after idempotent delivery to MongoDB.
    outbox jsonb
);
