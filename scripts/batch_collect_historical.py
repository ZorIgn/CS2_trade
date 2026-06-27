"""批量历史数据采集脚本 - 一次性获取大量饰品的历史价格数据"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from datetime import datetime, timezone
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import get_settings
from app.integrations.csqaq import CSQAQClient, CSQAQClientError
from app.storage.sqlite_store import SQLiteStore


class BatchHistoricalDataCollector:
    """批量历史数据采集器"""

    def __init__(self, settings=None):
        self.settings = settings or get_settings()
        self.store = SQLiteStore(self.settings.sqlite_db_path)
        self.client = CSQAQClient(
            api_token=self.settings.csqaq_api_token,
            base_url=self.settings.csqaq_base_url,
        )
        self.stats = {
            "total_symbols": 0,
            "success_count": 0,
            "failed_count": 0,
            "skipped_count": 0,
            "total_history_rows": 0,
            "errors": [],
        }

    async def ensure_ip_bound(self) -> None:
        """确保IP已绑定"""
        try:
            await self.client.ensure_bound(force=True)
            print(f"✓ IP绑定成功")
        except CSQAQClientError as exc:
            print(f"✗ IP绑定失败: {exc.message}")
            raise

    async def collect_all_goods_index(self) -> dict[str, Any]:
        """采集所有饰品ID索引"""
        print(f"\n[1/5] 采集饰品ID索引...")

        try:
            # 尝试获取全量饰品ID
            data = await self.client.get_all_goods_id()
            print(f"  获取全量饰品ID数量: {len(data) if isinstance(data, list) else '未知'}")

            goods_data = []
            if isinstance(data, list):
                for item in data:
                    if isinstance(item, dict):
                        goods_data.append({
                            "good_id": item.get("good_id"),
                            "market_hash_name": item.get("market_hash_name"),
                            "localized_name": item.get("localized_name"),
                        })

            # 保存到数据库
            if goods_data:
                saved = self.store.save_good_index(goods_data)
                print(f"  ✓ 保存 {saved} 个饰品ID到数据库")
                self.stats["total_symbols"] = saved
            else:
                print(f"  ⚠ 未获取到饰品数据，尝试备用方案...")

                # 备用方案：分页获取
                goods_data = await self._collect_goods_by_search()
                self.stats["total_symbols"] = len(goods_data)

            return {"total": len(goods_data), "items": goods_data}

        except CSQAQClientError as exc:
            print(f"  ✗ 采集失败: {exc.message}")
            return {"total": 0, "items": []}

    async def _collect_goods_by_search(self) -> list[dict]:
        """通过搜索获取饰品列表（备用方案）"""
        print(f"  使用搜索方式采集饰品...")

        # 常见搜索关键词
        search_keywords = [
            "AK-47", "M4A1", "M4A4", "AWP", "Desert Eagle",
            "USP", "Glock", "P250", "P90", "UMP-45",
            "Gloves", "Knife", "Karambit", "Butterfly",
            "M9 Bayonet", "Bayonet", "Flip Knife", "Falchion",
            "Shadow Daggers", "Bowie Knife", "Huntsman Knife",
            "Navaja", "Stiletto", "Ursus", "Skeleton Knife",
            "Paracord", "Survival Knife", "Nomad", "Talon"
        ]

        all_goods = []
        for keyword in search_keywords[:8]:  # 先搜索前8个关键词
            try:
                data = await self.client.get_good_id(search=keyword, page_size=100)
                if isinstance(data, list):
                    for item in data:
                        if isinstance(item, dict) and item not in all_goods:
                            all_goods.append({
                                "good_id": item.get("good_id"),
                                "market_hash_name": item.get("market_hash_name"),
                                "localized_name": item.get("localized_name"),
                            })
                print(f"    关键词 '{keyword}': 找到 {len(data) if isinstance(data, list) else 0} 个饰品")
                await asyncio.sleep(1.1)  # 避免频率限制
            except CSQAQClientError as exc:
                print(f"    搜索 '{keyword}' 失败: {exc.message}")

        # 去重保存
        saved = self.store.save_good_index(all_goods)
        print(f"  ✓ 通过搜索采集了 {saved} 个饰品ID")
        return all_goods

    async def collect_container_items(self, limit_containers: int = 10) -> int:
        """采集收藏品详情和饰品列表"""
        print(f"\n[2/5] 采集收藏品和饰品详情...")

        try:
            # 获取收藏品列表
            containers = await self.client.get_container_list()
            if not isinstance(containers, list):
                containers = []

            print(f"  找到 {len(containers)} 个收藏品")
            self.store.save_containers(containers)

            # 采集前N个收藏品的详情
            for container in containers[:limit_containers]:
                container_id = container.get("container_id")
                container_name = container.get("name", f"Container {container_id}")

                print(f"  采集收藏品: {container_name} (ID: {container_id})")

                try:
                    # 获取收藏品详情
                    detail = await self.client.get_container_detail(container_id)
                    if isinstance(detail, dict):
                        items = detail.get("items", [])
                        if isinstance(items, list):
                            self.store.save_container_items([
                                {
                                    "container_id": container_id,
                                    "good_id": item.get("good_id"),
                                    "localized_name": item.get("localized_name"),
                                    "image_url": item.get("image_url"),
                                    "rarity": item.get("rarity"),
                                    "quality": item.get("quality"),
                                    "price": item.get("price"),
                                }
                                for item in items
                            ])
                            print(f"    ✓ 收集了 {len(items)} 个饰品")

                except CSQAQClientError as exc:
                    print(f"    ✗ 采集失败: {exc.message}")

                await asyncio.sleep(1.1)  # 避免频率限制

            return sum(1 for c in containers[:limit_containers])

        except CSQAQClientError as exc:
            print(f"  ✗ 采集失败: {exc.message}")
            return 0

    async def collect_market_goods_by_collection(self, platform: str = "buff") -> int:
        """按收藏品采集市场商品"""
        print(f"\n[3/5] 采集市场商品数据...")

        try:
            # 获取饰品模板
            templates = await self.client.get_goods_template(page_size=1000)
            if not isinstance(templates, list):
                templates = []

            print(f"  获取到 {len(templates)} 个饰品模板")

            # 保存饰品模板
            from app.domain.enums import Rarity, SpecialKind
            from app.domain.models import SkinTemplate

            skins = []
            for template in templates:
                if not isinstance(template, dict):
                    continue

                try:
                    skin = SkinTemplate(
                        id=f"skin_{template.get('good_id', '')}",
                        source_good_id=template.get("good_id"),
                        market_hash_base=template.get("market_hash_base", ""),
                        localized_name=template.get("localized_name"),
                        image_url=template.get("image_url"),
                        collection=template.get("collection_name", ""),
                        rarity=self._parse_rarity(template.get("rarity", "")),
                        min_float=float(template.get("min_float", 0.0)),
                        max_float=float(template.get("max_float", 1.0)),
                        special_kind=self._parse_special_kind(template.get("special_kind", "")),
                    )
                    skins.append(skin)
                except (ValueError, TypeError):
                    continue

            if skins:
                self.store.save_templates(skins)
                print(f"  ✓ 保存了 {len(skins)} 个饰品模板")

            return len(skins)

        except CSQAQClientError as exc:
            print(f"  ✗ 采集失败: {exc.message}")
            return 0

    @staticmethod
    def _parse_rarity(rarity_str: str) -> Rarity:
        """解析稀有度"""
        rarity_map = {
            "消费级": Rarity.CONSUMER,
            "工业级": Rarity.INDUSTRIAL,
            "军规级": Rarity.MIL_SPEC,
            "受限": Rarity.RESTRICTED,
            "保密": Rarity.CLASSIFIED,
            "隐秘": Rarity.COVERT,
            "非凡": Rarity.EXTRAORDINARY,
        }
        return rarity_map.get(rarity_str, Rarity.MIL_SPEC)

    @staticmethod
    def _parse_special_kind(kind_str: str) -> SpecialKind:
        """解析特殊类型"""
        kind_map = {
            "knife": SpecialKind.KNIFE,
            "glove": SpecialKind.GLOVE,
        }
        return kind_map.get(kind_str.lower(), SpecialKind.NONE)

    async def collect_bulk_historical_prices(
        self,
        platform: str = "buff",
        period: str = "180",
        batch_size: int = 50,
        max_symbols: int = 500,
    ) -> None:
        """批量采集历史价格数据"""
        print(f"\n[4/5] 批量采集历史价格数据...")
        print(f"  目标数量: {max_symbols} 个饰品")
        print(f"  历史周期: {period} 天")
        print(f"  分批大小: {batch_size}")

        # 获取要采集的饰品列表
        good_index = self.store.list_good_index(limit=max_symbols)

        if not good_index:
            print(f"  ⚠ 没有找到饰品ID，先采集饰品索引...")
            await self.collect_all_goods_index()
            good_index = self.store.list_good_index(limit=max_symbols)

        print(f"  找到 {len(good_index)} 个饰品待采集")

        # 分批处理
        total_batches = (len(good_index) + batch_size - 1) // batch_size

        for batch_idx in range(total_batches):
            start_idx = batch_idx * batch_size
            end_idx = min(start_idx + batch_size, len(good_index))
            batch = good_index[start_idx:end_idx]

            print(f"\n  处理批次 {batch_idx + 1}/{total_batches} ({len(batch)} 个饰品)...")

            # 为当前批次的饰品获取历史数据
            await self._collect_batch_history(batch, platform, period)

            # 每批次后短暂休息
            if batch_idx < total_batches - 1:
                print(f"  等待 3 秒后继续...")
                await asyncio.sleep(3)

        print(f"\n  历史数据采集完成:")
        print(f"    成功: {self.stats['success_count']}")
        print(f"    失败: {self.stats['failed_count']}")
        print(f"    跳过: {self.stats['skipped_count']}")
        print(f"    总历史数据行: {self.stats['total_history_rows']}")

    async def _collect_batch_history(
        self,
        good_index: list[dict],
        platform: str,
        period: str,
    ) -> None:
        """处理单个批次的历史数据采集"""

        for i, good in enumerate(good_index):
            good_id = good.get("good_id")
            market_hash = good.get("market_hash_name")

            if not good_id or not market_hash:
                self.stats["skipped_count"] += 1
                continue

            progress = f"    [{i+1}/{len(good_index)}]"

            try:
                # 获取历史价格数据
                chart_data = await self.client.get_chart(
                    good_id=good_id,
                    key="sell_price",
                    platform=1 if platform == "buff" else 2,
                    period=period,
                )

                if isinstance(chart_data, dict):
                    # 解析并保存历史数据
                    timestamps = chart_data.get("timestamps", [])
                    prices = chart_data.get("values", [])

                    if timestamps and prices:
                        from app.domain.models import PriceHistory

                        history = PriceHistory(
                            market_hash_name=market_hash,
                            timestamps=timestamps,
                            prices=prices,
                            volumes=[0] * len(timestamps),  # 量数据可能不存在
                        )

                        rows_saved = self.store.save_history(history, platform)
                        self.stats["success_count"] += 1
                        self.stats["total_history_rows"] += rows_saved

                        print(f"{progress} ✓ {market_hash[:30]}... ({rows_saved} 行)")
                    else:
                        self.stats["skipped_count"] += 1
                        print(f"{progress} ⚠ {market_hash[:30]}... 无数据")

                else:
                    self.stats["failed_count"] += 1
                    print(f"{progress} ✗ {market_hash[:30]}... 数据格式错误")

            except CSQAQClientError as exc:
                self.stats["failed_count"] += 1
                self.stats["errors"].append({
                    "market_hash": market_hash,
                    "error": exc.message,
                })
                print(f"{progress} ✗ {market_hash[:30]}... {exc.message}")

            # 短暂延迟避免频率限制
            await asyncio.sleep(0.5)

    async def collect_current_quotes(self, platform: str = "buff", limit: int = 200) -> int:
        """采集当前报价数据"""
        print(f"\n[5/5] 采集当前报价数据...")

        try:
            # 获取饰品列表
            market_goods = self.store.list_market_goods(limit=limit)

            if not market_goods:
                print(f"  ⚠ 没有找到市场商品，尝试通过搜索获取...")
                # 这里可以添加备用逻辑
                return 0

            # 批量获取报价
            batch_size = 50
            total_batches = (len(market_goods) + batch_size - 1) // batch_size
            total_quotes = 0

            for batch_idx in range(total_batches):
                start_idx = batch_idx * batch_size
                end_idx = min(start_idx + batch_size, len(market_goods))
                batch = market_goods[start_idx:end_idx]

                market_hashes = [item.get("market_hash_name") for item in batch if item.get("market_hash_name")]

                if not market_hashes:
                    continue

                try:
                    prices_data = await self.client.get_prices_by_market_hash_name(market_hashes)

                    if isinstance(prices_data, dict):
                        from app.integrations.csqaq_normalizer import quotes_from_csqaq_price_response
                        from app.domain.models import MarketQuote

                        quotes = quotes_from_csqaq_price_response(prices_data, platform=platform)

                        # 保存报价
                        quote_objects = [
                            quote for quote in quotes.values()
                            if isinstance(quote, MarketQuote)
                        ]

                        saved = self.store.save_quotes(quote_objects)
                        total_quotes += saved

                        print(f"  批次 {batch_idx + 1}/{total_batches}: 保存了 {saved} 个报价")

                except CSQAQClientError as exc:
                    print(f"  批次 {batch_idx + 1} 失败: {exc.message}")

                await asyncio.sleep(1.1)

            print(f"  ✓ 总共保存了 {total_quotes} 个当前报价")
            return total_quotes

        except Exception as exc:
            print(f"  ✗ 采集失败: {exc}")
            return 0

    async def collect_all_data(
        self,
        platform: str = "buff",
        period: str = "180",
        max_symbols: int = 500,
    ) -> None:
        """执行完整的数据采集流程"""

        print("=" * 60)
        print("CS Trade 批量历史数据采集")
        print("=" * 60)
        print(f"配置:")
        print(f"  平台: {platform}")
        print(f"  历史周期: {period} 天")
        print(f"  最大饰品数: {max_symbols}")
        print(f"  数据库: {self.settings.sqlite_db_path}")
        print("=" * 60)

        try:
            # 1. IP绑定
            await self.ensure_ip_bound()

            # 2. 采集饰品索引
            await self.collect_all_goods_index()

            # 3. 采集收藏品详情
            await self.collect_container_items(limit_containers=10)

            # 4. 采集饰品模板
            await self.collect_market_goods_by_collection(platform)

            # 5. 批量采集历史价格
            await self.collect_bulk_historical_prices(
                platform=platform,
                period=period,
                max_symbols=max_symbols
            )

            # 6. 采集当前报价
            await self.collect_current_quotes(platform=platform, limit=200)

            # 7. 保存统计信息
            self._save_collection_report()

            print("\n" + "=" * 60)
            print("数据采集完成！")
            print("=" * 60)
            print(f"\n最终统计:")
            print(f"  总饰品数: {self.stats['total_symbols']}")
            print(f"  成功采集: {self.stats['success_count']}")
            print(f"  采集失败: {self.stats['failed_count']}")
            print(f"  历史数据总行数: {self.stats['total_history_rows']}")

            # 检查数据质量
            history_rows = self.store.count_history_rows(platform)
            print(f"\n数据质量检查:")
            print(f"  数据库历史行数: {history_rows}")

            if history_rows >= 80:
                print(f"  ✓ 数据充足，可以训练模型")
            else:
                print(f"  ⚠ 数据不足 ({history_rows}/80)，建议增加采集量")

        except Exception as exc:
            print(f"\n✗ 采集过程出错: {exc}")
            raise

    def _save_collection_report(self) -> None:
        """保存采集报告"""
        report = {
            "collected_at": datetime.now(timezone.utc).isoformat(),
            "statistics": self.stats,
            "configuration": {
                "platform": self.settings.default_platform,
                "database_path": self.settings.sqlite_db_path,
            }
        }

        report_path = Path(self.settings.sqlite_db_path).parent / "collection_report.json"
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"  ✓ 采集报告已保存: {report_path}")


async def main() -> None:
    parser = argparse.ArgumentParser(
        description="批量采集CS2饰品历史价格数据"
    )
    parser.add_argument("--platform", default="buff", help="交易平台")
    parser.add_argument("--period", default="180", help="历史数据周期（天）")
    parser.add_argument("--max-symbols", type=int, default=500, help="最大饰品数量")
    parser.add_argument("--skip-bind", action="store_true", help="跳过IP绑定")

    args = parser.parse_args()

    if not get_settings().csqaq_api_token:
        print("错误: 未配置CSQAQ_API_TOKEN，请在.env.local中配置")
        sys.exit(1)

    collector = BatchHistoricalDataCollector()

    try:
        if not args.skip_bind:
            await collector.ensure_ip_bound()

        await collector.collect_all_data(
            platform=args.platform,
            period=args.period,
            max_symbols=args.max_symbols,
        )
    except CSQAQClientError as exc:
        print(f"错误: {exc.message}")
        sys.exit(1)
    except KeyboardInterrupt:
        print("\n采集被用户中断")
        sys.exit(0)


if __name__ == "__main__":
    asyncio.run(main())