# 机械钟走时录波复听

观衡钟表修护合作社的四人走时检验台的纯后端工作流。台架把每段十六次擒纵间隔录成毫秒残差。逐条人工复听占用台架，平均走时会抵消交替误差，单一峰值也分不清连续偏摆和孤立撞击。给复听技师交接多尺度能量、压缩信号重建误差和按工位容量截取的复听件单。

## 本机启动

```bash
cp .env.example .env
python3 -c 'import pathlib,secrets; p=pathlib.Path(".env"); s=p.read_text(); p.write_text(s.replace("replace-with-a-random-string-of-32-or-more-characters",secrets.token_hex(32))); p.chmod(0o600)'
docker compose up -d --build --wait
curl --fail http://127.0.0.1:18291/healthz
curl --fail http://127.0.0.1:18291/api/workflow
```

直接访问 API 使用端口 19291，通过网关使用 18291，PostgreSQL 映射至 17791。所有对外端口绑定到回环地址。`/openapi.json` 提供请求与响应结构。Redis、PostgreSQL、API、后台作业和 Nginx 网关各自带健康检查。

首次启动会按 `SEED_DEMO=true` 准备 `escapement-bench-b06.json` 的合成观测及三种角色。可在容器里执行 `docker compose exec -T backend python -m scripts.seed_demo` 重跑装载。密码 `Local-clock-2026!` 仅供本地演示。非演示部署应设置独立的 `JWT_SECRET` 和 `POSTGRES_PASSWORD`，禁用 `SEED_DEMO`，并按部署环境配置 TLS。手工清理使用 `docker compose down`。只有明确要清除本地数据时才加 `-v`。

| 用户 | 角色权限 |
|---|---|
| analyst | 导入观测、提交计算、浏览并下载已发布产物 |
| reviewer | 审核门槛、记录最终结论、读取审计、下载已发布产物 |
| reader | 查看观测、运行摘要和已发布产物 |

## 按班次交接

1. 分析员在 08:30 从 `POST /api/auth/login` 获得令牌。
2. 值班员通过 `GET /api/escapement-windows` 定位 `escapement-bench-b06.json`。自有批次通过 `POST /api/escapement-windows` 以名称和 JSON 行导入。
3. 通过 `POST /api/runs` 提交 `dataset_id` 及可选 `parameters`。重复请求复用 `Idempotency-Key`。
4. 运行从 `queued` 进入 `running`，最终保存 `succeeded` 或 `failed`。使用 `GET /api/runs/{id}` 获取结果。该结果的 `handoff.review_ids` 列出待复核项。
5. 审核员检查 Haar 离散小波变换 指标 `retained_detail_energy`。门槛为 ≥ 0.88，低质量输出只能拒绝。
6. 审核员向 `PUT /api/runs/{id}/review` 写入 `approve` 或 `reject` 及说明。
7. 下游从 `GET /api/runs/{id}/release` 取带输入 SHA-256 的发布清单，并从同前缀的 `release.csv` 获取观测级或特征级交付。

登录请求样例

```bash
curl --fail http://127.0.0.1:18291/api/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"username":"analyst","password":"Local-clock-2026!"}'
```

后续请求需提供 `Authorization: Bearer <access_token>`。读接口使用 `limit`、`offset` 分页。数据名称在同一工程内唯一，重复上传相同内容返回同一批次 ID。

## 容量约束交接

审批通过后，`GET /api/runs/{id}/release/movement-listening-queue?capacity=5` 生成本班次计划。
容量接受 0–500 的整数。容量为 0 时交接项为空，同时保留本批的需求摘要。下游可用返回的输入 SHA-256 定位源批次。

一条观测记录 16 次擒纵间隔相对 500 ms 标称值的残差。同一机芯可有多段录波。每次把相邻两个近似系数取和与差，各除以根号 2，再递归分解和。保留一个直流项与绝对值最高的 keep_details 个细节系数，按逆变换恢复信号。门槛检查批中保留细节系数的平方和占原始细节平方和的比例。细节能量为零的整批输入会报错。

容量单位为一次十分钟的台架复听。交接单对每台机芯只占一个名额，使用触发幅度最大的录波，并返回检查标称走时、复听交替偏摆或回放突发冲击的指令。超出名额的机芯另列候补。

验收可先用常值、固定间隔交替和单次脉冲核对各级响应。保留 15 个细节时，逆变换应还原原录波。模拟样本含常见扰动与多个机芯的重复录波，可进一步检查零名额和重复机芯去重。

## 观测与算法

每行均需提供批次内唯一的 `id`。范围、参数默认值和错误由 `/api/workflow` 与 API 共同约束。

| 字段 | 输入范围 |
|---|---|
| `bench` | 类别字符串 |
| `movement` | 类别字符串 |
| `e01_ms` | -100–100 |
| `e02_ms` | -100–100 |
| `e03_ms` | -100–100 |
| `e04_ms` | -100–100 |
| `e05_ms` | -100–100 |
| `e06_ms` | -100–100 |
| `e07_ms` | -100–100 |
| `e08_ms` | -100–100 |
| `e09_ms` | -100–100 |
| `e10_ms` | -100–100 |
| `e11_ms` | -100–100 |
| `e12_ms` | -100–100 |
| `e13_ms` | -100–100 |
| `e14_ms` | -100–100 |
| `e15_ms` | -100–100 |
| `e16_ms` | -100–100 |

调优字段为 `keep_details`。可查阅 `backend/src/domain/algorithm.py` 中的拟合、指标和导出字段。`fixture.py` 固定模拟数据随机种子，作业保存输入哈希及算法参数。演示数据用于验证代码和交接流程，门槛为该模拟团队的验收设置。

## 检定台走时判定域

`backend/src/domain/timing/` 是与上面录波工作流并列的纯标准库领域包，落地检定台台差估计、走时判定与账本交接规则，不依赖数据库或 Web 框架，可直接在宿主 Python 3.11 上验证：

```bash
cd backend && python3 -m unittest discover -s tests
```

规则与模块对应关系：

1. **以检定台为零点估台差**（`bias.py`）。一条换台记录给出同机芯两台均值差 `d` 与误差上限 `ε`，形成差分约束 `d-ε ≤ b_目标 − b_源 ≤ d+ε`。检定台偏差固定为 0，用 Bellman–Ford 在约束图上求各台偏差的可行区间；与检定台不连通（台差解不出）的台进入 `unknown`，约束自相矛盾（负环）时除零点外全部待定。
2. **按最偏修正均值验走时**（`judge.py`、`interval.py`）。单台测值区间扣减该台台差区间得修正区间，同机芯多台读数逐端点取均值，两端点即最偏的可能修正均值。修正区间被原限完全包含判 `pass`，整体越出上/下限判 `fail`，跨限、与边界相切后仍有越限可能或台差待定判 `pending`；边界相切仍算在限内。数值全程用 `Decimal`，避免二进制浮点在边界比较上误判。
3. **版本化账本与可回读**（`ledger.py`、`models.py`）。换台记录与测值只追加版本，更正必须带理由，历史版本、落账序号与原始签发快照永久保留；`facts_as_of(序号)` 可回放任一签发时刻已落账的事实。
4. **改判暂停与交接**。晚到的更正或迟到新事实会把受影响机芯的最近一次签发标记失效并暂停交接，重签后按新判定办理；同批未改判机芯照常交接。交接单把机芯分入 `passed / failed / pending / paused / unsigned`。
5. **更正与签发并发**。账单用一把可重入锁串行化所有写操作，签发只读取持锁时刻已落账的当前版本；`tests/test_timing_ledger.py` 用多线程交织更正与签发，并逐快照回放核对结论一致。

## 源码

- `backend/src/domain/` 定义观测、算法、复核门槛和样本。
- `backend/src/routes/`、`schemas/`、`services/`、`models/` 分别处理 HTTP、数据结构、业务和查询。
- `backend/src/worker.py` 执行后台任务。PostgreSQL 保存队列和领取租约，Redis 加速唤醒并执行请求配额。
- `backend/migrations/` 保存数据库约束。角色、作业状态及审核枚举同时见 `backend/src/enums.py`。

本地开发可在宿主机运行 Python 3.11。安装 `backend/requirements.txt` 并设置 `DATABASE_URL`、`REDIS_URL`、`JWT_SECRET` 后，在 `backend/` 执行 `uvicorn src.app:app` 及 `python -m src.worker`。也可以直接通过 Compose 验证完整工作流。

License: MIT
