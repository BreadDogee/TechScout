BEGIN;

CREATE TABLE alembic_version (
    version_num VARCHAR(32) NOT NULL,
    CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
);

-- Running upgrade  -> 0001

CREATE TABLE admins (id uuid PRIMARY KEY, email text UNIQUE NOT NULL, password_hash text NOT NULL,
created_at timestamptz NOT NULL DEFAULT now());

CREATE TABLE imports (id uuid PRIMARY KEY, kind text NOT NULL CHECK(kind IN ('catalog','offers')),
file_name text NOT NULL, file_content text NOT NULL, status text NOT NULL DEFAULT 'uploaded'
CHECK(status IN ('uploaded','processing','completed','failed')), accepted_count integer NOT NULL DEFAULT 0 CHECK(accepted_count>=0),
rejected_count integer NOT NULL DEFAULT 0 CHECK(rejected_count>=0), uploaded_by uuid NOT NULL REFERENCES admins(id),
created_at timestamptz NOT NULL DEFAULT now(), finished_at timestamptz);

CREATE TABLE import_rows (import_id uuid REFERENCES imports(id), row_number integer CHECK(row_number>=1),
status text NOT NULL CHECK(status IN ('accepted','rejected')), reason text, raw jsonb,
created_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY(import_id,row_number),
CONSTRAINT rejected_has_reason CHECK(status!='rejected' OR reason IS NOT NULL));

CREATE TABLE phone_models (id uuid PRIMARY KEY, slug text UNIQUE NOT NULL, brand text NOT NULL,
name text NOT NULL, released_on date, updates_until date, updates_source_url text, updates_checked_on date,
is_active boolean NOT NULL DEFAULT true, import_id uuid REFERENCES imports(id), created_at timestamptz DEFAULT now() NOT NULL,
updated_at timestamptz DEFAULT now() NOT NULL);

CREATE TABLE modifications (id uuid PRIMARY KEY, model_id uuid NOT NULL REFERENCES phone_models(id),
sku text UNIQUE NOT NULL, storage_gb integer NOT NULL CHECK(storage_gb>0), ram_gb integer CHECK(ram_gb>0),
region text NOT NULL, nfc_payment boolean, import_id uuid REFERENCES imports(id), created_at timestamptz DEFAULT now() NOT NULL);

CREATE TABLE characteristics (id uuid PRIMARY KEY, model_id uuid NOT NULL REFERENCES phone_models(id),
code text NOT NULL, value_num numeric, value_text text, unit text, source_url text, checked_on date,
import_id uuid REFERENCES imports(id), created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
UNIQUE(model_id,code), CONSTRAINT characteristic_value CHECK(value_num IS NULL OR value_text IS NULL));

CREATE TABLE stores (id uuid PRIMARY KEY, code text UNIQUE NOT NULL, name text NOT NULL,
is_demo boolean NOT NULL DEFAULT true, created_at timestamptz NOT NULL DEFAULT now());

CREATE TABLE offers (id uuid PRIMARY KEY, modification_id uuid NOT NULL REFERENCES modifications(id),
store_id uuid NOT NULL REFERENCES stores(id), price_rub numeric(14,2) NOT NULL CHECK(price_rub>=0),
delivery_rub numeric(14,2) NOT NULL CHECK(delivery_rub>=0), in_stock boolean NOT NULL DEFAULT true,
warranty text NOT NULL CHECK(warranty IN ('official','store','unknown')), is_demo boolean NOT NULL DEFAULT true,
price_checked_on date, import_id uuid REFERENCES imports(id), created_at timestamptz NOT NULL DEFAULT now(),
updated_at timestamptz NOT NULL DEFAULT now());

CREATE TABLE selections (id uuid PRIMARY KEY, input_mode text NOT NULL CHECK(input_mode IN ('text','form')),
input_text text, profile jsonb NOT NULL, profile_source text NOT NULL CHECK(profile_source IN ('llm','form')),
status text NOT NULL CHECK(status IN ('found','empty')), relax_hint text, created_at timestamptz NOT NULL DEFAULT now(),
CONSTRAINT empty_hint CHECK(status!='empty' OR relax_hint IS NOT NULL));

CREATE TABLE selection_items (selection_id uuid REFERENCES selections(id), rank integer CHECK(rank BETWEEN 1 AND 3),
model_id uuid NOT NULL REFERENCES phone_models(id), offer_id uuid NOT NULL REFERENCES offers(id),
score numeric NOT NULL, explanation jsonb NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
PRIMARY KEY(selection_id,rank), UNIQUE(selection_id,model_id));

INSERT INTO alembic_version (version_num) VALUES ('0001') RETURNING alembic_version.version_num;

-- Running upgrade 0001 -> 0002

CREATE INDEX modifications_model_idx ON modifications(model_id);

CREATE INDEX offers_available_idx ON offers(modification_id,price_rub) WHERE in_stock;

CREATE INDEX imports_pending_idx ON imports(created_at) WHERE status='uploaded';

UPDATE alembic_version SET version_num='0002' WHERE alembic_version.version_num = '0001';

-- Running upgrade 0002 -> 0003

ALTER TABLE selection_items ADD COLUMN candidate_snapshot jsonb;

CREATE TABLE selection_keys (key text PRIMARY KEY, fingerprint text NOT NULL,
    selection_id uuid UNIQUE NOT NULL REFERENCES selections(id), created_at timestamptz NOT NULL DEFAULT now());

UPDATE alembic_version SET version_num='0003' WHERE alembic_version.version_num = '0002';

COMMIT;
