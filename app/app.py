# -*- coding: utf-8 -*-
"""
================================================================================
 职工社团活动管理系统 —— Flask 后端服务（app.py）
================================================================================
 技术栈：Python 3 + Flask + pymssql（SQL Server 2012+）
 数据表：职工表 / 社团表 / 参加表 / 活动表 / 通知表（中文表名与中文列名）

 接口清单：
   GET  /                    前端单页应用
   GET  /api/dashboard       看板四个统计卡片
   GET  /api/applications    入社申请列表（?status=待确认|全部&keyword=）
   POST /api/approve         审批（同意 / 拒绝）
   GET  /api/stats           图表数据（饼图 + 柱状图）
   GET  /api/notices         最近通知（?limit=8）
   GET  /api/health          连通性自检

 运行方式：
   1) 连接 SQL Server（生产 / 答辩演示）
      Windows:  set DB_BACKEND=mssql && set MSSQL_SERVER=127.0.0.1 ^
                set MSSQL_USER=sa && set MSSQL_PASSWORD=你的密码 && set MSSQL_DB=ClubDB
      Linux/Mac: export DB_BACKEND=mssql MSSQL_SERVER=127.0.0.1 MSSQL_USER=sa \
                 MSSQL_PASSWORD=你的密码 MSSQL_DB=ClubDB
      pip install flask pymssql
      python app.py            ->  http://127.0.0.1:5000

   2) 本机暂时没有 SQL Server 时，用内置 SQLite 演示库先看界面效果
      export DB_BACKEND=sqlite && python app.py

 如果你的库沿用英文表名（Employee / Club / JoinClub / Activity / Notice），
 不必改动本文件任何 SQL，只要在 SQL Server 里建一层中文视图做适配即可：

   CREATE VIEW 职工表 AS SELECT EmpID AS 职工号, EName AS 姓名, EDept AS 部门 FROM Employee;
   CREATE VIEW 社团表 AS SELECT ClubID AS 社团编号, ClubName AS 社团名称, LeaderID AS 负责人编号,
                            MaxMembers AS 人数上限, ClubStatus AS 状态 FROM Club;
   CREATE VIEW 参加表 AS SELECT EmpID AS 职工号, ClubID AS 社团编号, JoinDate AS 申请日期,
                            JoinStatus AS 状态, AuditorID AS 审批人编号,
                            AuditTime AS 审批时间, AuditRemark AS 审批意见 FROM JoinClub;
   CREATE VIEW 活动表 AS SELECT ActID AS 活动编号, ActName AS 活动名称, ClubID AS 社团编号,
                            ActTime AS 活动时间, ActPlace AS 活动地点, ActStatus AS 状态 FROM Activity;
   CREATE VIEW 通知表 AS SELECT NoticeID AS 通知编号, NoticeType AS 通知类型, NTitle AS 标题,
                            NContent AS 内容, SenderID AS 发送人编号, SendTime AS 发送时间,
                            ClubID AS 社团编号, ReceiverID AS 接收职工编号, IsRead AS 是否已读 FROM Notice;
   -- 参加表是"单表视图"，SQL Server 允许通过它执行 UPDATE，审批逻辑可原样复用。
================================================================================
"""

import os
import datetime
import logging

from flask import Flask, g, jsonify, render_template, request

logging.basicConfig(level=logging.INFO,
                    format='%(asctime)s [%(levelname)s] %(message)s')
log = logging.getLogger('club-admin')

# ------------------------------------------------------------------------------
# 1. 配置：全部来自环境变量，禁止把账号密码硬编码进源码
# ------------------------------------------------------------------------------
DB_BACKEND  = os.getenv('DB_BACKEND', 'mssql').lower()      # mssql | sqlite
SQLITE_PATH = os.getenv('SQLITE_PATH', 'demo_club.db')

MSSQL_CONF = {
    'server':   os.getenv('MSSQL_SERVER', '127.0.0.1'),
    'user':     os.getenv('MSSQL_USER', 'sa'),
    'password': os.getenv('MSSQL_PASSWORD', ''),
    'database': os.getenv('MSSQL_DB', 'ClubDB'),
    'port':     int(os.getenv('MSSQL_PORT', '1433')),
    'charset':  os.getenv('MSSQL_CHARSET', 'utf8'),
}

# 页面与接口同源部署时其实不需要 CORS；保留配置只为前后端分离调试方便
CORS_ORIGINS = [o.strip() for o in os.getenv('CORS_ORIGINS', '*').split(',')]

STATUS_PENDING  = '待确认'
STATUS_ACCEPTED = '已确认'
STATUS_REJECTED = '已拒绝'

app = Flask(__name__)

# Flask 2.3 起 JSON_AS_ASCII 被 app.json.ensure_ascii 取代，这里做版本兼容
try:
    app.json.ensure_ascii = False          # JSON 直接输出中文，便于抓包调试
except AttributeError:
    app.config['JSON_AS_ASCII'] = False


# ------------------------------------------------------------------------------
# 2. 数据访问层
#    · SQL 统一使用 ? 占位符 + [中文标识符]，由适配层翻译成各方言；
#    · 所有外部输入一律参数化传递，杜绝 SQL 注入；
#    · 连接按请求创建、随请求关闭（pymssql 不提供连接池，
#      若并发量大请改用 DBUtils.PooledDB 或 Flask-SQLAlchemy）。
# ------------------------------------------------------------------------------
class Conn:
    """一次请求一个连接，避免多线程共享连接导致的串数据与状态错乱。"""

    def __init__(self, backend):
        self.backend = backend
        if backend == 'mssql':
            import pymssql                 # 延迟导入：演示模式无需安装驱动
            self.raw = pymssql.connect(
                server=MSSQL_CONF['server'], user=MSSQL_CONF['user'],
                password=MSSQL_CONF['password'], database=MSSQL_CONF['database'],
                port=MSSQL_CONF['port'], charset=MSSQL_CONF['charset'],
                login_timeout=10, timeout=30, autocommit=False)
        elif backend == 'sqlite':
            import sqlite3
            self.raw = sqlite3.connect(SQLITE_PATH, check_same_thread=False)
            self.raw.row_factory = sqlite3.Row
        else:
            raise ValueError('不支持的 DB_BACKEND：%s（可选 mssql / sqlite）' % backend)

    # ---- 方言处理 ----
    def _sql(self, sql):
        """pymssql 用 %s 占位符。SQL 文本中不出现字面量 %（通配符一律放在参数值里），
        因此这里的替换是安全的。"""
        return sql.replace('?', '%s') if self.backend == 'mssql' else sql

    def _limit(self, sql, n):
        """把取前 N 条的语义下推到数据库，而不是整表读进内存再切片。"""
        n = max(1, min(int(n), 200))          # 整数白名单化，无注入风险
        if self.backend == 'mssql':
            return sql + f' OFFSET 0 ROWS FETCH NEXT {n} ROWS ONLY'   # 需配合 ORDER BY
        return sql + f' LIMIT {n}'

    # ---- 查询 / 执行 ----
    def query(self, sql, params=(), limit=None):
        if limit is not None:
            sql = self._limit(sql, n=limit)
        cur = self.raw.cursor()
        try:
            cur.execute(self._sql(sql), tuple(params))
            return [normalize(dict(r)) for r in cur.fetchall()]
        finally:
            cur.close()

    def execute(self, sql, params=()):
        """返回受影响行数；提交与否由调用方（事务边界）决定。"""
        cur = self.raw.cursor()
        try:
            cur.execute(self._sql(sql), tuple(params))
            return cur.rowcount
        finally:
            cur.close()

    def commit(self):
        self.raw.commit()

    def rollback(self):
        self.raw.rollback()

    def close(self):
        self.raw.close()


def normalize(row):
    """把 date / datetime / bytes 等类型转成 JSON 可序列化的形式。"""
    out = {}
    for k, v in row.items():
        if isinstance(v, datetime.datetime):
            out[k] = v.strftime('%Y-%m-%d %H:%M:%S')
        elif isinstance(v, datetime.date):
            out[k] = v.strftime('%Y-%m-%d')
        elif isinstance(v, (bytes, bytearray)):
            out[k] = v.decode('utf-8', 'ignore')
        else:
            out[k] = v
    return out


def get_db():
    """取当前请求的数据库连接，首次访问时创建。"""
    if 'db' not in g:
        g.db = Conn(DB_BACKEND)
        log.debug('数据库连接已建立（backend=%s）', DB_BACKEND)
    return g.db


@app.teardown_appcontext
def close_db(exc):
    """请求结束统一归还连接；异常时先回滚，避免事务悬挂。"""
    conn = g.pop('db', None)
    if conn is not None:
        if exc is not None:
            try:
                conn.rollback()
            except Exception:
                pass
        conn.close()


# ------------------------------------------------------------------------------
# 3. 中间件：CORS + 统一异常处理
# ------------------------------------------------------------------------------
@app.after_request
def add_cors_headers(resp):
    origin = request.headers.get('Origin', '')
    if CORS_ORIGINS == ['*']:
        resp.headers['Access-Control-Allow-Origin'] = '*'
    elif origin in CORS_ORIGINS:
        resp.headers['Access-Control-Allow-Origin'] = origin
        resp.headers['Access-Control-Allow-Credentials'] = 'true'
    resp.headers['Access-Control-Allow-Methods'] = 'GET, POST, PUT, DELETE, OPTIONS'
    resp.headers['Access-Control-Allow-Headers'] = 'Content-Type, Authorization'
    resp.headers['Access-Control-Max-Age'] = '86400'
    return resp


@app.errorhandler(404)
def not_found(e):
    if request.path.startswith('/api/'):
        return jsonify(code=404, message='接口不存在'), 404
    return e


@app.errorhandler(500)
def server_error(e):
    log.exception('服务器内部错误')
    return jsonify(code=500, message='服务器内部错误'), 500


@app.errorhandler(Exception)
def unhandled(e):
    """数据库连不上等异常统一转成 JSON，前端才能给出友好提示而不是白屏。"""
    log.exception('未处理异常：%s', e)
    return jsonify(code=500, message='服务异常：%s' % e), 500


# ------------------------------------------------------------------------------
# 4. 工具函数
# ------------------------------------------------------------------------------
def month_range():
    """本月起止时间。在 Python 侧算好再作为参数传入，
    这样 SQL 不依赖 GETDATE() / datetime('now') 之类的方言函数，可跨库移植。"""
    today = datetime.date.today()
    start = today.replace(day=1)
    end = (start + datetime.timedelta(days=32)).replace(day=1)
    return start.strftime('%Y-%m-%d'), end.strftime('%Y-%m-%d')


def safe_int(value, default, lo, hi):
    try:
        n = int(value)
    except (TypeError, ValueError):
        return default
    return max(lo, min(n, hi))


# ------------------------------------------------------------------------------
# 5. 页面路由
# ------------------------------------------------------------------------------
@app.route('/')
def index():
    return render_template('index.html', backend=DB_BACKEND)


# ------------------------------------------------------------------------------
# 6. REST API
# ------------------------------------------------------------------------------
@app.route('/api/dashboard', methods=['GET'])
def api_dashboard():
    """看板顶部四个统计卡片：累计社团数 / 总职工数 / 待审批人数 / 本月活动场次。"""
    m_start, m_end = month_range()
    conn = get_db()
    try:
        clubs     = conn.query("SELECT COUNT(*) AS [值] FROM [社团表]")[0]['值']
        employees = conn.query("SELECT COUNT(*) AS [值] FROM [职工表]")[0]['值']
        pending   = conn.query(
            "SELECT COUNT(*) AS [值] FROM [参加表] WHERE [状态] = ?",
            (STATUS_PENDING,))[0]['值']
        acts      = conn.query(
            "SELECT COUNT(*) AS [值] FROM [活动表] WHERE [活动时间] >= ? AND [活动时间] < ?",
            (m_start, m_end))[0]['值']
        return jsonify(code=0, data={
            'clubCount':     clubs,
            'employeeCount': employees,
            'pendingCount':  pending,
            'activityCount': acts,
            'month':         m_start[:7],
        })
    except Exception as exc:
        log.exception('dashboard 查询失败')
        return jsonify(code=500, message='数据库连接或查询失败：%s' % exc), 500


@app.route('/api/applications', methods=['GET'])
def api_applications():
    """入社申请列表。status=待确认 / 已确认 / 已拒绝 / 全部；keyword 按姓名或社团名称模糊匹配。"""
    status  = request.args.get('status', STATUS_PENDING)
    keyword = (request.args.get('keyword') or '').strip()[:30]
    # 状态走白名单校验：非法值一律回落到"待确认"，避免把任意字符串带进查询条件
    if status not in (STATUS_PENDING, STATUS_ACCEPTED, STATUS_REJECTED, '全部'):
        status = STATUS_PENDING

    sql = (
        "SELECT j.[职工号], e.[姓名], e.[部门], "
        "       j.[社团编号], c.[社团名称], c.[负责人编号], l.[姓名] AS [负责人], "
        "       j.[申请日期], j.[状态], j.[审批时间], j.[审批意见], a.[姓名] AS [审批人] "
        "FROM [参加表] j "
        "INNER JOIN [职工表] e ON e.[职工号] = j.[职工号] "
        "INNER JOIN [社团表] c ON c.[社团编号] = j.[社团编号] "
        "LEFT  JOIN [职工表] l ON l.[职工号] = c.[负责人编号] "
        "LEFT  JOIN [职工表] a ON a.[职工号] = j.[审批人编号] "
        "WHERE 1 = 1")
    params = []

    if status != '全部':
        sql += " AND j.[状态] = ?"
        params.append(status)
    if keyword:
        # 通配符放在参数值里，SQL 文本中不出现字面量 %，兼容 pymssql 的 %s 风格
        sql += " AND (e.[姓名] LIKE ? OR c.[社团名称] LIKE ?)"
        params.extend([f'%{keyword}%', f'%{keyword}%'])
    sql += " ORDER BY j.[申请日期] DESC"

    conn = get_db()
    try:
        rows = conn.query(sql, params)
        return jsonify(code=0, data=rows, total=len(rows))
    except Exception as exc:
        log.exception('applications 查询失败')
        return jsonify(code=500, message='查询失败：%s' % exc), 500


@app.route('/api/approve', methods=['POST', 'OPTIONS'])
def api_approve():
    """审批：把一条"待确认"的入社申请改为"已确认"或"已拒绝"。

    业务规则：
      1) 只允许处理待确认记录，重复提交返回 409（UPDATE 的 WHERE 再带一次状态，
         形成乐观锁语义，防止两个负责人同时点"同意"）；
      2) 确认前校验社团人数上限，超额则拒绝写入；
      3) 审批结果与"审批结果通知"在同一事务中提交，要么都成功要么都回滚；
      4) 通知的发送人必须是真实存在的职工（外键约束），因此从社团负责人回退取值。
    """
    if request.method == 'OPTIONS':
        return ('', 204)

    body = request.get_json(silent=True) or {}
    emp_id  = str(body.get('职工号') or '').strip()
    club_id = str(body.get('社团编号') or '').strip()
    result  = str(body.get('结果') or '').strip()
    remark  = str(body.get('审批意见') or '').strip()[:100]
    auditor = str(body.get('审批人编号') or '').strip()

    # ---- 参数校验：白名单 + 长度限制，绝不信任前端 ----
    if result not in (STATUS_ACCEPTED, STATUS_REJECTED):
        return jsonify(code=400, message='审批结果非法，只允许"已确认"或"已拒绝"'), 400
    if not emp_id or not club_id:
        return jsonify(code=400, message='缺少职工号或社团编号'), 400
    if len(emp_id) > 20 or len(club_id) > 20:
        return jsonify(code=400, message='参数长度超限'), 400

    now = datetime.datetime.now()
    conn = get_db()
    try:
        # 1) 读取当前记录与社团信息
        rows = conn.query(
            "SELECT j.[状态], c.[负责人编号], c.[人数上限], "
            "       (SELECT COUNT(*) FROM [参加表] j2 "
            "         WHERE j2.[社团编号] = c.[社团编号] AND j2.[状态] = ?) AS [现有] "
            "FROM [参加表] j "
            "INNER JOIN [社团表] c ON c.[社团编号] = j.[社团编号] "
            "WHERE j.[职工号] = ? AND j.[社团编号] = ?",
            (STATUS_ACCEPTED, emp_id, club_id))
        if not rows:
            return jsonify(code=404, message='该申请记录不存在'), 404

        row = rows[0]
        if row['状态'] != STATUS_PENDING:
            return jsonify(code=409, message='该申请已被处理（当前状态：%s）' % row['状态']), 409

        # 2) 通过时校验人数上限（跨行聚合规则无法用 CHECK 表达，只能在事务内判断）
        if result == STATUS_ACCEPTED and row['现有'] >= row['人数上限']:
            conn.rollback()
            return jsonify(code=400,
                           message='社团名额已满（上限 %s 人），无法确认' % row['人数上限']), 400

        # 3) 确定审批人：优先用前端传入的负责人，非法或缺省时回退到社团负责人
        final_auditor = auditor if auditor and auditor != emp_id else (row['负责人编号'] or None)

        # 4) 更新审批结果
        affected = conn.execute(
            "UPDATE [参加表] SET [状态] = ?, [审批人编号] = ?, [审批时间] = ?, [审批意见] = ? "
            "WHERE [职工号] = ? AND [社团编号] = ? AND [状态] = ?",
            (result, final_auditor, now,
             remark or ('欢迎加入本社团' if result == STATUS_ACCEPTED else '暂不符合条件'),
             emp_id, club_id, STATUS_PENDING))
        if affected == 0:
            conn.rollback()
            return jsonify(code=409, message='该申请已被他人处理，请刷新列表'), 409

        # 5) 写入一条"审批结果"通知（发送人必须存在于职工表，否则违反外键约束）
        if final_auditor:
            conn.execute(
                "INSERT INTO [通知表] "
                "([通知类型], [标题], [内容], [发送人编号], [发送时间], "
                " [社团编号], [接收职工编号], [是否已读]) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                ('审批结果',
                 '入社申请%s' % ('已通过' if result == STATUS_ACCEPTED else '未通过'),
                 '您申请加入社团的审批结果为【%s】。%s' % (result, remark),
                 final_auditor, now, club_id, emp_id, 0))

        conn.commit()
        return jsonify(code=0, message='审批成功',
                       data={'职工号': emp_id, '社团编号': club_id, '结果': result})
    except Exception as exc:
        conn.rollback()
        log.exception('approve 失败')
        return jsonify(code=500, message='审批失败：%s' % exc), 500


@app.route('/api/stats', methods=['GET'])
def api_stats():
    """图表数据：饼图（各社团已确认人数）+ 柱状图（各社团活动场次）。

    两处都使用 LEFT JOIN，保证"零成员 / 零活动"的社团仍然出现在图上；
    若写成 INNER JOIN，这类社团会被静默丢弃，统计口径就漏项了。
    注意过滤条件必须写在 ON 子句里：写在 WHERE 里会让 LEFT JOIN 退化为 INNER JOIN。"""
    pie_sql = (
        "SELECT c.[社团名称] AS [name], COUNT(j.[职工号]) AS [value] "
        "FROM [社团表] c "
        "LEFT JOIN [参加表] j ON j.[社团编号] = c.[社团编号] AND j.[状态] = ? "
        "GROUP BY c.[社团名称] "
        "ORDER BY COUNT(j.[职工号]) DESC")
    bar_sql = (
        "SELECT c.[社团名称] AS [name], COUNT(a.[活动编号]) AS [value] "
        "FROM [社团表] c "
        "LEFT JOIN [活动表] a ON a.[社团编号] = c.[社团编号] "
        "GROUP BY c.[社团名称] "
        "ORDER BY COUNT(a.[活动编号]) DESC")
    conn = get_db()
    try:
        return jsonify(code=0, data={
            'pie': conn.query(pie_sql, (STATUS_ACCEPTED,)),
            'bar': conn.query(bar_sql),
            'generatedAt': datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        })
    except Exception as exc:
        log.exception('stats 查询失败')
        return jsonify(code=500, message='统计查询失败：%s' % exc), 500


@app.route('/api/notices', methods=['GET'])
def api_notices():
    """最近通知列表（看板滚动区数据源）。"""
    limit = safe_int(request.args.get('limit'), 8, 1, 50)
    sql = (
        "SELECT n.[通知编号], n.[通知类型], n.[标题], n.[内容], n.[发送时间], "
        "       e.[姓名] AS [发送人], c.[社团名称] "
        "FROM [通知表] n "
        "LEFT JOIN [职工表] e ON e.[职工号] = n.[发送人编号] "
        "LEFT JOIN [社团表] c ON c.[社团编号] = n.[社团编号] "
        "ORDER BY n.[发送时间] DESC")
    conn = get_db()
    try:
        rows = conn.query(sql, (), limit=limit)
        return jsonify(code=0, data=rows, total=len(rows))
    except Exception as exc:
        log.exception('notices 查询失败')
        return jsonify(code=500, message='查询失败：%s' % exc), 500


@app.route('/api/health', methods=['GET'])
def api_health():
    try:
        get_db().query("SELECT COUNT(*) AS [值] FROM [职工表]")
        return jsonify(code=0, data={'backend': DB_BACKEND, 'status': 'connected'})
    except Exception as exc:
        return jsonify(code=500, data={'backend': DB_BACKEND},
                       message='数据库不可用：%s' % exc), 500


# ------------------------------------------------------------------------------
# 7. 演示库初始化（仅 DB_BACKEND=sqlite 时使用，方便无 SQL Server 环境看效果）
# ------------------------------------------------------------------------------
def init_demo_db():
    import sqlite3
    if os.path.exists(SQLITE_PATH):
        return
    log.info('未发现演示库，正在创建 %s', SQLITE_PATH)
    conn = sqlite3.connect(SQLITE_PATH)
    cur = conn.cursor()
    cur.executescript("""
        CREATE TABLE 职工表(职工号 TEXT PRIMARY KEY, 姓名 TEXT, 性别 TEXT,
                            年龄 INTEGER, 部门 TEXT, 联系电话 TEXT);
        CREATE TABLE 社团表(社团编号 TEXT PRIMARY KEY, 社团名称 TEXT, 类别 TEXT,
                            负责人编号 TEXT, 活动地点 TEXT, 人数上限 INTEGER, 状态 TEXT);
        CREATE TABLE 参加表(职工号 TEXT, 社团编号 TEXT, 申请日期 TEXT, 状态 TEXT,
                            审批人编号 TEXT, 审批时间 TEXT, 审批意见 TEXT,
                            PRIMARY KEY(职工号, 社团编号));
        CREATE TABLE 活动表(活动编号 TEXT PRIMARY KEY, 活动名称 TEXT, 社团编号 TEXT,
                            活动时间 TEXT, 活动地点 TEXT, 人数限额 INTEGER, 状态 TEXT);
        CREATE TABLE 通知表(通知编号 INTEGER PRIMARY KEY AUTOINCREMENT, 通知类型 TEXT,
                            标题 TEXT, 内容 TEXT, 发送人编号 TEXT, 发送时间 TEXT,
                            活动编号 TEXT, 社团编号 TEXT, 接收职工编号 TEXT, 是否已读 INTEGER);
    """)

    emps = [('100001', '张伟', '男', 38, '教务处', '13800000001'),
            ('100002', '李娜', '女', 34, '计算机学院', '13800000002'),
            ('100003', '王强', '男', 41, '机械学院', '13800000003'),
            ('100004', '赵敏', '女', 31, '外国语学院', '13800000004'),
            ('100005', '陈刚', '男', 36, '总务处', '13800000005'),
            ('100006', '刘芳', '女', 33, '财务处', '13800000006'),
            ('100007', '孙浩', '男', 29, '体育学院', '13800000007'),
            ('100008', '周雪', '女', 35, '图书馆', '13800000008'),
            ('100009', '吴磊', '男', 30, '计算机学院', '13800000009'),
            ('100010', '郑洁', '女', 27, '学工处', '13800000010')]
    clubs = [('C001', '篮球社', '体育类', '100007', '西区体育馆', 30, '正常'),
             ('C002', '摄影协会', '文艺类', '100002', '艺术楼205', 25, '正常'),
             ('C003', '读书社', '学术类', '100004', '图书馆报告厅', 40, '正常'),
             ('C004', '志愿者服务队', '公益类', '100001', '行政楼101', 50, '正常'),
             ('C005', '羽毛球社', '体育类', '100005', '东区风雨球馆', 20, '正常'),
             ('C006', '合唱团', '文艺类', '100006', '音乐厅', 35, '正常')]

    this_month = datetime.date.today().replace(day=1).strftime('%Y-%m')
    acts = [('A00001', '春季师生篮球友谊赛', 'C001', '2026-04-20 15:00:00', '西区体育馆', 20, '已结束'),
            ('A00002', '校园秋色外拍活动', 'C002', '2026-10-09 08:30:00', '校门集合', 15, '已结束'),
            ('A00003', '《乡土中国》读书会', 'C003', f'{this_month}-12 19:00:00', '图书馆报告厅', 30, '报名中'),
            ('A00004', '社区敬老志愿服务', 'C004', f'{this_month}-18 09:00:00', '南湖社区', 25, '报名中'),
            ('A00005', '迎新年长跑活动', 'C001', f'{this_month}-25 07:30:00', '南校区操场', 50, '报名中'),
            ('A00006', '红歌合唱排练', 'C006', '2026-09-28 19:00:00', '音乐厅', 20, '已结束'),
            ('A00007', '教职工趣味运动会', 'C004', '2026-11-08 08:30:00', '北校区田径场', 60, '已结束')]
    joins = [('100001', 'C001', '2026-03-05 09:12:00', '已确认', '100007', '2026-03-06 10:00:00', '欢迎加入'),
             ('100002', 'C001', '2026-03-06 14:20:00', '已拒绝', '100007', '2026-03-07 09:30:00', '名额已满'),
             ('100003', 'C001', '2026-03-08 16:05:00', '已确认', '100007', '2026-03-09 08:40:00', ''),
             ('100004', 'C002', '2026-04-02 10:00:00', '已确认', '100002', '2026-04-03 11:00:00', '有基础'),
             ('100005', 'C002', '2026-11-10 15:30:00', '待确认', None, None, None),
             ('100006', 'C003', '2026-05-06 09:00:00', '已确认', '100004', '2026-05-07 10:10:00', ''),
             ('100007', 'C003', '2026-11-14 11:25:00', '待确认', None, None, None),
             ('100008', 'C004', '2026-06-01 08:30:00', '已确认', '100001', '2026-06-02 09:00:00', ''),
             ('100009', 'C004', '2026-11-18 13:40:00', '待确认', None, None, None),
             ('100010', 'C005', '2026-11-20 17:00:00', '待确认', None, None, None),
             ('100001', 'C003', '2026-11-21 09:15:00', '待确认', None, None, None),
             ('100002', 'C006', '2026-09-10 10:20:00', '已确认', '100006', '2026-09-11 09:00:00', '音色条件符合')]
    notices = [('活动通知', '趣味运动会圆满结束', '感谢各位职工的参与，成绩单将在工会网站公示。',
                '100001', '2026-11-08 18:00:00', 'A00007', 'C004', 1),
               ('活动通知', '迎新年长跑活动报名中', '25 日 07:30 南校区操场集合，5 公里健康跑。',
                '100007', '2026-11-20 09:30:00', 'A00005', 'C001', 0),
               ('社团公告', '敬老志愿服务集合通知', '本月 18 日 09:00 行政楼前集合，请携带工作证。',
                '100001', '2026-11-21 16:00:00', 'A00004', 'C004', 0),
               ('活动通知', '乡土中国读书会预告', '本月 12 日 19:00 图书馆报告厅，由文学院教师领读。',
                '100004', '2026-11-22 10:00:00', 'A00003', 'C003', 0),
               ('审批结果', '入社申请已通过', '您申请加入合唱团已通过审核。',
                '100006', '2026-09-11 09:05:00', None, 'C006', 1),
               ('社团公告', '摄影协会影展征稿', '年度影展现面向全校职工征稿，截稿 12 月 30 日。',
                '100002', '2026-11-23 14:20:00', None, 'C002', 0)]

    cur.executemany("INSERT INTO 职工表 VALUES(?,?,?,?,?,?)", emps)
    cur.executemany("INSERT INTO 社团表 VALUES(?,?,?,?,?,?,?)", clubs)
    cur.executemany("INSERT INTO 活动表 VALUES(?,?,?,?,?,?,?)", acts)
    cur.executemany("INSERT INTO 参加表 VALUES(?,?,?,?,?,?,?)", joins)
    cur.executemany("INSERT INTO 通知表(通知类型,标题,内容,发送人编号,发送时间,活动编号,社团编号,是否已读)"
                    " VALUES(?,?,?,?,?,?,?,?)", notices)
    conn.commit()
    conn.close()


if DB_BACKEND == 'sqlite':
    init_demo_db()


if __name__ == '__main__':
    port = int(os.getenv('PORT', '5000'))
    log.info('职工社团活动管理系统启动，数据后端=%s，端口=%s', DB_BACKEND, port)
    # debug 开关同样由环境变量控制，生产环境务必保持关闭
    app.run(host='0.0.0.0', port=port,
            debug=os.getenv('FLASK_DEBUG', '0') == '1',
            threaded=True)
