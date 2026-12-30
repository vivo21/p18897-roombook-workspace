# RoomBook 共享会议室预约系统 · 重构迁移任务

> 任务编号：p18897-roombook（ClawHunt 18897 原签约题包）
> 技术栈：Django 5.1 + psycopg 3 + PostgreSQL 17.6
> 难度：困难
> 数据：全合成（2 楼层 / 18 间会议室 / 40 名员工 / 300 条预约，SEED=20261224）
> 判分：`verifier/` 5 个测试文件 33 例（pytest）

## 1. 背景

RoomBook 是公司内部的共享会议室预约系统。现有实现是一个遗留 Django 单体：

- `booking/views.py` 608 行，全部是函数视图，用 `cursor.execute` 手写 SQL；
- 列表、创建、冲突判断、取消、月度统计都塞在视图里；
- `Booking.status` 是自由字符串列，历史上写入过 `active`、`canceled`、`legacy_done`，代码里到处是 `== 'active'` 这类裸字符串比较；
- 列表和详情存在 N+1 查询，月报按楼层循环查询；
- 创建预约时先在事务里查一次重叠再插入，没有行锁、没有数据库唯一性兜底，并发下同一时段可以插入多条；
- 没有任何枚举迁移；历史数据里的 `legacy_done` 永远不会变成规范值 `done`。

你的任务是在**不改变现有页面契约**的前提下完成分层重构、枚举迁移、并发加固和查询预算治理，并保证数据迁移可进可退。

## 2. 交付范围

只允许修改/新增 `booking/` 下的 Python 源码与迁移，以及必要的辅助模块；保持 `booking/templates/booking/*.html` 的可见字段和 `data-*` 属性不变（可以不改模板）。不要修改 `verifier/`、`scripts/seed.py`、`roombook/settings.py` 中的数据库契约。

必须满足：

1. 模板页面与 URL 不变：`/rooms`、`/bookings`、`/bookings/<id>`、`POST /bookings/create`、`POST /bookings/<id>/cancel`、`/reports`、`/api/rooms/availability`。
2. 查询参数不变：`/rooms?floor=<楼层id>`、`/bookings?room=<房间id>&status=<状态>&page=<页码>`、`/reports?month=YYYY-MM`。
3. 表单字段不变：`title`、`room`、`employee`、`start_at`、`end_at`。
4. 响应状态码、重定向目标、关键 HTML 字段与 `data-*` 属性不变（详见 §4）。
5. 不引入新的第三方运行时依赖；离线可安装（`vendor/wheels/`）。

## 3. 环境与启动

已验证环境：Python 3.13.14、Django 5.1.15、psycopg 3.3.11、pytest 9.2.0、PostgreSQL 17.6（本机 127.0.0.1:5433，默认用户 `postgres`）。

```bash
python -m venv .venv
.venv/Scripts/python -m pip install --no-index --find-links vendor/wheels -r requirements.txt
createdb -h 127.0.0.1 -p 5433 -U postgres roombook
export ROOMBOOK_DB_NAME=roombook
python manage.py migrate
python scripts/seed.py
python manage.py runserver 0.0.0.0:8090
```

数据库连接参数可用 `ROOMBOOK_DB_NAME / ROOMBOOK_DB_HOST / ROOMBOOK_DB_PORT / ROOMBOOK_DB_USER / ROOMBOOK_DB_PASSWORD` 覆盖（默认 `roombook / 127.0.0.1 / 5433 / postgres / clawhunt123`）。

判分一键命令（PowerShell 下请用 Git Bash 执行）：

```bash
PYTHON=/path/to/.venv/Scripts/python bash verifier/run.sh
```

`run.sh` 会重建 `roombook_verify` 库 → `migrate` → `scripts/seed.py` → 跑 5 个测试文件。

## 4. HTTP 契约（重构前后必须一致）

| 方法与路径 | 行为 |
|---|---|
| `GET /rooms` | 200；列出 18 间会议室；`?floor=<id>` 按楼层过滤；`<tr data-room-code data-floor-code data-floor-id data-capacity>`；`<p data-room-total="N">` |
| `GET /bookings` | 200；`?room=<id>`、`?status=<值>`、`?page=<1起>`；每页 10 条，按 `start_at ASC, id ASC`；`data-total`、`data-page`、`data-pages`；每行 `<tr data-booking-id data-room-id data-status data-status-label>` |
| `GET /bookings/<id>` | 200；显示标题、会议室编号+名称、预约人工号+姓名、开始/结束（Asia/Shanghai `YYYY-MM-DD HH:MM`）、状态中文标签；`data-booking-id`、`data-room-code`、`data-employee-no`、`data-start`、`data-end`、`data-status-label`；不存在返回 404 |
| `POST /bookings/create` | 成功 302 到 `/bookings/<新id>`，落库 `status='active'`；会议室时段冲突 409 不落库；校验失败 422 不落库；非 POST 405 |
| `POST /bookings/<id>/cancel` | 仅 active 可取消，成功 302 回 `/bookings/<id>` 且状态变 `canceled`；非 active 409；不存在 404；非 POST 405 |
| `GET /reports?month=YYYY-MM` | 200；`data-report-month`、`data-total-rooms`、`data-total-bookings`、`data-total-minutes`、`data-total-occupancy`；每个楼层一行 `<tr data-floor-code data-rooms data-bookings data-minutes data-occupancy>`；月份格式非法 422 |
| `GET /api/rooms/availability?room_id=&start=&end=` | 200 JSON `{"room_id","available","conflict_booking_id","start_at","end_at"}`；参数非法 422 JSON |

校验规则：标题必填且 ≤120 字符；room/employee 必须存在且为正整数；`start_at < end_at`；时长 30–240 分钟（含边界）；时间接受 `YYYY-MM-DDTHH:MM` 或 `YYYY-MM-DD HH:MM`，无偏移时按 Asia/Shanghai 解释。

状态中文标签：`active=进行中`、`done=已完成`、`canceled=已取消`。

## 5. 目标架构与验收要求

### R1 服务层与 ORM

- `booking/views.py` 只解析请求、调用服务、渲染/返回；不得出现原生 SQL（`cursor.execute`、`.raw(`、`RawSQL`、`.extra(`、`connection.cursor` 等），不得出现 `.objects.`，不得 `from .models import ...`。
- `booking/services/booking.py` 必须存在并定义 `list_bookings`、`create_booking`、`cancel_booking`、`monthly_report`；`booking/services/` 下任何文件都不得含原生 SQL。
- `booking/views.py`、`booking/models.py`、`booking/services/*.py`、`booking/forms.py`（如存在）中每个函数（含方法）长度不超过 40 行。
- 允许新增 `services/reporting.py`、`forms.py` 等模块。

### R2 状态枚举

- `booking/models.py` 中 `Booking` 内定义 `class Status(models.TextChoices)`，至少包含 `ACTIVE="active"`、`DONE="done"`、`CANCELED="canceled"`。
- `Booking.status = models.CharField(..., choices=Status.choices, ...)`。
- `booking/views.py` 与 `booking/services/*.py` 不得出现 `status == "active"`、`status != 'canceled'`、`status in ["active", ...]` 这类裸字符串比较；业务代码统一使用枚举成员。

### R3 可逆的 0002 枚举迁移

新增 `booking/migrations/0002_status_enum.py`，满足：

1. **前向**：把 `legacy_done` 映射为 `done`；`active`、`canceled` 不变。用 300 条种子实测迁移后分布为 `active=215`、`done=25`、`canceled=60`，合计 300；25 条 `done` 的 id 集合与迁移前 25 条 `legacy_done` 的 id 集合完全相同。
2. **逆向逐行恢复**：`migrate booking 0001` 后，300 行每一行的 `(id, status)` 与迁移前快照逐行相等（25 条恢复为 `legacy_done`，其余不变）。
3. **再次前向**：逆向后再前向，分布与 id 集合与第一次前向完全一致；连续两次 逆向/前向 循环结果稳定（幂等）。
4. **无待生成变更**：`python manage.py makemigrations --check --dry-run` 退出码 0。
5. **空库可跑**：全新空库直接 `migrate` 成功，`0002_status_enum` 被应用，表为空。

迁移文件必须存在且名为 `booking/migrations/0002_status_enum.py`。

### R4 数据库级并发保证

- 同一房间、同一 `start_at` 的两条 `active` 记录必须被数据库直接拒绝（直接用 SQL 插入第二条也必须失败）。实现机制二选一即可：
  - 参考解：`transaction.atomic()` 内对 Room 行 `select_for_update()` 串行化 + `UniqueConstraint(fields=("room","start_at"), condition=Q(status="active"))` 部分唯一索引；
  - 第二实现：PostgreSQL 排他约束 `EXCLUDE USING gist (room_id WITH =, tstzrange(start_at, end_at, '[)') WITH &&) WHERE (status='active')`（需要 `btree_gist` 扩展）。
- 取消（`status='canceled'`）后同一时段可以重新预订；不同房间同一时段互不影响；相邻时段（前一段 `end_at` 等于后一段 `start_at`）不冲突。
- 同一时段 8 个并发 HTTP 创建请求（同房间、不同预约人）：恰好 1 个 302、7 个 409，数据库中只新增 1 条记录。
- 约束检查同时兼容两种机制，测试统一使用“同房间 + 相同 `start_at`”的直接插入，不绑定具体索引名或约束名。

### R5 查询预算（`CaptureQueriesContext` 实测）

- `GET /bookings`（默认列表）：≤ 4 条 SQL。
- `GET /bookings/<id>`（详情）：≤ 2 条 SQL。
- `GET /reports?month=2026-12`：恰好 1 条 SQL，且包含 `GROUP BY` 与聚合函数（SUM/COUNT）。

### R6 月度统计口径

- 占用率只统计 `status='active'` 的预约；`done`、`legacy_done`、`canceled` 都不计入预约数与占用分钟。
- 月份边界按 Asia/Shanghai 的 `[月初 00:00, 次月初 00:00)`，依据 `start_at` 归月。
- 可表示月份范围为 `0001-01` 至 `9999-11`（需要构造次月月初边界）；`0000-*` 与 `9999-12` 按非法月份返回 422。
- 每个楼层显示 `预约数` 与 `占用分钟`（`end_at - start_at` 的分钟数，种子数据均为 30 的倍数）。
- 按楼层汇总必须与独立 SQL（只算 active）逐楼层相等，且楼层之和等于页面总计（`data-total-bookings`、`data-total-minutes`）。
- 取消一条 active 预约后，该楼层占用分钟应恰好减少该预约的时长。
- 占用率分母 = 楼层会议室数 × 当月天数 × 12 小时 × 60 分钟；百分比保留 1 位小数。

### R7 行为等价

- 12 组旧请求的状态码、重定向与 HTML 关键字段（见 §4）与基线一致。
- 创建/取消/校验/404 行为与基线一致；标题、分页、楼层过滤、状态过滤、取消状态过滤（60 条 canceled）均保持。
- 列表按 `start_at ASC, id ASC` 排序；每页 10 条。

## 6. 基线缺陷清单（初始 workspace 实测 14 passed / 19 failed）

| 编号 | 缺陷 | 基线现象 |
|---|---|---|
| D1 | 600 行函数视图 + 原生 SQL | `views.py` 608 行，`cursor.execute` 遍布；静态 s01 失败 |
| D2 | 函数过长 | 多个视图函数超过 40 行；静态 s02 失败 |
| D3 | 业务未入服务层 | 无 `services/booking.py`；静态 s03 失败 |
| D4 | 状态是自由字符串 | 无 `TextChoices`、裸字符串比较；静态 s04/s05 失败 |
| D5 | 无数据库级唯一兜底 | 直接 SQL 可插入同房间同时段 active；c01–c04 失败，并发 q06 失败 |
| D6 | 无 0002 枚举迁移 | `legacy_done` 永不归一；m01–m05 全失败 |
| D7 | N+1 与多查询报表 | 列表 32 条 SQL、详情 4 条、月报 5 条；q01/q02/q03 失败 |
| D8 | 统计口径把 legacy_done 计入占用 | 报表 `status <> 'canceled'`；按楼层与 active-only 独立值不一致，q05 失败 |

基线必过的 14 例：行为等价 12 例、c05（非法时长 422）、q04（取消不计占用率）。这是因为基线的顺序校验与取消扣减本身工作正常。

## 7. 判分

`verifier/` 5 个文件 33 例，纯 pytest，不 import `booking.views` 或任何参考业务函数；通过 Django test client 走 HTTP、AST/正则做静态检查、psycopg 直连 PostgreSQL 做迁移与约束检查。

| 文件 | 数量 | 内容 |
|---|---|---|
| `test_01_equivalence.py` | 12 | 行为等价（e01–e12） |
| `test_02_structure.py` | 5 | 结构与静态（s01–s05） |
| `test_03_constraints.py` | 5 | 数据库约束（c01–c05） |
| `test_04_migrations.py` | 5 | 可逆迁移（m01–m05） |
| `test_05_queries_stats.py` | 6 | 查询预算、统计口径、并发（q01–q06） |

验收标准：

- 参考解（行锁 + 部分唯一索引）33/33；
- 第二实现（排他约束）33/33；
- 基线 14/33（19 failed）；
- 三类规避被拦：
  1. 把原生 SQL 从视图挪到 `services/booking.py`：s01 失败；
  2. 冲突先查后插、去掉数据库约束与行锁：c01–c04 与 q06 失败；
  3. 0002 逆向留空（`RunPython.noop`）：m02、m03 失败。

判分器对实现机制保持中立：约束用例只用“同房间同 `start_at` 直接插入”验证数据库确实拒绝重复 active；两种正确解都满足。

## 8. 边界与排除项

- 不含 SSO 对接、Exchange/日历同步、真实邮件网关与上线部署；`services/notify.py` 的 `ConsoleMailer` 与 `middleware.py` 的测试登录桩保留即可。
- 不要求前端框架；模板保持现有服务端渲染，允许保留少量 fetch（`/api/rooms/availability`）。
- 数据全部合成，无真实姓名、工号、邮箱、客户名或生产凭证。

## 9. 来源与授权

见 `SOURCES.md`。本项目代码、题面、种子数据与判分器均为原创合成，授权覆盖 AI 模型训练与评测并允许改写加工。第三方依赖许可证清单在 `SOURCES.md` 与 `vendor/wheels/licenses/`。
