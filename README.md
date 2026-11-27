# 职工社团活动管理系统

> 《数据库原理与应用》课程设计作品 · 工会 / 职工社团活动管理场景
>
> SQL Server 2012+ · Flask · 原生 HTML / CSS / JavaScript

一套可直接运行的职工社团活动管理系统：统一账号登录，区分**系统管理员、社团负责人、普通职工**三类角色，覆盖活动发布与报名、取消报名与考勤、社团申请与审批、职工管理等完整业务闭环。

仓库同时包含三部分成果：

- `db/`：SQL Server 完整实施脚本（建库、测试数据、查询、视图、索引、存储过程、触发器）
- `app/`：Flask 后端 + 登录页 / 管理后台 / 职工端（对接 SQL Server，也可用 SQLite 演示）
- `docs/`：静态演示页面（ECharts 本地引用，无需外网），可直接部署到 GitHub Pages

## 功能概览

- **统一登录与权限**：6 位职工号 + 密码登录；系统管理员管理全局，社团负责人只能管理自己负责的社团。
- **活动全流程**：发布活动 → 职工报名 → 截止前取消 → 负责人维护签到 / 请假 → 删除活动。名额按“已确认”实时统计，取消后立即释放。
- **社团全流程**：管理员新增社团 → 职工申请 / 撤销 → 负责人审批 → 退出社团 → 管理员完整删除。
- **职工管理**：按条件筛选、新增职工身份、在关联检查通过后物理删除。
- **数据看板**：累计社团数、总职工人数、待审批申请、本月活动四项统计均可下钻；ECharts 展示社团人数与活动次数。
- **个人中心**：查看账号与任职信息，修改本人资料和登录密码。
- **双数据后端**：正式环境使用 SQL Server；没有 SQL Server 时可用 SQLite 演示模式一键启动。
- **安全与一致性**：参数化 SQL、PBKDF2-SHA256 密码哈希、后端逐接口权限校验、事务锁、级联清理与回滚。

## 页面与账号

| 页面 | 地址 | 用途 |
| --- | --- | --- |
| 账号登录 | `/login` | 职工号与密码登录，选择职工端或管理端 |
| 管理后台 | `/` | 系统管理员管理全局；社团负责人管理本社团审批、活动、报名名单和考勤 |
| 职工端 | `/user` | 报名活动、取消报名、申请 / 退出社团、查看我的社团和我的活动、维护个人资料 |
| 修改密码 | `/change-password` | 登录后修改本人密码 |

演示库内置账号（初始密码均为 `000000`）：

| 职工号 | 角色 | 说明 |
| --- | --- | --- |
| `100001` | 系统管理员 | `ADMIN_EMP_IDS` 默认值，同时是志愿者服务队负责人 |
| `100007` | 社团负责人 | 篮球社负责人，只能管理篮球社事务 |
| `100008` | 普通职工 | 职工端普通账号 |

> 正式库请通过 `ADMIN_EMP_IDS` 指定管理员职工号，并提醒职工首次登录后修改初始密码。

## 界面预览

以下截图来自 `docs/` 下的静态 Mock 演示，用于展示看板与活动管理的视觉结构；Flask 实时系统使用同一套业务字段和交互。

| 工作台 | 活动看板 |
| --- | --- |
| ![工作台](docs/preview/workspace.png) | ![活动看板](docs/preview/activities.png) |

更多截图见 [`docs/preview/`](docs/preview)。

## 快速开始

### 环境要求

- Python 3.10+
- SQL Server 2012+（可选；不使用 SQL Server 时走 SQLite 演示模式）
- Windows 集成认证需安装 **ODBC Driver 18 for SQL Server**；SQL 账号认证可使用 `pymssql`

安装依赖：

```bash
cd app
pip install -r requirements.txt
```

### 方式一：SQL Server（正式运行）

```bat
set DB_BACKEND=mssql
set MSSQL_AUTH=windows
set MSSQL_SERVER=localhost\SQLEXPRESS
set MSSQL_DB=ClubDB
set ADMIN_EMP_IDS=100001
set SECRET_KEY=请替换为足够长的随机字符串
python app.py
```

使用 SQL 账号认证时，将 `MSSQL_AUTH` 设为 `sql`，并配置 `MSSQL_SERVER`、`MSSQL_PORT`、`MSSQL_USER`、`MSSQL_PASSWORD`、`MSSQL_DB`。Linux / macOS 下把 `set` 换成 `export`。

可选环境变量：`MSSQL_ODBC_DRIVER`（默认 `ODBC Driver 18 for SQL Server`）、`MSSQL_CHARSET`、`CORS_ORIGINS`、`PORT`（默认 `5000`）、`FLASK_DEBUG`、`ADMIN_EMP_IDS`、`SECRET_KEY`、`DEFAULT_EMPLOYEE_PASSWORD`（默认 `000000`）。

### 方式二：SQLite 演示（无需安装数据库）

```bash
set DB_BACKEND=sqlite
python app.py
```

首次启动会自动创建 `demo_club.db` 并填充演示数据。SQLite 演示库仅在文件不存在时初始化；已有文件只会补充登录字段，不会删除数据。需要重新生成时请指定新的 `SQLITE_PATH`，不要直接删除已有数据文件。

### 访问系统

启动后访问 `http://127.0.0.1:5000/login`。`/` 是管理后台，`/user` 是职工端，旧地址 `/portal` 会自动跳转到登录页。未登录访问受保护页面会跳转到登录页。

### 初始化 / 升级数据库

- 新库：在 SSMS 中按 `GO` 分批执行 `db/ClubDB.sql`，或使用 `sqlcmd -C -S "localhost\SQLEXPRESS" -E -i db/ClubDB.sql`。**脚本开头会删除并重建 `ClubDB`。**
- 已有库：只执行非破坏性升级脚本 `db/UpgradeLogin.sql`。它仅增加 `PasswordHash` 和 `MustChangePassword` 两列，不重建数据库、不删除业务数据。
- **不要**对需要保留数据的正式库直接执行 `db/ClubDB.sql`。

## 项目结构

```
.
├── docs/                    # GitHub Pages 站点根目录
│   ├── index.html           # 单文件静态演示（HTML + CSS + 原生 JS）
│   ├── vendor/
│   │   └── echarts.min.js   # 本地 ECharts 5.4.3
│   └── preview/             # 静态演示截图
├── db/
│   ├── ClubDB.sql           # SQL Server 完整实施脚本
│   └── UpgradeLogin.sql     # 已有 SQL Server 库的非破坏性登录字段升级
├── app/
│   ├── app.py               # Flask 后端、权限校验、业务接口
│   ├── requirements.txt
│   ├── static/vendor/       # Bootstrap / FontAwesome / ECharts 本地资源
│   └── templates/
│       ├── login.html       # 登录与自主修改密码
│       ├── index.html       # 管理后台
│       └── user.html        # 职工端五个视图与报名 / 入社交互
├── README.md
└── .gitignore
```

## 业务规则

### 活动报名与考勤

- 活动状态为“报名中”且未到 `EnrollDeadline` 时可报名；名额只统计 `已确认` 报名，接口使用活动行事务锁，避免并发超额。
- 职工可在截止前取消报名，记录改为 `已取消`，签到字段同时清空，名额立即释放；截止前可重新报名。
- 已签到、已拒绝或活动已不在报名阶段时不能取消报名。
- 管理端报名名单只保留“待确认 / 已确认”，已取消记录不显示。
- 负责人或系统管理员可对已确认报名执行“签到 / 请假 / 重置”：签到写入签到时间，请假或重置清空签到时间。
- 签到、取消报名、报名和删除活动都会对活动行加事务锁，避免并发状态冲突。

### 社团与入社

- 职工提交申请后 `JoinClub.JoinStatus` 为 `待确认`；负责人审批通过 / 拒绝，被拒绝后可重新申请。
- 社团成员数按“已确认社员 + 负责人”统计：负责人无需申请入社，“我的社团”直接包含本人负责的社团；负责人同时具有已确认入社记录时只计一次。
- 申请、审批与退出校验身份、社团状态、重复记录和人数上限（负责人占用一个名额），并对社团行加事务锁；社团负责人不能退出自己的社团。
- 社团删除为完整物理删除：按通知 → 报名 → 活动 → 成员申请 → 社团的顺序在同一事务内清理，任一步失败全部回滚。

### 删除操作

- 活动删除为不可恢复的物理删除，确认框会显示将删除的报名记录数量；同一事务内删除关联通知、报名记录和活动本身。仅暂停活动请将状态改为“已取消”。
- 职工删除仅系统管理员可操作，且不能删除当前登录账号；存在社团、报名、审批或通知关联时返回 409 并保留全部数据。
- 退出或撤销入社直接删除 `JoinClub` 记录，不保留退出历史；退出社团不会删除该职工的活动报名记录。

## API 一览

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/api/auth/login` | 职工号与密码登录，参数 `empId`、`password`、`mode=employee\|admin` |
| GET | `/api/auth/me` | 当前登录账号、角色和负责社团 |
| POST | `/api/auth/logout` | 退出登录并清空 Session |
| POST | `/api/auth/change-password` | 修改密码，参数 `currentPassword`、`newPassword`、`confirmPassword` |
| GET | `/api/admin/options` | 发布 / 编辑活动的社团与职工选项 |
| GET | `/api/admin/clubs` | 系统管理员社团列表，支持 `keyword`、`status`、`type` 筛选，返回关联记录数量 |
| POST | `/api/admin/clubs` | 系统管理员新增社团；校验编号、名称、负责人、日期和人数上限 |
| DELETE | `/api/admin/clubs/<id>` | 系统管理员完整删除社团；事务内清理成员申请、活动、报名和通知 |
| GET | `/api/admin/employees` | 职工列表，支持 `keyword`、`status` 筛选，返回年龄与在职状态 |
| POST | `/api/admin/employees` | 新增职工身份与初始密码；校验字段、成年年龄、唯一性 |
| DELETE | `/api/admin/employees/<id>` | 物理删除职工；禁止删除本人，存在关联时返回 409 |
| GET | `/api/admin/activities` | 活动列表，支持 `status`、`keyword` 筛选 |
| POST | `/api/admin/activities` | 发布活动；事务内分配唯一编号，报名中通知自动去重 |
| PUT | `/api/admin/activities/<id>` | 更新活动信息与状态，校验人数下限 |
| DELETE | `/api/admin/activities/<id>` | 删除活动；同一事务内删除其报名记录与关联通知 |
| GET | `/api/admin/activities/<id>/enrollments` | 报名名单与签到状态，仅含待确认和已确认记录 |
| PUT | `/api/admin/activities/<id>/enrollments/<emp_id>` | 维护已确认报名考勤，参数 `attendStatus`（`已签到\|请假\|未签到`） |
| GET | `/api/dashboard` | 当前角色范围内的四项统计 |
| GET | `/api/admin/dashboard/<kind>` | 统计明细，`kind=clubs\|employees\|pending\|activities` |
| GET | `/api/applications` | 入社申请列表，支持 `status`、`keyword` 筛选 |
| POST | `/api/approve` | 审批（同意 / 拒绝），乐观并发控制 + 自动发送审批结果通知 |
| GET | `/api/stats` | 各社团成员人数（含负责人）与活动次数 |
| GET | `/api/notices` | 通知列表 |
| GET / PUT | `/api/user/profile` | 读取本人资料 / 修改姓名、性别、出生日期、电话和邮箱 |
| GET | `/api/user/activities` | 用户活动列表，支持 `view=open\|all\|ended`、`keyword`、`type` |
| POST | `/api/user/enroll` | 活动报名，参数 `actId`；重复 / 截止 / 满员分别返回冲突提示 |
| DELETE | `/api/user/enrollments/<act_id>` | 截止前取消本人报名；记录置为 `已取消` 并释放名额 |
| GET | `/api/user/clubs` | 社团广场，支持 `keyword`、`type` 筛选，并返回当前身份的成员状态 |
| POST | `/api/user/clubs/<id>/apply` | 提交入社申请；校验离职、解散、重复、满员和负责人身份 |
| DELETE | `/api/user/clubs/<id>` | 退出社团或撤销申请，直接删除 `JoinClub` 记录 |
| GET | `/api/user/clubs/mine` | 当前职工已加入的社团，以及本人负责的社团 |
| GET | `/api/user/activities/mine` | 当前职工已确认报名的活动、签到状态与 `canCancel` |

所有 SQL 均使用参数化查询，输出字段经归一化与前端转义后渲染。

## 数据库设计要点

- 6 张表：`Employee`、`Club`、`JoinClub`、`Activity`、`JoinActivity`、`Notice`，全部满足第三范式。
- `Employee.PasswordHash` 保存 PBKDF2-SHA256 密码哈希，`MustChangePassword` 保留为兼容字段并统一为 `0`，不阻止首次登录；角色不冗余落库，由 `ADMIN_EMP_IDS` 和 `Club.LeaderID` 推导。
- 活动表只存 `ClubID` 外键，不存社团名称，避免传递依赖导致的更新异常。
- `JoinClub` 采用组合主键 `(EmpID, ClubID)`，从数据库层面杜绝重复入社；`JoinStatus` 三态（待确认 / 已确认 / 已拒绝）支撑审批闭环。
- `JoinActivity` 采用组合主键 `(EmpID, ActID)`，用 `JAStatus` 保留“已取消”历史，签到时间与签到状态保持一致。
- 年龄不落库，由出生日期派生为计算列；已报名人数不落库，由明细表统计得出。
- 名额上限属于跨行规则，无法用 CHECK 表达，由存储过程和接口在事务中校验。
- 触发器 `trg_AfterInsertActivity` 基于 `inserted` 伪表做集合式插入，实现“发布活动即自动通知”；应用层识别触发器标题，避免重复通知。
- SQL Server 使用事务级应用锁分配活动编号，SQLite 使用写事务锁，避免并发发布读到相同最大值。

## 部署

### GitHub Pages（静态演示）

静态版入口是 `docs/index.html`，图表库取自同目录 `vendor/echarts.min.js`；页面数据来自文件内的 Mock 对象，所有增删改仅保存在浏览器内存中，不连接 Flask 或 SQL Server。首次发布需在仓库中开启一次 Pages：

1. 打开仓库 `Settings → Pages`。
2. `Source` 选择 `Deploy from a branch`，Branch 选择 `main`，目录选择 `/docs`，保存。
3. 约 1 分钟后访问 `https://framerer.github.io/club-activity-system/`。

> ECharts 已放在 `docs/vendor/` 下本地引用，打开静态演示不需要外网；Flask 实时系统同样使用本地静态资源。

### 生产运行

Flask 内置服务器只适合开发调试。生产环境请使用 WSGI 服务器（如 waitress / gunicorn）并置于反向代理之后，同时设置强随机 `SECRET_KEY`、关闭 `FLASK_DEBUG`、限制 `CORS_ORIGINS`，并为数据库账号授予最小权限。

## 安全说明

- 所有 SQL 使用参数化查询，不拼接用户输入。
- 密码只保存 PBKDF2-SHA256 哈希，不保存明文；初始密码 `000000` 仅用于演示，正式使用前应要求职工修改。
- 权限在后端逐接口校验：职工端只能操作本人数据；负责人只能管理自己负责的社团；职工管理仅系统管理员可用。
- `.env`、本地数据库文件、日志和编辑器配置已加入 `.gitignore`，请勿提交真实数据库密码或密钥。

## License

仅用于课程学习与教学演示。