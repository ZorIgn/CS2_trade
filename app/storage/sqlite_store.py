from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import sqlite3

from app.domain.enums import Rarity, SpecialKind
from app.domain.models import Catalog, MarketQuote, PriceHistory, SkinTemplate


class SQLiteStore:
    def __init__(self, path: str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.init_schema()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        return conn

    def init_schema(self) -> None:
        with self.connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS skin_templates (
                    id TEXT PRIMARY KEY,
                    source_good_id INTEGER,
                    market_hash_base TEXT NOT NULL,
                    collection TEXT NOT NULL,
                    rarity TEXT NOT NULL,
                    min_float REAL NOT NULL,
                    max_float REAL NOT NULL,
                    stattrak_eligible INTEGER NOT NULL DEFAULT 1,
                    is_souvenir INTEGER NOT NULL DEFAULT 0,
                    is_contraband INTEGER NOT NULL DEFAULT 0,
                    special_kind TEXT NOT NULL DEFAULT 'none',
                    source TEXT NOT NULL DEFAULT 'csqaq',
                    updated_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_skin_templates_collection_rarity
                ON skin_templates(collection, rarity);

                CREATE TABLE IF NOT EXISTS market_quotes (
                    market_hash_name TEXT NOT NULL,
                    platform TEXT NOT NULL,
                    sell_price REAL NOT NULL,
                    sell_num INTEGER NOT NULL DEFAULT 0,
                    buy_price REAL,
                    buy_num INTEGER NOT NULL DEFAULT 0,
                    turnover_7d INTEGER NOT NULL DEFAULT 0,
                    source TEXT NOT NULL DEFAULT 'csqaq',
                    observed_at TEXT NOT NULL,
                    PRIMARY KEY (market_hash_name, platform, observed_at)
                );

                CREATE INDEX IF NOT EXISTS idx_market_quotes_latest
                ON market_quotes(platform, market_hash_name, observed_at DESC);

                CREATE TABLE IF NOT EXISTS market_goods (
                    market_hash_name TEXT PRIMARY KEY,
                    source_good_id INTEGER,
                    market_hash_base TEXT NOT NULL,
                    collection TEXT NOT NULL,
                    rarity TEXT NOT NULL,
                    wear TEXT NOT NULL,
                    min_float REAL NOT NULL,
                    max_float REAL NOT NULL,
                    special_kind TEXT NOT NULL DEFAULT 'none',
                    updated_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_market_goods_base
                ON market_goods(market_hash_base, collection, rarity);

                CREATE TABLE IF NOT EXISTS price_history_daily (
                    market_hash_name TEXT NOT NULL,
                    platform TEXT NOT NULL,
                    ts INTEGER NOT NULL,
                    sell_price REAL NOT NULL,
                    volume INTEGER NOT NULL DEFAULT 0,
                    source TEXT NOT NULL DEFAULT 'csqaq',
                    PRIMARY KEY (market_hash_name, platform, ts)
                );

                CREATE TABLE IF NOT EXISTS sync_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    kind TEXT NOT NULL,
                    status TEXT NOT NULL,
                    detail TEXT,
                    created_at TEXT NOT NULL
                );
                """
            )

    def save_templates(self, templates: list[SkinTemplate]) -> int:
        now = _now()
        with self.connect() as conn:
            conn.executemany(
                """
                INSERT INTO skin_templates (
                    id, source_good_id, market_hash_base, collection, rarity,
                    min_float, max_float, stattrak_eligible, is_souvenir,
                    is_contraband, special_kind, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    source_good_id=excluded.source_good_id,
                    market_hash_base=excluded.market_hash_base,
                    collection=excluded.collection,
                    rarity=excluded.rarity,
                    min_float=excluded.min_float,
                    max_float=excluded.max_float,
                    stattrak_eligible=excluded.stattrak_eligible,
                    is_souvenir=excluded.is_souvenir,
                    is_contraband=excluded.is_contraband,
                    special_kind=excluded.special_kind,
                    updated_at=excluded.updated_at
                """,
                [
                    (
                        item.id,
                        item.source_good_id,
                        item.market_hash_base,
                        item.collection,
                        item.rarity.value,
                        item.min_float,
                        item.max_float,
                        int(item.stattrak_eligible),
                        int(item.is_souvenir),
                        int(item.is_contraband),
                        item.special_kind.value,
                        now,
                    )
                    for item in templates
                ],
            )
        return len(templates)

    def save_market_goods(self, goods: list[dict]) -> int:
        now = _now()
        with self.connect() as conn:
            conn.executemany(
                """
                INSERT INTO market_goods (
                    market_hash_name, source_good_id, market_hash_base, collection,
                    rarity, wear, min_float, max_float, special_kind, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(market_hash_name) DO UPDATE SET
                    source_good_id=excluded.source_good_id,
                    market_hash_base=excluded.market_hash_base,
                    collection=excluded.collection,
                    rarity=excluded.rarity,
                    wear=excluded.wear,
                    min_float=excluded.min_float,
                    max_float=excluded.max_float,
                    special_kind=excluded.special_kind,
                    updated_at=excluded.updated_at
                """,
                [
                    (
                        item["market_hash_name"],
                        item.get("source_good_id"),
                        item["market_hash_base"],
                        item["collection"],
                        item["rarity"],
                        item.get("wear", ""),
                        item["min_float"],
                        item["max_float"],
                        item.get("special_kind", "none"),
                        now,
                    )
                    for item in goods
                ],
            )
        return len(goods)

    def save_quotes(self, quotes: list[MarketQuote]) -> int:
        now = _now()
        with self.connect() as conn:
            conn.executemany(
                """
                INSERT OR REPLACE INTO market_quotes (
                    market_hash_name, platform, sell_price, sell_num,
                    buy_price, buy_num, turnover_7d, observed_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        quote.market_hash_name,
                        quote.platform,
                        quote.sell_price,
                        quote.sell_num,
                        quote.buy_price,
                        quote.buy_num,
                        quote.turnover_7d,
                        quote.updated_at.isoformat() if quote.updated_at else now,
                    )
                    for quote in quotes
                ],
            )
        return len(quotes)

    def save_history(self, history: PriceHistory, platform: str) -> int:
        rows = [
            (
                history.market_hash_name,
                platform,
                int(ts),
                float(price),
                int(history.volumes[index]) if index < len(history.volumes) else 0,
            )
            for index, (ts, price) in enumerate(zip(history.timestamps, history.prices))
            if price is not None and float(price) > 0
        ]
        with self.connect() as conn:
            conn.executemany(
                """
                INSERT OR REPLACE INTO price_history_daily (
                    market_hash_name, platform, ts, sell_price, volume
                )
                VALUES (?, ?, ?, ?, ?)
                """,
                rows,
            )
        return len(rows)

    def load_catalog(self) -> Catalog:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM skin_templates").fetchall()
        skins = [
            SkinTemplate(
                id=row["id"],
                source_good_id=row["source_good_id"],
                market_hash_base=row["market_hash_base"],
                collection=row["collection"],
                rarity=Rarity(row["rarity"]),
                min_float=float(row["min_float"]),
                max_float=float(row["max_float"]),
                stattrak_eligible=bool(row["stattrak_eligible"]),
                is_souvenir=bool(row["is_souvenir"]),
                is_contraband=bool(row["is_contraband"]),
                special_kind=SpecialKind(row["special_kind"]),
            )
            for row in rows
        ]
        return Catalog(skins=skins)

    def load_latest_quotes(self, platform: str) -> dict[str, MarketQuote]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT mq.*
                FROM market_quotes mq
                JOIN (
                    SELECT market_hash_name, platform, MAX(observed_at) AS observed_at
                    FROM market_quotes
                    WHERE platform = ?
                    GROUP BY market_hash_name, platform
                ) latest
                ON latest.market_hash_name = mq.market_hash_name
                AND latest.platform = mq.platform
                AND latest.observed_at = mq.observed_at
                """,
                (platform,),
            ).fetchall()
        return {
            row["market_hash_name"]: MarketQuote(
                market_hash_name=row["market_hash_name"],
                platform=row["platform"],
                sell_price=float(row["sell_price"]),
                sell_num=int(row["sell_num"]),
                buy_price=float(row["buy_price"]) if row["buy_price"] is not None else None,
                buy_num=int(row["buy_num"]),
                turnover_7d=int(row["turnover_7d"]),
                updated_at=datetime.fromisoformat(row["observed_at"]),
            )
            for row in rows
        }

    def load_history(self, market_hash_name: str, platform: str, limit: int = 120) -> PriceHistory | None:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT ts, sell_price, volume
                FROM price_history_daily
                WHERE market_hash_name = ? AND platform = ?
                ORDER BY ts DESC
                LIMIT ?
                """,
                (market_hash_name, platform, limit),
            ).fetchall()
        if not rows:
            return None
        rows = list(reversed(rows))
        return PriceHistory(
            market_hash_name=market_hash_name,
            timestamps=[int(row["ts"]) for row in rows],
            prices=[float(row["sell_price"]) for row in rows],
            volumes=[int(row["volume"]) for row in rows],
        )

    def get_market_good_id(self, market_hash_name: str) -> int | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT source_good_id FROM market_goods WHERE market_hash_name = ?",
                (market_hash_name,),
            ).fetchone()
        if not row:
            return None
        return int(row["source_good_id"]) if row["source_good_id"] is not None else None

    def list_market_goods(self, limit: int | None = None) -> list[dict]:
        query = "SELECT * FROM market_goods ORDER BY market_hash_name"
        params: tuple = ()
        if limit is not None:
            query += " LIMIT ?"
            params = (limit,)
        with self.connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [dict(row) for row in rows]

    def record_sync_run(self, kind: str, status: str, detail: str | None = None) -> None:
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO sync_runs(kind, status, detail, created_at) VALUES (?, ?, ?, ?)",
                (kind, status, detail, _now()),
            )


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()
