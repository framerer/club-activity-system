/* =====================================================================================
   职工社团活动管理系统 —— SQL Server 数据库实施脚本
   -------------------------------------------------------------------------------------
   适用版本：SQL Server 2012 及以上（未使用 CREATE OR ALTER，兼容性好）
   设计说明：
     1. 全部含中文的列统一使用 NVARCHAR，字符串字面量统一加 N 前缀，
        避免因数据库排序规则（Collation）非 Chinese_PRC 而产生乱码。
     2. 建表顺序遵循"先主表、后从表"的参照依赖：
        Employee → Club → JoinClub → Activity → JoinActivity → Notice
     3. 年龄不落库，由出生日期派生为计算列；"已报名人数"不落库，由明细表统计得出，
        以消除更新异常，保证全部关系模式达到第三范式。
   执行方式：SSMS 中逐段（按 GO 分批）执行，或 sqlcmd -i ClubDB.sql
   ===================================================================================== */

USE master;
GO

/* 若已存在同名数据库，先分离连接再删除，便于反复调试（正式环境请谨慎使用） */
IF DB_ID(N'ClubDB') IS NOT NULL
BEGIN
    ALTER DATABASE ClubDB SET SINGLE_USER WITH ROLLBACK IMMEDIATE;
    DROP DATABASE ClubDB;
END
GO

/* ------------------------------------------------------------------
   1.1 创建数据库
   ------------------------------------------------------------------ */
CREATE DATABASE ClubDB;
GO

/* 如需指定存放路径与初始大小，可改用下面的写法（路径按实际机器修改）：
CREATE DATABASE ClubDB
ON  PRIMARY ( NAME = N'ClubDB_Data', FILENAME = N'D:\SQLDATA\ClubDB_Data.mdf',
              SIZE = 8MB, MAXSIZE = UNLIMITED, FILEGROWTH = 10% )
LOG ON        ( NAME = N'ClubDB_Log',  FILENAME = N'D:\SQLDATA\ClubDB_Log.ldf',
              SIZE = 5MB, FILEGROWTH = 10% );
GO
*/

USE ClubDB;
GO

/* ===================================================================================
   第 1 步：建表（6 张表）
   =================================================================================== */

/* ------------------------------------------------------------------
   表 1：职工表 Employee —— 全库的主表，被 5 张表引用，必须最先创建
   ------------------------------------------------------------------ */
CREATE TABLE Employee
(
    EmpID           CHAR(6)       NOT NULL,             -- 职工号，主键，如 100001
    EName           NVARCHAR(20)  NOT NULL,             -- 姓名
    EGender         CHAR(2)       NOT NULL
                  CONSTRAINT DF_Employee_Gender   DEFAULT (N'男'),
    EBirthDate      DATE          NOT NULL,             -- 出生日期（真实存储项）
    EAge            AS (DATEDIFF(YEAR, EBirthDate, GETDATE())),  -- 年龄：计算列，不占存储空间
    EDept           NVARCHAR(30)  NULL,                 -- 部门
    EPhone          VARCHAR(20)   NULL,                 -- 联系电话
    EEmail          VARCHAR(50)   NULL,                 -- 电子邮箱
    HireDate        DATE          NULL
                  CONSTRAINT DF_Employee_Hire     DEFAULT (CONVERT(DATE, GETDATE())),
    EEmployStatus   NVARCHAR(10)  NOT NULL
                  CONSTRAINT DF_Employee_Status    DEFAULT (N'在职'),
    PasswordHash     VARCHAR(255) NULL,                 -- PBKDF2 密码哈希；NULL 表示尚未首次登录
    MustChangePassword BIT NOT NULL
                  CONSTRAINT DF_Employee_MustChangePassword DEFAULT (0),

    /* 约束定义 */
    CONSTRAINT PK_Employee          PRIMARY KEY (EmpID),
    /* 年龄必须大于 18 周岁：等价于出生日期不晚于"当前日期减 18 年"。
       注意：含 GETDATE() 的 CHECK 约束是非确定性的，只在 INSERT/UPDATE 时校验一次，
       不会随时间推移自动重新检查历史记录，这是 SQL Server 的固有行为。 */
    CONSTRAINT CK_Employee_Age18    CHECK (EBirthDate <= DATEADD(YEAR, -18, GETDATE())),
    CONSTRAINT CK_Employee_Gender   CHECK (EGender IN (N'男', N'女')),
    CONSTRAINT CK_Employee_Status   CHECK (EEmployStatus IN (N'在职', N'离职'))
);
GO

/* 邮箱唯一：SQL Server 的 UNIQUE 约束只允许存在"一个" NULL，
   多个不填邮箱的职工会被判为冲突，因此这里改用"筛选唯一索引"，只对非空值做唯一性校验。 */
CREATE UNIQUE INDEX UQ_Employee_Email
    ON Employee (EEmail)
    WHERE EEmail IS NOT NULL;
GO

/* ------------------------------------------------------------------
   表 2：社团表 Club —— 引用 Employee（负责人编号）
   ------------------------------------------------------------------
   【概念 → 逻辑的落地说明】
   E-R 图中"职工 —1:n— 负责 —1:n— 社团"是一个一对多联系：
   一名职工可以负责多个社团，一个社团只有一名负责人。
   按 1:n 联系的转换规则，应把"1 端"（职工）的主键复制到"n 端"
   （社团）的关系模式中作为外键，联系本身不需要单独建表。
   因此需求描述里社团的"负责人"属性，在概念模型中是"负责"联系，
   在物理表中就是下面的 LeaderID 列 + FK_Club_Leader 约束。
   三者必须一一对应，否则报告与代码会前后不一致。
   ------------------------------------------------------------------ */
CREATE TABLE Club
(
    ClubID      CHAR(4)        NOT NULL,                -- 社团编号，如 C001
    ClubName    NVARCHAR(30)   NOT NULL,                -- 社团名称，全库唯一
    ClubType    NVARCHAR(10)   NOT NULL,                -- 社团类别
    LeaderID    CHAR(6)        NOT NULL,                -- 负责人编号（"负责"联系落地为外键，非空：社团必须有人负责）
    ClubPlace   NVARCHAR(50)   NULL,                    -- 常驻活动地点
    FoundDate   DATE           NOT NULL,                -- 成立日期
    MaxMembers  INT            NOT NULL,                -- 人数上限（审批时校验）
    ClubDesc    NVARCHAR(200)  NULL,                    -- 社团简介
    ClubStatus  NVARCHAR(10)   NOT NULL
                CONSTRAINT DF_Club_Status DEFAULT (N'正常'),

    CONSTRAINT PK_Club            PRIMARY KEY (ClubID),
    CONSTRAINT UQ_Club_Name       UNIQUE (ClubName),
    /* 外键：负责人必须是已存在的职工。默认 NO ACTION，
       即"该职工仍是某社团负责人时，不允许删除该职工记录"。 */
    CONSTRAINT FK_Club_Leader     FOREIGN KEY (LeaderID) REFERENCES Employee (EmpID),
    CONSTRAINT CK_Club_Type       CHECK (ClubType IN (N'体育类', N'文艺类', N'学术类', N'公益类', N'其他')),
    CONSTRAINT CK_Club_MaxMembers CHECK (MaxMembers > 0 AND MaxMembers <= 200),
    CONSTRAINT CK_Club_Status     CHECK (ClubStatus IN (N'正常', N'解散'))
);
GO

/* ------------------------------------------------------------------
   表 3：参加表 JoinClub —— 职工与社团的多对多联系，含审批状态
   ------------------------------------------------------------------ */
CREATE TABLE JoinClub
(
    EmpID        CHAR(6)       NOT NULL,                -- 职工号（主键之一 + 外键）
    ClubID       CHAR(4)       NOT NULL,                -- 社团编号（主键之一 + 外键）
    JoinDate     DATETIME      NOT NULL
                 CONSTRAINT DF_JoinClub_Date  DEFAULT (GETDATE()),
    JoinStatus   NVARCHAR(10)  NOT NULL
                 CONSTRAINT DF_JoinClub_Stat  DEFAULT (N'待确认'),
    AuditorID    CHAR(6)       NULL,                    -- 审批人编号（社团负责人）
    AuditTime    DATETIME      NULL,                    -- 审批时间
    AuditRemark  NVARCHAR(100) NULL,                    -- 审批意见

    /* 组合主键：保证"同一职工对同一社团只能有一条申请记录"，
       从数据库层面杜绝重复报名，无需在应用层做去重。 */
    CONSTRAINT PK_JoinClub        PRIMARY KEY (EmpID, ClubID),
    CONSTRAINT FK_JoinClub_Emp    FOREIGN KEY (EmpID)     REFERENCES Employee (EmpID),
    CONSTRAINT FK_JoinClub_Club   FOREIGN KEY (ClubID)    REFERENCES Club     (ClubID),
    CONSTRAINT FK_JoinClub_Audit  FOREIGN KEY (AuditorID) REFERENCES Employee (EmpID),
    CONSTRAINT CK_JoinClub_Status CHECK (JoinStatus IN (N'待确认', N'已确认', N'已拒绝')),
    /* 业务规则：审批一旦结束（状态不再是"待确认"），必须留下审批人，实现责任可追溯 */
    CONSTRAINT CK_JoinClub_Audit  CHECK (JoinStatus = N'待确认' OR AuditorID IS NOT NULL)
);
GO

/* ------------------------------------------------------------------
   表 4：活动表 Activity —— 只存社团编号，不存社团名称（消除冗余）
   ------------------------------------------------------------------
   【概念 → 逻辑的落地说明】
   需求描述中活动带有"社团""负责人"两个属性，在 E-R 图中它们被
   抽象为"社团 —1:n— 举办 —1:n— 活动"联系，因此属性从活动实体中
   移出（这是消除传递依赖的必要步骤）。但联系必须在物理层落地，
   否则就查不出"这场活动是哪个社团、由谁组织"。落地方式：
     · ClubID   —— 举办联系的外键，FK_Activity_Club，NOT NULL；
     · LeaderID —— 该活动的执行人（可空，为空时沿用所属社团负责人）。
   两者共同保证概念设计与物理结构的信息量完全等价。
   ------------------------------------------------------------------ */
CREATE TABLE Activity
(
    ActID          CHAR(6)       NOT NULL,               -- 活动编号，如 A00001
    ActName        NVARCHAR(50)  NOT NULL,               -- 活动名称
    ClubID         CHAR(4)       NOT NULL,               -- 社团编号（"举办"联系落地为外键，代替"社团名称"）
    LeaderID       CHAR(6)       NULL,                   -- 活动执行人编号（外键，可空则沿用社团负责人）
    ActPlace       NVARCHAR(50)  NULL,                   -- 活动地点
    ActTime        DATETIME      NOT NULL,               -- 活动时间
    EnrollDeadline DATETIME      NULL,                   -- 报名截止时间
    MaxNum         INT           NULL,                   -- 人数限额（原"人数"字段改为限额）
    ActStatus      NVARCHAR(10)  NOT NULL
                   CONSTRAINT DF_Activity_Status DEFAULT (N'报名中'),
    ActDesc        NVARCHAR(200) NULL,                   -- 活动说明

    CONSTRAINT PK_Activity          PRIMARY KEY (ActID),
    CONSTRAINT FK_Activity_Club     FOREIGN KEY (ClubID)   REFERENCES Club     (ClubID),
    CONSTRAINT FK_Activity_Leader   FOREIGN KEY (LeaderID) REFERENCES Employee (EmpID),
    CONSTRAINT CK_Activity_Status   CHECK (ActStatus IN (N'报名中', N'进行中', N'已结束', N'已取消')),
    CONSTRAINT CK_Activity_MaxNum   CHECK (MaxNum IS NULL OR MaxNum > 0),
    /* 业务规则：报名截止时间不得晚于活动开始时间 */
    CONSTRAINT CK_Activity_Deadline CHECK (EnrollDeadline IS NULL OR EnrollDeadline <= ActTime)
);
GO

/* ------------------------------------------------------------------
   表 5：参加活动表 JoinActivity —— 职工与活动的多对多联系
   ------------------------------------------------------------------ */
CREATE TABLE JoinActivity
(
    EmpID        CHAR(6)       NOT NULL,                 -- 职工号（主键之一 + 外键）
    ActID        CHAR(6)       NOT NULL,                 -- 活动编号（主键之一 + 外键）
    EnrollTime   DATETIME      NOT NULL
                 CONSTRAINT DF_JoinAct_Time   DEFAULT (GETDATE()),
    JAStatus     NVARCHAR(10)  NOT NULL
                 CONSTRAINT DF_JoinAct_Stat   DEFAULT (N'待确认'),
    AttendStatus NVARCHAR(10)  NOT NULL
                 CONSTRAINT DF_JoinAct_Attend DEFAULT (N'未签到'),
    CheckinTime  DATETIME      NULL,                     -- 签到时间

    CONSTRAINT PK_JoinActivity        PRIMARY KEY (EmpID, ActID),
    CONSTRAINT FK_JoinActivity_Emp    FOREIGN KEY (EmpID) REFERENCES Employee (EmpID),
    CONSTRAINT FK_JoinActivity_Act    FOREIGN KEY (ActID) REFERENCES Activity (ActID),
    CONSTRAINT CK_JoinActivity_Status CHECK (JAStatus IN (N'待确认', N'已确认', N'已拒绝', N'已取消')),
    CONSTRAINT CK_JoinActivity_Attend CHECK (AttendStatus IN (N'未签到', N'已签到', N'请假')),
    /* 业务规则：一旦写入签到时间，出席情况必须为"已签到" */
    CONSTRAINT CK_JoinActivity_Check  CHECK (CheckinTime IS NULL OR AttendStatus = N'已签到')
);
GO

/* ------------------------------------------------------------------
   表 6：通知表 Notice —— 被引用最少、引用最多的表，最后创建
   ------------------------------------------------------------------ */
CREATE TABLE Notice
(
    NoticeID     INT            IDENTITY(1,1) NOT NULL,  -- 通知编号，自增主键
    NoticeType   NVARCHAR(10)   NOT NULL,                -- 通知类型
    NTitle       NVARCHAR(50)   NOT NULL,                -- 标题
    NContent     NVARCHAR(500)  NOT NULL,                -- 内容
    SenderID     CHAR(6)        NOT NULL,                -- 发送人编号（外键）
    SendTime     DATETIME       NOT NULL
                 CONSTRAINT DF_Notice_Time DEFAULT (GETDATE()),
    ActID        CHAR(6)        NULL,                    -- 关联活动编号（外键，可空=非活动类通知）
    ClubID       CHAR(4)        NULL,                    -- 关联社团编号（外键，可空=非社团类通知）
    ReceiverID   CHAR(6)        NULL,                    -- 接收职工编号；NULL 表示面向该社团/活动全体成员群发
    IsRead       BIT            NOT NULL
                 CONSTRAINT DF_Notice_Read  DEFAULT (0),
    ReadTime     DATETIME       NULL,                    -- 阅读时间

    CONSTRAINT PK_Notice         PRIMARY KEY (NoticeID),
    CONSTRAINT FK_Notice_Sender  FOREIGN KEY (SenderID)   REFERENCES Employee (EmpID),
    CONSTRAINT FK_Notice_Recevr  FOREIGN KEY (ReceiverID) REFERENCES Employee (EmpID),
    CONSTRAINT FK_Notice_Act     FOREIGN KEY (ActID)      REFERENCES Activity (ActID),
    CONSTRAINT FK_Notice_Club    FOREIGN KEY (ClubID)     REFERENCES Club     (ClubID),
    CONSTRAINT CK_Notice_Type    CHECK (NoticeType IN (N'活动通知', N'活动变更', N'审批结果', N'社团公告')),
    /* 业务规则："审批结果"属于一对一回执通知，必须指明接收人，不允许群发 */
    CONSTRAINT CK_Notice_Receiver CHECK (NoticeType <> N'审批结果' OR ReceiverID IS NOT NULL)
);
GO

/* 外键列建立非聚集索引：SQL Server 不会自动为外键建索引，
   缺索引时父表的删除/更新检查会退化为对子表的全表扫描。 */
CREATE INDEX IX_JoinClub_Club   ON JoinClub (ClubID)   INCLUDE (EmpID, JoinStatus);
CREATE INDEX IX_Activity_Club   ON Activity (ClubID)   INCLUDE (ActName, ActTime);
CREATE INDEX IX_JoinActivity_Act ON JoinActivity (ActID) INCLUDE (EmpID, JAStatus);
GO

/* ===================================================================================
   第 2 步：插入测试数据
   -----------------------------------------------------------------------------------
   插入顺序同样遵循参照完整性：Employee → Club → JoinClub → Activity → JoinActivity → Notice
   注意：EAge 是计算列，不出现在 INSERT 列表中；NoticeID 是自增列，同样不显式赋值。
   =================================================================================== */

/* ---------- 2.1 职工表：8 条（出生日期均早于 2008-11-25，满足"年满 18 周岁"约束） ---------- */
INSERT INTO Employee (EmpID, EName, EGender, EBirthDate, EDept, EPhone, EEmail, HireDate, EEmployStatus)
VALUES
    (N'100001', N'张伟',   N'男', '1988-03-12', N'教务处',     '13800000001', 'zw@school.edu.cn',  '2010-09-01', N'在职'),
    (N'100002', N'李娜',   N'女', '1992-07-25', N'计算机学院', '13800000002', 'ln@school.edu.cn',  '2015-07-01', N'在职'),
    (N'100003', N'王强',   N'男', '1985-11-02', N'机械学院',   '13800000003', NULL,                '2008-03-15', N'在职'),
    (N'100004', N'赵敏',   N'女', '1995-01-18', N'外国语学院', '13800000004', NULL,                '2018-09-01', N'在职'),
    (N'100005', N'陈刚',   N'男', '1990-06-30', N'总务处',     '13800000005', 'cg@school.edu.cn',  '2012-02-20', N'在职'),
    (N'100006', N'刘芳',   N'女', '1993-09-09', N'财务处',     '13800000006', NULL,                '2017-07-01', N'在职'),
    (N'100007', N'孙浩',   N'男', '1997-04-16', N'体育学院',   '13800000007', NULL,                '2020-09-01', N'在职'),
    (N'100008', N'周雪',   N'女', '1991-12-05', N'图书馆',     '13800000008', NULL,                '2014-03-01', N'离职');

/* 验证：计算列自动得出年龄 */
SELECT EmpID, EName, EBirthDate, EAge, EDept FROM Employee;
GO

/* ---------- 2.2 社团表：6 条，负责人取自上面已存在的职工号 ----------
   C005 羽毛球社：只有一条待确认申请、尚未举办活动 —— 用于演示 LEFT JOIN
   C006 网球社：有成员、无活动 —— 用于第 3.2 步的"删除社团"演示 */
INSERT INTO Club (ClubID, ClubName, ClubType, LeaderID, ClubPlace, FoundDate, MaxMembers, ClubDesc, ClubStatus)
VALUES
    (N'C001', N'篮球社',     N'体育类', N'100007', N'西区体育馆',   '2019-03-01', 30, N'每周三、周六下午开展对抗训练',   N'正常'),
    (N'C002', N'摄影协会',   N'文艺类', N'100002', N'艺术楼 205',   '2020-09-15', 25, N'外拍、后期修图与年度影展',       N'正常'),
    (N'C003', N'读书社',     N'学术类', N'100004', N'图书馆报告厅', '2018-04-20', 40, N'每月一期主题读书会',             N'正常'),
    (N'C004', N'志愿者服务队', N'公益类', N'100001', N'行政楼 101',   '2017-05-04', 50, N'社区服务、支教与大型活动保障',   N'正常'),
    (N'C005', N'羽毛球社',   N'体育类', N'100005', N'东区风雨球馆', '2021-10-11', 20, N'新组建社团，尚未开展活动',       N'正常'),
    (N'C006', N'网球社',     N'体育类', N'100006', N'网球场 B 区',  '2024-09-01', 15, N'拟于下学期开展培训，现筹备中',   N'正常');
GO

/* ---------- 2.3 参加表：11 条（含三种状态；已确认/已拒绝的记录必须带审批人） ---------- */
INSERT INTO JoinClub (EmpID, ClubID, JoinDate, JoinStatus, AuditorID, AuditTime, AuditRemark)
VALUES
    (N'100001', N'C001', '2024-03-05 09:12:00', N'已确认', N'100007', '2024-03-06 10:00:00', N'欢迎加入'),
    (N'100002', N'C001', '2024-03-06 14:20:00', N'已拒绝', N'100007', '2024-03-07 09:30:00', N'名额已满，建议报羽毛球社'),
    (N'100003', N'C001', '2024-03-08 16:05:00', N'已确认', N'100007', '2024-03-09 08:40:00', NULL),
    (N'100004', N'C002', '2024-04-02 10:00:00', N'已确认', N'100002', '2024-04-03 11:00:00', N'有基础，通过'),
    (N'100005', N'C002', '2024-04-10 15:30:00', N'待确认', NULL, NULL, NULL),
    (N'100006', N'C003', '2024-05-06 09:00:00', N'已确认', N'100004', '2024-05-07 10:10:00', NULL),
    (N'100007', N'C003', '2024-05-08 11:25:00', N'待确认', NULL, NULL, NULL),
    (N'100008', N'C004', '2023-09-01 08:30:00', N'已确认', N'100001', '2023-09-02 09:00:00', N'长期参与社区服务'),
    (N'100002', N'C004', '2024-06-01 13:40:00', N'已确认', N'100001', '2024-06-02 09:15:00', NULL),
    (N'100006', N'C005', '2024-11-01 17:00:00', N'待确认', NULL, NULL, NULL),
    (N'100003', N'C006', '2024-09-10 10:20:00', N'已确认', N'100006', '2024-09-11 09:00:00', N'有网球基础');
GO

/* ---------- 2.4 活动表：6 条（C005、C006 均不安排活动，用于演示 LEFT JOIN） ---------- */
INSERT INTO Activity (ActID, ActName, ClubID, LeaderID, ActPlace, ActTime, EnrollDeadline, MaxNum, ActStatus, ActDesc)
VALUES
    (N'A00001', N'春季师生篮球友谊赛', N'C001', N'100007', N'西区体育馆',   '2024-04-20 15:00', '2024-04-18 18:00', 20, N'已结束', N'与各学院教工队进行三场友谊赛'),
    (N'A00002', N'校园秋色外拍活动',   N'C002', N'100002', N'校门集合',     '2024-11-09 08:30', '2024-11-07 17:00', 15, N'已结束', N'含后期修图现场教学'),
    (N'A00003', N'《乡土中国》读书会', N'C003', N'100004', N'图书馆报告厅', '2024-12-06 19:00', '2024-12-04 17:00', 30, N'报名中', N'由文学院教师领读'),
    (N'A00004', N'社区敬老志愿服务',   N'C004', N'100001', N'南湖社区',     '2024-12-14 09:00', '2024-12-12 17:00', 25, N'报名中', N'需携带工作证'),
    (N'A00005', N'迎新年长跑活动',     N'C001', N'100003', N'南校区操场',   '2025-01-01 07:30', '2024-12-28 17:00', 50, N'报名中', N'5 公里健康跑'),
    (N'A00006', N'年度读书总结会',     N'C003', NULL,       N'图书馆报告厅', '2025-03-08 14:00', '2025-03-05 17:00', 16, N'报名中', N'LeaderID 为空，由所属社团负责人代为组织');
GO

/* ---------- 2.5 参加活动表：9 条 ---------- */
INSERT INTO JoinActivity (EmpID, ActID, EnrollTime, JAStatus, AttendStatus, CheckinTime)
VALUES
    (N'100001', N'A00001', '2024-04-10 10:00:00', N'已确认', N'已签到', '2024-04-20 14:40:00'),
    (N'100003', N'A00001', '2024-04-11 09:20:00', N'已确认', N'已签到', '2024-04-20 14:45:00'),
    (N'100007', N'A00001', '2024-04-09 16:00:00', N'已确认', N'请假',   NULL),
    (N'100004', N'A00002', '2024-11-02 11:00:00', N'已确认', N'已签到', '2024-11-09 08:20:00'),
    (N'100006', N'A00002', '2024-11-03 15:30:00', N'已拒绝', N'未签到', NULL),
    (N'100002', N'A00003', '2024-11-20 09:00:00', N'待确认', N'未签到', NULL),
    (N'100006', N'A00003', '2024-11-22 14:10:00', N'已确认', N'未签到', NULL),
    (N'100008', N'A00004', '2024-11-18 08:50:00', N'已确认', N'未签到', NULL),
    (N'100005', N'A00005', '2024-11-25 10:00:00', N'已取消', N'未签到', NULL);
GO

/* ---------- 2.6 通知表：7 条（ReceiverID 为 NULL 表示群发） ---------- */
INSERT INTO Notice (NoticeType, NTitle, NContent, SenderID, SendTime, ActID, ClubID, ReceiverID, IsRead, ReadTime)
VALUES
    (N'活动通知', N'春季师生篮球友谊赛通知', N'4 月 20 日 15:00 于西区体育馆举行，请参赛职工提前 20 分钟到场热身。', N'100007', '2024-04-12 09:00:00', N'A00001', N'C001', NULL, 1, '2024-04-12 10:30:00'),
    (N'活动通知', N'校园秋色外拍活动通知',   N'11 月 9 日 08:30 在校门集合，请自备相机与三脚架，中午统一安排午餐。', N'100002', '2024-11-04 10:00:00', N'A00002', N'C002', NULL, 1, '2024-11-04 11:00:00'),
    (N'审批结果', N'入社申请已通过',         N'您申请加入篮球社的申请已通过审核，欢迎参与后续训练。',                 N'100007', '2024-03-06 10:05:00', NULL, N'C001', N'100001', 1, '2024-03-06 12:00:00'),
    (N'审批结果', N'入社申请未通过',         N'因名额已满，本次篮球社申请未通过，可关注羽毛球社的招募。',             N'100007', '2024-03-07 09:35:00', NULL, N'C001', N'100002', 0, NULL),
    (N'社团公告', N'读书社 12 月活动预告',   N'本月共读《乡土中国》，12 月 6 日 19:00 于图书馆报告厅，欢迎社员参加。', N'100004', '2024-11-25 16:00:00', N'A00003', N'C003', NULL, 0, NULL),
    (N'活动变更', N'敬老志愿服务时间确认',   N'社区敬老志愿服务定于 12 月 14 日 09:00 开始，地点南湖社区，请勿迟到。', N'100001', '2024-11-24 09:00:00', N'A00004', N'C004', NULL, 0, NULL),
    (N'活动通知', N'迎新年长跑活动通知',     N'1 月 1 日 07:30 南校区操场集合，5 公里健康跑，报名截止 12 月 28 日。',   N'100003', '2024-11-25 10:30:00', N'A00005', N'C001', NULL, 0, NULL);
GO

/* ===================================================================================
   第 3 步：基础操作演示（增、删、改、查）
   =================================================================================== */

/* ---------- 3.1 新增一名职工（INSERT） ---------- */
INSERT INTO Employee (EmpID, EName, EGender, EBirthDate, EDept, EPhone, EEmail, HireDate)
VALUES (N'100009', N'吴磊', N'男', '1996-08-21', N'计算机学院', '13800000009', 'wl@school.edu.cn', '2026-03-01');

SELECT EmpID, EName, EAge, EDept FROM Employee WHERE EmpID = N'100009';
GO

/* 反例（预期报错，用于报告中的完整性说明）：
   INSERT INTO Employee VALUES (N'100010', N'测试', N'男', '2012-01-01', NULL, NULL, NULL, NULL, N'在职');
   → 违反 CK_Employee_Age18，提示与 CHECK 约束冲突，数据库自动拒绝写入。 */

/* ---------- 3.2 删除某个社团（DELETE） ----------
   网球社 C006 在参加表中有 1 条成员记录，若直接删除主表将被外键拦截：
     DELETE FROM Club WHERE ClubID = N'C006';
     -- 报错：The DELETE statement conflicted with the REFERENCE constraint "FK_JoinClub_Club"
   正确做法是按"从表 → 主表"的逆序清理，并放在同一事务中保证原子性。 */
BEGIN TRAN;
    /* 先删除该社团名下的所有从表数据 */
    DELETE FROM Notice       WHERE ClubID = N'C006';
    DELETE FROM JoinActivity WHERE ActID IN (SELECT ActID FROM Activity WHERE ClubID = N'C006');
    DELETE FROM Activity     WHERE ClubID = N'C006';
    DELETE FROM JoinClub     WHERE ClubID = N'C006';
    /* 再删除主表记录 */
    DELETE FROM Club         WHERE ClubID = N'C006';
COMMIT;

/* 生产环境推荐：不物理删除，仅将状态置为"解散"，保留历史数据供年度统计使用 */
-- UPDATE Club SET ClubStatus = N'解散' WHERE ClubID = N'C006';

SELECT ClubID, ClubName, ClubStatus FROM Club;
GO

/* ---------- 3.3 审批：将一条入社申请由"待确认"改为"已确认"（UPDATE） ----------
   受 CK_JoinClub_Audit 约束，状态变更时必须同时写入审批人。 */
UPDATE JoinClub
SET    JoinStatus  = N'已确认',
       AuditorID   = N'100002',          -- 摄影协会负责人
       AuditTime   = GETDATE(),
       AuditRemark = N'名额充足，通过'
WHERE  EmpID = N'100005' AND ClubID = N'C002';

SELECT jc.EmpID, e.EName, c.ClubName, jc.JoinStatus, jc.AuditorID, jc.AuditRemark
FROM   JoinClub jc
       JOIN Employee e ON e.EmpID = jc.EmpID
       JOIN Club     c ON c.ClubID = jc.ClubID
WHERE  jc.EmpID = N'100005' AND jc.ClubID = N'C002';
GO

/* ===================================================================================
   第 4 步：综合查询与统计（重点）
   =================================================================================== */

/* ---------- 4.1 查询某职工参加的所有社团（三表自然连接） ----------
   社团名称来自 Club 表、姓名来自 Employee 表，参加表只存编号，
   这正是"消除冗余后以连接换取一致性"的落地体现。 */
SELECT e.EName      AS [职工姓名],
       e.EDept      AS [部门],
       c.ClubName   AS [社团名称],
       c.ClubType   AS [社团类别],
       jc.JoinStatus AS [审批状态],
       jc.JoinDate   AS [申请日期]
FROM   JoinClub jc
       INNER JOIN Employee e ON e.EmpID = jc.EmpID
       INNER JOIN Club     c ON c.ClubID = jc.ClubID
WHERE  e.EName = N'张伟'                 -- 也可写成 jc.EmpID = N'100001'，按编号查询可走主键索引
ORDER BY jc.JoinStatus, jc.JoinDate DESC;
GO

/* ---------- 4.2 统计每个社团当前"已确认"的总人数（降序） ----------
   要点：WHERE 在分组前过滤，只统计已通过审批的成员；
        因主键为 (EmpID, ClubID)，一个职工在同一社团至多一条记录，故 COUNT(*) 即为人数。 */
SELECT c.ClubID     AS [社团编号],
       c.ClubName   AS [社团名称],
       c.MaxMembers AS [人数上限],
       COUNT(jc.EmpID) AS [已确认人数],
       CASE WHEN COUNT(jc.EmpID) >= c.MaxMembers THEN N'已满' ELSE N'可报名' END AS [招募状态]
FROM   Club c
       LEFT JOIN JoinClub jc
              ON jc.ClubID = c.ClubID
             AND jc.JoinStatus = N'已确认'   -- 过滤条件写在 ON 中，保证无成员的社团也能出现在结果里
GROUP BY c.ClubID, c.ClubName, c.MaxMembers
ORDER BY [已确认人数] DESC, c.ClubID;
GO

/* ---------- 4.3 统计每个社团举办的活动场次（LEFT JOIN 保留零场次社团） ----------
   若用 INNER JOIN，尚未开展活动的 C005 羽毛球社将从结果中消失，
   统计报表因此会漏项——这是 LEFT JOIN 在本需求中的关键作用。 */
SELECT c.ClubID    AS [社团编号],
       c.ClubName  AS [社团名称],
       COUNT(a.ActID) AS [活动场次],
       COUNT(DISTINCT ja.EmpID) AS [累计报名人次],
       CONVERT(VARCHAR(10), MAX(a.ActTime), 120) AS [最近活动日期]
FROM   Club c
       LEFT JOIN Activity     a  ON a.ClubID = c.ClubID
       LEFT JOIN JoinActivity ja ON ja.ActID = a.ActID AND ja.JAStatus <> N'已取消'
GROUP BY c.ClubID, c.ClubName
ORDER BY [活动场次] DESC, [累计报名人次] DESC;
GO

/* ---------- 4.4 附加：每位职工的参团与参加活动情况（综合统计） ---------- */
SELECT e.EmpID AS [职工号],
       e.EName AS [姓名],
       ISNULL(club.[参团数], 0)     AS [参团数],
       ISNULL(act.[参加活动数], 0)  AS [参加活动数],
       ISNULL(act.[实际出席数], 0)  AS [实际出席数]
FROM   Employee e
       LEFT JOIN (SELECT EmpID, COUNT(*) AS [参团数]
                    FROM JoinClub WHERE JoinStatus = N'已确认'
                   GROUP BY EmpID) club ON club.EmpID = e.EmpID
       LEFT JOIN (SELECT EmpID,
                         COUNT(*) AS [参加活动数],
                         SUM(CASE WHEN AttendStatus = N'已签到' THEN 1 ELSE 0 END) AS [实际出席数]
                    FROM JoinActivity WHERE JAStatus IN (N'已确认', N'已拒绝')
                   GROUP BY EmpID) act ON act.EmpID = e.EmpID
WHERE  e.EEmployStatus = N'在职'
ORDER BY [参加活动数] DESC, e.EmpID;
GO

/* ===================================================================================
   第 5 步：数据库高级应用（视图 / 索引 / 存储过程 / 触发器）
   =================================================================================== */

/* ---------- 5.1 视图 vw_Activity_Notice ----------
   作用：把活动、社团、通知三张表的连接逻辑封装在数据库内部，
        应用层只需 SELECT 中文列名，既隐藏了表结构与外键编号，
        又保证各界面的统计口径一致。 */
IF OBJECT_ID(N'vw_Activity_Notice', N'V') IS NOT NULL
    DROP VIEW vw_Activity_Notice;
GO

CREATE VIEW vw_Activity_Notice
AS
    SELECT a.ActID        AS [活动编号],
           a.ActName      AS [活动名称],
           c.ClubName     AS [所属社团],
           c.ClubType     AS [社团类别],
           a.ActPlace     AS [活动地点],
           a.ActTime      AS [活动时间],
           a.ActStatus    AS [活动状态],
           n.NoticeType   AS [通知类型],
           n.NTitle       AS [通知标题],
           n.NContent     AS [通知内容],
           n.SendTime     AS [发送时间],
           s.EName        AS [发布人],
           CASE WHEN n.NoticeID IS NULL THEN N'未发送' ELSE N'已发送' END AS [通知状态]
    FROM   Activity a
           INNER JOIN Club     c ON c.ClubID = a.ClubID        -- 社团名称在此处实时取得，活动表不存副本
           LEFT  JOIN Notice   n ON n.ActID  = a.ActID         -- 保留尚未发通知的活动
           LEFT  JOIN Employee s ON s.EmpID  = n.SenderID;
GO

SELECT * FROM vw_Activity_Notice ORDER BY [活动时间];
GO

/* ---------- 5.2 索引：职工表姓名列上的非聚集索引 ----------
   作用说明：
     1. Employee 表按主键 EmpID 以聚簇索引组织（堆表上则另当别论），
        按姓名查询原本需要全表扫描；建立非聚集索引后，姓名以 B 树有序存放，
        查询代价由 O(n) 降为 O(log n)，在职工规模上万时效果显著。
     2. INCLUDE (EDept, EPhone, EEmployStatus) 把常用输出列放在索引叶节点的"非键列"中，
        形成覆盖索引，避免回表查找（Key Lookup），一条语句可完全由索引满足。
     3. 姓名是查询界面最常用的检索条件，索引同样加速其与 JoinClub 等表连接时的排序合并。
   使用限制：
     - LIKE '张%' 可用索引（前缀匹配），LIKE '%伟%' 无法利用索引有序性；
     - 索引会占用存储并略微降低 INSERT/UPDATE 性能，故仅对高频查询列建立。 */
IF EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_Employee_EName' AND object_id = OBJECT_ID(N'Employee'))
    DROP INDEX IX_Employee_EName ON Employee;
GO

CREATE NONCLUSTERED INDEX IX_Employee_EName
    ON Employee (EName)
    INCLUDE (EDept, EPhone, EEmployStatus);
GO

/* 验证索引是否被使用：执行下面的语句并查看"实际执行计划"，应出现 Index Seek */
SET STATISTICS IO ON;
SELECT EmpID, EName, EDept, EPhone FROM Employee WHERE EName = N'张伟';
SET STATISTICS IO OFF;
GO

/* ---------- 5.3 存储过程 proc_ApplyJoinClub ----------
   功能：职工提交入社申请。先校验职工与社团是否存在、是否已申请过，
        再校验社团人数上限，最后插入一条状态为"待确认"的记录。
   优点：把业务规则集中在数据库端，避免各应用界面重复实现、口径不一。 */
IF OBJECT_ID(N'proc_ApplyJoinClub', N'P') IS NOT NULL
    DROP PROCEDURE proc_ApplyJoinClub;
GO

CREATE PROCEDURE proc_ApplyJoinClub
    @EmpID      CHAR(6),
    @ClubID     CHAR(4),
    @ResultMsg  NVARCHAR(100) OUTPUT     -- 返回处理结果说明
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;                   -- 出现运行时错误时自动回滚事务

    /* 1) 校验职工是否存在且在职 */
    IF NOT EXISTS (SELECT 1 FROM Employee WHERE EmpID = @EmpID)
    BEGIN
        SET @ResultMsg = N'申请失败：职工号不存在。';
        RETURN 1;
    END
    IF EXISTS (SELECT 1 FROM Employee WHERE EmpID = @EmpID AND EEmployStatus = N'离职')
    BEGIN
        SET @ResultMsg = N'申请失败：该职工已离职，不能参加社团。';
        RETURN 2;
    END

    /* 2) 校验社团是否存在且处于正常状态 */
    IF NOT EXISTS (SELECT 1 FROM Club WHERE ClubID = @ClubID)
    BEGIN
        SET @ResultMsg = N'申请失败：社团编号不存在。';
        RETURN 3;
    END
    IF EXISTS (SELECT 1 FROM Club WHERE ClubID = @ClubID AND ClubStatus = N'解散')
    BEGIN
        SET @ResultMsg = N'申请失败：该社团已解散。';
        RETURN 4;
    END

    /* 3) 校验是否已存在申请记录（组合主键的语义在业务层提前给出友好提示） */
    IF EXISTS (SELECT 1 FROM JoinClub WHERE EmpID = @EmpID AND ClubID = @ClubID)
    BEGIN
        DECLARE @st NVARCHAR(10);
        SELECT @st = JoinStatus FROM JoinClub WHERE EmpID = @EmpID AND ClubID = @ClubID;
        SET @ResultMsg = N'申请未提交：该职工已存在申请记录，当前状态为"' + @st + N'"。';
        RETURN 5;
    END

    /* 4) 校验人数上限（跨行聚合规则无法用 CHECK 表达，只能放在过程或触发器中） */
    DECLARE @max INT, @cur INT;
    SELECT @max = MaxMembers FROM Club WHERE ClubID = @ClubID;
    SELECT @cur = COUNT(*) FROM JoinClub WHERE ClubID = @ClubID AND JoinStatus = N'已确认';
    IF @cur >= @max
    BEGIN
        SET @ResultMsg = N'申请失败：社团名额已满（上限 ' + CAST(@max AS NVARCHAR(10)) + N' 人）。';
        RETURN 6;
    END

    /* 5) 通过全部校验，写入一条"待确认"的申请 */
    BEGIN TRY
        BEGIN TRANSACTION;
            INSERT INTO JoinClub (EmpID, ClubID, JoinDate, JoinStatus)
            VALUES (@EmpID, @ClubID, GETDATE(), N'待确认');
        COMMIT TRANSACTION;
        SET @ResultMsg = N'申请已提交，等待社团负责人审批。';
        RETURN 0;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
        SET @ResultMsg = N'提交失败：' + ERROR_MESSAGE();
        RETURN 99;
    END CATCH
END
GO

/* 调用示例一：正常提交 */
DECLARE @msg1 NVARCHAR(100);
EXEC proc_ApplyJoinClub @EmpID = N'100009', @ClubID = N'C002', @ResultMsg = @msg1 OUTPUT;
SELECT @msg1 AS [返回信息1];

/* 调用示例二：重复提交（预期被拦截） */
DECLARE @msg2 NVARCHAR(100);
EXEC proc_ApplyJoinClub @EmpID = N'100009', @ClubID = N'C002', @ResultMsg = @msg2 OUTPUT;
SELECT @msg2 AS [返回信息2];

SELECT EmpID, ClubID, JoinStatus, JoinDate FROM JoinClub WHERE EmpID = N'100009';
GO

/* ---------- 5.4 触发器 trg_AfterInsertActivity ----------
   功能：活动表新增活动后，自动向通知表插入一条默认的活动通知，
        实现"发布活动即通知到位"，避免负责人遗漏通知环节。
   设计要点：
     1. 使用 AFTER INSERT 而非 INSTEAD OF，让原插入先成功落库；
     2. inserted 是逻辑表，可能包含多行，必须写成集合式 INSERT...SELECT，
        不能假设只有一行（这是初学者最常犯的错误）；
     3. Notice.SenderID 为 NOT NULL，而 Activity.LeaderID 可空，
        故用 ISNULL 回退到所属社团负责人，保证外键与非空约束同时成立；
     4. 用 NOT EXISTS 防止同一活动重复插入默认通知；应用层同时识别本触发器标题，
        避免应用层再次写入一条不同标题的报名通知。 */
IF OBJECT_ID(N'trg_AfterInsertActivity', N'TR') IS NOT NULL
    DROP TRIGGER trg_AfterInsertActivity;
GO

CREATE TRIGGER trg_AfterInsertActivity
ON Activity
AFTER INSERT
AS
BEGIN
    SET NOCOUNT ON;

    INSERT INTO Notice (NoticeType, NTitle, NContent, SenderID, SendTime, ActID, ClubID, ReceiverID, IsRead)
    SELECT N'活动通知',
           LEFT(N'新活动发布：' + i.ActName, 50),
           N'新活动发布，请踊跃报名！活动时间：'
             + CONVERT(VARCHAR(16), i.ActTime, 120)
             + CASE WHEN i.ActPlace IS NOT NULL THEN N'，地点：' + i.ActPlace ELSE N'' END
             + CASE WHEN i.EnrollDeadline IS NOT NULL
                    THEN N'，报名截止：' + CONVERT(VARCHAR(16), i.EnrollDeadline, 120) ELSE N'' END,
           ISNULL(i.LeaderID, c.LeaderID),          -- 活动执行人为空时，由社团负责人作为发送人
           GETDATE(),
           i.ActID,
           i.ClubID,
           NULL,                                    -- NULL 表示面向该社团/该活动全体成员群发
           0
    FROM   inserted i
           INNER JOIN Club c ON c.ClubID = i.ClubID
    WHERE  i.ActStatus = N'报名中'                  -- 已取消的活动不发通知
      AND  NOT EXISTS (SELECT 1
                       FROM   Notice n
                       WHERE  n.ActID = i.ActID
                         AND  n.NoticeType = N'活动通知'
                         AND  n.NTitle LIKE N'新活动发布：%');
END
GO

/* 触发器效果验证：插入一条新活动，随后查询通知表应自动多出 1 条记录 */
INSERT INTO Activity (ActID, ActName, ClubID, LeaderID, ActPlace, ActTime, EnrollDeadline, MaxNum, ActStatus, ActDesc)
VALUES (N'A00007', N'教职工趣味运动会', N'C004', N'100001', N'北校区田径场', '2026-04-11 08:30', '2026-04-08 17:00', 60, N'报名中', N'两人三足、拔河、投壶等项目');

SELECT NoticeID, NoticeType, NTitle, NContent, SenderID, SendTime, ActID, ClubID
FROM   Notice
WHERE  ActID = N'A00007';
GO

/* ===================================================================================
   第 6 步：概念模型与物理结构的一致性验证（答辩演示用）
   -----------------------------------------------------------------------------------
   需求分析给出的字段清单（用户视角）与 E-R 图（模型视角）本来就不可能逐字对应，
   本脚本的对应关系如下，可据此逐条核对，避免"图上没有、表里也没有"的信息丢失：

   ┌────────────────┬──────────────────────────┬────────────────────────┬─────────────────────┐
   │ 需求图中的字段 │ 概念模型中的位置         │ 物理表中的列           │ 对应约束            │
   ├────────────────┼──────────────────────────┼────────────────────────┼─────────────────────┤
   │ 活动的"社团"   │ 社团—举办—活动 1:n 联系  │ Activity.ClubID        │ FK_Activity_Club    │
   │ 活动的"负责人" │ 活动的组织成员           │ Activity.LeaderID      │ FK_Activity_Leader  │
   │ 社团的"负责人" │ 职工—负责—社团 1:n 联系  │ Club.LeaderID          │ FK_Club_Leader      │
   │ 社员名单       │ 职工—参加社团—社团 m:n   │ JoinClub 整张表        │ PK_JoinClub         │
   │ 活动报名名单   │ 职工—参加活动—活动 m:n   │ JoinActivity 整张表    │ PK_JoinActivity     │
   │ 活动通知       │ 新增"发送通知"功能       │ Notice 整张表          │ PK_Notice           │
   └────────────────┴──────────────────────────┴────────────────────────┴─────────────────────┘

   下面三段查询就是这个对应关系的可执行证据。 */

/* ---------- 6.1 验证外键链路完整：活动 → 社团 → 负责人 三级可追溯 ----------
   如果 Activity.ClubID 或 Club.LeaderID 缺失，这条 SQL 要么无法连接，要么负责人一列全为空。 */
SELECT  a.ActID                          AS [活动编号],
        a.ActName                        AS [活动名称],
        c.ClubID                         AS [社团编号],
        c.ClubName                       AS [社团名称],           -- 名称只从社团表取，活动表不存
        ISNULL(a.LeaderID, c.LeaderID)   AS [组织者编号],          -- 活动执行人为空时回退到社团负责人
        ISNULL(al.EName,  el.EName)      AS [组织者姓名],
        CASE WHEN a.LeaderID IS NULL THEN N'社团负责人代办' ELSE N'活动指定执行人' END AS [归属方式]
FROM    Activity a
        INNER JOIN Club     c  ON c.ClubID   = a.ClubID            -- 举办联系的外键落地
        LEFT  JOIN Employee el  ON el.EmpID  = c.LeaderID          -- 负责联系的外键落地
        LEFT  JOIN Employee al  ON al.EmpID  = a.LeaderID
ORDER BY a.ActID;

/* ---------- 6.2 反向验证：每个社团的负责人与社团名称是否唯一确定 ----------
   负责人姓名来自 Employee 的连接，社团名称来自 Club 本身，全程无冗余存储。 */
SELECT  c.ClubID                    AS [社团编号],
        c.ClubName                  AS [社团名称],
        c.LeaderID                  AS [负责人编号],
        e.EName                     AS [负责人姓名],
        e.EDept                     AS [负责人部门],
        (SELECT COUNT(*) FROM JoinClub  j WHERE j.ClubID = c.ClubID AND j.JoinStatus = N'已确认') AS [成员数],
        (SELECT COUNT(*) FROM Activity  a WHERE a.ClubID = c.ClubID)                              AS [主办活动数]
FROM    Club c
        INNER JOIN Employee e ON e.EmpID = c.LeaderID
ORDER BY c.ClubID;

/* ---------- 6.3 结构自证：活动表里确实没有"社团名称"这一列 ----------
   查元数据而不是靠人说，答辩时可当场运行。 */
SELECT  t.name AS [表名], c.name AS [列名], ty.name AS [数据类型], c.is_nullable AS [可空]
FROM    sys.columns c
        INNER JOIN sys.tables   t  ON t.object_id  = c.object_id
        INNER JOIN sys.types    ty ON ty.user_type_id = c.user_type_id
WHERE   t.name IN (N'Activity', N'Club')
ORDER BY t.name, c.column_id;

/* ---------- 6.4 全部外键约束一览：证明参照完整性已真正建立 ---------- */
SELECT  OBJECT_NAME(f.parent_object_id)   AS [子表],
        COL_NAME(ic.parent_object_id, ic.parent_column_id) AS [外键列],
        OBJECT_NAME(f.referenced_object_id) AS [父表],
        COL_NAME(ic.referenced_object_id, ic.referenced_column_id) AS [被引用列],
        f.name                              AS [约束名],
        CASE f.delete_referential_action
             WHEN 0 THEN N'NO ACTION' WHEN 1 THEN N'CASCADE'
             WHEN 2 THEN N'SET NULL'  WHEN 3 THEN N'SET DEFAULT' END AS [删除行为]
FROM    sys.foreign_keys f
        INNER JOIN sys.foreign_key_columns ic ON ic.constraint_object_id = f.object_id
ORDER BY [子表], [外键列];
GO

/* ===================================================================================
   第 7 步：Flask 后端适配视图
   -----------------------------------------------------------------------------------
   后端统一使用中文业务字段查询；这些视图均为单表视图，支持查询和更新。
   单独执行本段即可为已有 ClubDB 补齐适配层，不必重跑开头的 DROP DATABASE。
   =================================================================================== */
IF OBJECT_ID(N'参加表', N'V') IS NOT NULL DROP VIEW [dbo].[参加表];
IF OBJECT_ID(N'活动表', N'V') IS NOT NULL DROP VIEW [dbo].[活动表];
IF OBJECT_ID(N'通知表', N'V') IS NOT NULL DROP VIEW [dbo].[通知表];
IF OBJECT_ID(N'社团表', N'V') IS NOT NULL DROP VIEW [dbo].[社团表];
IF OBJECT_ID(N'职工表', N'V') IS NOT NULL DROP VIEW [dbo].[职工表];
GO

CREATE VIEW [dbo].[职工表] AS
SELECT EmpID AS [职工号], EName AS [姓名], EDept AS [部门]
FROM [dbo].[Employee];
GO

CREATE VIEW [dbo].[社团表] AS
SELECT ClubID AS [社团编号], ClubName AS [社团名称], LeaderID AS [负责人编号],
       MaxMembers AS [人数上限], ClubStatus AS [状态]
FROM [dbo].[Club];
GO

CREATE VIEW [dbo].[参加表] AS
SELECT EmpID AS [职工号], ClubID AS [社团编号], JoinDate AS [申请日期],
       JoinStatus AS [状态], AuditorID AS [审批人编号],
       AuditTime AS [审批时间], AuditRemark AS [审批意见]
FROM [dbo].[JoinClub];
GO

CREATE VIEW [dbo].[活动表] AS
SELECT ActID AS [活动编号], ActName AS [活动名称], ClubID AS [社团编号],
       ActTime AS [活动时间]
FROM [dbo].[Activity];
GO

CREATE VIEW [dbo].[通知表] AS
SELECT NoticeID AS [通知编号], NoticeType AS [通知类型], NTitle AS [标题],
       NContent AS [内容], SenderID AS [发送人编号], SendTime AS [发送时间],
       ClubID AS [社团编号], ReceiverID AS [接收职工编号], IsRead AS [是否已读]
FROM [dbo].[Notice];
GO

/* ===================================================================================
   附：执行本脚本时的常见问题
   -----------------------------------------------------------------------------------
   1. 建表报错"找不到对象 Employee"：说明打乱了建表顺序，主表必须先于从表创建。
   2. 插入数据报 FOREIGN KEY 冲突：检查职工号/社团编号/活动编号是否已在主表中存在，
      测试数据必须按 Employee → Club → JoinClub → Activity → JoinActivity → Notice 顺序插入。
   3. 向 EAge 列插入数值报错：计算列不允许直接更新，只能通过修改 EBirthDate 间接改变。
   4. UPDATE JoinStatus 为"已确认"却未写 AuditorID：违反 CK_JoinClub_Audit 约束。
   5. 重复执行整个脚本会因触发器产生重复通知：脚本开头已 DROP DATABASE，
      若单独重跑第 5 步，请先 DELETE FROM Notice WHERE NoticeType = N'活动通知' AND ActID = N'A00007'。
   6. DELETE Employee 报 FK_Club_Leader 外键冲突：说明该职工仍是某个社团的负责人。
      这正是参照完整性在起作用——必须先改派负责人
      （UPDATE Club SET LeaderID = N'新职工号' WHERE LeaderID = N'原职工号'）
      或先处理该社团，才能删除职工记录。
   7. 若老师追问"社团表里到底有没有负责人字段"：运行第 6.3、6.4 两段查询，
      元数据会直接显示 Club.LeaderID 及 FK_Club_Leader 约束，无需口头解释。
   =================================================================================== */
