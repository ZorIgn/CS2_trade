<div align="center">

# 🎯 CS2 Trade Lab

**面向 CS2 炼金合同的概率、价格预测与风险分析平台**

从配方构建、实时行情和磨损计算，到 T+7 预测、EV 与尾部风险的一体化工作台。

[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![LightGBM](https://img.shields.io/badge/LightGBM-optional%20ML-9ACD32)](https://lightgbm.readthedocs.io/)
[![SQLite](https://img.shields.io/badge/SQLite-local%20storage-003B57?logo=sqlite&logoColor=white)](https://www.sqlite.org/)

[核心能力](#-核心能力) · [系统架构](#️-系统架构) · [快速开始](#-快速开始) · [API](#-api) · [风险说明](#️-风险说明)

</div>

---

## 📖 项目简介

**CS2 Trade Lab** 是一个用于评估 Counter-Strike 2 炼金合同的 FastAPI Web 应用。它把市场报价、收藏品权重、磨损区间、输出概率、T+7 价格预测和风险指标放到同一条可复现链路中。

项目围绕一个实际决策展开：构建候选配方，获取 CSQAQ / Buff 风格行情，枚举所有合法输出，并判断预期收益是否值得承担磨损、流动性、费用和模型风险。

> 💡 一句话概括：**不只算“能出什么”，还要算“在什么价格与风险下值得做”。**

## ✨ 核心能力

- 🎲 **炼金规则引擎** —— 支持常规 10 件合同、混合收藏品权重和 5 件隐秘级特殊合同。
- 🧮 **磨损精确计算** —— 按输出磨损区间和输入归一化平均磨损计算每个结果。
- 📡 **市场数据接入** —— 统一处理 CSQAQ 的目录模板、报价、历史价格、容器与商品 ID。
- 🔍 **机会扫描** —— 按预算、价格、流动性与风险约束筛选候选材料和组合。
- 📈 **T+7 预测** —— 提供基线模型和可选 LightGBM 分位数模型。
- 🧯 **风险报告** —— 计算 EV、ROI、胜负概率、VaR / CVaR、流动性折价、磨损边界风险、Sharpe / Sortino 和因子分解。
- 🖥️ **浏览器工作台** —— 手动评估配方，并查看模型、回测和算法状态。

## 🏗️ 系统架构

```mermaid
flowchart LR
    I[输入材料与预算] --> R[炼金规则引擎]
    M[CSQAQ / 市场行情] --> N[报价与模板归一化]
    N --> R
    R --> O[输出枚举 + 概率 + 磨损]
    H[历史价格] --> P[T+7 预测]
    O --> E[EV / ROI / 流动性]
    P --> E
    E --> K[VaR / CVaR / 边界风险]
    K --> A[API + Web 报告]
```

### 磨损公式

```text
output_float =
  output_min
  + average_normalized_input_float × (output_max - output_min)
```

## 📜 已实现规则

| 合同类型 | 输入 | 输出 |
| --- | --- | --- |
| 常规合同 | 10 件相同稀有度物品 | 下一稀有度武器皮肤 |
| 特殊合同 | 5 件普通隐秘级物品 | 对应收藏品的普通刀或手套 |
| StatTrak 特殊合同 | 5 件 StatTrak 隐秘级物品 | StatTrak 刀；不包含手套 |

实现还包含混合收藏品概率、StatTrak / 普通输入隔离、纪念品属性处理和非法输入类型过滤。

规则参考：

- [Counter-Strike 2 Update — 2025-10-22](https://steamstore-a.akamaihd.net/news/externalpost/steam_community_announcements/1814309641424632)
- [Counter-Strike 2 Update — 2026-05-22](https://steamstore-a.akamaihd.net/news/externalpost/steam_community_announcements/1833334318570409)

## 🛠️ 技术栈

| 领域 | 选型 |
| --- | --- |
| API | FastAPI、Uvicorn、Pydantic、HTTPX |
| 规则与分析 | Python、NumPy、Pandas |
| 机器学习 | scikit-learn、LightGBM、MLflow（可选） |
| 存储 | SQLite |
| 数据源 | CSQAQ / Buff 风格市场数据 |
| 测试 | Pytest |

## 🚀 快速开始

```bash
git clone https://github.com/ZorIgn/CS2_trade.git
cd CS2_trade

python -m venv .venv
# Windows PowerShell
.\.venv\Scripts\Activate.ps1

python -m pip install -r requirements.txt
# 需要训练和回测时
python -m pip install -r requirements-ml.txt

copy .env.example .env.local
python -m uvicorn app.main:app --reload
```

打开 <http://127.0.0.1:8000>。

最小配置：

```text
CSQAQ_API_TOKEN=your_token
DEFAULT_PLATFORM=buff
SQLITE_DB_PATH=app/storage/cs_trade.db
T7_MODEL_PATH=models/t7_lightgbm.pkl
```

## 🔄 数据与模型流水线

```bash
# 清理本地生成的市场与模型数据
python scripts/reset_tradeup_data.py --yes

# 采集目录和市场数据
python scripts/collect_full.py --reset --period 730 --max 0 --platform buff

# 训练、回测并生成报告
python scripts/pipeline.py --skip-collect
```

数据库、模型、报告和图表属于可再生产物，默认不提交到 Git。

## 🔌 API

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| `GET` | `/health` | 服务健康检查 |
| `GET` | `/api/catalog` | 获取皮肤模板和报价键 |
| `POST` | `/api/recipes/evaluate` | 用显式价格或报价评估配方 |
| `POST` | `/api/live/evaluate` | 获取实时输出并评估 |
| `POST` | `/api/live/prices` | 获取和归一化实时报价 |
| `POST` | `/api/market/items/search` | 搜索合法炼金材料 |
| `POST` | `/api/market/opportunities` | 按预算和风险扫描机会 |
| `GET` | `/api/model/report` | 查看模型与回测摘要 |
| `GET` | `/api/algorithm/metrics` | 查看系统能力和数据状态 |

## 📂 项目结构

```text
app/
├── domain/          炼金规则、EV、推荐、预测与回测
├── integrations/    CSQAQ 客户端和响应归一化
├── storage/         SQLite 持久化与 schema
├── ml/              特征工程与 LightGBM 训练
├── services/        启动和同步编排
└── web/             浏览器工作台
scripts/             数据同步、重置、训练、流水线与诊断
tests/               规则、归一化、EV 与推荐测试
```

## 🧪 开发验证

```bash
python -m pytest
python -m py_compile app/domain/tradeup_rules.py app/domain/models.py app/integrations/csqaq_normalizer.py
```

测试覆盖常规与 5 件特殊合同、混合概率、磨损公式、纪念品处理、StatTrak 输出限制和市场数据归一化。

## 🧭 项目沿革

本项目吸收了历史仓库 [`csgo_trade_up_contract_calculator`](https://github.com/ZorIgn/csgo_trade_up_contract_calculator) 中的收藏品索引、磨损计算、输出枚举和 EV 思路，并将 2019 年的单脚本离线实验升级为服务化、可测试、可接实时行情的 CS2 分析平台。

## ⚠️ 风险说明

本项目是分析工具，不构成投资建议。CS2 物品市场存在价格波动、费用、流动性、数据延迟和规则更新风险；执行真实合同前，请重新核验实时成交深度、材料磨损、平台费用和 Valve 最新规则。
