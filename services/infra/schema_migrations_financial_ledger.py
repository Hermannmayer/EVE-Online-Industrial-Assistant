"""长期财务账本持久化表（v33）幂等 DDL 定义模块，供 schema_migrations.py 调用。"""

from __future__ import annotations

FINANCIAL_LEDGER_DDL_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS wallet_transactions_archive (
        owner_type TEXT NOT NULL,
        owner_id INTEGER NOT NULL,
        division INTEGER NOT NULL DEFAULT 1,
        transaction_id INTEGER NOT NULL,
        date_iso TEXT NOT NULL,
        type_id INTEGER NOT NULL,
        quantity INTEGER NOT NULL,
        unit_price REAL NOT NULL,
        is_buy INTEGER NOT NULL,
        location_id INTEGER DEFAULT 0,
        client_id INTEGER DEFAULT 0,
        journal_ref_id INTEGER DEFAULT 0,
        is_internal_transfer INTEGER NOT NULL DEFAULT 0,
        is_ignored INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (owner_type, owner_id, division, transaction_id)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_wta_owner_date ON wallet_transactions_archive(owner_type, owner_id, date_iso)",
    "CREATE INDEX IF NOT EXISTS idx_wta_type_date ON wallet_transactions_archive(type_id, date_iso)",
    """
    CREATE TABLE IF NOT EXISTS wallet_journal_archive (
        owner_type TEXT NOT NULL,
        owner_id INTEGER NOT NULL,
        division INTEGER NOT NULL DEFAULT 1,
        journal_id INTEGER NOT NULL,
        date_iso TEXT NOT NULL,
        ref_type TEXT NOT NULL,
        amount REAL NOT NULL,
        balance REAL,
        first_party_id INTEGER DEFAULT 0,
        second_party_id INTEGER DEFAULT 0,
        context_id INTEGER DEFAULT 0,
        context_id_type TEXT DEFAULT '',
        expense_category TEXT NOT NULL DEFAULT 'other',
        is_internal_transfer INTEGER NOT NULL DEFAULT 0,
        is_ignored INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (owner_type, owner_id, division, journal_id)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_wja_owner_date ON wallet_journal_archive(owner_type, owner_id, date_iso)",
    "CREATE INDEX IF NOT EXISTS idx_wja_cat_date ON wallet_journal_archive(expense_category, date_iso)",
    """
    CREATE TABLE IF NOT EXISTS cost_lot_entries (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        owner_type TEXT NOT NULL,
        owner_id INTEGER NOT NULL,
        type_id INTEGER NOT NULL,
        quantity REAL NOT NULL,
        unit_cost REAL NOT NULL,
        manual_unit_cost REAL,
        source_kind TEXT NOT NULL,
        source_ref_id INTEGER NOT NULL,
        included_job_tax REAL NOT NULL DEFAULT 0,
        cost_basis TEXT NOT NULL DEFAULT 'actual',
        is_ignored INTEGER NOT NULL DEFAULT 0,
        occurred_at TEXT NOT NULL
    )
    """,
    """
    CREATE UNIQUE INDEX IF NOT EXISTS uq_cost_lot_source
    ON cost_lot_entries(source_kind, owner_type, owner_id, source_ref_id, type_id)
    """,
    "CREATE INDEX IF NOT EXISTS idx_cost_lot_type_time ON cost_lot_entries(type_id, occurred_at)",
    """
    CREATE TABLE IF NOT EXISTS private_contract_items_cache (
        contract_id INTEGER PRIMARY KEY,
        owner_type TEXT NOT NULL,
        owner_id INTEGER NOT NULL,
        items_json TEXT NOT NULL,
        fetched_at TEXT NOT NULL
    )
    """,
)
