# 职工社团活动管理系统

《数据库原理与应用》课程设计作品 · 工会 / 职工社团活动场景的 PC 端后台管理系统。

包含三部分成果：**SQL Server 数据库实施脚本**、**Flask 后端与多页实时系统**、**零依赖单文件前端演示（可直接部署到 GitHub Pages）**。

## 实时系统

登录页、管理后台和职工端共用同一个 Flask 后端和 SQL Server 数据库：

| 页面 | 地址 | 用途 |
| --- | --- | --- |
| 账号登录 | `/login` | 职工号与密码登录，选择职工端或管理端 |
| 管理后台 | `/` | 系统管理员管理全局；社团负责人管理本社团审批、活动和报名名单 |
| 职工端 | `/user` | 登录后报名活动、申请与退出社团、查看我的社团和我的活动 |

核心流程：管理员发布活动后，活动和通知写入数据库；职工登录并报名，`JoinActivity` 实时新增；管理员或该社团负责人刷新活动列表即可看到报名人数，并可打开报名名单查看职工、部门、报名时间和状态。活动状态调整后，职工端列表同步更新。

登录与权限：账号为 6 位数字职工号，初始密码统一为 `000000`，可直接登录，不强制首次改密；用户可自行在 `/change-password` 修改为 8—64 位密码。密码使用带独立盐值的 PBKDF2-SHA256 哈希保存，不保存明文。职工端入口允许所有在职职工登录；管理端入口仅允许系统管理员和社团负责人登录。系统管理员由环境变量 `ADMIN_EMP_IDS` 配置（默认 `100001`，多个账号用逗号分隔）；社团负责人角色根据 `Club.LeaderID` 动态判断。负责人只能查询和操作自己负责社团的申请、活动、报名名单、通知和统计，不能进入职工管理；所有权限均在后端接口校验。

职工端现有五个视图：

- **活动广场**：搜索、按社团类别筛选，查看可报名 / 全部 / 已结束活动并报名。
- **社团广场**：搜索社团，查看负责人、地点、简介、已确认人数和名额，提交入社申请。
- **我的社团**：只显示审批通过的社团，可退出社团；待审批申请在社团广场显示为“待审批”，可直接撤销。
- **我的活动**：只显示已确认报名的活动，包含报名时间、活动状态和签到状态，未来活动优先排列。
- **个人中心**：查看账号与任职信息，修改姓名、性别、出生日期、联系电话和邮箱，并可自行修改登录密码。职工号、部门、入职日期和在职状态由管理员维护；资料与密码接口均使用当前登录身份，不能指定其他职工号。

入社采用“申请后管理员审批”：职工提交后 `JoinClub.JoinStatus` 为 `待确认`，管理员在原有入社审批页通过或拒绝。被拒绝后可重新申请，重新申请会清空上次审批信息。申请与退出均校验身份、社团状态、重复记录和人数上限，并对社团行加事务锁。

活动删除为不可恢复的物理删除：管理端点击“删除”后必须二次确认，弹窗会显示将删除的报名记录数量；确认后在同一个事务中删除关联通知、报名记录和活动本身，任一步失败都会全部回滚。删除后活动列表、看板和职工端“我的活动”同步更新。仅希望暂停活动时，请使用“编辑”将状态改为“已取消”，以保留历史报名和签到记录。

管理端“职工管理”支持按职工号、姓名、部门搜索，按全部 / 在职 / 离职筛选，并可新增或删除职工。新增时校验 6 位数字职工号、姓名、性别、年满 18 周岁、入职日期不晚于今天、手机号与邮箱长度、邮箱格式、职工号及邮箱唯一性。新增成功后即可登录；负责人资格由后续社团负责人设置决定。该功能只创建职工身份与初始登录密码，不创建额外账号体系。

职工删除为不可恢复的物理删除，仅系统管理员可操作，且不能删除当前登录账号。点击“删除”后需二次确认；后端在事务内锁定职工记录并检查社团负责人、入社申请 / 成员、入社审批人、活动负责人、活动报名、通知发送人与接收人关联，存在任一关联时返回冲突提示并保留全部数据，不级联删除业务历史。无关联职工可直接删除，成功后列表、看板与活动职工选项同步刷新。

管理端顶部四个统计卡均可点击查看明细：累计社团数、总职工人数、待审批申请和本月活动。系统管理员查看全系统数据；社团负责人查看自己负责社团的范围，卡片名称相应显示为“负责社团数”和“社团职工数”。

退出或撤销按约定直接删除 `JoinClub` 记录，不保留退出历史；社团负责人不能退出自己的社团。退出社团不会删除该职工的活动报名记录。职工端与报名接口均要求登录，不再允许通过下拉框任意切换职工身份。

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
│   ├── ClubDB.sql           # SQL Server 完整实施脚本（建库/建表/数据/查询/视图/索引/存储过程/触发器）
│   └── UpgradeLogin.sql     # 已有 SQL Server 库的非破坏性登录字段升级
├── app/                     # Flask 后端 + 登录页 / 管理端 / 职工端（对接 SQL Server）
│   ├── app.py
│   ├── requirements.txt
│   ├── static/vendor/       # Bootstrap / FontAwesome / ECharts 本地资源
│   └── templates/
│       ├── login.html       # 登录与自主修改密码
│       ├── index.html       # 管理后台
│       └── user.html        # 职工端四个视图与报名 / 入社交互
├── README.md
└── .gitignore
```

## 技术栈

| 层次 | 选型 |
| --- | --- |
| 数据库 | SQL Server 2012+（T-SQL），6 张表 + 视图 + 非聚集索引 + 存储过程 + 触发器 |
| 后端 | Python 3 + Flask + pymssql / pyodbc（另内置 SQLite 演示模式，无 SQL Server 也能跑） |
| 前端 | HTML5 + 原生 CSS + 原生 JavaScript（Fetch），Bootstrap / FontAwesome / ECharts 本地资源，内联 SVG 图标 |

## 快速开始

### 1. 纯静态演示（零依赖）

直接用浏览器打开 `docs/index.html` 即可。数据来自文件顶部的 `mockData` 对象，所有增删改仅在内存中生效。该文件是独立的静态 Mock 演示，不连接 Flask 或 SQL Server；实时业务请使用 `/login`、`/` 和 `/user` 三个页面。

### 2. Flask 后端 + SQL Server

```bash
cd app
pip install -r requirements.txt

# Windows 集成认证（本机 SQLEXPRESS）
set DB_BACKEND=mssql
set MSSQL_AUTH=windows
set MSSQL_SERVER=localhost\SQLEXPRESS
set MSSQL_DB=ClubDB
set ADMIN_EMP_IDS=100001
set SECRET_KEY=请替换为足够长的随机字符串
python app.py
```

使用 SQL 账号认证时，将 `MSSQL_AUTH` 设为 `sql`，并配置 `MSSQL_SERVER`、`MSSQL_PORT`、`MSSQL_USER`、`MSSQL_PASSWORD` 和 `MSSQL_DB`。

Linux / macOS 下把 `set` 换成 `export`。可选变量：`MSSQL_ODBC_DRIVER`（默认 `ODBC Driver 18 for SQL Server`）、`MSSQL_CHARSET`（默认 `utf8`）、`CORS_ORIGINS`（默认 `*`）、`PORT`（默认 5000）、`FLASK_DEBUG`、`ADMIN_EMP_IDS`（默认 `100001`）、`SECRET_KEY`、`DEFAULT_EMPLOYEE_PASSWORD`（默认 `000000`）。

访问 `http://127.0.0.1:5000/login` 登录；`/` 是管理后台，`/user` 是职工端。旧地址 `/portal` 会自动跳转到登录页。未登录访问受保护页面会跳转到登录页。首次登录使用职工号和默认密码 `000000`，验证成功后直接进入所选页面；需要时可访问 `/change-password` 自行改密。职工端支持按可报名 / 全部 / 已结束切换活动，按活动名、社团名、地点搜索，按社团类别筛选，以及报名确认、重复报名和名额校验。报名接口使用活动行事务锁，避免并发超额报名。

SQLite 演示库仅在 `SQLITE_PATH` 指向的文件不存在时自动初始化；已有 SQLite 演示库会自动补充登录字段，不会删除数据。如需重新生成，请指定一个新的数据库路径，不要直接删除已有数据文件。

已有 SQL Server 数据库请执行非破坏性升级脚本 `db/UpgradeLogin.sql`，它只增加 `PasswordHash` 和 `MustChangePassword` 两列、将改密标记设为 `0`，不重建数据库、不删除业务数据。不要对需要保留数据的正式库直接执行 `db/ClubDB.sql`。

若本机没有 SQL Server，可用演示模式（首次启动自动建 SQLite 测试库 `demo_club.db`）：

```bash
set DB_BACKEND=sqlite
python app.py
```

### 3. 数据库脚本

在 SSMS 中按 `GO` 分批执行 `db/ClubDB.sql`，或用命令行：

```bash
sqlcmd -C -S "localhost\SQLEXPRESS" -E -i db/ClubDB.sql
```

脚本开头会删除并重建 `ClubDB`。如果数据库已经存在且数据需要保留，只执行第 7 步的中文适配视图段。

脚本包含 7 个步骤：建库建表 → 测试数据 → 增删改演示 → 综合查询与统计（LEFT JOIN 重点） → 视图 / 索引 / 存储过程 / 触发器 → 概念模型与物理结构一致性验证 → Flask 中文适配视图。

## API 一览

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/api/auth/login` | 职工号与密码登录，参数 `empId`、`password`、`mode=employee\|admin` |
| GET | `/api/auth/me` | 当前登录账号、角色和负责社团 |
| POST | `/api/auth/logout` | 退出登录并清空 Session |
| POST | `/api/auth/change-password` | 修改密码，参数 `currentPassword`、`newPassword`、`confirmPassword` |
| GET | `/api/admin/options` | 发布 / 编辑活动的社团与职工选项 |
| GET | `/api/admin/employees` | 职工列表，支持 `keyword`、`status` 筛选，返回年龄与在职状态 |
| POST | `/api/admin/employees` | 新增职工身份与初始密码；校验字段、成年年龄、唯一性 |
| DELETE | `/api/admin/employees/<id>` | 系统管理员物理删除职工；禁止删除本人，存在社团、报名、审批或通知关联时返回 409 |
| GET | `/api/admin/activities` | 活动列表，支持 `status`、`keyword` 筛选 |
| POST | `/api/admin/activities` | 发布活动；开放报名时自动写入通知 |
| PUT | `/api/admin/activities/<id>` | 更新活动信息与状态，校验人数下限 |
| DELETE | `/api/admin/activities/<id>` | 删除活动；同一事务内删除其报名记录与关联通知，返回删除数量 |
| GET | `/api/admin/activities/<id>/enrollments` | 活动报名名单与签到状态 |
| GET | `/api/dashboard` | 当前角色范围内的四项统计 |
| GET | `/api/admin/dashboard/<kind>` | 统计明细，`kind=clubs\|employees\|pending\|activities` |
| GET | `/api/applications` | 入社申请列表，支持 `status`、`keyword` 筛选 |
| POST | `/api/approve` | 审批（同意 / 拒绝），乐观并发控制 + 自动发送审批结果通知 |
| GET | `/api/stats` | 各社团人数分布与活动次数 |
| GET | `/api/notices` | 通知列表 |
| GET / PUT | `/api/user/profile` | 读取当前职工资料 / 修改本人姓名、性别、出生日期、电话和邮箱；校验成年年龄、字段长度、邮箱格式与唯一性 |
| GET | `/api/user/activities` | 用户活动列表，支持 `view=open\|all\|ended`、`keyword`、`type` |
| POST | `/api/user/enroll` | 活动报名，参数 `actId`；未选身份返回 401，重复 / 截止 / 满员分别返回冲突提示 |
| GET | `/api/user/clubs` | 社团广场，支持 `keyword`、`type` 筛选，并返回当前身份的成员状态 |
| POST | `/api/user/clubs/<id>/apply` | 提交入社申请；校验离职、解散、重复、满员和负责人身份 |
| DELETE | `/api/user/clubs/<id>` | 退出社团或撤销申请，直接删除 `JoinClub` 记录 |
| GET | `/api/user/clubs/mine` | 当前职工已审批加入的社团 |
| GET | `/api/user/activities/mine` | 当前职工已确认报名的活动与签到状态 |

所有 SQL 均使用参数化查询，输出字段经前端转义后渲染。

## 数据库设计要点

- 6 张表：`Employee`、`Club`、`JoinClub`、`Activity`、`JoinActivity`、`Notice`，全部满足第三范式。
- `Employee.PasswordHash` 保存 PBKDF2-SHA256 密码哈希，`MustChangePassword` 保留为兼容字段并统一为 `0`，不阻止首次登录；角色不冗余落库，由 `ADMIN_EMP_IDS` 和 `Club.LeaderID` 推导。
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
