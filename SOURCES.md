# SOURCES · 来源与授权

## 1. 素材来源

- **题目与代码**：RoomBook 共享会议室预约系统由本账号为 ClawHunt 18897 原创构建，全部代码为合成示例，不对应任何真实公司的生产系统。
- **合成数据**：`scripts/seed.py` 固定 `SEED=20261224`，生成 2 个楼层（一层、二层）、18 间会议室（青松厅…菊花厅）、40 名员工（员工01…员工40，工号 E001…E040）与 300 条预约（预约-001…预约-300）。
  - 状态分布：215 条 `active`、60 条 `canceled`、25 条 `legacy_done`（在 0002 迁移前以旧值写入；迁移后为 25 条 `done`）。
  - 时间范围：2026-12-01 至 2026-12-31（Asia/Shanghai），每天 08:00–20:00，时长 30/60/90/120 分钟。
  - 同一房间内任意两条预约时段互不重叠，保证 0002 加数据库约束时对种子数据可成功。
  - 员工邮箱统一为 `employeeNN@example.invalid`；无真实姓名、工号、邮箱、客户名称、生产数据或有效凭证。
- **图标/页面**：模板为纯 HTML + 内联 CSS，无第三方图标、字体或图片素材。
- **轨迹**：`trajectory.md` 是参考求解轨迹（3 轮），为构造题包而合成记录，不是真实用户工单日志；其中数字均来自本机实测输出。

## 2. 授权

- 本项目交付的代码、TASK 题面、trajectory、verifier、种子脚本与证据文档均为原创作品，版权归交付方所有；授权 ClawHunt 与买家用于 AI 模型训练与评测，并允许改写、加工与再分发。
- 所有第三方依赖通过其公开许可证使用，未修改其源码；许可证文件随 `vendor/wheels/licenses/` 提供。

## 3. 第三方依赖与许可证（本机锁定版本）

| 组件 | 版本 | 许可证 | 许可证文件 |
|---|---|---|---|
| Django | 5.1.15 | BSD-3-Clause | `vendor/wheels/licenses/` |
| psycopg | 3.3.11 | LGPL-3.0（psycopg-binary 同） | `vendor/wheels/licenses/` |
| tzdata | 2026.6 | Apache-2.0 | `vendor/wheels/licenses/` |
| pytest | 9.2.0 | MIT | `vendor/wheels/licenses/` |
| pytest-django | 4.14.0 | BSD-3-Clause（见 `pytest-django-4.14.0.txt`） | `vendor/wheels/licenses/pytest-django-4.14.0.txt` |
| asgiref | 3.14.0 | BSD-3-Clause | `vendor/wheels/licenses/` |
| sqlparse | 0.6.1 | BSD-3-Clause | `vendor/wheels/licenses/` |
| packaging | 26.4 | Apache-2.0 / BSD-2-Clause | `vendor/wheels/licenses/` |
| pluggy | 1.7.0 | MIT | `vendor/wheels/licenses/` |
| iniconfig | 2.3.1 | MIT | `vendor/wheels/licenses/` |
| colorama | 0.4.6 | BSD-3-Clause | `vendor/wheels/licenses/` |
| pygments | 2.21.1 | BSD-2-Clause | `vendor/wheels/licenses/` |
| PostgreSQL | 17.6 | PostgreSQL License | 本机服务，不随包分发 |

说明：`pytest-django` 在 `requirements.txt` 与离线 wheel 中保留，但 `verifier/run.sh` 用 `-p no:django` 显式禁用其测试数据库生命周期，判分器直接使用自己准备好的 PostgreSQL 库。
