# RoomBook 重构迁移 · 3 轮参考求解轨迹（合成）

> 性质说明：本文件是为题包构造的**参考求解轨迹**，不是真实用户的工单对话。3 轮分别对应买家/验收方关注的三组验收点，每轮末尾的数字来自本机基线或参考解的真实运行结果（Python 3.13.14 / Django 5.1.15 / psycopg 3.3.11 / pytest 9.2.0 / PostgreSQL 17.6@5433）。

## 第 1 轮 · 服务层与 ORM（拆分 600 行函数视图）

**本轮目标**：把视图里的业务规则与 SQL 搬进服务层，去掉 N+1，同时保持页面、参数和状态码不变。

**输入/反馈**（验收方口吻）：
> 现有 `booking/views.py` 608 行，列表、创建、取消、统计全在视图里用 `cursor.execute` 拼 SQL。请把业务落到 `booking/services/booking.py`，视图只做请求解析与渲染；列表每页 10 条但单页跑了 32 条 SQL，详情 4 条，报告 5 条，必须降到列表≤4、详情≤2、月报 1 条聚合。模板字段和所有 `data-*` 属性不能变。

**分析与修改**：
1. 新增 `booking/services/booking.py`：`list_rooms`、`list_bookings`、`get_booking`、`create_booking`、`cancel_booking`、`monthly_report`、`check_availability`，统一用 ORM；列表与详情用 `select_related("room__floor", "employee")`。
2. 新增 `booking/forms.py`：标题/房间/员工/时间窗解析与 30–240 分钟校验，422 错误结构与基线一致。
3. 新增 `booking/services/reporting.py`：月报改为 `Floor.objects.values(...).annotate(Count/Sum(Extract(end-start)))` 一条 GROUP BY 聚合。
4. `booking/views.py` 缩到 76 行共 9 个函数（含 1 个错误响应助手，每个业务视图 ≤10 行），不出现 `.objects.`、不导入 models、不含任何 SQL 字符串；模板零改动。
5. `services/notify.py`、`middleware.py` 两个桩保留，仍不发真实邮件、不查登录表。

**本轮实测**：
- 列表 `CaptureQueriesContext` 32 → **2** 条（COUNT + 分页 JOIN）；详情 4 → **1** 条；月报 5 → **1** 条且 SQL 含 `GROUP BY`。
- 行为等价 12 例全部通过；静态 s01、s02、s03 由失败变通过。

**关键决策**：`list_bookings` 过滤 `status` 时仍接受任意字符串参数（页面过滤器行为不变），但业务判定与比较统一走枚举（第 2 轮引入）。

## 第 2 轮 · 枚举与可逆数据迁移

**本轮目标**：把 `status` 字符串列升级为 `TextChoices`，并补一版可进可退的 0002 数据迁移。

**输入/反馈**（验收方口吻）：
> `Booking.status` 现在是无约束 CharField，25 条历史数据是 `legacy_done`。请定义 `Status(models.TextChoices)`（active=进行中 / done=已完成 / canceled=已取消），代码里不要再裸字符串比较；新增 `0002_status_enum`，前向把 `legacy_done` 迁成 `done`（300 条种子迁移后 done 必须恰好 25 条），逆向要逐行恢复成 `legacy_done`，再次前向结果稳定；`makemigrations --check` 不能有待生成变更，空库也能跑。

**分析与修改**：
1. `booking/models.py`：`Booking.Status` 增加 `ACTIVE/DONE/CANCELED`，`status = models.CharField(..., choices=Status.choices, default=Status.ACTIVE)`。
2. 生成 `booking/migrations/0002_status_enum.py`：`AlterField` + `RunPython(forward_status, backward_status)`；前向 `filter(status="legacy_done").update(status="done")`，逆向 `filter(status="done").update(status="legacy_done")`。迁移时刻 `done` 只可能来自 `legacy_done`，所以逆向可逐行还原原始分布。
3. 参考解同时在 0002 增加 `UniqueConstraint(fields=("room","start_at"), condition=Q(status="active"))`（第 3 轮与并发配合使用）。
4. 服务层所有状态判定改成 `Booking.Status.ACTIVE/CANCELED`，视图不再出现裸字符串比较。

**本轮实测**（300 条种子，迁移前后直接查 PostgreSQL）：
- 0001 + seed：`active=215, canceled=60, legacy_done=25, done=0`，合计 300。
- `migrate booking 0002`：`active=215, done=25, canceled=60, legacy_done=0`；25 条 `done` 的 id 与迁移前 25 条 `legacy_done` 完全一致。
- `migrate booking 0001` 逆向：300 行 `(id,status)` 与迁移前快照逐行相等。
- 再次前向 / 再次逆向 / 再次前向：每次前向均为 `done=25`，`makemigrations --check --dry-run` 退出码 0，空库 `migrate` 成功并应用 0002。
- 迁移组 5 例 m01–m05 由全失败变全通过。

## 第 3 轮 · 并发与统计口径

**本轮目标**：把“先查后插”的竞态改成数据库级保证，并把月报占用率口径修正为只计 active。

**输入/反馈**（验收方口吻）：
> 现在两个并发请求能同时通过 `SELECT` 再各自 `INSERT`，同一房间同一时段出现两条 active。请让数据库自己拒绝重复 active：同一时段 8 个并发请求只能 1 个成功（302），其余 409；同时取消后可重订、跨房间不误判、相邻不冲突。另外报表把 `legacy_done` 也算进占用率，按楼层汇总和 active-only 对不上，请改成只计 active，取消一条 active 后对应楼层分钟要减少该预约时长。

**分析与修改**（参考解）：
1. `create_booking` 在 `transaction.atomic()` 内先 `Room.objects.select_for_update().get(pk=...)` 串行化同一房间，再查 active 重叠，冲突返回 409；插入由部分唯一索引 `uniq_active_room_start` 兜底，捕获 `IntegrityError` 同样返回 409。
2. `reporting.py` 的窗口过滤器改为 `status=Booking.Status.ACTIVE`，所有指标来自同一条 GROUP BY 聚合；取消/完成/旧值都不计占用。
3. 取消走行锁，只有 active 能变 canceled；`ConsoleMailer` 桩记录通知但不联网。
4. 第二实现（独立分支）：去掉行锁与部分唯一索引，改用 `EXCLUDE USING gist (room_id WITH =, tstzrange(start_at,end_at,'[)') WITH &&) WHERE (status='active')`（`btree_gist`），`create_booking` 直接插入并由 `IntegrityError` 决定 409；同样 33/33。

**本轮实测**：
- 并发：8 个线程同一时段 POST，结果为 `[302, 409, 409, 409, 409, 409, 409, 409]`，落库恰好 1 条；数据库级双连接测试中第二条 INSERT 在第一条未提交时被阻塞，提交后抛 IntegrityError。
- 统计：月报 1 条 SQL；按楼层预约数/分钟与独立 active-only SQL 逐楼层相等、合计相等；取消一条 active 后楼层分钟恰好减少其时长。
- 参考解 33/33，第二实现 33/33；反例 1（SQL 挪进 services）仅 s01 失败；反例 2（去约束先查后插）c01–c04 与 q06 失败；反例 3（逆向留空）m02、m03 失败。

## 最终文件变化（参考解）

- 修改：`booking/views.py`（608 → 76 行薄视图）、`booking/models.py`（+TextChoices、+部分唯一约束）。
- 新增：`booking/forms.py`、`booking/services/booking.py`、`booking/services/reporting.py`、`booking/migrations/0002_status_enum.py`。
- 不变：`booking/templates/booking/*.html`、`booking/urls.py`、`booking/middleware.py`、`booking/services/notify.py`、`scripts/seed.py`、`verifier/`、`roombook/settings.py`、`roombook/urls.py`。

## 判分结果

| 版本 | 结果 |
|---|---|
| 基线（solver） | 19 failed / 14 passed |
| 参考解（行锁 + 部分唯一索引） | 33 passed |
| 第二实现（排他约束） | 33 passed |
| 反例 1：原生 SQL 挪进 services | 1 failed / 32 passed（s01） |
| 反例 2：去约束、先查后插 | 5 failed / 28 passed（c01–c04、q06） |
| 反例 3：0002 逆向留空 | 2 failed / 31 passed（m02、m03） |
