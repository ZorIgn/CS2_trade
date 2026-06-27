"""经典配方数据同步脚本 - 采集训练所需的历史数据"""

from __future__ import annotations

import argparse
import asyncio
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import get_settings
from app.domain.classic_recipes import ClassicRecipeManager
from app.integrations.csqaq import CSQAQClientError
from app.services.csqaq_sync import CSQAQSyncService


async def main() -> None:
    parser = argparse.ArgumentParser(
        description="同步经典配方相关数据用于模型训练"
    )
    parser.add_argument("--period", default="180", help="历史数据周期天数")
    parser.add_argument("--platform", default=None, help="交易平台")
    parser.add_argument("--skip-bind", action="store_true", help="跳过IP绑定")
    parser.add_argument("--force", action="store_true", help="强制重新同步")

    args = parser.parse_args()
    settings = get_settings()

    if not settings.csqaq_api_token:
        print("错误: 未配置CSQAQ_API_TOKEN")
        return

    recipe_manager = ClassicRecipeManager()
    sync_service = CSQAQSyncService(settings)

    print("=" * 60)
    print("经典配方数据同步")
    print("=" * 60)

    # 1. 同步收藏品索引
    print("\n[1/5] 同步收藏品/箱子索引...")
    try:
        summary = await sync_service.sync_container_index(bind_ip_first=not args.skip_bind)
        print(f"  ✓ 收藏品数量: {summary.containers}")
    except CSQAQClientError as exc:
        print(f"  ✗ 同步失败: {exc.message}")

    # 2. 同步饰品ID索引
    print("\n[2/5] 同步饰品ID索引...")
    try:
        summary = await sync_service.sync_good_index(bind_ip_first=False)
        print(f"  ✓ 饰品ID数量: {summary.good_index}")
    except CSQAQClientError as exc:
        print(f"  ✗ 同步失败: {exc.message}")

    # 3. 同步经典配方相关的收藏品详情
    print("\n[3/5] 同步经典配方收藏品详情...")
    collections_to_sync = set(recipe_manager.get_all_collections_for_sync())

    for collection_name in collections_to_sync:
        print(f"  同步收藏品: {collection_name}")
        try:
            # 尝试找到对应的容器ID
            containers = sync_service.store.list_containers()
            container = next(
                (c for c in containers if _matches_collection(c.get("name"), collection_name)),
                None
            )
            if container:
                summary = await sync_service.sync_container(
                    container_id=container["container_id"],
                    platform=args.platform or settings.default_platform,
                    detail_limit=100,
                    bind_ip_first=True,
                    collection_name=collection_name,
                )
                print(f"    ✓ 同步完成: details={summary.goods_details}, quotes={summary.quotes}")
        except CSQAQClientError as exc:
            print(f"    ✗ 同步失败: {exc.message}")

    # 4. 刷新最新报价
    print("\n[4/5] 刷新最新报价...")
    try:
        saved = await sync_service.refresh_cached_prices(
            platform=args.platform or settings.default_platform,
            limit=1000,
            bind_ip_first=True,
        )
        print(f"  ✓ 刷新报价数量: {saved}")
    except CSQAQClientError as exc:
        print(f"  ✗ 刷新失败: {exc.message}")

    # 5. 同步历史价格
    print("\n[5/5] 同步历史价格...")
    try:
        # 首先同步热门饰品的历史价格
        saved = await sync_service.sync_histories(
            platform=args.platform or settings.default_platform,
            limit=200,
            period=args.period,
            bind_ip_first=False,
        )
        print(f"  ✓ 历史数据行数: {saved}")

    except CSQAQClientError as exc:
        print(f"  ✗ 同步失败: {exc.message}")

    print("\n" + "=" * 60)
    print("数据同步完成")
    print("=" * 60)

    # 显示当前状态
    store = sync_service.store
    catalog = store.load_catalog()
    history_rows = store.count_history_rows(args.platform or settings.default_platform)
    print(f"\n当前状态:")
    print(f"  历史数据总行数: {history_rows}")
    print(f"  饰品模板数量: {len(catalog.skins)}")
    print(f"  配方数量: {len(recipe_manager.all_recipes())}")

    if history_rows < 80:
        print(f"\n⚠️  历史数据不足 ({history_rows}/80)，无法训练模型")
        print("   建议增加同步周期和数量")
    else:
        print(f"\n✓ 历史数据充足，可以训练模型")


def _matches_collection(left: str | None, right: str | None) -> bool:
    import re
    lval = re.sub(r"[\s_\-:：·（）()\[\]]+", "", (left or "").lower())
    rval = re.sub(r"[\s_\-:：·（）()\[\]]+", "", (right or "").lower())
    return bool(lval and rval and (lval == rval or lval in rval or rval in lval))


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except CSQAQClientError as exc:
        raise SystemExit(f"CSQAQ error: {exc.message}") from exc
