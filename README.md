> 本地环境准备见 [RUNNING.md](RUNNING.md)。当前执行环境不提供 Docker，不要先尝试 `docker compose`。

# 高速绿通查验复核入口实验（`tollappeal`）

面向**高速收费稽核运营师**的纯 Python 3.11 标准库后端服务，围绕**鲜活农产品绿通复核引导会话**提供在线检索、目录暂存发布与回滚、禁售与窗口校验、双时点遥测兼容及回执审计能力，最终输出**经互斥层哈希分流并带异常熔断保护的复核入口**。

## 核心特性

- **零第三方依赖**：全程仅使用 Python 3.11 标准库（`sqlite3`、`http.server.ThreadingHTTPServer`、`dataclasses`、`argparse`、`unittest`），无需联网装包。
- **持久化状态与版本传播**：内置 SQLite WAL 账本与原子 JSON 回执导出，维护 `lexicon`、`catalog`、`restriction`、`telemetry` 四维世代号。
- **双形态交互**：提供结构化 CLI 子命令与 JSON HTTP API，内置 `sample_data/baseline_seed.json` 与 `sample_data/dirty_scenario.json`。

## 模块结构

- **M1 `appeal_parser`（绿通货类术语解析）**：规整鲜活农产品俗称与车道类型并保留原文本偏移。
- **M2 `lane_catalog`（复核入口配置签发）**：暂存入口文案与策略增量，支持乐观锁签发与回滚。
- **M3 `policy_freeze_gate`（政策停用与时段拦截）**：按半开政策窗拦截暂停复核通道，熔断期间禁止越权放量。
- **M4 `entry_recall`（入口候选项双路召回）**：在可用复核入口上执行货类倒排与站点匹配 RRF 融合。
- **M5 `srm_telemetry`（SRM 失衡与错误率监测）**：按双时点统计各桶样本占比卡方偏离与异常归因率。
- **M6 `experiment_router`（互斥哈希分流与熔断）**：执行确定性 salted-hash 互斥层分桶并在 SRM/错误越界时熔断切回对照。
- **M7 `guardrail_ledger`（分流熔断审计台账）**：持久化分流与熔断回执，策略升版或熔断后拒绝陈旧凭据。

## 快速开始

```bash
# 1. 初始化数据并检查状态
PYTHONPATH=src python3 -m tollappeal init-db
PYTHONPATH=src python3 -m tollappeal status

# 2. 执行常规查询与脏数据退化演示
PYTHONPATH=src python3 -m tollappeal route-appeal --query "活鱼水车申诉 水产" --at "2026-12-02T10:00:00Z"
PYTHONPATH=src python3 -m tollappeal demo-dirty

# 3. 启动 HTTP 服务（默认端口 18250）
PYTHONPATH=src python3 -m tollappeal serve --host 0.0.0.0 --port 18250
```

## 运行测试

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -p "test_*.py" -v
pytest -q
```

## Docker Compose 部署

```bash
docker compose up -d --build
curl -s http://127.0.0.1:18250/healthz
```

更多契约与运维细节请参阅 `docs/SPEC.md`、`docs/DEPTH.md` 与 `docs/RUNBOOK.md`。
