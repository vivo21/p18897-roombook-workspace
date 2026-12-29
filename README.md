# RoomBook 会议室预约 · 重构迁移题包（做题者工作区）

> ClawHunt 18897 原签约题包：共享会议室预约系统从 608 行函数视图 + 原生 SQL + 字符串状态迁到 Django 5.1 服务层 + ORM + TextChoices（含可逆 0002 数据迁移与数据库级并发冲突保证），verifier 5 文件 33 例。

本仓库是**做题者工作区**，只包含初始工程（基线）、题面、3 轮参考轨迹、种子脚本与 33 例 verifier；**不含参考解、第二实现或反例答案**。参考补丁、第二实现、证据与独立复核在单独的 solution 判分包仓库。

## 目录

```
TASK.md                    题目说明（环境、HTTP 契约、验收要求、基线缺陷、判分）
trajectory.md              3 轮参考求解轨迹（合成，含实测数字）
SOURCES.md                 来源与授权、第三方依赖许可证
requirements.txt           锁定依赖（Django 5.1.15 / psycopg 3.3.11 / pytest 9.2.0）
LICENSE                    原创代码与题面授权
manage.py                  Django 入口
roombook/                  Django project（settings/urls/wsgi/asgi）
booking/                   Django app（基线：函数视图 + 原生 SQL + 字符串状态）
  models.py                Floor/Room/Employee/Booking（status 为 CharField，无 choices）
  views.py                 608 行函数视图（基线缺陷 D1–D8）
  urls.py / middleware.py / services/notify.py / templates/ / migrations/0001_initial.py
scripts/seed.py            确定性种子（SEED=20261224，2 楼层/18 会议室/40 员工/300 预约，25 条 legacy_done）
verifier/                  5 个测试文件 33 例 + conftest/support/prepare_db/run.sh
vendor/wheels/             离线依赖轮子（cp313 win_amd64）+ 许可证
MANIFEST.sha256            本仓库受控文件哈希
```

初始工程共 **16 个 Python 源文件**（含包 `__init__.py` 与 `scripts/seed.py`）。参考解为 **20 个 Python 源文件**（基线 16 个 + `booking/forms.py`、`booking/services/booking.py`、`booking/services/reporting.py`、`booking/migrations/0002_status_enum.py`）。

## 运行

```bash
python -m venv .venv
.venv/Scripts/python -m pip install --no-index --find-links vendor/wheels -r requirements.txt
export ROOMBOOK_DB_NAME=roombook
createdb -h 127.0.0.1 -p 5433 -U postgres roombook
python manage.py migrate
python scripts/seed.py
python manage.py runserver 0.0.0.0:8090
```

判分（Git Bash）：

```bash
PYTHON=/path/to/.venv/Scripts/python bash verifier/run.sh
```

基线预期：`19 failed, 14 passed`（行为等价 12 例通过，c05 与 q04 通过，其余全失败）。

## 分支与交付

- 本仓库默认分支 `solver`：纯基线工作区，无任何答案分支或答案文件。
- 参考解 / 第二实现 / 反例与全部证据见 `vivo21/p18897-roombook-solution`。
- 固定 commit 与证据路径见 solution 仓 `README.md`、`EVIDENCE.md` 与消息回复。
