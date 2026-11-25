# 职工社团活动管理系统

《数据库原理与应用》课程设计作品 · 工会 / 职工社团活动场景的 PC 端后台管理系统。

包含三部分成果：**SQL Server 数据库实施脚本**、**Flask 后端接口 + 管理界面**、**零依赖单文件前端演示（可直接部署到 GitHub Pages）**。

## 在线演示

纯静态版本（Mock 数据，无需后端）：部署 GitHub Pages 后访问 `https://<你的用户名>.github.io/<仓库名>/`

| 页面 | 说明 |
| --- | --- |
| 工作台 | 4 张统计卡、进行中活动列表、待我处理、部门参与分布、快捷入口 |
| 社团管理 | 搜索 / 状态筛选 / 导出、新增与编辑弹窗、删除二次确认 |
| 活动看板 | 3 列卡片流、类别与状态胶囊、报名进度、活动详情与名单 |
| 数据统计 | 各社团人数环形图、各社团活动次数柱状图、时间范围切换 |

界面预览图见 [`docs/preview/`](docs/preview)。

## 目录结构

```
.
├── docs/                    # GitHub Pages 站点根目录
│   ├── index.html           # 单文件前端演示（HTML + CSS + 原生 JS + ECharts 5.5.0）
│   └── preview/             # 1440×900 实测截图
├── db/
│   └── ClubDB.sql           # SQL Server 完整实施脚本（建库/建表/数据/查询/视图/索引/存储过程/触发器）
├── app/                     # Flask 后端 + 管理界面（对接 SQL Server）
│   ├── app.py
│   ├── requirements.txt
│   └── templates/index.html
├── README.md
└── .gitignore
```

## 技术栈

| 层次 | 选型 |
| --- | --- |
| 数据库 | SQL Server 2012+（T-SQL），6 张表 + 视图 + 非聚集索引 + 存储过程 + 触发器 |
| 后端 | Python 3 + Flask + pymssql（另内置 SQLite 演示模式，无 SQL Server 也能跑） |
| 前端 | HTML5 + 原生 CSS + 原生 JavaScript（Fetch），ECharts 5.5.0 CDN，内联 SVG 图标 |

## 快速开始

### 1. 纯静态演示（零依赖）

直接用浏览器打开 `docs/index.html` 即可。数据来自文件顶部的 `mockData` 对象，所有增删改仅在内存中生效。

### 2. Flask 后端 + SQL Server

```bash
cd app
pip install -r requirements.txt

# 先执行 db/ClubDB.sql 建库建表，再配置连接信息（Windows 示例）
set DB_BACKEND=mssql
set MSSQL_SERVER=127.0.0.1
set MSSQL_PORT=1433
set MSSQL_USER=sa
set MSSQL_PASSWORD=你的密码
set MSSQL_DB=ClubDB
python app.py
```

Linux / macOS 下把 `set` 换成 `export`。可选变量：`MSSQL_CHARSET`（默认 `utf8`）、`CORS_ORIGINS`（默认 `*`）、`PORT`（默认 5000）、`FLASK_DEBUG`。

访问 `http://127.0.0.1:5000`。

若本机没有 SQL Server，可用演示模式（首次启动自动建 SQLite 测试库 `demo_club.db`）：

```bash
set DB_BACKEND=sqlite
python app.py
```

### 3. 数据库脚本

在 SSMS 中按 `GO` 分批执行 `db/ClubDB.sql`，或用命令行：

```bash
sqlcmd -S localhost -U sa -P 你的密码 -i db/ClubDB.sql
```

脚本包含 6 个步骤：建库建表 → 测试数据 → 增删改演示 → 综合查询与统计（LEFT JOIN 重点） → 视图 / 索引 / 存储过程 / 触发器 → 概念模型与物理结构一致性验证。

## API 一览

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/dashboard` | 看板统计（社团数、职工数、待审批数、本月活动场次） |
| GET | `/api/applications` | 入社申请列表，支持 `status`、`keyword` 筛选 |
| POST | `/api/approve` | 审批（同意 / 拒绝），乐观并发控制 + 自动发送审批结果通知 |
| GET | `/api/stats` | 各社团人数分布与活动次数 |
| GET | `/api/notices` | 通知列表 |

所有 SQL 均使用参数化查询，输出字段经前端转义后渲染。

## 数据库设计要点

- 6 张表：`Employee`、`Club`、`JoinClub`、`Activity`、`JoinActivity`、`Notice`，全部满足第三范式。
- 活动表只存 `ClubID` 外键，不存社团名称，避免传递依赖导致的更新异常。
- `JoinClub` 采用组合主键 `(EmpID, ClubID)`，从数据库层面杜绝重复报名；`JoinStatus` 三态（待确认 / 已确认 / 已拒绝）支撑审批闭环。
- 年龄不落库，由出生日期派生为计算列；已报名人数不落库，由明细表统计得出。
- 名额上限属于跨行规则，无法用 CHECK 表达，改由存储过程 `proc_ApplyJoinClub` 在事务中校验。
- 触发器 `trg_AfterInsertActivity` 基于 `inserted` 伪表做集合式插入，实现「发布活动即自动通知」。

## 部署到 GitHub Pages

1. 仓库 `Settings → Pages → Source` 选择 `Deploy from a branch`。
2. Branch 选 `main`，目录选 `/docs`，保存。
3. 约 1 分钟后访问 `https://<你的用户名>.github.io/<仓库名>/`。

## License

仅用于课程学习与教学演示。
