"""Conexão, transações e migrações versionadas. Sem dependência da interface."""
from contextlib import closing, contextmanager
from datetime import datetime
from pathlib import Path
import sqlite3
import uuid
import unicodedata
from horizonte.category_styles import ICON_LABELS

APP_ID = 0x485A464E
SCHEMA_VERSION = 11

MIGRATIONS = {1: """
CREATE TABLE accounts (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL COLLATE NOCASE UNIQUE CHECK(length(trim(name)) BETWEEN 1 AND 80),
    kind TEXT NOT NULL CHECK(kind IN ('Corrente', 'Dinheiro', 'Poupança', 'Outra')),
    opening_cents INTEGER NOT NULL CHECK(typeof(opening_cents)='integer' AND abs(opening_cents)<=99999999999999),
    reference_date TEXT NOT NULL CHECK(length(reference_date)=10 AND date(reference_date) IS NOT NULL AND date(reference_date)=reference_date),
    archived INTEGER NOT NULL DEFAULT 0 CHECK(archived IN (0,1))
);
CREATE TABLE categories (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL COLLATE NOCASE CHECK(length(trim(name)) BETWEEN 1 AND 80),
    kind TEXT NOT NULL CHECK(kind IN ('income','expense')),
    archived INTEGER NOT NULL DEFAULT 0 CHECK(archived IN (0,1)),
    UNIQUE(name, kind)
);
CREATE TABLE entries (
    id INTEGER PRIMARY KEY,
    request_key TEXT NOT NULL UNIQUE,
    description TEXT NOT NULL CHECK(length(trim(description)) BETWEEN 1 AND 160),
    kind TEXT NOT NULL CHECK(kind IN ('income','expense')),
    amount_cents INTEGER NOT NULL CHECK(typeof(amount_cents)='integer' AND amount_cents BETWEEN 1 AND 99999999999999),
    account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE RESTRICT,
    category_id INTEGER NOT NULL REFERENCES categories(id) ON DELETE RESTRICT,
    due_date TEXT NOT NULL CHECK(length(due_date)=10 AND date(due_date) IS NOT NULL AND date(due_date)=due_date),
    status TEXT NOT NULL CHECK(status IN ('pending','paid')),
    paid_date TEXT CHECK(paid_date IS NULL OR (length(paid_date)=10 AND date(paid_date) IS NOT NULL AND date(paid_date)=paid_date)),
    notes TEXT NOT NULL DEFAULT '' CHECK(length(notes)<=4000),
    deleted_at TEXT,
    CHECK((status='pending' AND paid_date IS NULL) OR (status='paid' AND paid_date IS NOT NULL))
);
CREATE INDEX entries_due ON entries(due_date);
CREATE INDEX entries_paid ON entries(paid_date);
CREATE INDEX entries_account ON entries(account_id);
CREATE TABLE transfers (
    id INTEGER PRIMARY KEY,
    request_key TEXT NOT NULL UNIQUE,
    source_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE RESTRICT,
    target_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE RESTRICT,
    amount_cents INTEGER NOT NULL CHECK(typeof(amount_cents)='integer' AND amount_cents BETWEEN 1 AND 99999999999999),
    date TEXT NOT NULL CHECK(length(date)=10 AND date(date) IS NOT NULL AND date(date)=date),
    description TEXT NOT NULL DEFAULT '' CHECK(length(description)<=160),
    voided_at TEXT,
    CHECK(source_id<>target_id)
);
CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE audit (
    id INTEGER PRIMARY KEY,
    at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    entity TEXT NOT NULL,
    entity_id INTEGER NOT NULL,
    action TEXT NOT NULL
);
CREATE TRIGGER entries_kind_insert BEFORE INSERT ON entries
WHEN (SELECT kind FROM categories WHERE id=NEW.category_id)<>NEW.kind
BEGIN SELECT RAISE(ABORT,'category_kind'); END;
CREATE TRIGGER entries_kind_update BEFORE UPDATE ON entries
WHEN (SELECT kind FROM categories WHERE id=NEW.category_id)<>NEW.kind
BEGIN SELECT RAISE(ABORT,'category_kind'); END;
CREATE TRIGGER categories_kind_guard BEFORE UPDATE OF kind ON categories
WHEN OLD.kind<>NEW.kind AND EXISTS(SELECT 1 FROM entries WHERE category_id=OLD.id)
BEGIN SELECT RAISE(ABORT,'category_in_use'); END;
""", 2: """
ALTER TABLE transfers ADD COLUMN revision INTEGER NOT NULL DEFAULT 1;
CREATE TABLE challenges (
    id INTEGER PRIMARY KEY, request_key TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL CHECK(length(trim(name)) BETWEEN 1 AND 80),
    description TEXT NOT NULL DEFAULT '' CHECK(length(description)<=4000),
    start_month TEXT NOT NULL, duration INTEGER NOT NULL CHECK(duration BETWEEN 1 AND 600),
    mode TEXT NOT NULL CHECK(mode IN ('fixed','progressive','target')),
    first_cents INTEGER NOT NULL, increment_cents INTEGER NOT NULL, target_cents INTEGER NOT NULL,
    due_day INTEGER NOT NULL CHECK(due_day BETWEEN 0 AND 31),
    revision INTEGER NOT NULL DEFAULT 1, archived INTEGER NOT NULL DEFAULT 0 CHECK(archived IN (0,1))
);
CREATE TABLE installments (
    id INTEGER PRIMARY KEY, challenge_id INTEGER NOT NULL REFERENCES challenges(id) ON DELETE RESTRICT,
    reference_month TEXT NOT NULL CHECK(length(reference_month)=10 AND substr(reference_month,9,2)='01' AND date(reference_month) IS NOT NULL),
    due_date TEXT NOT NULL CHECK(length(due_date)=10 AND date(due_date) IS NOT NULL AND date(due_date)=due_date),
    planned_cents INTEGER NOT NULL CHECK(typeof(planned_cents)='integer' AND planned_cents BETWEEN 1 AND 99999999999999),
    active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)),
    UNIQUE(challenge_id,reference_month)
);
CREATE TABLE deposits (
    id INTEGER PRIMARY KEY, request_key TEXT NOT NULL UNIQUE,
    installment_id INTEGER NOT NULL REFERENCES installments(id) ON DELETE RESTRICT,
    amount_cents INTEGER NOT NULL CHECK(typeof(amount_cents)='integer' AND amount_cents BETWEEN 1 AND 99999999999999),
    actual_date TEXT NOT NULL CHECK(length(actual_date)=10 AND date(actual_date) IS NOT NULL AND date(actual_date)=actual_date),
    mode TEXT NOT NULL CHECK(mode IN ('progress','transfer')),
    transfer_id INTEGER REFERENCES transfers(id) ON DELETE RESTRICT,
    notes TEXT NOT NULL DEFAULT '' CHECK(length(notes)<=4000),
    voided_at TEXT, revision INTEGER NOT NULL DEFAULT 1,
    CHECK((mode='progress' AND transfer_id IS NULL) OR (mode='transfer' AND transfer_id IS NOT NULL))
);
CREATE UNIQUE INDEX deposits_transfer_once ON deposits(transfer_id) WHERE transfer_id IS NOT NULL AND voided_at IS NULL;
CREATE INDEX deposits_installment ON deposits(installment_id);
CREATE TABLE deposit_events (
    id INTEGER PRIMARY KEY, deposit_id INTEGER NOT NULL REFERENCES deposits(id),
    at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    action TEXT NOT NULL, old_cents INTEGER, new_cents INTEGER,
    old_date TEXT, new_date TEXT, reason TEXT NOT NULL
);
CREATE TABLE challenge_changes (
    id INTEGER PRIMARY KEY, challenge_id INTEGER NOT NULL REFERENCES challenges(id),
    request_key TEXT NOT NULL UNIQUE,
    at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    old_total INTEGER NOT NULL, new_total INTEGER NOT NULL, description TEXT NOT NULL
);
CREATE TABLE schedule_changes (
    id INTEGER PRIMARY KEY, change_id INTEGER NOT NULL REFERENCES challenge_changes(id),
    installment_id INTEGER NOT NULL REFERENCES installments(id),
    old_cents INTEGER, new_cents INTEGER, old_due TEXT, new_due TEXT,
    old_active INTEGER, new_active INTEGER
);
CREATE TRIGGER deposit_link_insert BEFORE INSERT ON deposits
WHEN NEW.voided_at IS NULL AND NEW.transfer_id IS NOT NULL AND NOT EXISTS(
    SELECT 1 FROM transfers WHERE id=NEW.transfer_id AND voided_at IS NULL
    AND amount_cents=NEW.amount_cents AND date=NEW.actual_date)
BEGIN SELECT RAISE(ABORT,'inconsistent_transfer'); END;
CREATE TRIGGER deposit_link_update BEFORE UPDATE ON deposits
WHEN NEW.voided_at IS NULL AND NEW.transfer_id IS NOT NULL AND NOT EXISTS(
    SELECT 1 FROM transfers WHERE id=NEW.transfer_id AND voided_at IS NULL
    AND amount_cents=NEW.amount_cents AND date=NEW.actual_date)
BEGIN SELECT RAISE(ABORT,'inconsistent_transfer'); END;
""", 3: """
CREATE TABLE recurring_series (
    id INTEGER PRIMARY KEY, request_key TEXT NOT NULL UNIQUE,
    generated_through TEXT, revision INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE recurring_rules (
    id INTEGER PRIMARY KEY, series_id INTEGER NOT NULL REFERENCES recurring_series(id),
    start_month TEXT NOT NULL CHECK(length(start_month)=10 AND date(start_month)=start_month AND substr(start_month,9,2)='01'),
    end_month TEXT CHECK(end_month IS NULL OR (date(end_month)=end_month AND length(end_month)=10 AND substr(end_month,9,2)='01' AND end_month>=start_month)),
    description TEXT NOT NULL CHECK(length(trim(description)) BETWEEN 1 AND 160),
    kind TEXT NOT NULL CHECK(kind IN ('income','expense')),
    amount_cents INTEGER NOT NULL CHECK(typeof(amount_cents)='integer' AND amount_cents BETWEEN 1 AND 99999999999999),
    account_id INTEGER NOT NULL REFERENCES accounts(id),
    category_id INTEGER NOT NULL REFERENCES categories(id),
    due_day INTEGER NOT NULL CHECK(due_day BETWEEN 0 AND 31),
    notes TEXT NOT NULL DEFAULT '' CHECK(length(notes)<=4000),
    superseded INTEGER NOT NULL DEFAULT 0 CHECK(superseded IN (0,1))
);
CREATE TRIGGER recurring_overlap_insert BEFORE INSERT ON recurring_rules
WHEN NEW.superseded=0 AND EXISTS(SELECT 1 FROM recurring_rules r WHERE r.series_id=NEW.series_id AND r.superseded=0
    AND r.start_month<=COALESCE(NEW.end_month,'9999-12-01') AND COALESCE(r.end_month,'9999-12-01')>=NEW.start_month)
BEGIN SELECT RAISE(ABORT,'overlapping_rules'); END;
CREATE TRIGGER recurring_overlap_update BEFORE UPDATE ON recurring_rules
WHEN NEW.superseded=0 AND EXISTS(SELECT 1 FROM recurring_rules r WHERE r.id<>NEW.id AND r.series_id=NEW.series_id AND r.superseded=0
    AND r.start_month<=COALESCE(NEW.end_month,'9999-12-01') AND COALESCE(r.end_month,'9999-12-01')>=NEW.start_month)
BEGIN SELECT RAISE(ABORT,'overlapping_rules'); END;
CREATE TRIGGER recurring_kind_insert BEFORE INSERT ON recurring_rules
WHEN (SELECT kind FROM categories WHERE id=NEW.category_id)<>NEW.kind
BEGIN SELECT RAISE(ABORT,'category_kind'); END;
ALTER TABLE entries ADD COLUMN series_id INTEGER REFERENCES recurring_series(id);
ALTER TABLE entries ADD COLUMN occurrence_month TEXT;
ALTER TABLE entries ADD COLUMN rule_id INTEGER REFERENCES recurring_rules(id);
ALTER TABLE entries ADD COLUMN is_exception INTEGER NOT NULL DEFAULT 0 CHECK(is_exception IN (0,1));
ALTER TABLE entries ADD COLUMN recurrence_cancelled INTEGER NOT NULL DEFAULT 0 CHECK(recurrence_cancelled IN (0,1));
ALTER TABLE entries ADD COLUMN revision INTEGER NOT NULL DEFAULT 1;
CREATE UNIQUE INDEX entry_occurrence_once ON entries(series_id,occurrence_month) WHERE series_id IS NOT NULL;
CREATE TRIGGER recurring_entry_insert BEFORE INSERT ON entries
WHEN (NEW.series_id IS NOT NULL OR NEW.rule_id IS NOT NULL OR NEW.occurrence_month IS NOT NULL) AND NOT EXISTS(
    SELECT 1 FROM recurring_rules r WHERE r.id=NEW.rule_id AND r.series_id=NEW.series_id
    AND NEW.occurrence_month IS NOT NULL AND length(NEW.occurrence_month)=10 AND substr(NEW.occurrence_month,9,2)='01')
BEGIN SELECT RAISE(ABORT,'invalid_occurrence'); END;
CREATE TRIGGER recurring_entry_update BEFORE UPDATE ON entries
WHEN (NEW.series_id IS NOT NULL OR NEW.rule_id IS NOT NULL OR NEW.occurrence_month IS NOT NULL) AND NOT EXISTS(
    SELECT 1 FROM recurring_rules r WHERE r.id=NEW.rule_id AND r.series_id=NEW.series_id
    AND NEW.occurrence_month IS NOT NULL AND length(NEW.occurrence_month)=10 AND substr(NEW.occurrence_month,9,2)='01')
BEGIN SELECT RAISE(ABORT,'invalid_occurrence'); END;
CREATE TABLE recurrence_changes (
    id INTEGER PRIMARY KEY, series_id INTEGER NOT NULL REFERENCES recurring_series(id), request_key TEXT NOT NULL UNIQUE,
    at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    from_month TEXT NOT NULL, new_rule_id INTEGER REFERENCES recurring_rules(id),
    action TEXT NOT NULL, changed_count INTEGER NOT NULL, preserved_count INTEGER NOT NULL
);
CREATE TABLE budgets (
    id INTEGER PRIMARY KEY, month TEXT NOT NULL CHECK(length(month)=10 AND date(month)=month AND substr(month,9,2)='01'),
    category_id INTEGER NOT NULL REFERENCES categories(id),
    limit_cents INTEGER NOT NULL CHECK(typeof(limit_cents)='integer' AND limit_cents BETWEEN 1 AND 99999999999999),
    UNIQUE(month,category_id)
);
CREATE TRIGGER budgets_expense_insert BEFORE INSERT ON budgets
WHEN (SELECT kind FROM categories WHERE id=NEW.category_id)<>'expense'
BEGIN SELECT RAISE(ABORT,'expense_category_required'); END;
CREATE TRIGGER categories_rule_kind_guard BEFORE UPDATE OF kind ON categories
WHEN OLD.kind<>NEW.kind AND (EXISTS(SELECT 1 FROM recurring_rules WHERE category_id=OLD.id) OR EXISTS(SELECT 1 FROM budgets WHERE category_id=OLD.id))
BEGIN SELECT RAISE(ABORT,'category_in_use'); END;
""", 4: """
ALTER TABLE recurring_series ADD COLUMN mode TEXT NOT NULL DEFAULT 'monthly' CHECK(mode IN ('monthly','installments'));
ALTER TABLE recurring_series ADD COLUMN installment_count INTEGER;
ALTER TABLE recurring_series ADD COLUMN installment_total_cents INTEGER;
ALTER TABLE entries ADD COLUMN installment_number INTEGER CHECK(installment_number IS NULL OR installment_number BETWEEN 1 AND 600);
CREATE UNIQUE INDEX entry_installment_once ON entries(series_id,installment_number) WHERE installment_number IS NOT NULL;
CREATE TRIGGER installment_series_insert BEFORE INSERT ON recurring_series
WHEN (NEW.mode='monthly' AND (NEW.installment_count IS NOT NULL OR NEW.installment_total_cents IS NOT NULL))
OR (NEW.mode='installments' AND (NEW.installment_count IS NULL OR typeof(NEW.installment_count)<>'integer'
OR NEW.installment_count NOT BETWEEN 2 AND 600 OR NEW.installment_total_cents IS NULL
OR typeof(NEW.installment_total_cents)<>'integer' OR NEW.installment_total_cents<NEW.installment_count OR NEW.installment_total_cents>99999999999999))
BEGIN SELECT RAISE(ABORT,'invalid_installments'); END;
CREATE TRIGGER installment_series_update BEFORE UPDATE ON recurring_series
WHEN NEW.mode<>OLD.mode OR NEW.installment_count IS NOT OLD.installment_count OR NEW.installment_total_cents IS NOT OLD.installment_total_cents
BEGIN SELECT RAISE(ABORT,'immutable_installment_plan'); END;
CREATE TRIGGER installment_entry_insert BEFORE INSERT ON entries
WHEN ((SELECT mode FROM recurring_series WHERE id=NEW.series_id)='installments' AND NEW.installment_number IS NULL)
OR (NEW.installment_number IS NOT NULL AND NOT EXISTS(SELECT 1 FROM recurring_series s WHERE s.id=NEW.series_id AND s.mode='installments' AND NEW.installment_number<=s.installment_count))
BEGIN SELECT RAISE(ABORT,'invalid_installment_link'); END;
CREATE TRIGGER installment_entry_update BEFORE UPDATE ON entries
WHEN ((SELECT mode FROM recurring_series WHERE id=NEW.series_id)='installments' AND NEW.installment_number IS NULL)
OR (NEW.installment_number IS NOT NULL AND NOT EXISTS(SELECT 1 FROM recurring_series s WHERE s.id=NEW.series_id AND s.mode='installments' AND NEW.installment_number<=s.installment_count))
BEGIN SELECT RAISE(ABORT,'invalid_installment_link'); END;
""", 5: """
ALTER TABLE categories ADD COLUMN icon_key TEXT NOT NULL DEFAULT 'tag' CHECK(icon_key IN ("""
    + ','.join("'" + key + "'" for key in ICON_LABELS) + """));
ALTER TABLE categories ADD COLUMN color TEXT NOT NULL DEFAULT '#2563EB'
    CHECK(length(color)=7 AND substr(color,1,1)='#' AND substr(color,2) NOT GLOB '*[^0-9A-Fa-f]*');
""", 6: """
CREATE TABLE receipts (
    id INTEGER PRIMARY KEY,
    entry_id INTEGER NOT NULL REFERENCES entries(id),
    filename TEXT NOT NULL CHECK(length(filename) BETWEEN 1 AND 180),
    media_type TEXT NOT NULL CHECK(media_type IN ('image/jpeg','image/png','image/webp')),
    content BLOB NOT NULL CHECK(typeof(content)='blob' AND length(content) BETWEEN 1 AND 15728640),
    sha256 TEXT NOT NULL CHECK(length(sha256)=64),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S','now')),
    UNIQUE(entry_id,sha256)
);
CREATE INDEX receipts_entry ON receipts(entry_id);
CREATE TRIGGER receipt_paid_expense BEFORE INSERT ON receipts
WHEN NOT EXISTS(SELECT 1 FROM entries WHERE id=NEW.entry_id AND kind='expense' AND status='paid' AND deleted_at IS NULL)
BEGIN SELECT RAISE(ABORT,'receipt_requires_paid_expense'); END;
""", 7: """
CREATE TABLE sync_devices (
    id INTEGER PRIMARY KEY,
    device_key TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL CHECK(length(name) BETWEEN 1 AND 80),
    secret_hash TEXT NOT NULL CHECK(length(secret_hash)=64),
    created_at TEXT NOT NULL,
    last_seen TEXT,
    revoked_at TEXT
);
CREATE TABLE sync_operations (
    id INTEGER PRIMARY KEY,
    device_id INTEGER NOT NULL REFERENCES sync_devices(id),
    operation_key TEXT NOT NULL,
    payload_hash TEXT NOT NULL CHECK(length(payload_hash)=64),
    result_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(device_id,operation_key)
);
""", 8: """
CREATE TABLE savings_records (
    id INTEGER PRIMARY KEY,
    reference_month TEXT NOT NULL CHECK(length(reference_month)=10 AND date(reference_month) IS NOT NULL AND date(reference_month)=reference_month AND substr(reference_month,9,2)='01'),
    half INTEGER NOT NULL CHECK(half IN (1,2)),
    available_cents INTEGER NOT NULL CHECK(typeof(available_cents)='integer' AND available_cents BETWEEN 1 AND 99999999999999),
    reserve_bps INTEGER NOT NULL CHECK(typeof(reserve_bps)='integer' AND reserve_bps BETWEEN 0 AND 10000),
    planned_cents INTEGER NOT NULL CHECK(typeof(planned_cents)='integer' AND planned_cents BETWEEN 1 AND 99999999999999),
    saved_cents INTEGER NOT NULL CHECK(typeof(saved_cents)='integer' AND saved_cents BETWEEN 0 AND 99999999999999),
    revision INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    UNIQUE(reference_month,half)
);
""", 9: """
CREATE TABLE investment_positions (
    id INTEGER PRIMARY KEY,
    symbol TEXT NOT NULL COLLATE NOCASE UNIQUE CHECK(length(symbol) BETWEEN 2 AND 32),
    name TEXT NOT NULL CHECK(length(trim(name)) BETWEEN 1 AND 120),
    asset_class TEXT NOT NULL CHECK(asset_class IN ('acoes','fiis','renda_fixa','exterior','etfs','cripto')),
    sector TEXT NOT NULL DEFAULT '' CHECK(length(sector)<=80),
    quantity_units INTEGER NOT NULL DEFAULT 0 CHECK(typeof(quantity_units)='integer' AND quantity_units BETWEEN 0 AND 9000000000000000000),
    average_units INTEGER NOT NULL DEFAULT 0 CHECK(typeof(average_units)='integer' AND average_units BETWEEN 0 AND 9000000000000000000),
    price_units INTEGER CHECK(price_units IS NULL OR (typeof(price_units)='integer' AND price_units BETWEEN 1 AND 9000000000000000000)),
    balance_cents INTEGER CHECK(balance_cents IS NULL OR (typeof(balance_cents)='integer' AND balance_cents BETWEEN 0 AND 99999999999999)),
    principal_cents INTEGER CHECK(principal_cents IS NULL OR (typeof(principal_cents)='integer' AND principal_cents BETWEEN 0 AND 99999999999999)),
    price_as_of TEXT,
    checked_at TEXT,
    price_source TEXT NOT NULL DEFAULT '' CHECK(length(price_source)<=160),
    in_plan INTEGER NOT NULL DEFAULT 1 CHECK(in_plan IN (0,1)),
    weight INTEGER NOT NULL DEFAULT 1 CHECK(typeof(weight)='integer' AND weight BETWEEN 1 AND 100),
    notes TEXT NOT NULL DEFAULT '' CHECK(length(notes)<=2000),
    revision INTEGER NOT NULL DEFAULT 0,
    CHECK(asset_class='renda_fixa' OR (balance_cents IS NULL AND principal_cents IS NULL))
);
""", 10: """
ALTER TABLE investment_positions ADD COLUMN opening_quantity_units INTEGER
    CHECK(opening_quantity_units IS NULL OR (typeof(opening_quantity_units)='integer' AND opening_quantity_units BETWEEN 0 AND 9000000000000000000));
ALTER TABLE investment_positions ADD COLUMN opening_average_units INTEGER
    CHECK(opening_average_units IS NULL OR (typeof(opening_average_units)='integer' AND opening_average_units BETWEEN 0 AND 9000000000000000000));
CREATE TABLE investment_trades (
    id INTEGER PRIMARY KEY,
    position_id INTEGER NOT NULL REFERENCES investment_positions(id),
    operation TEXT NOT NULL CHECK(operation IN ('buy','sell')),
    traded_on TEXT NOT NULL,
    quantity_units INTEGER NOT NULL CHECK(typeof(quantity_units)='integer' AND quantity_units BETWEEN 1 AND 9000000000000000000),
    price_units INTEGER NOT NULL CHECK(typeof(price_units)='integer' AND price_units BETWEEN 1 AND 9000000000000000000),
    fees_cents INTEGER NOT NULL DEFAULT 0 CHECK(typeof(fees_cents)='integer' AND fees_cents BETWEEN 0 AND 99999999999999),
    notes TEXT NOT NULL DEFAULT '' CHECK(length(notes)<=2000),
    request_key TEXT NOT NULL UNIQUE CHECK(length(request_key) BETWEEN 1 AND 100),
    revision INTEGER NOT NULL DEFAULT 0 CHECK(typeof(revision)='integer' AND revision>=0),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    voided_at TEXT
);
CREATE INDEX investment_trades_position ON investment_trades(position_id,traded_on,id);
""", 11: """
ALTER TABLE investment_positions ADD COLUMN opening_balance_cents INTEGER CHECK(opening_balance_cents IS NULL OR (typeof(opening_balance_cents)='integer' AND opening_balance_cents BETWEEN 0 AND 99999999999999));
ALTER TABLE investment_positions ADD COLUMN opening_principal_cents INTEGER CHECK(opening_principal_cents IS NULL OR (typeof(opening_principal_cents)='integer' AND opening_principal_cents BETWEEN 0 AND 99999999999999));
CREATE TABLE investment_cashflows (
    id INTEGER PRIMARY KEY,
    position_id INTEGER NOT NULL REFERENCES investment_positions(id),
    operation TEXT NOT NULL CHECK(operation IN ('buy','sell','balance')),
    traded_on TEXT NOT NULL,
    amount_cents INTEGER NOT NULL CHECK(typeof(amount_cents)='integer' AND amount_cents BETWEEN 0 AND 99999999999999),
    principal_cents INTEGER NOT NULL DEFAULT 0 CHECK(typeof(principal_cents)='integer' AND principal_cents BETWEEN 0 AND 99999999999999),
    fees_cents INTEGER NOT NULL DEFAULT 0 CHECK(typeof(fees_cents)='integer' AND fees_cents BETWEEN 0 AND 99999999999999),
    notes TEXT NOT NULL DEFAULT '' CHECK(length(notes)<=2000),
    request_key TEXT NOT NULL UNIQUE CHECK(length(request_key) BETWEEN 1 AND 100),
    revision INTEGER NOT NULL DEFAULT 0 CHECK(typeof(revision)='integer' AND revision>=0),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    voided_at TEXT
);
CREATE INDEX cashflows_position ON investment_cashflows(position_id,traded_on,id);
CREATE TABLE investment_snapshots (
    id INTEGER PRIMARY KEY,
    observed_on TEXT NOT NULL,
    asset_class TEXT NOT NULL CHECK(asset_class IN ('acoes','fiis','renda_fixa','exterior','etfs','cripto')),
    value_cents INTEGER CHECK(value_cents IS NULL OR (typeof(value_cents)='integer' AND value_cents BETWEEN 0 AND 99999999999999)),
    cost_cents INTEGER CHECK(cost_cents IS NULL OR (typeof(cost_cents)='integer' AND cost_cents BETWEEN 0 AND 99999999999999)),
    UNIQUE(observed_on,asset_class)
);
"""}


class Database:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        existed = self.path.exists() and self.path.stat().st_size > 0
        self.conn = sqlite3.connect(self.path, isolation_level=None, timeout=10)
        self.conn.row_factory = sqlite3.Row
        self.conn.create_function('search_fold', 1, lambda text: ''.join(ch for ch in unicodedata.normalize('NFKD', text.casefold()) if not unicodedata.combining(ch)), deterministic=True)
        try:
            current = self.conn.execute("PRAGMA user_version").fetchone()[0]
            app_id = self.conn.execute("PRAGMA application_id").fetchone()[0]
            tables = self.conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            if (tables and app_id != APP_ID) or current > SCHEMA_VERSION:
                raise ValueError("Banco incompatível. Abra com uma versão compatível do Horizonte.")
            self.conn.execute("PRAGMA foreign_keys=ON")
            self.conn.execute("PRAGMA journal_mode=WAL")
            self.conn.execute("PRAGMA synchronous=FULL")
            if current < SCHEMA_VERSION:
                if existed:
                    self._migration_backup()
                for version in range(current + 1, SCHEMA_VERSION + 1):
                    try:
                        self.conn.executescript(
                            "BEGIN IMMEDIATE;\n" + MIGRATIONS[version]
                            + f"\nPRAGMA application_id={APP_ID}; PRAGMA user_version={version}; COMMIT;"
                        )
                    except BaseException:
                        if self.conn.in_transaction:
                            self.conn.rollback()
                        raise
        except BaseException:
            self.conn.close()
            raise

    def _migration_backup(self):
        folder = self.path.parent / "backups"
        folder.mkdir(exist_ok=True)
        dest = folder / f"horizonte-pre-migracao-{datetime.now():%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:8]}.sqlite3"
        snapshot(self.conn, dest)

    @contextmanager
    def transaction(self):
        if self.conn.in_transaction:
            point = 'operation_' + uuid.uuid4().hex
            self.conn.execute(f'SAVEPOINT {point}')
            try:
                yield self.conn
                self.conn.execute(f'RELEASE SAVEPOINT {point}')
            except BaseException:
                self.conn.execute(f'ROLLBACK TO SAVEPOINT {point}')
                self.conn.execute(f'RELEASE SAVEPOINT {point}')
                raise
            return
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            yield self.conn
            self.conn.commit()
        except BaseException:
            self.conn.rollback()
            raise

    def get_setting(self, key, default=""):
        row = self.conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row[0] if row else default

    def set_setting(self, key, value):
        with self.transaction() as con:
            con.execute("INSERT INTO settings VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, str(value)))

    def close(self):
        self.conn.close()


def snapshot(source: sqlite3.Connection, destination: Path):
    """Backup consistente mesmo em WAL. Publica o arquivo só após validação."""
    temp = destination.with_name(destination.name + ".partial")
    try:
        with closing(sqlite3.connect(temp)) as target:
            source.backup(target)
            if target.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValueError("O backup não passou na verificação de integridade.")
        temp.replace(destination)
    finally:
        temp.unlink(missing_ok=True)
