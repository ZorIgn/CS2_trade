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
                    localized_name TEXT,
                    image_url TEXT,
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
                    localized_name TEXT,
                    image_url TEXT,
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

                CREATE TABLE IF NOT EXISTS good_index (
                    good_id INTEGER PRIMARY KEY,
                    localized_name TEXT,
                    market_hash_name TEXT NOT NULL,
                    source TEXT NOT NULL DEFAULT 'csqaq',
                    updated_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_good_index_name
                ON good_index(localized_name, market_hash_name);

                CREATE TABLE IF NOT EXISTS containers (
                    container_id INTEGER PRIMARY KEY,
                    name TEXT NOT NULL,
                    image_url TEXT,
                    comment TEXT,
                    game_created_at TEXT,
                    updated_at TEXT NOT NULL,
                    detail_loaded_at TEXT
                );

                CREATE TABLE IF NOT EXISTS container_items (
                    container_id INTEGER NOT NULL,
                    good_id INTEGER NOT NULL,
                    localized_name TEXT,
                    image_url TEXT,
                    rarity TEXT,
                    quality TEXT,
                    price REAL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (container_id, good_id)
                );

                CREATE INDEX IF NOT EXISTS idx_container_items_container
                ON container_items(container_id, rarity);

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
            self._ensure_column(conn, "skin_templates", "localized_name", "TEXT")
            self._ensure_column(conn, "skin_templates", "image_url", "TEXT")
            self._ensure_column(conn, "market_goods", "localized_name", "TEXT")
            self._ensure_column(conn, "market_goods", "image_url", "TEXT")
            self._ensure_column(conn, "containers", "detail_loaded_at", "TEXT")

    @staticmethod
    def _ensure_column(conn: sqlite3.Connection, table: str, column: str, ddl: str) -> None:
        columns = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
        if column not in columns:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")

    def save_templates(self, templates: list[SkinTemplate]) -> int:
        now = _now()
        with self.connect() as conn:
            conn.executemany(
                """
                INSERT INTO skin_templates (
                    id, source_good_id, market_hash_base, collection, rarity,
                    min_float, max_float, localized_name, image_url,
                    stattrak_eligible, is_souvenir, is_contraband,
                    special_kind, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    source_good_id=excluded.source_good_id,
                    market_hash_base=excluded.market_hash_base,
                    collection=excluded.collection,
                    rarity=excluded.rarity,
                    min_float=excluded.min_float,
                    max_float=excluded.max_float,
                    localized_name=excluded.localized_name,
                    image_url=excluded.image_url,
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
                        item.localized_name,
                        item.image_url,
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
                    market_hash_name, source_good_id, market_hash_base,
                    localized_name, image_url, collection, rarity, wear,
                    min_float, max_float, special_kind, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(market_hash_name) DO UPDATE SET
                    source_good_id=excluded.source_good_id,
                    market_hash_base=excluded.market_hash_base,
                    localized_name=excluded.localized_name,
                    image_url=excluded.image_url,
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
                        item.get("localized_name"),
                        item.get("image_url"),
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

    def save_good_index(self, rows: list[dict]) -> int:
        now = _now()
        with self.connect() as conn:
            conn.executemany(
                """
                INSERT INTO good_index (
                    good_id, localized_name, market_hash_name, updated_at
                )
                VALUES (?, ?, ?, ?)
                ON CONFLICT(good_id) DO UPDATE SET
                    localized_name=excluded.localized_name,
                    market_hash_name=excluded.market_hash_name,
                    updated_at=excluded.updated_at
                """,
                [
                    (
                        item["good_id"],
                        item.get("localized_name"),
                        item["market_hash_name"],
                        now,
                    )
                    for item in rows
                ],
            )
        return len(rows)

    def save_containers(self, rows: list[dict]) -> int:
        now = _now()
        with self.connect() as conn:
            conn.executemany(
                """
                INSERT INTO containers (
                    container_id, name, image_url, comment, game_created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(container_id) DO UPDATE SET
                    name=excluded.name,
                    image_url=excluded.image_url,
                    comment=excluded.comment,
                    game_created_at=excluded.game_created_at,
                    updated_at=excluded.updated_at
                """,
                [
                    (
                        item["container_id"],
                        item["name"],
                        item.get("image_url"),
                        item.get("comment"),
                        item.get("created_at"),
                        now,
                    )
                    for item in rows
                ],
            )
        return len(rows)

    def mark_container_detail_loaded(self, container_id: int) -> None:
        with self.connect() as conn:
            conn.execute(
                "UPDATE containers SET detail_loaded_at = ? WHERE container_id = ?",
                (_now(), container_id),
            )

    def save_container_items(self, rows: list[dict]) -> int:
        now = _now()
        with self.connect() as conn:
            conn.executemany(
                """
                INSERT INTO container_items (
                    container_id, good_id, localized_name, image_url,
                    rarity, quality, price, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(container_id, good_id) DO UPDATE SET
                    localized_name=excluded.localized_name,
                    image_url=excluded.image_url,
                    rarity=excluded.rarity,
                    quality=excluded.quality,
                    price=excluded.price,
                    updated_at=excluded.updated_at
                """,
                [
                    (
                        item["container_id"],
                        item["good_id"],
                        item.get("localized_name"),
                        item.get("image_url"),
                        item.get("rarity"),
                        item.get("quality"),
                        item.get("price"),
                        now,
                    )
                    for item in rows
                ],
            )
        return len(rows)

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
        skins = []
        for row in rows:
            special_kind = SpecialKind(row["special_kind"])
            rarity = (
                Rarity.EXTRAORDINARY
                if special_kind != SpecialKind.NONE
                else Rarity(row["rarity"])
            )
            skins.append(
                SkinTemplate(
                    id=row["id"],
                    source_good_id=row["source_good_id"],
                    market_hash_base=row["market_hash_base"],
                    collection=row["collection"],
                    rarity=rarity,
                    min_float=float(row["min_float"]),
                    max_float=float(row["max_float"]),
                    localized_name=row["localized_name"],
                    image_url=row["image_url"],
                    stattrak_eligible=bool(row["stattrak_eligible"]),
                    is_souvenir=bool(row["is_souvenir"]),
                    is_contraband=bool(row["is_contraband"]),
                    special_kind=special_kind,
                )
            )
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

    def load_market_index(self, platform: str, limit: int = 180) -> PriceHistory | None:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT ts,
                       AVG(sell_price) AS sell_price,
                       SUM(volume) AS volume
                FROM price_history_daily
                WHERE platform = ?
                GROUP BY ts
                ORDER BY ts DESC
                LIMIT ?
                """,
                (platform, limit),
            ).fetchall()
        if not rows:
            return None
        rows = list(reversed(rows))
        return PriceHistory(
            market_hash_name="cs2_market_index",
            timestamps=[int(row["ts"]) for row in rows],
            prices=[float(row["sell_price"]) for row in rows],
            volumes=[int(row["volume"] or 0) for row in rows],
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

    def list_market_goods_by_collection(
        self, collection: str, limit: int | None = None
    ) -> list[dict]:
        query = "SELECT * FROM market_goods WHERE collection = ? ORDER BY market_hash_name"
        params: tuple = (collection,)
        if limit is not None:
            query += " LIMIT ?"
            params = (collection, limit)
        with self.connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [dict(row) for row in rows]

    def list_good_index(self, query: str | None = None, limit: int = 100) -> list[dict]:
        sql = "SELECT * FROM good_index"
        params: tuple = ()
        if query:
            sql += " WHERE localized_name LIKE ? OR market_hash_name LIKE ?"
            like = f"%{query}%"
            params = (like, like)
        sql += " ORDER BY good_id LIMIT ?"
        params = (*params, limit)
        with self.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [dict(row) for row in rows]

    def count_good_index(self) -> int:
        with self.connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS count FROM good_index").fetchone()
        return int(row["count"])

    def list_containers(self, limit: int | None = None) -> list[dict]:
        query = """
            SELECT c.*,
                   COUNT(DISTINCT ci.good_id) AS item_count,
                   COUNT(DISTINCT st.id) AS template_count
            FROM containers c
            LEFT JOIN container_items ci ON ci.container_id = c.container_id
            LEFT JOIN skin_templates st ON st.collection = c.name
            GROUP BY c.container_id
            ORDER BY c.container_id
        """
        params: tuple = ()
        if limit is not None:
            query += " LIMIT ?"
            params = (limit,)
        with self.connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [dict(row) for row in rows]

    def get_container(self, container_id: int) -> dict | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM containers WHERE container_id = ?",
                (container_id,),
            ).fetchone()
        return dict(row) if row else None

    def list_container_items(self, container_id: int) -> list[dict]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT *
                FROM container_items
                WHERE container_id = ?
                ORDER BY
                    CASE rarity
                        WHEN '非凡' THEN 0
                        WHEN '隐秘' THEN 1
                        WHEN '保密' THEN 2
                        WHEN '受限' THEN 3
                        WHEN '军规级' THEN 4
                        ELSE 5
                    END,
                    price DESC,
                    good_id
                """,
                (container_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def count_templates_for_collection(self, collection: str) -> int:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS count FROM skin_templates WHERE collection = ?",
                (collection,),
            ).fetchone()
        return int(row["count"])

    def count_history_rows(self, platform: str) -> int:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS count FROM price_history_daily WHERE platform = ?",
                (platform,),
            ).fetchone()
        return int(row["count"])

    def record_sync_run(self, kind: str, status: str, detail: str | None = None) -> None:
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO sync_runs(kind, status, detail, created_at) VALUES (?, ?, ?, ?)",
                (kind, status, detail, _now()),
            )

    def clear_tradeup_data(self) -> dict[str, int]:
        tables = [
            "recipe_evaluations",
            "model_predictions",
            "price_history_daily",
            "market_quotes",
            "market_goods",
            "skin_templates",
            "container_items",
            "containers",
            "good_index",
        ]
        deleted: dict[str, int] = {}
        with self.connect() as conn:
            for table in tables:
                try:
                    before = conn.execute(f"SELECT COUNT(*) AS count FROM {table}").fetchone()["count"]
                    conn.execute(f"DELETE FROM {table}")
                    deleted[table] = int(before)
                except sqlite3.OperationalError:
                    deleted[table] = 0
            conn.execute(
                "INSERT INTO sync_runs(kind, status, detail, created_at) VALUES (?, ?, ?, ?)",
                ("reset_tradeup_data", "ok", str(deleted), _now()),
            )
        return deleted


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()
