"""全覆盖数据采集 - 所有收藏品基础信息 + 热门饰品近2年交易数据"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import get_settings
from app.data.tradeup_filters import is_tradeup_container_name, row_looks_tradeup_related
from app.integrations.csqaq import CSQAQClient, CSQAQClientError
from app.storage.sqlite_store import SQLiteStore
from app.domain.models import PriceHistory, SkinTemplate
from app.domain.enums import Rarity, SpecialKind, WEAR_THRESHOLDS


async def step_container_index(client, store):
    print("\n[1/5] 全覆盖收藏品索引...")
    try:
        data = await client.get_container_list()
        if isinstance(data, list):
            from app.integrations.csqaq_normalizer import container_rows_from_csqaq
            rows = container_rows_from_csqaq(data)
            store.save_containers(rows)
        print(f"  ✓ 收藏品总数: {len(store.list_containers())}")
    except CSQAQClientError as e:
        print(f"  ✗ 失败: {e.message}")


# ── 有效炼金收藏品清单 ──────────────────────────────────────
# 只有这些武器箱和皮肤收藏品能进行炼金合同
TRADEUP_COLLECTIONS = {
    # 皮肤收藏品（可直接炼金）
    "创世纪", "攀升", "寒带", "热辐射", "列车停放站2025", "平面设计",
    "狩猎运动", "死亡游乐园2024", "画廊", "阿努比斯", "荒漠迷城2021",
    "列车停放站2021", "炙热沙城II 2021", "殒命大厦2021", "远古", "控制",
    "浩劫", "运河水城", "圣马克镇", "挪威人", "荒漠迷城", "意大利小镇",
    "湖畔激战", "列车停放站", "安全处所", "炙热沙城II", "殒命大厦",
    "雨林遗迹", "佣兵训练营", "办公室", "炼狱小镇",
    # 武器箱系列
    "千瓦", "变革", "反冲", "梦魇", "裂空", "棱彩2号", "棱彩",
    "命悬一线", "地平线", "光谱2号", "光谱", "手套", "伽玛2号", "伽玛",
    "幻彩3号", "野火", "左轮武器箱", "暗影", "弯曲猎手", "神魔", "旭日",
    "解体厂", "幻彩2号", "幻彩", "先锋", "死城之谜", "电竞2014夏季",
    "突围", "死亡游乐园", "古堡激战", "猎杀者", "金库危机", "凤凰",
    "冬季攻势", "电竞2013冬季", "军火交易2号", "无畏", "英勇",
    "电竞2013", "军火交易3号",
    # 英文别名
    "Kilowatt", "Revolution", "Recoil", "Nightmare", "Fracture",
    "Prisma 2", "Prisma", "Danger Zone", "Horizon", "Spectrum 2", "Spectrum",
    "Glove", "Gamma 2", "Gamma", "Chroma 3", "Wildfire", "Revolver",
    "Shadow", "Huntsman", "Gods and Monsters", "Sunrise", "Breakout",
    "Death", "Phoenix", "Winter Offensive", "Esports 2013 Winter",
    "Arms Deal 3", "Arms Deal 2",
    "Anubis", "Gallery", "Genesis", "Boreal", "Ascent", "Thermal",
    "Ancient", "Control", "Havoc", "Mirage 2021", "Train 2021",
    "Dust II 2021", "Vertigo 2021",
}


def _is_tradeup_container(name: str) -> bool:
    """只保留能进行炼金的武器箱和皮肤收藏品"""
    return is_tradeup_container_name(name, aliases=sorted(TRADEUP_COLLECTIONS))


async def step_container_detail(client, store, max_c=543):
    print(f"\n[2/5] 加载收藏品详情 (最多{max_c}个)...")
    from app.integrations.csqaq_normalizer import container_items_from_csqaq
    containers = store.list_containers(limit=max_c)
    tradeup_containers = [c for c in containers if _is_tradeup_container(c.get("name", ""))]
    total = len(tradeup_containers)
    skipped = len(containers) - total
    print(f"  总数: {len(containers)}, 可炼金: {total}, 跳过: {skipped}")
    loaded = 0
    for container in tradeup_containers:
        cid = container["container_id"]
        if store.list_container_items(cid):
            continue
        rows = []
        try:
            data = await client.get_container_detail(cid)
        except CSQAQClientError as e:
            # IP不符时重绑再试一次
            if "IP" in e.message and "不符" in e.message:
                print(f"  ⚠ IP不符，重绑后重试 {container.get('name', cid)}...")
                try:
                    await client.ensure_bound(force=True)
                    data = await client.get_container_detail(cid)
                except CSQAQClientError:
                    print(f"  ✗ {container.get('name', cid)}: 重试仍失败")
                    await asyncio.sleep(0.5)
                    continue
            else:
                print(f"  ✗ {container.get('name', cid)}: {e.message[:60]}")
                await asyncio.sleep(0.5)
                continue

        if isinstance(data, list):
            raw_items = data
        elif isinstance(data, dict):
            raw_items = data.get("items", []) or data.get("data", []) or []
        else:
            raw_items = []
        if isinstance(raw_items, list) and raw_items:
            rows = container_items_from_csqaq(cid, raw_items)
            if rows:
                store.save_container_items(rows)
                loaded += 1
        print(f"  ✓ {container.get('name', cid)} ({len(rows)} 饰品)")
        await asyncio.sleep(0.5)
    with store.connect() as conn:
        cnt = conn.execute("SELECT COUNT(*) FROM container_items").fetchone()[0]
    print(f"  已加载详情: {loaded} 个, 饰品项总数: {cnt}")


async def step_catalog(client, store):
    print("\n[3/5] 构建完整饰品目录...")

    # 模板API
    added = 0
    try:
        for page in range(1, 6):
            data = await client.get_goods_template(page_index=page, page_size=500)
            if not isinstance(data, list) or not data:
                break
            skins = []
            for t in data:
                if not isinstance(t, dict) or not t.get("market_hash_base"):
                    continue
                if not row_looks_tradeup_related(t):
                    continue
                try:
                    skin = SkinTemplate(
                        id=f"t_{t.get('good_id', f'p{page}_{added}')}",
                        source_good_id=t.get("good_id"),
                        market_hash_base=t.get("market_hash_base", ""),
                        localized_name=t.get("localized_name"),
                        image_url=t.get("image_url"),
                        collection=t.get("collection_name", "Unknown"),
                        rarity=_parse_rarity(t.get("rarity", "mil_spec")),
                        min_float=float(t.get("min_float", 0.0)),
                        max_float=float(t.get("max_float", 1.0)),
                        special_kind=_parse_special(t.get("special_kind", "none")),
                    )
                    skins.append(skin)
                except (ValueError, TypeError):
                    continue
            if skins:
                store.save_templates(skins)
                added += len(skins)
            await asyncio.sleep(0.6)
        print(f"  ✓ 模板API添加 {added} 个")
    except CSQAQClientError as e:
        print(f"  ⚠ 模板API: {e.message[:60]}")

    # 从container_items补齐 (sqlite3.Row用下标访问，不用.get())
    with store.connect() as conn:
        rows = conn.execute("""
            SELECT DISTINCT ci.good_id, ci.localized_name, ci.image_url,
                   ci.rarity, ci.quality, c.name as collection
            FROM container_items ci
            JOIN containers c ON c.container_id = ci.container_id
            WHERE ci.good_id IS NOT NULL
        """).fetchall()

    cat = store.load_catalog()
    existing_ids = {s.id for s in cat.skins}
    extra = []
    for r in rows:
        if not row_looks_tradeup_related({
            "market_hash_base": r["localized_name"],
            "name": r["localized_name"],
            "rarity_localized_name": r["rarity"],
        }):
            continue
        gid = f"ci_{r['good_id']}"
        if gid in existing_ids:
            continue
        rarity_val = r["rarity"] or ""
        col = r["collection"] or "Unknown"
        extra.append(SkinTemplate(
            id=gid, source_good_id=r["good_id"],
            market_hash_base=r["localized_name"] or str(r["good_id"]),
            localized_name=r["localized_name"], image_url=r["image_url"],
            collection=col,
            rarity=_cn_rarity(rarity_val),
            min_float=0.0, max_float=1.0,
            special_kind=SpecialKind.NONE,
        ))
    if extra:
        store.save_templates(extra)
    print(f"  ✓ 容器补齐 {len(extra)} 个")
    print(f"  饰品目录总数: {len(store.load_catalog().skins)}")


async def step_prices(client, store, platform="buff", batch=50, limit=0):
    print(f"\n[4/5] 刷新当前报价 (platform={platform})...")
    names: list[str] = []
    seen: set[str] = set()

    for row in store.list_market_goods(limit=None):
        name = row.get("market_hash_name")
        if name and name not in seen and row_looks_tradeup_related(row):
            seen.add(name)
            names.append(name)

    if not names:
        for skin in store.load_catalog().skins:
            for wear, lower, upper in WEAR_THRESHOLDS:
                if min(skin.max_float, upper) <= max(skin.min_float, lower):
                    continue
                name = skin.market_hash_name(wear)
                if name not in seen:
                    seen.add(name)
                    names.append(name)

    if limit and limit > 0:
        names = names[:limit]

    from app.integrations.csqaq_normalizer import quotes_from_csqaq_price_response
    saved = 0
    for start in range(0, len(names), batch):
        current = names[start:start + batch]
        try:
            data = await client.get_prices_by_market_hash_name(current)
            quotes = list(quotes_from_csqaq_price_response(data, platform=platform).values())
            saved += store.save_quotes(quotes)
        except (CSQAQClientError, ValueError) as e:
            print(f"  ⚠ 报价批次 {start // batch + 1}: {str(e)[:80]}")
        print(f"  {min(start + batch, len(names))}/{len(names)} saved={saved}")
        await asyncio.sleep(0.4)
    print(f"  ✓ 当前报价: {saved} 条")


async def step_history(client, store, platform="buff", period="730", batch=30, limit=0):
    target_label = "all" if not limit or limit <= 0 else str(limit)
    print(f"\n[5/5] 批量历史价格 (周期={period}天, 目标={target_label})...")
    catalog = store.load_catalog()
    market_goods = store.list_market_goods(limit=limit)

    good_ids = {}
    # 先用 market_goods 的 good_id 映射
    for g in market_goods:
        sid = g.get("source_good_id")
        if sid:
            good_ids[int(sid)] = g["market_hash_name"]
    # 补充 skin_templates 的 good_id
    for s in catalog.skins:
        if s.source_good_id and s.source_good_id not in good_ids:
            good_ids[s.source_good_id] = s.market_hash_base

    print(f"  采集目标: {len(good_ids)} 个饰品")
    items = list(good_ids.items())
    total = len(items) if not limit or limit <= 0 else min(len(items), limit)
    ok, fail, rows = 0, 0, 0

    from app.domain.models import PriceHistory as PH
    for start in range(0, total, batch):
        batch_items = items[start:start + batch]
        for gid, name in batch_items:
            chart = None
            for retry in range(3):
                try:
                    chart = await client.get_chart(
                        good_id=gid, key="sell_price",
                        platform=1 if platform == "buff" else 2,
                        period=period,
                    )
                    break
                except CSQAQClientError:
                    if retry < 2:
                        await asyncio.sleep(1.5 * (retry + 1))
                    else:
                        fail += 1
            if chart is None:
                await asyncio.sleep(0.2)
                continue
            if isinstance(chart, dict):
                ts = chart.get("timestamp", [])
                vals = chart.get("main_data", [])
                if ts and vals:
                    ph = PH(market_hash_name=name or str(gid),
                            timestamps=ts, prices=vals, volumes=[0] * len(ts))
                    rows += store.save_history(ph, platform)
                    ok += 1
                else:
                    fail += 1
            else:
                fail += 1
            await asyncio.sleep(0.2)

        done = start + len(batch_items)
        print(f"  {done}/{total}: ✓{ok} ✗{fail} rows={rows}")

        if ok > 0 and ok % 80 == 0:
            await asyncio.sleep(3)

    final_rows = store.count_history_rows(platform)
    syms = store.connect().execute(
        "SELECT COUNT(DISTINCT market_hash_name) FROM price_history_daily WHERE platform=?",
        (platform,),
    ).fetchone()[0]
    print(f"  ✓ 完成: {final_rows} 行, {syms} 饰品")


def _parse_rarity(r: str) -> Rarity:
    m = {"消费级": Rarity.CONSUMER, "工业级": Rarity.INDUSTRIAL, "军规级": Rarity.MIL_SPEC,
         "受限": Rarity.RESTRICTED, "保密": Rarity.CLASSIFIED, "隐秘": Rarity.COVERT,
         "非凡": Rarity.EXTRAORDINARY}
    return m.get(r, Rarity.MIL_SPEC)


def _parse_special(k: str) -> SpecialKind:
    return SpecialKind.KNIFE if "knife" in k.lower() else SpecialKind.GLOVE if "glove" in k.lower() else SpecialKind.NONE


def _cn_rarity(r: str) -> Rarity:
    m = {"非凡": Rarity.EXTRAORDINARY, "隐秘": Rarity.COVERT, "保密": Rarity.CLASSIFIED,
         "受限": Rarity.RESTRICTED, "军规级": Rarity.MIL_SPEC, "工业级": Rarity.INDUSTRIAL,
         "消费级": Rarity.CONSUMER}
    return m.get(r, Rarity.MIL_SPEC)


async def main():
    p = argparse.ArgumentParser(description="全覆盖数据采集")
    p.add_argument("--platform", default="buff")
    p.add_argument("--period", default="730")
    p.add_argument("--max", type=int, default=0, help="最大采集饰品数，0表示不截断")
    p.add_argument("--reset", action="store_true", help="采集前清理本地可炼金缓存")
    p.add_argument("--skip-detail", action="store_true")
    p.add_argument("--skip-catalog", action="store_true")
    p.add_argument("--skip-prices", action="store_true")
    p.add_argument("--skip-history", action="store_true")
    args = p.parse_args()

    s = get_settings()
    if not s.csqaq_api_token:
        print("✗ 未配置 CSQAQ_API_TOKEN")
        sys.exit(1)

    store = SQLiteStore(s.sqlite_db_path)
    client = CSQAQClient(api_token=s.csqaq_api_token, base_url=s.csqaq_base_url)
    if args.reset:
        deleted = store.clear_tradeup_data()
        print(f"✓ 已清理旧数据: {deleted}")

    print("=" * 60)
    print("全覆盖数据采集")
    print(f"平台={args.platform} 周期={args.period}天 目标={args.max}")
    print("=" * 60)

    await client.ensure_bound(force=True)
    print("✓ IP已绑定")

    await step_container_index(client, store)
    if not args.skip_detail:
        await step_container_detail(client, store)
    if not args.skip_catalog:
        await step_catalog(client, store)
    if not args.skip_prices:
        await step_prices(client, store, args.platform, limit=args.max)
    if not args.skip_history:
        await step_history(client, store, args.platform, args.period, limit=args.max)

    cat = store.load_catalog()
    r = store.count_history_rows(args.platform)
    syms = store.connect().execute(
        "SELECT COUNT(DISTINCT market_hash_name) FROM price_history_daily WHERE platform=?",
        (args.platform,),
    ).fetchone()[0]
    print("\n✓ 采集报告:")
    print(f"  饰品: {len(cat.skins)}, 收藏品: {len(cat.collections())}")
    print(f"  历史: {r} 行, {syms} 饰品")


if __name__ == "__main__":
    asyncio.run(main())
