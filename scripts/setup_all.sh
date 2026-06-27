#!/bin/bash

# CS Trade 一键设置脚本
# 完成数据采集、模型训练和启动服务

set -e  # 遇到错误时退出

echo "=================================="
echo "CS Trade 本地环境一键设置"
echo "=================================="

# 配置参数
PLATFORM=${PLATFORM:-"buff"}
PERIOD=${PERIOD:-"180"}
MAX_SYMBOLS=${MAX_SYMBOLS:-"500"}
HORIZON_DAYS=${HORIZON_DAYS:-"7"}
MIN_ROWS=${MIN_ROWS:-"80"}

echo ""
echo "配置参数:"
echo "  平台: $PLATFORM"
echo "  历史周期: $PERIOD 天"
echo "  最大饰品数: $MAX_SYMBOLS"
echo "  预测天数: $HORIZON_DAYS"
echo "  最小训练样本: $MIN_ROWS"
echo ""

# 检查配置文件
if [ ! -f ".env.local" ]; then
    echo "❌ 错误: 未找到 .env.local 文件"
    echo "请先创建 .env.local 文件并配置 CSQAQ_API_TOKEN"
    exit 1
fi

echo "✓ 找到 .env.local 配置文件"

# 检查依赖
echo ""
echo "检查依赖..."

python -c "import fastapi" 2>/dev/null || {
    echo "❌ 缺少依赖: fastapi"
    exit 1
}
python -c "import lightgbm" 2>/dev/null || {
    echo "❌ 缺少依赖: lightgbm"
    exit 1
}
python -c "import pandas" 2>/dev/null || {
    echo "❌ 缺少依赖: pandas"
    exit 1
}

echo "✓ 所有依赖已安装"

# 创建必要目录
echo ""
echo "创建目录结构..."
mkdir -p models
mkdir -p app/storage
echo "✓ 目录创建完成"

# 第一步：批量采集历史数据
echo ""
echo "=================================="
echo "步骤 1/3: 批量采集历史数据"
echo "=================================="

python scripts/batch_collect_historical.py \
    --platform "$PLATFORM" \
    --period "$PERIOD" \
    --max-symbols "$MAX_SYMBOLS"

if [ $? -ne 0 ]; then
    echo "❌ 数据采集失败"
    exit 1
fi

# 检查数据质量
echo ""
echo "检查数据质量..."
python -c "
from app.storage.sqlite_store import SQLiteStore
from app.config import get_settings

store = SQLiteStore(get_settings().sqlite_db_path)
history_rows = store.count_history_rows('$PLATFORM')

print(f'历史数据行数: {history_rows}')

if history_rows < $MIN_ROWS:
    print('❌ 数据不足，无法训练模型')
    exit(1)
else:
    print('✓ 数据充足')
"

if [ $? -ne 0 ]; then
    echo "❌ 数据质量检查失败"
    exit 1
fi

# 第二步：训练因子模型
echo ""
echo "=================================="
echo "步骤 2/3: 训练因子模型"
echo "=================================="

python scripts/train_factor_model.py \
    --platform "$PLATFORM" \
    --horizon-days "$HORIZON_DAYS" \
    --min-rows "$MIN_ROWS"

if [ $? -ne 0 ]; then
    echo "❌ 模型训练失败"
    exit 1
fi

# 检查模型文件
if [ ! -f "models/t7_lightgbm.pkl" ]; then
    echo "❌ 模型文件未生成"
    exit 1
fi

echo "✓ 模型训练完成"

# 第三步：启动服务
echo ""
echo "=================================="
echo "步骤 3/3: 启动Web服务"
echo "=================================="

echo "正在启动服务..."
echo "访问地址: http://127.0.0.1:8000"
echo "API文档: http://127.0.0.1:8000/docs"
echo ""
echo "按 Ctrl+C 停止服务"
echo ""

python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000