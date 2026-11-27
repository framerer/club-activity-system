# -*- coding: utf-8 -*-
"""
================================================================================
 职工社团活动管理系统 —— Flask 后端服务（app.py）
================================================================================
 技术栈：Python 3 + Flask + pymssql / pyodbc（SQL Server 2012+）
 数据表：Employee / Club / JoinClub / Activity / JoinActivity / Notice

 页面：
   GET  /                    管理后台
   GET  /portal              兼容旧链接，自动跳转登录页
   GET  /user                职工端：活动广场 / 社团广场 / 我的社团 / 我的活动 / 个人中心

 接口清单：
   GET  /api/admin/options   发布活动所需社团与职工选项
   GET  /api/admin/clubs     社团列表（GET）/ 新增社团（POST，仅系统管理员）
   DELETE /api/admin/clubs/<id> 完整删除社团及其成员申请、活动、报名与通知
   GET  /api/admin/employees 职工列表（GET）/ 新增职工（POST）
   DELETE /api/admin/employees/<id> 删除无关联数据的职工（仅系统管理员）
   GET  /api/admin/activities 活动列表与发布（POST）
   PUT  /api/admin/activities/<id> 更新活动
   DELETE /api/admin/activities/<id> 删除活动及其报名与关联通知
   GET  /api/admin/activities/<id>/enrollments 报名名单
   PUT  /api/admin/activities/<id>/enrollments/<emp_id> 更新签到或请假状态
   DELETE /api/user/enrollments/<act_id> 职工在报名截止前取消报名
   GET  /api/dashboard       看板四个统计卡片
   GET  /api/applications    入社申请列表（?status=待确认|全部&keyword=）
   POST /api/approve         审批（同意 / 拒绝）
   GET  /api/stats           图表数据（饼图 + 柱状图）
   GET  /api/notices         最近通知（?limit=8）
   GET  /api/user/profile    当前职工资料与角色信息（GET）/ 修改本人资料（PUT）
   GET  /api/user/activities 职工活动列表与筛选
   POST /api/user/enroll     活动报名（actId）
   DELETE /api/user/enrollments/<act_id> 截止前取消报名
   GET  /api/user/clubs    社团广场列表与筛选（keyword / type）
   POST /api/user/clubs/<id>/apply 申请加入社团
   DELETE /api/user/clubs/<id> 退出社团或撤销申请
   GET  /api/user/clubs/mine 我的已加入社团
   GET  /api/user/activities/mine 我的已确认活动报名与签到状态
   GET  /api/health          连通性自检

 运行方式：
   1) 连接 SQL Server（Windows 集成认证或账号认证，见 README）
      Windows:  set DB_BACKEND=mssql && set MSSQL_SERVER=127.0.0.1 ^
                set MSSQL_USER=sa && set MSSQL_PASSWORD=你的密码 && set MSSQL_DB=ClubDB
      Linux/Mac: export DB_BACKEND=mssql MSSQL_SERVER=127.0.0.1 MSSQL_USER=sa \
                 MSSQL_PASSWORD=你的密码 MSSQL_DB=ClubDB
      pip install flask pymssql pyodbc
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
import hmac
import logging
import re
from functools import wraps

from flask import Flask, g, jsonify, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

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

MSSQL_AUTH = os.getenv('MSSQL_AUTH', 'sql').lower()
MSSQL_ODBC_DRIVER = os.getenv('MSSQL_ODBC_DRIVER', 'ODBC Driver 18 for SQL Server')

# 页面与接口同源部署时其实不需要 CORS；保留配置只为前后端分离调试方便
CORS_ORIGINS = [o.strip() for o in os.getenv('CORS_ORIGINS', '*').split(',')]

STATUS_PENDING  = '待确认'
STATUS_ACCEPTED = '已确认'
STATUS_REJECTED = '已拒绝'
CLUB_TYPES = ('体育类', '文艺类', '学术类', '公益类', '其他')

# 社团成员口径：负责人天然是成员；若负责人已有“已确认”入社记录，不重复计数。
CLUB_MEMBER_COUNT_SQL = (
    "(SELECT COUNT(*) FROM JoinClub jm "
    "WHERE jm.ClubID = c.ClubID AND jm.JoinStatus = ? AND jm.EmpID <> c.LeaderID) + 1"
)
DEFAULT_EMPLOYEE_PASSWORD = os.getenv('DEFAULT_EMPLOYEE_PASSWORD', '000000')
ADMIN_EMP_IDS = tuple(
    value.strip() for value in os.getenv('ADMIN_EMP_IDS', '100001').split(',')
    if value.strip())

app = Flask(__name__)
app.secret_key = os.getenv('SECRET_KEY') or os.urandom(32)
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE='Lax',
)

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
            if MSSQL_AUTH not in ('sql', 'windows'):
                raise ValueError('不支持的 MSSQL_AUTH：%s（可选 sql / windows）' % MSSQL_AUTH)
            if MSSQL_AUTH == 'windows':
                import pyodbc
                self.driver = 'pyodbc'
                self.raw = pyodbc.connect(
                    driver=MSSQL_ODBC_DRIVER,
                    server=MSSQL_CONF['server'],
                    database=MSSQL_CONF['database'],
                    trusted_connection='yes',
                    encrypt='yes',
                    trustservercertificate='yes',
                    autocommit=False,
                    timeout=10)
            else:
                import pymssql
                self.driver = 'pymssql'
                self.raw = pymssql.connect(
                    server=MSSQL_CONF['server'], user=MSSQL_CONF['user'],
                    password=MSSQL_CONF['password'], database=MSSQL_CONF['database'],
                    port=MSSQL_CONF['port'], charset=MSSQL_CONF['charset'],
                    login_timeout=10, timeout=30, autocommit=False)
        elif backend == 'sqlite':
            import sqlite3
            self.driver = 'sqlite'
            self.raw = sqlite3.connect(SQLITE_PATH, check_same_thread=False)
            self.raw.row_factory = sqlite3.Row
        else:
            raise ValueError('不支持的 DB_BACKEND：%s（可选 mssql / sqlite）' % backend)

    # ---- 方言处理 ----
    def _sql(self, sql):
        """pymssql 用 %s 占位符。SQL 文本中不出现字面量 %（通配符一律放在参数值里），
        因此这里的替换是安全的。"""
        return sql.replace('?', '%s') if self.driver == 'pymssql' else sql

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
            columns = [column[0] for column in cur.description]
            return [normalize(dict(zip(columns, row))) for row in cur.fetchall()]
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


@app.errorhandler(405)
def method_not_allowed(e):
    if request.path.startswith('/api/'):
        return jsonify(code=405, message='请求方法不被允许'), 405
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


def password_hash(password):
    return generate_password_hash(password, method='pbkdf2:sha256', salt_length=16)


def get_auth_user():
    if 'auth_user' in g:
        return g.auth_user
    emp_id = session.get('auth_emp_id')
    if not emp_id:
        return None
    conn = get_db()
    rows = conn.query(
        'SELECT EmpID AS [id], EName AS [name], EDept AS [dept], '
        'EEmployStatus AS [status], PasswordHash AS [passwordHash], '
        'MustChangePassword AS [mustChangePassword] FROM Employee WHERE EmpID = ?',
        (emp_id,))
    if not rows or rows[0]['status'] != '在职':
        session.pop('auth_emp_id', None)
        session.pop('auth_role', None)
        g.auth_user = None
        return None
    clubs = conn.query(
        'SELECT ClubID AS [id], ClubName AS [name] FROM Club '
        'WHERE LeaderID = ? ORDER BY ClubName', (emp_id,))
    role = 'admin' if emp_id in ADMIN_EMP_IDS else ('leader' if clubs else 'employee')
    role_label = {'admin': '系统管理员', 'leader': '社团负责人', 'employee': '职工'}[role]
    user = dict(rows[0])
    user.update(role=role, roleLabel=role_label, clubs=clubs,
                mustChangePassword=bool(rows[0]['mustChangePassword']))
    session['auth_role'] = role
    g.auth_user = user
    return user


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if request.method == 'OPTIONS':
            return ('', 204)
        user = get_auth_user()
        if not user:
            return jsonify(code=401, message='请先登录'), 401
        return view(*args, **kwargs)
    return wrapped


def admin_required(admin_only=False):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if request.method == 'OPTIONS':
                return ('', 204)
            user = get_auth_user()
            if not user:
                return jsonify(code=401, message='请先登录管理端'), 401
            if user['role'] == 'employee':
                return jsonify(code=403, message='当前账号没有管理权限'), 403
            if admin_only and user['role'] != 'admin':
                return jsonify(code=403, message='仅系统管理员可以执行该操作'), 403
            return view(*args, **kwargs)
        return wrapped
    return decorator


def club_scope(alias='c'):
    user = get_auth_user()
    if user['role'] == 'admin':
        return '', []
    club_ids = [club['id'] for club in user['clubs']]
    if not club_ids:
        return ' AND 1 = 0', []
    placeholders = ','.join('?' for _ in club_ids)
    qualifier = f'{alias}.' if alias else ''
    return f' AND {qualifier}ClubID IN ({placeholders})', club_ids


def can_manage_club(club_id):
    user = get_auth_user()
    if user['role'] == 'admin':
        return True
    return any(club['id'] == club_id for club in user['clubs'])


# ------------------------------------------------------------------------------
# 5. 页面路由
# ------------------------------------------------------------------------------
@app.route('/favicon.ico')
def favicon():
    return ('', 204)


@app.route('/')
def index():
    user = get_auth_user()
    if not user:
        return redirect(url_for('login_page', next='/'))
    if user['role'] == 'employee':
        return redirect(url_for('user_index'))
    return render_template('index.html', backend=DB_BACKEND)


@app.route('/login')
def login_page():
    return render_template('login.html', backend=DB_BACKEND,
                           change_mode=False, default_password=DEFAULT_EMPLOYEE_PASSWORD)


@app.route('/change-password')
@login_required
def change_password_page():
    return render_template('login.html', backend=DB_BACKEND,
                           change_mode=True, default_password=DEFAULT_EMPLOYEE_PASSWORD)


@app.route('/user')
def user_index():
    user = get_auth_user()
    if not user:
        return redirect(url_for('login_page', next='/user'))
    return render_template('user.html', backend=DB_BACKEND)


@app.route('/api/auth/login', methods=['POST'])
def api_auth_login():
    body = request.get_json(silent=True) or {}
    emp_id = str(body.get('empId') or '').strip()
    password = str(body.get('password') or '')
    mode = str(body.get('mode') or 'employee').strip()
    if not re.fullmatch(r'\d{6}', emp_id):
        return jsonify(code=400, message='请输入 6 位数字职工号'), 400
    if not password or len(password) > 128:
        return jsonify(code=400, message='请输入登录密码'), 400
    if mode not in ('employee', 'admin'):
        return jsonify(code=400, message='请选择登录入口'), 400

    conn = get_db()
    try:
        rows = conn.query(
            'SELECT EmpID AS [id], EName AS [name], EDept AS [dept], '
            'EEmployStatus AS [status], PasswordHash AS [passwordHash], '
            'MustChangePassword AS [mustChangePassword] FROM Employee WHERE EmpID = ?',
            (emp_id,))
        if not rows or rows[0]['status'] != '在职':
            return jsonify(code=401, message='职工号或密码不正确'), 401
        employee = rows[0]
        stored_hash = employee['passwordHash']
        if stored_hash:
            valid = check_password_hash(stored_hash, password)
        else:
            valid = hmac.compare_digest(password, DEFAULT_EMPLOYEE_PASSWORD)
        if not valid:
            return jsonify(code=401, message='职工号或密码不正确'), 401

        clubs = conn.query(
            'SELECT ClubID AS [id], ClubName AS [name] FROM Club '
            'WHERE LeaderID = ? ORDER BY ClubName', (emp_id,))
        role = 'admin' if emp_id in ADMIN_EMP_IDS else ('leader' if clubs else 'employee')
        if mode == 'admin' and role == 'employee':
            return jsonify(code=403, message='该账号不是社团负责人或系统管理员'), 403
        if not stored_hash:
            conn.execute('UPDATE Employee SET PasswordHash = ?, MustChangePassword = 0 WHERE EmpID = ?',
                         (password_hash(DEFAULT_EMPLOYEE_PASSWORD), emp_id))
            conn.commit()
        session.clear()
        session['auth_emp_id'] = emp_id
        session['auth_role'] = role
        session['emp_id'] = emp_id
        role_label = {'admin': '系统管理员', 'leader': '社团负责人', 'employee': '职工'}[role]
        target = url_for('user_index') if mode == 'employee' else url_for('index')
        return jsonify(code=0, message='登录成功', data={
            'id': emp_id, 'name': employee['name'], 'role': role,
            'roleLabel': role_label, 'clubs': clubs,
            'mustChangePassword': False,
            'redirect': target})
    except Exception as exc:
        conn.rollback()
        log.exception('登录失败')
        return jsonify(code=500, message='登录失败：%s' % exc), 500


@app.route('/api/auth/me', methods=['GET'])
@login_required
def api_auth_me():
    user = get_auth_user()
    return jsonify(code=0, data={
        'id': user['id'], 'name': user['name'], 'dept': user['dept'],
        'role': user['role'], 'roleLabel': user['roleLabel'], 'clubs': user['clubs'],
        'mustChangePassword': user['mustChangePassword']})


@app.route('/api/auth/logout', methods=['POST'])
def api_auth_logout():
    session.clear()
    return jsonify(code=0, message='已退出登录')


@app.route('/api/auth/change-password', methods=['POST'])
@login_required
def api_auth_change_password():
    body = request.get_json(silent=True) or {}
    current_password = str(body.get('currentPassword') or '')
    new_password = str(body.get('newPassword') or '')
    confirm_password = str(body.get('confirmPassword') or '')
    if not current_password or len(current_password) > 128:
        return jsonify(code=400, message='请输入当前密码'), 400
    if len(new_password) < 8 or len(new_password) > 64:
        return jsonify(code=400, message='新密码长度必须为 8—64 位'), 400
    if new_password != confirm_password:
        return jsonify(code=400, message='两次输入的新密码不一致'), 400
    if new_password == DEFAULT_EMPLOYEE_PASSWORD:
        return jsonify(code=400, message='新密码不能与默认密码相同'), 400

    user = get_auth_user()
    stored_hash = user['passwordHash']
    valid = check_password_hash(stored_hash, current_password) if stored_hash else (
        hmac.compare_digest(current_password, DEFAULT_EMPLOYEE_PASSWORD))
    if not valid:
        return jsonify(code=400, message='当前密码不正确'), 400
    conn = get_db()
    try:
        conn.execute('UPDATE Employee SET PasswordHash = ?, MustChangePassword = 0 WHERE EmpID = ?',
                     (password_hash(new_password), user['id']))
        conn.commit()
        user['passwordHash'] = None
        user['mustChangePassword'] = False
        target = url_for('user_index') if user['role'] == 'employee' else url_for('index')
        return jsonify(code=0, message='密码修改成功', data={'redirect': target})
    except Exception as exc:
        conn.rollback()
        log.exception('修改密码失败')
        return jsonify(code=500, message='密码修改失败：%s' % exc), 500


# ------------------------------------------------------------------------------
# 6. REST API
# ------------------------------------------------------------------------------
@app.route('/api/user/profile', methods=['GET', 'PUT'])
@login_required
def api_user_profile():
    user = get_auth_user()
    conn = get_db()

    def read_profile():
        rows = conn.query(
            'SELECT EmpID AS [id], EName AS [name], EGender AS [gender], '
            '       EBirthDate AS [birthDate], EDept AS [dept], EPhone AS [phone], '
            '       EEmail AS [email], HireDate AS [hireDate], '
            '       EEmployStatus AS [status] FROM Employee WHERE EmpID = ?', (user['id'],))
        profile = rows[0]
        birth = datetime.date.fromisoformat(str(profile['birthDate'])[:10])
        today = datetime.date.today()
        profile['age'] = today.year - birth.year - ((today.month, today.day) < (birth.month, birth.day))
        return profile

    if request.method == 'GET':
        try:
            return jsonify(code=0, data={
                'current': read_profile(),
                'auth': {'role': user['role'], 'roleLabel': user['roleLabel'], 'clubs': user['clubs']}})
        except Exception:
            log.exception('user profile 查询失败')
            return jsonify(code=500, message='个人资料读取失败'), 500

    body = request.get_json(silent=True) or {}
    name = str(body.get('name') or '').strip()
    gender = str(body.get('gender') or '').strip()
    phone = str(body.get('phone') or '').strip()
    email = str(body.get('email') or '').strip()
    if not name or len(name) > 20:
        return jsonify(code=400, message='请输入 1—20 个字的姓名'), 400
    if gender not in ('男', '女'):
        return jsonify(code=400, message='请选择性别'), 400
    if len(phone) > 20:
        return jsonify(code=400, message='联系电话不能超过 20 个字符'), 400
    if len(email) > 50 or (email and not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', email)):
        return jsonify(code=400, message='请输入有效邮箱（不超过 50 个字符）'), 400
    try:
        birth_date = datetime.date.fromisoformat(str(body.get('birthDate') or ''))
    except (TypeError, ValueError):
        return jsonify(code=400, message='请选择有效出生日期'), 400
    today = datetime.date.today()
    try:
        adult_date = today.replace(year=today.year - 18)
    except ValueError:
        adult_date = today.replace(year=today.year - 18, day=28)
    if birth_date > adult_date:
        return jsonify(code=400, message='职工必须年满 18 周岁'), 400

    try:
        if email and conn.query(
                'SELECT EmpID AS [id] FROM Employee WHERE EmpID <> ? AND LOWER(EEmail) = LOWER(?)',
                (user['id'], email)):
            conn.rollback()
            return jsonify(code=409, message='邮箱已被其他职工使用'), 409
        conn.execute(
            'UPDATE Employee SET EName = ?, EGender = ?, EBirthDate = ?, '
            'EPhone = ?, EEmail = ? WHERE EmpID = ?',
            (name, gender, birth_date, phone or None, email or None, user['id']))
        profile = read_profile()
        conn.commit()
        user['name'] = profile['name']
        user['dept'] = profile['dept']
        return jsonify(code=0, message='个人资料已保存', data={
            'current': profile,
            'auth': {'role': user['role'], 'roleLabel': user['roleLabel'], 'clubs': user['clubs']}})
    except Exception:
        conn.rollback()
        log.exception('user profile 更新失败')
        return jsonify(code=500, message='个人资料保存失败，请稍后重试'), 500


@app.route('/api/user/activities', methods=['GET'])
@login_required
def api_user_activities():
    view = request.args.get('view', 'open')
    if view not in ('open', 'all', 'ended'):
        view = 'open'
    keyword = (request.args.get('keyword') or '').strip()[:50]
    club_type = (request.args.get('type') or '').strip()[:10]
    if club_type not in CLUB_TYPES:
        club_type = ''

    now = datetime.datetime.now()
    conditions = []
    params = [STATUS_ACCEPTED]
    if view == 'open':
        conditions.append('a.ActStatus = ?')
        params.append('报名中')
        conditions.append('(a.EnrollDeadline IS NULL OR a.EnrollDeadline > ?)')
        params.append(now)
    elif view == 'ended':
        conditions.append('a.ActStatus = ?')
        params.append('已结束')
    if keyword:
        conditions.append('(a.ActName LIKE ? OR c.ClubName LIKE ? OR a.ActPlace LIKE ?)')
        pattern = f'%{keyword}%'
        params.extend([pattern, pattern, pattern])
    if club_type:
        conditions.append('c.ClubType = ?')
        params.append(club_type)

    where_sql = ' WHERE ' + ' AND '.join(conditions) if conditions else ''
    sql = (
        "SELECT a.ActID AS [id], a.ActName AS [name], a.ActTime AS [time], "
        "       a.ActPlace AS [place], a.EnrollDeadline AS [deadline], "
        "       a.MaxNum AS [capacity], a.ActStatus AS [status], a.ActDesc AS [description], "
        "       c.ClubName AS [club], c.ClubType AS [type], "
        "       (SELECT COUNT(*) FROM JoinActivity ja "
        "         WHERE ja.ActID = a.ActID AND ja.JAStatus = ?) AS [enrolled] "
        "FROM Activity a INNER JOIN Club c ON c.ClubID = a.ClubID"
        + where_sql +
        " ORDER BY CASE WHEN a.ActTime >= ? THEN 0 ELSE 1 END, a.ActTime ASC")
    params.append(now)

    conn = get_db()
    try:
        rows = conn.query(sql, params)
        enrollment_map = {}
        emp_id = session.get('emp_id')
        if emp_id:
            enrollments = conn.query(
                "SELECT ActID AS [id], JAStatus AS [status] FROM JoinActivity WHERE EmpID = ?",
                (emp_id,))
            enrollment_map = {row['id']: row['status'] for row in enrollments}

        for row in rows:
            deadline = datetime.datetime.fromisoformat(row['deadline']) if row['deadline'] else None
            my_status = enrollment_map.get(row['id'])
            if my_status in (STATUS_PENDING, STATUS_ACCEPTED):
                signup_state = 'enrolled'
            elif row['status'] != '报名中':
                signup_state = row['status']
            elif deadline and deadline <= now:
                signup_state = 'closed'
            elif row['capacity'] is not None and row['enrolled'] >= row['capacity']:
                signup_state = 'full'
            else:
                signup_state = 'open'
            row['myStatus'] = my_status
            row['signupState'] = signup_state
            row['canEnroll'] = signup_state == 'open'
            row['remaining'] = (max(0, row['capacity'] - row['enrolled'])
                                if row['capacity'] is not None else None)
        return jsonify(code=0, data=rows)
    except Exception as exc:
        log.exception('user activities 查询失败')
        return jsonify(code=500, message='活动读取失败：%s' % exc), 500


@app.route('/api/user/clubs', methods=['GET'])
@login_required
def api_user_clubs():
    keyword = (request.args.get('keyword') or '').strip()[:50]
    club_type = (request.args.get('type') or '').strip()[:10]
    if club_type not in CLUB_TYPES:
        club_type = ''
    conditions = ['c.ClubStatus = ?']
    params = ['正常']
    if keyword:
        conditions.append('(c.ClubName LIKE ? OR c.ClubPlace LIKE ? OR c.ClubDesc LIKE ?)')
        pattern = '%' + keyword + '%'
        params.extend([pattern, pattern, pattern])
    if club_type:
        conditions.append('c.ClubType = ?')
        params.append(club_type)

    emp_id = session.get('emp_id')
    conn = get_db()
    try:
        rows = conn.query(
            "SELECT c.ClubID AS [id], c.ClubName AS [name], c.ClubType AS [type], "
            "       c.LeaderID AS [leaderId], e.EName AS [leader], c.ClubPlace AS [place], "
            "       c.FoundDate AS [founded], c.MaxMembers AS [capacity], c.ClubDesc AS [description], "
            "       " + CLUB_MEMBER_COUNT_SQL + " AS [memberCount], "
            "       (SELECT j2.JoinStatus FROM JoinClub j2 WHERE j2.ClubID = c.ClubID AND j2.EmpID = ?) AS [membership] "
            "FROM Club c INNER JOIN Employee e ON e.EmpID = c.LeaderID "
            "WHERE " + ' AND '.join(conditions) + ' ORDER BY c.ClubName',
            [STATUS_ACCEPTED, emp_id or ''] + params)
        for row in rows:
            row['isLeader'] = row['leaderId'] == emp_id
        return jsonify(code=0, data=rows)
    except Exception as exc:
        log.exception('user clubs 查询失败')
        return jsonify(code=500, message='社团读取失败：%s' % exc), 500


@app.route('/api/user/clubs/mine', methods=['GET'])
@login_required
def api_user_clubs_mine():
    emp_id = session.get('emp_id')
    if not emp_id:
        return jsonify(code=401, message='请先选择职工身份'), 401
    conn = get_db()
    try:
        rows = conn.query(
            "SELECT c.ClubID AS [id], c.ClubName AS [name], c.ClubType AS [type], "
            "       c.LeaderID AS [leaderId], e.EName AS [leader], c.ClubPlace AS [place], "
            "       c.FoundDate AS [founded], c.MaxMembers AS [capacity], c.ClubDesc AS [description], "
            "       c.ClubStatus AS [clubStatus], j.JoinDate AS [joinDate], j.AuditTime AS [joinedAt], "
            "       " + CLUB_MEMBER_COUNT_SQL + " AS [memberCount] "
            "FROM Club c INNER JOIN Employee e ON e.EmpID = c.LeaderID "
            "LEFT JOIN JoinClub j ON j.ClubID = c.ClubID AND j.EmpID = ? AND j.JoinStatus = ? "
            "WHERE j.EmpID IS NOT NULL OR c.LeaderID = ? "
            "ORDER BY CASE WHEN c.LeaderID = ? THEN 0 ELSE 1 END, j.JoinDate DESC",
            (STATUS_ACCEPTED, emp_id, STATUS_ACCEPTED, emp_id, emp_id))
        for row in rows:
            row['membership'] = STATUS_ACCEPTED
            row['isLeader'] = row['leaderId'] == emp_id
        return jsonify(code=0, data=rows)
    except Exception as exc:
        log.exception('user clubs mine 查询失败')
        return jsonify(code=500, message='我的社团读取失败：%s' % exc), 500


@app.route('/api/user/clubs/<club_id>/apply', methods=['POST'])
@login_required
def api_user_club_apply(club_id):
    emp_id = session.get('emp_id')
    if not emp_id:
        return jsonify(code=401, message='请先选择职工身份'), 401
    club_id = str(club_id or '').strip()
    if not club_id or len(club_id) > 20:
        return jsonify(code=400, message='社团编号格式不正确'), 400

    now = datetime.datetime.now()
    conn = get_db()
    try:
        locked = conn.execute('UPDATE Club SET ClubName = ClubName WHERE ClubID = ?', (club_id,))
        if locked == 0:
            conn.rollback()
            return jsonify(code=404, message='社团不存在'), 404
        employee = conn.query(
            'SELECT EmpID AS [id], EEmployStatus AS [status] FROM Employee WHERE EmpID = ?',
            (emp_id,))
        if not employee:
            conn.rollback()
            session.pop('emp_id', None)
            return jsonify(code=401, message='当前职工身份已失效，请重新选择'), 401
        if employee[0]['status'] == '离职':
            conn.rollback()
            return jsonify(code=403, message='离职职工不能申请加入社团'), 403
        club = conn.query(
            'SELECT ClubID AS [id], LeaderID AS [leaderId], ClubStatus AS [status], '
            'MaxMembers AS [capacity] FROM Club WHERE ClubID = ?', (club_id,))[0]
        if club['status'] != '正常':
            conn.rollback()
            return jsonify(code=409, message='该社团已解散，不能申请加入'), 409
        if club['leaderId'] == emp_id:
            conn.rollback()
            return jsonify(code=409, message='你是本社团负责人，无需申请加入'), 409

        existing = conn.query(
            'SELECT JoinStatus AS [status] FROM JoinClub WHERE EmpID = ? AND ClubID = ?',
            (emp_id, club_id))
        if existing and existing[0]['status'] in (STATUS_PENDING, STATUS_ACCEPTED):
            conn.rollback()
            return jsonify(code=409, message='你已经申请或加入该社团'), 409
        enrolled = conn.query(
            'SELECT COUNT(*) AS [value] FROM JoinClub '
            'WHERE ClubID = ? AND JoinStatus = ? AND EmpID <> ?',
            (club_id, STATUS_ACCEPTED, club['leaderId']))[0]['value']
        if enrolled + 1 >= club['capacity']:
            conn.rollback()
            return jsonify(code=409, message='社团名额已满'), 409

        if existing:
            conn.execute(
                'UPDATE JoinClub SET JoinDate = ?, JoinStatus = ?, AuditorID = NULL, '
                'AuditTime = NULL, AuditRemark = NULL WHERE EmpID = ? AND ClubID = ?',
                (now, STATUS_PENDING, emp_id, club_id))
        else:
            conn.execute(
                'INSERT INTO JoinClub (EmpID, ClubID, JoinDate, JoinStatus) VALUES (?, ?, ?, ?)',
                (emp_id, club_id, now, STATUS_PENDING))
        conn.commit()
        return jsonify(code=0, message='申请已提交，等待管理员审批', data={'status': STATUS_PENDING})
    except Exception as exc:
        conn.rollback()
        log.exception('user club apply 失败')
        return jsonify(code=500, message='申请失败：%s' % exc), 500


@app.route('/api/user/clubs/<club_id>', methods=['DELETE'])
@login_required
def api_user_club_leave(club_id):
    emp_id = session.get('emp_id')
    if not emp_id:
        return jsonify(code=401, message='请先选择职工身份'), 401
    club_id = str(club_id or '').strip()
    if not club_id or len(club_id) > 20:
        return jsonify(code=400, message='社团编号格式不正确'), 400

    conn = get_db()
    try:
        locked = conn.execute('UPDATE Club SET ClubName = ClubName WHERE ClubID = ?', (club_id,))
        if locked == 0:
            conn.rollback()
            return jsonify(code=404, message='社团不存在'), 404
        existing = conn.query(
            'SELECT JoinStatus AS [status] FROM JoinClub WHERE EmpID = ? AND ClubID = ?',
            (emp_id, club_id))
        if not existing:
            conn.rollback()
            return jsonify(code=404, message='你没有该社团的申请或成员记录'), 404
        club = conn.query('SELECT LeaderID AS [leaderId] FROM Club WHERE ClubID = ?', (club_id,))[0]
        if club['leaderId'] == emp_id:
            conn.rollback()
            return jsonify(code=409, message='社团负责人不能退出自己的社团'), 409
        conn.execute('DELETE FROM JoinClub WHERE EmpID = ? AND ClubID = ?', (emp_id, club_id))
        conn.commit()
        message = '已退出社团' if existing[0]['status'] == STATUS_ACCEPTED else '已撤销申请'
        return jsonify(code=0, message=message)
    except Exception as exc:
        conn.rollback()
        log.exception('user club leave 失败')
        return jsonify(code=500, message='操作失败：%s' % exc), 500


@app.route('/api/user/activities/mine', methods=['GET'])
@login_required
def api_user_activities_mine():
    emp_id = session.get('emp_id')
    if not emp_id:
        return jsonify(code=401, message='请先选择职工身份'), 401
    now = datetime.datetime.now()
    conn = get_db()
    try:
        rows = conn.query(
            "SELECT a.ActID AS [id], a.ActName AS [name], a.ActTime AS [time], "
            "       a.ActPlace AS [place], a.EnrollDeadline AS [deadline], "
            "       a.ActStatus AS [status], a.ActDesc AS [description], "
            "       c.ClubName AS [club], c.ClubType AS [type], "
            "       j.EnrollTime AS [enrollTime], j.JAStatus AS [enrollStatus], "
            "       j.AttendStatus AS [attendStatus], j.CheckinTime AS [checkinTime] "
            "FROM JoinActivity j INNER JOIN Activity a ON a.ActID = j.ActID "
            "INNER JOIN Club c ON c.ClubID = a.ClubID "
            "WHERE j.EmpID = ? AND j.JAStatus = ? "
            "ORDER BY CASE WHEN a.ActTime >= ? THEN 0 ELSE 1 END, a.ActTime ASC",
            (emp_id, STATUS_ACCEPTED, now))
        for row in rows:
            deadline = (datetime.datetime.fromisoformat(row['deadline'])
                        if row['deadline'] else None)
            row['canCancel'] = (
                row['status'] == '报名中'
                and (deadline is None or deadline > now)
                and row['attendStatus'] != '已签到')
        return jsonify(code=0, data=rows)
    except Exception as exc:
        log.exception('user activities mine 查询失败')
        return jsonify(code=500, message='我的活动读取失败：%s' % exc), 500


@app.route('/api/user/enroll', methods=['POST'])
@login_required
def api_user_enroll():
    emp_id = session.get('emp_id')
    if not emp_id:
        return jsonify(code=401, message='请先选择职工身份'), 401
    body = request.get_json(silent=True) or {}
    act_id = str(body.get('actId') or '').strip()
    if not act_id:
        return jsonify(code=400, message='缺少活动编号'), 400
    if len(act_id) > 20:
        return jsonify(code=400, message='活动编号格式不正确'), 400

    now = datetime.datetime.now()
    conn = get_db()
    try:
        locked = conn.execute('UPDATE Activity SET ActName = ActName WHERE ActID = ?', (act_id,))
        if locked == 0:
            conn.rollback()
            return jsonify(code=404, message='活动不存在'), 404

        rows = conn.query(
            "SELECT ActID AS [id], ActStatus AS [status], EnrollDeadline AS [deadline], "
            "       MaxNum AS [capacity] FROM Activity WHERE ActID = ?", (act_id,))
        activity = rows[0]
        deadline = datetime.datetime.fromisoformat(activity['deadline']) if activity['deadline'] else None
        if activity['status'] != '报名中':
            conn.rollback()
            return jsonify(code=409, message='该活动当前不在报名中'), 409
        if deadline and deadline <= now:
            conn.rollback()
            return jsonify(code=409, message='报名已截止'), 409

        existing = conn.query(
            "SELECT JAStatus AS [status], AttendStatus AS [attend] "
            "FROM JoinActivity WHERE EmpID = ? AND ActID = ?", (emp_id, act_id))
        if existing:
            if existing[0]['status'] in (STATUS_PENDING, STATUS_ACCEPTED):
                conn.rollback()
                return jsonify(code=409, message='你已经报名过该活动'), 409
            if existing[0]['attend'] == '已签到':
                conn.rollback()
                return jsonify(code=409, message='该活动已签到，不能重复报名'), 409

        enrolled = conn.query(
            "SELECT COUNT(*) AS [value] FROM JoinActivity "
            "WHERE ActID = ? AND JAStatus = ?", (act_id, STATUS_ACCEPTED))[0]['value']
        if activity['capacity'] is not None and enrolled >= activity['capacity']:
            conn.rollback()
            return jsonify(code=400, message='报名名额已满'), 400

        if existing:
            conn.execute(
                "UPDATE JoinActivity SET EnrollTime = ?, JAStatus = ?, "
                "AttendStatus = ?, CheckinTime = NULL WHERE EmpID = ? AND ActID = ?",
                (now, STATUS_ACCEPTED, '未签到', emp_id, act_id))
        else:
            conn.execute(
                "INSERT INTO JoinActivity (EmpID, ActID, EnrollTime, JAStatus, AttendStatus) "
                "VALUES (?, ?, ?, ?, ?)",
                (emp_id, act_id, now, STATUS_ACCEPTED, '未签到'))

        enrolled = conn.query(
            "SELECT COUNT(*) AS [value] FROM JoinActivity "
            "WHERE ActID = ? AND JAStatus = ?", (act_id, STATUS_ACCEPTED))[0]['value']
        conn.commit()
        return jsonify(code=0, message='报名成功', data={
            'actId': act_id, 'status': STATUS_ACCEPTED, 'enrolled': enrolled})
    except Exception as exc:
        conn.rollback()
        log.exception('user enroll 失败')
        return jsonify(code=500, message='报名失败：%s' % exc), 500


@app.route('/api/user/enrollments/<act_id>', methods=['DELETE'])
@login_required
def api_user_cancel_enroll(act_id):
    emp_id = session.get('emp_id')
    if not emp_id:
        return jsonify(code=401, message='请先选择职工身份'), 401
    act_id = str(act_id or '').strip()
    if not re.fullmatch(r'A\d{5}', act_id):
        return jsonify(code=400, message='活动编号格式不正确'), 400

    now = datetime.datetime.now()
    conn = get_db()
    try:
        locked = conn.execute('UPDATE Activity SET ActName = ActName WHERE ActID = ?', (act_id,))
        if locked == 0:
            conn.rollback()
            return jsonify(code=404, message='活动不存在'), 404
        rows = conn.query(
            "SELECT a.ActStatus AS [actStatus], a.EnrollDeadline AS [deadline], "
            "       j.JAStatus AS [joinStatus], j.AttendStatus AS [attendStatus] "
            "FROM JoinActivity j INNER JOIN Activity a ON a.ActID = j.ActID "
            "WHERE j.EmpID = ? AND j.ActID = ?", (emp_id, act_id))
        if not rows:
            conn.rollback()
            return jsonify(code=404, message='没有该活动的报名记录'), 404
        record = rows[0]
        if record['joinStatus'] == '已取消':
            conn.rollback()
            return jsonify(code=409, message='该活动报名已取消'), 409
        if record['joinStatus'] not in (STATUS_PENDING, STATUS_ACCEPTED):
            conn.rollback()
            return jsonify(code=409, message='当前报名状态不能取消'), 409
        if record['attendStatus'] == '已签到':
            conn.rollback()
            return jsonify(code=409, message='该活动已签到，不能取消报名'), 409
        if record['actStatus'] != '报名中':
            conn.rollback()
            return jsonify(code=409, message='活动已不在报名阶段，不能取消报名'), 409
        deadline = (datetime.datetime.fromisoformat(record['deadline'])
                    if record['deadline'] else None)
        if deadline and deadline <= now:
            conn.rollback()
            return jsonify(code=409, message='报名已截止，不能取消报名'), 409

        affected = conn.execute(
            "UPDATE JoinActivity SET JAStatus = ?, AttendStatus = ?, CheckinTime = NULL "
            "WHERE EmpID = ? AND ActID = ? AND JAStatus IN (?, ?)",
            ('已取消', '未签到', emp_id, act_id, STATUS_PENDING, STATUS_ACCEPTED))
        if affected == 0:
            conn.rollback()
            return jsonify(code=409, message='报名状态已变化，请刷新后重试'), 409
        conn.commit()
        return jsonify(code=0, message='已取消报名，名额已释放', data={
            'actId': act_id, 'status': '已取消'})
    except Exception as exc:
        conn.rollback()
        log.exception('user cancel enroll 失败')
        return jsonify(code=500, message='取消报名失败：%s' % exc), 500


@app.route('/portal')
def portal():
    return redirect(url_for('login_page'))


ACTIVITY_STATUSES = ('报名中', '进行中', '已结束', '已取消')
ATTEND_STATUSES = ('未签到', '已签到', '请假')


def parse_datetime(value, field):
    if not value:
        return None
    try:
        return datetime.datetime.fromisoformat(str(value).strip().replace('T', ' '))
    except ValueError:
        raise ValueError('%s格式不正确' % field)


def activity_payload(body):
    name = str(body.get('name') or '').strip()
    club_id = str(body.get('clubId') or '').strip()
    place = str(body.get('place') or '').strip()
    description = str(body.get('description') or '').strip()
    leader_id = str(body.get('leaderId') or '').strip() or None
    status = str(body.get('status') or '报名中').strip()
    if not name or len(name) > 50:
        raise ValueError('活动名称不能为空且不能超过 50 字')
    if not club_id or len(club_id) > 20:
        raise ValueError('请选择主办社团')
    if len(place) > 50 or len(description) > 200:
        raise ValueError('地点不能超过 50 字，说明不能超过 200 字')
    if leader_id and len(leader_id) > 20:
        raise ValueError('负责人编号格式不正确')
    if status not in ACTIVITY_STATUSES:
        raise ValueError('活动状态不正确')
    act_time = parse_datetime(body.get('time'), '活动时间')
    if act_time is None:
        raise ValueError('请选择活动时间')
    deadline = parse_datetime(body.get('deadline'), '报名截止时间')
    if deadline and deadline > act_time:
        raise ValueError('报名截止时间不能晚于活动开始时间')
    raw_capacity = body.get('capacity')
    if raw_capacity in (None, ''):
        capacity = None
    else:
        try:
            capacity = int(raw_capacity)
        except (TypeError, ValueError):
            raise ValueError('人数上限必须是整数')
        if capacity <= 0:
            raise ValueError('人数上限必须大于 0')
    return {
        'name': name, 'clubId': club_id, 'leaderId': leader_id,
        'place': place or None, 'time': act_time, 'deadline': deadline,
        'capacity': capacity, 'status': status, 'description': description or None,
    }


def next_activity_id(conn):
    # 编号必须在同一事务内分配，避免并发请求读取相同的最大编号。
    if conn.backend == 'mssql':
        locks = conn.query(
            "DECLARE @result INT; "
            "EXEC @result = sp_getapplock @Resource = N'ClubActivityIdAllocation', "
            "@LockMode = N'Exclusive', @LockOwner = N'Transaction', @LockTimeout = 5000; "
            "SELECT @result AS [result]")
        if not locks or locks[0]['result'] < 0:
            raise TimeoutError('活动编号分配超时')
    elif not conn.raw.in_transaction:
        conn.execute('BEGIN IMMEDIATE')
    rows = conn.query('SELECT ActID AS [id] FROM Activity')
    numbers = []
    for row in rows:
        value = str(row['id'] or '')
        if len(value) == 6 and value.startswith('A') and value[1:].isdigit():
            numbers.append(int(value[1:]))
    number = max(numbers, default=0) + 1
    if number > 99999:
        raise ValueError('活动编号已用尽')
    return 'A%05d' % number


def publish_activity_notice(conn, act_id, club_id, leader_id, name):
    title = ('活动报名已开放：' + name)[:50]
    conn.execute(
        "INSERT INTO Notice (NoticeType, NTitle, NContent, SenderID, SendTime, ActID, ClubID, ReceiverID, IsRead) "
        "SELECT ?, ?, ?, COALESCE(?, c.LeaderID), ?, ?, ?, NULL, 0 "
        "FROM Club c WHERE c.ClubID = ? AND NOT EXISTS ("
        "SELECT 1 FROM Notice n WHERE n.ActID = ? AND n.NoticeType = ? "
        "AND (n.NTitle LIKE ? OR n.NTitle LIKE ?))",
        ('活动通知', title, '活动报名已开放，请及时查看活动详情并报名。',
         leader_id, datetime.datetime.now(), act_id, club_id, club_id, act_id,
         '活动通知', '活动报名已开放：%', '新活动发布：%'))


@app.route('/api/admin/options', methods=['GET'])
@admin_required()
def api_admin_options():
    conn = get_db()
    try:
        scope_sql, scope_params = club_scope('')
        clubs = conn.query(
            'SELECT ClubID AS [id], ClubName AS [name], ClubType AS [type], '
            'LeaderID AS [leaderId] FROM Club WHERE ClubStatus = ?'
            + scope_sql + ' ORDER BY ClubName', ['正常'] + scope_params)
        employees = conn.query(
            'SELECT EmpID AS [id], EName AS [name], EDept AS [dept] '
            "FROM Employee WHERE EEmployStatus = '在职' ORDER BY EDept, EName")
        return jsonify(code=0, data={'clubs': clubs, 'employees': employees})
    except Exception as exc:
        log.exception('admin options 查询失败')
        return jsonify(code=500, message='基础数据读取失败：%s' % exc), 500


@app.route('/api/admin/clubs', methods=['GET', 'POST'])
@admin_required(admin_only=True)
def api_admin_clubs():
    conn = get_db()
    if request.method == 'GET':
        keyword = (request.args.get('keyword') or '').strip()[:50]
        status = (request.args.get('status') or '全部').strip()
        club_type = (request.args.get('type') or '全部').strip()
        if status not in ('全部', '正常', '解散'):
            status = '全部'
        if club_type not in CLUB_TYPES + ('全部',):
            club_type = '全部'
        conditions = []
        params = []
        if keyword:
            conditions.append('(c.ClubID LIKE ? OR c.ClubName LIKE ? OR c.ClubPlace LIKE ? OR e.EName LIKE ?)')
            pattern = '%' + keyword + '%'
            params.extend([pattern] * 4)
        if status != '全部':
            conditions.append('c.ClubStatus = ?')
            params.append(status)
        if club_type != '全部':
            conditions.append('c.ClubType = ?')
            params.append(club_type)
        where_sql = ' WHERE ' + ' AND '.join(conditions) if conditions else ''
        try:
            rows = conn.query(
                'SELECT c.ClubID AS [id], c.ClubName AS [name], c.ClubType AS [type], '
                'c.LeaderID AS [leaderId], e.EName AS [leader], c.ClubPlace AS [place], '
                'c.FoundDate AS [founded], c.MaxMembers AS [capacity], c.ClubDesc AS [description], '
                'c.ClubStatus AS [status], '
                '(SELECT COUNT(*) FROM JoinClub j WHERE j.ClubID = c.ClubID) AS [membershipCount], '
                + CLUB_MEMBER_COUNT_SQL + ' AS [memberCount], '
                '(SELECT COUNT(*) FROM JoinClub j WHERE j.ClubID = c.ClubID AND j.JoinStatus = ?) AS [pendingCount], '
                '(SELECT COUNT(*) FROM Activity a WHERE a.ClubID = c.ClubID) AS [activityCount], '
                '(SELECT COUNT(*) FROM JoinActivity j WHERE j.ActID IN '
                ' (SELECT a.ActID FROM Activity a WHERE a.ClubID = c.ClubID)) AS [enrollmentCount], '
                '(SELECT COUNT(*) FROM Notice n WHERE n.ClubID = c.ClubID) AS [noticeCount], '
                '(SELECT COUNT(*) FROM Notice n WHERE n.ClubID = c.ClubID OR n.ActID IN '
                ' (SELECT a.ActID FROM Activity a WHERE a.ClubID = c.ClubID)) AS [relatedNoticeCount] '
                'FROM Club c INNER JOIN Employee e ON e.EmpID = c.LeaderID'
                + where_sql + ' ORDER BY c.ClubID',
                [STATUS_ACCEPTED, STATUS_PENDING] + params)
            return jsonify(code=0, data=rows)
        except Exception as exc:
            log.exception('admin clubs 查询失败')
            return jsonify(code=500, message='社团读取失败：%s' % exc), 500

    body = request.get_json(silent=True) or {}
    club_id = str(body.get('clubId') or '').strip().upper()
    name = str(body.get('name') or '').strip()
    club_type = str(body.get('type') or '').strip()
    leader_id = str(body.get('leaderId') or '').strip()
    place = str(body.get('place') or '').strip()
    description = str(body.get('description') or '').strip()
    if not re.fullmatch(r'C\d{3}', club_id) or club_id == 'C000':
        return jsonify(code=400, message='社团编号须为 C001—C999'), 400
    if not name or len(name) > 30:
        return jsonify(code=400, message='请输入 1—30 个字的社团名称'), 400
    if club_type not in CLUB_TYPES:
        return jsonify(code=400, message='请选择有效的社团类别'), 400
    if not re.fullmatch(r'\d{6}', leader_id):
        return jsonify(code=400, message='请选择社团负责人'), 400
    if len(place) > 50 or len(description) > 200:
        return jsonify(code=400, message='活动地点不能超过 50 字，社团简介不能超过 200 字'), 400
    try:
        capacity = int(body.get('capacity'))
    except (TypeError, ValueError):
        return jsonify(code=400, message='请输入有效的人数上限'), 400
    if not 1 <= capacity <= 200:
        return jsonify(code=400, message='人数上限须为 1—200'), 400
    try:
        founded = datetime.date.fromisoformat(str(body.get('founded') or ''))
    except ValueError:
        return jsonify(code=400, message='请选择有效的成立日期'), 400
    if founded > datetime.date.today():
        return jsonify(code=400, message='成立日期不能晚于今天'), 400

    try:
        if conn.query('SELECT ClubID AS [id] FROM Club WHERE ClubID = ?', (club_id,)):
            conn.rollback()
            return jsonify(code=409, message='社团编号已存在'), 409
        if conn.query('SELECT ClubID AS [id] FROM Club WHERE ClubName = ?', (name,)):
            conn.rollback()
            return jsonify(code=409, message='社团名称已存在'), 409
        if not conn.query(
                "SELECT EmpID AS [id] FROM Employee WHERE EmpID = ? AND EEmployStatus = '在职'",
                (leader_id,)):
            conn.rollback()
            return jsonify(code=400, message='负责人不存在或已离职'), 400
        conn.execute(
            'INSERT INTO Club (ClubID, ClubName, ClubType, LeaderID, ClubPlace, FoundDate, '
            'MaxMembers, ClubDesc, ClubStatus) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)',
            (club_id, name, club_type, leader_id, place or None, founded,
             capacity, description or None, '正常'))
        conn.commit()
        return jsonify(code=0, message='社团新增成功', data={'id': club_id, 'name': name}), 201
    except Exception as exc:
        conn.rollback()
        sql_code = str(getattr(exc, 'sqlstate', '') or (exc.args[0] if exc.args else ''))
        if sql_code in ('23000', '2601', '2627') or 'UNIQUE constraint failed' in str(exc):
            return jsonify(code=409, message='社团编号或名称已存在'), 409
        log.exception('admin club 新增失败')
        return jsonify(code=500, message='社团新增失败：%s' % exc), 500


@app.route('/api/admin/clubs/<club_id>', methods=['DELETE'])
@admin_required(admin_only=True)
def api_admin_club_delete(club_id):
    club_id = str(club_id or '').strip().upper()
    if not re.fullmatch(r'C\d{3}', club_id):
        return jsonify(code=400, message='社团编号格式不正确'), 400
    conn = get_db()
    try:
        locked = conn.execute('UPDATE Club SET ClubName = ClubName WHERE ClubID = ?', (club_id,))
        if locked == 0:
            conn.rollback()
            return jsonify(code=404, message='社团不存在'), 404
        club = conn.query('SELECT ClubName AS [name] FROM Club WHERE ClubID = ?', (club_id,))[0]
        membership_count = conn.query(
            'SELECT COUNT(*) AS [value] FROM JoinClub WHERE ClubID = ?', (club_id,))[0]['value']
        activity_count = conn.query(
            'SELECT COUNT(*) AS [value] FROM Activity WHERE ClubID = ?', (club_id,))[0]['value']
        enrollment_count = conn.query(
            'SELECT COUNT(*) AS [value] FROM JoinActivity '
            'WHERE ActID IN (SELECT ActID FROM Activity WHERE ClubID = ?)', (club_id,))[0]['value']
        notice_count = conn.query(
            'SELECT COUNT(*) AS [value] FROM Notice WHERE ClubID = ? OR ActID IN '
            '(SELECT ActID FROM Activity WHERE ClubID = ?)', (club_id, club_id))[0]['value']
        conn.execute(
            'DELETE FROM Notice WHERE ClubID = ? OR ActID IN '
            '(SELECT ActID FROM Activity WHERE ClubID = ?)', (club_id, club_id))
        conn.execute(
            'DELETE FROM JoinActivity WHERE ActID IN '
            '(SELECT ActID FROM Activity WHERE ClubID = ?)', (club_id,))
        conn.execute('DELETE FROM Activity WHERE ClubID = ?', (club_id,))
        conn.execute('DELETE FROM JoinClub WHERE ClubID = ?', (club_id,))
        affected = conn.execute('DELETE FROM Club WHERE ClubID = ?', (club_id,))
        if affected == 0:
            conn.rollback()
            return jsonify(code=404, message='社团不存在'), 404
        conn.commit()
        return jsonify(code=0, message='社团及关联业务已删除', data={
            'id': club_id, 'name': club['name'],
            'membershipsDeleted': membership_count,
            'activitiesDeleted': activity_count,
            'enrollmentsDeleted': enrollment_count,
            'noticesDeleted': notice_count})
    except Exception:
        conn.rollback()
        log.exception('admin club 删除失败')
        return jsonify(code=500, message='社团删除失败，请稍后重试'), 500


@app.route('/api/admin/employees', methods=['GET', 'POST'])
@admin_required(admin_only=True)
def api_admin_employees():
    conn = get_db()
    if request.method == 'GET':
        keyword = (request.args.get('keyword') or '').strip()[:30]
        status = (request.args.get('status') or '全部').strip()
        if status not in ('全部', '在职', '离职'):
            status = '全部'
        conditions = []
        params = []
        if keyword:
            conditions.append('(EmpID LIKE ? OR EName LIKE ? OR EDept LIKE ? OR EPhone LIKE ?)')
            pattern = '%' + keyword + '%'
            params.extend([pattern] * 4)
        if status != '全部':
            conditions.append('EEmployStatus = ?')
            params.append(status)
        where_sql = ' WHERE ' + ' AND '.join(conditions) if conditions else ''
        try:
            rows = conn.query(
                'SELECT EmpID AS [id], EName AS [name], EGender AS [gender], '
                'EBirthDate AS [birthDate], EDept AS [dept], EPhone AS [phone], '
                'EEmail AS [email], HireDate AS [hireDate], EEmployStatus AS [status] '
                'FROM Employee' + where_sql + ' ORDER BY EDept, EName, EmpID', params)
            today = datetime.date.today()
            for row in rows:
                birth = datetime.date.fromisoformat(str(row['birthDate'])[:10])
                row['age'] = today.year - birth.year - (
                    (today.month, today.day) < (birth.month, birth.day))
            return jsonify(code=0, data=rows)
        except Exception as exc:
            log.exception('admin employees 查询失败')
            return jsonify(code=500, message='职工读取失败：%s' % exc), 500

    body = request.get_json(silent=True) or {}
    emp_id = str(body.get('empId') or '').strip()
    name = str(body.get('name') or '').strip()
    gender = str(body.get('gender') or '').strip()
    dept = str(body.get('dept') or '').strip()
    phone = str(body.get('phone') or '').strip()
    email = str(body.get('email') or '').strip()
    status = str(body.get('status') or '在职').strip()
    if not re.fullmatch(r'\d{6}', emp_id):
        return jsonify(code=400, message='职工号必须为 6 位数字'), 400
    if not name or len(name) > 20:
        return jsonify(code=400, message='请输入 1—20 个字的职工姓名'), 400
    if gender not in ('男', '女'):
        return jsonify(code=400, message='请选择性别'), 400
    if len(dept) > 30 or len(phone) > 20:
        return jsonify(code=400, message='部门或联系电话长度超限'), 400
    if len(email) > 50 or (email and not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', email)):
        return jsonify(code=400, message='请输入有效邮箱（不超过 50 个字符）'), 400
    if status not in ('在职', '离职'):
        return jsonify(code=400, message='请选择在职状态'), 400
    try:
        birth_date = datetime.date.fromisoformat(str(body.get('birthDate') or ''))
    except ValueError:
        return jsonify(code=400, message='请选择有效出生日期'), 400
    today = datetime.date.today()
    try:
        adult_date = today.replace(year=today.year - 18)
    except ValueError:
        adult_date = today.replace(year=today.year - 18, day=28)
    if birth_date > adult_date:
        return jsonify(code=400, message='职工必须年满 18 周岁'), 400
    try:
        hire_date = (datetime.date.fromisoformat(str(body['hireDate']))
                     if body.get('hireDate') else None)
    except ValueError:
        return jsonify(code=400, message='请选择有效入职日期'), 400
    if hire_date and hire_date > today:
        return jsonify(code=400, message='入职日期不能晚于今天'), 400

    try:
        if conn.query('SELECT EmpID AS [id] FROM Employee WHERE EmpID = ?', (emp_id,)):
            conn.rollback()
            return jsonify(code=409, message='职工号已存在'), 409
        if email and conn.query('SELECT EmpID AS [id] FROM Employee WHERE EEmail = ?', (email,)):
            conn.rollback()
            return jsonify(code=409, message='邮箱已被其他职工使用'), 409
        conn.execute(
            'INSERT INTO Employee '
            '(EmpID, EName, EGender, EBirthDate, EDept, EPhone, EEmail, HireDate, EEmployStatus, '
            'PasswordHash, MustChangePassword) '
            'VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
            (emp_id, name, gender, birth_date, dept or None, phone or None,
             email or None, hire_date, status, password_hash(DEFAULT_EMPLOYEE_PASSWORD), 0))
        conn.commit()
        return jsonify(code=0, message='职工新增成功', data={
            'id': emp_id, 'name': name, 'gender': gender,
            'birthDate': birth_date.isoformat(), 'dept': dept or None,
            'phone': phone or None, 'email': email or None,
            'hireDate': hire_date.isoformat() if hire_date else None,
            'status': status}), 201
    except Exception as exc:
        conn.rollback()
        log.exception('admin employee 新增失败')
        return jsonify(code=500, message='职工新增失败：%s' % exc), 500


@app.route('/api/admin/employees/<emp_id>', methods=['DELETE'])
@admin_required(admin_only=True)
def api_admin_employee_delete(emp_id):
    emp_id = str(emp_id or '').strip()
    if not re.fullmatch(r'\d{6}', emp_id):
        return jsonify(code=400, message='职工号必须为 6 位数字'), 400
    if emp_id == get_auth_user()['id']:
        return jsonify(code=409, message='不能删除当前登录账号'), 409

    dependencies = (
        ('Club', 'LeaderID', '社团负责人记录'),
        ('JoinClub', 'EmpID', '入社申请或成员记录'),
        ('JoinClub', 'AuditorID', '入社审批记录'),
        ('Activity', 'LeaderID', '活动负责人记录'),
        ('JoinActivity', 'EmpID', '活动报名记录'),
        ('Notice', 'SenderID', '发送的通知'),
        ('Notice', 'ReceiverID', '接收的通知'),
    )
    conn = get_db()
    try:
        locked = conn.execute('UPDATE Employee SET EName = EName WHERE EmpID = ?', (emp_id,))
        if locked == 0:
            conn.rollback()
            return jsonify(code=404, message='职工不存在'), 404
        employee = conn.query('SELECT EName AS [name] FROM Employee WHERE EmpID = ?', (emp_id,))[0]
        related = []
        for table, column, label in dependencies:
            count = conn.query(
                'SELECT COUNT(*) AS [value] FROM %s WHERE %s = ?' % (table, column),
                (emp_id,))[0]['value']
            if count:
                related.append('%s %d 条' % (label, count))
        if related:
            conn.rollback()
            return jsonify(code=409, message='该职工存在%s，已阻止删除；请先处理相关业务' % (
                '、'.join(related))), 409
        conn.execute('DELETE FROM Employee WHERE EmpID = ?', (emp_id,))
        conn.commit()
        return jsonify(code=0, message='职工已删除', data={'id': emp_id, 'name': employee['name']})
    except Exception:
        conn.rollback()
        log.exception('admin employee 删除失败')
        return jsonify(code=500, message='职工删除失败，请确认没有并发新增的关联数据后重试'), 500


@app.route('/api/admin/activities', methods=['GET', 'POST'])
@admin_required()
def api_admin_activities():
    conn = get_db()
    if request.method == 'GET':
        status = request.args.get('status', '全部')
        if status not in ACTIVITY_STATUSES + ('全部',):
            status = '全部'
        keyword = (request.args.get('keyword') or '').strip()[:50]
        params = []
        conditions = []
        if status != '全部':
            conditions.append('a.ActStatus = ?')
            params.append(status)
        if keyword:
            conditions.append('(a.ActName LIKE ? OR c.ClubName LIKE ? OR a.ActPlace LIKE ?)')
            pattern = '%' + keyword + '%'
            params.extend([pattern, pattern, pattern])
        scope_sql, scope_params = club_scope('c')
        where_sql = (' WHERE ' + ' AND '.join(conditions) if conditions else ' WHERE 1 = 1') + scope_sql
        params.extend(scope_params)
        sql = (
            "SELECT a.ActID AS [id], a.ActName AS [name], a.ClubID AS [clubId], "
            "       c.ClubName AS [club], c.ClubType AS [type], "
            "       COALESCE(a.LeaderID, c.LeaderID) AS [leaderId], "
            "       e.EName AS [leader], a.ActPlace AS [place], a.ActTime AS [time], "
            "       a.EnrollDeadline AS [deadline], a.MaxNum AS [capacity], "
            "       a.ActStatus AS [status], a.ActDesc AS [description], "
            "       (SELECT COUNT(*) FROM JoinActivity j WHERE j.ActID = a.ActID AND j.JAStatus = ?) AS [enrolled], "
            "       (SELECT COUNT(*) FROM JoinActivity j WHERE j.ActID = a.ActID AND j.JAStatus = ?) AS [pending] "
            "FROM Activity a INNER JOIN Club c ON c.ClubID = a.ClubID "
            "LEFT JOIN Employee e ON e.EmpID = COALESCE(a.LeaderID, c.LeaderID)"
            + where_sql + ' ORDER BY a.ActTime DESC')
        params = [STATUS_ACCEPTED, STATUS_PENDING] + params
        try:
            return jsonify(code=0, data=conn.query(sql, params))
        except Exception as exc:
            log.exception('admin activities 查询失败')
            return jsonify(code=500, message='活动读取失败：%s' % exc), 500

    try:
        data = activity_payload(request.get_json(silent=True) or {})
    except ValueError as exc:
        return jsonify(code=400, message=str(exc)), 400
    try:
        if not can_manage_club(data['clubId']):
            conn.rollback()
            return jsonify(code=403, message='只能管理自己负责社团的活动'), 403
        club = conn.query(
            'SELECT LeaderID AS [leaderId], ClubStatus AS [status] FROM Club WHERE ClubID = ?',
            (data['clubId'],))
        if not club or club[0]['status'] != '正常':
            conn.rollback()
            return jsonify(code=400, message='主办社团不存在或已解散'), 400
        if data['leaderId'] and not conn.query(
                'SELECT EmpID AS [id] FROM Employee WHERE EmpID = ?', (data['leaderId'],)):
            conn.rollback()
            return jsonify(code=400, message='活动负责人不存在'), 400
        act_id = next_activity_id(conn)
        conn.execute(
            'INSERT INTO Activity (ActID, ActName, ClubID, LeaderID, ActPlace, ActTime, '
            'EnrollDeadline, MaxNum, ActStatus, ActDesc) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
            (act_id, data['name'], data['clubId'], data['leaderId'], data['place'], data['time'],
             data['deadline'], data['capacity'], data['status'], data['description']))
        if data['status'] == '报名中':
            publish_activity_notice(conn, act_id, data['clubId'], data['leaderId'], data['name'])
        conn.commit()
        return jsonify(code=0, message='活动发布成功', data={'id': act_id})
    except TimeoutError:
        conn.rollback()
        return jsonify(code=409, message='活动发布繁忙，请稍后重试'), 409
    except ValueError as exc:
        conn.rollback()
        return jsonify(code=400, message=str(exc)), 400
    except Exception as exc:
        conn.rollback()
        log.exception('admin activity 创建失败')
        return jsonify(code=500, message='活动发布失败：%s' % exc), 500


@app.route('/api/admin/activities/<act_id>', methods=['PUT'])
@admin_required()
def api_admin_activity_update(act_id):
    try:
        data = activity_payload(request.get_json(silent=True) or {})
    except ValueError as exc:
        return jsonify(code=400, message=str(exc)), 400
    conn = get_db()
    try:
        old = conn.query(
            'SELECT ActID AS [id], ActStatus AS [status], ClubID AS [clubId], '
            'LeaderID AS [leaderId] FROM Activity WHERE ActID = ?', (act_id,))
        if not old:
            conn.rollback()
            return jsonify(code=404, message='活动不存在'), 404
        if not can_manage_club(old[0]['clubId']) or not can_manage_club(data['clubId']):
            conn.rollback()
            return jsonify(code=403, message='只能管理自己负责社团的活动'), 403
        club = conn.query(
            'SELECT LeaderID AS [leaderId], ClubStatus AS [status] FROM Club WHERE ClubID = ?',
            (data['clubId'],))
        if not club or club[0]['status'] != '正常':
            conn.rollback()
            return jsonify(code=400, message='主办社团不存在或已解散'), 400
        if data['leaderId'] and not conn.query(
                'SELECT EmpID AS [id] FROM Employee WHERE EmpID = ?', (data['leaderId'],)):
            conn.rollback()
            return jsonify(code=400, message='活动负责人不存在'), 400
        if data['capacity'] is not None:
            enrolled = conn.query(
                'SELECT COUNT(*) AS [value] FROM JoinActivity WHERE ActID = ? AND JAStatus = ?',
                (act_id, STATUS_ACCEPTED))[0]['value']
            if enrolled > data['capacity']:
                conn.rollback()
                return jsonify(code=400, message='人数上限不能小于已确认报名人数'), 400
        conn.execute(
            'UPDATE Activity SET ActName = ?, ClubID = ?, LeaderID = ?, ActPlace = ?, '
            'ActTime = ?, EnrollDeadline = ?, MaxNum = ?, ActStatus = ?, ActDesc = ? WHERE ActID = ?',
            (data['name'], data['clubId'], data['leaderId'], data['place'], data['time'],
             data['deadline'], data['capacity'], data['status'], data['description'], act_id))
        if data['status'] == '报名中' and old[0]['status'] != '报名中':
            publish_activity_notice(conn, act_id, data['clubId'], data['leaderId'], data['name'])
        conn.commit()
        return jsonify(code=0, message='活动已更新')
    except Exception as exc:
        conn.rollback()
        log.exception('admin activity 更新失败')
        return jsonify(code=500, message='活动更新失败：%s' % exc), 500


@app.route('/api/admin/activities/<act_id>', methods=['DELETE'])
@admin_required()
def api_admin_activity_delete(act_id):
    act_id = str(act_id or '').strip()
    if not act_id or len(act_id) > 20:
        return jsonify(code=400, message='活动编号格式不正确'), 400

    conn = get_db()
    try:
        locked = conn.execute('UPDATE Activity SET ActName = ActName WHERE ActID = ?', (act_id,))
        if locked == 0:
            conn.rollback()
            return jsonify(code=404, message='活动不存在'), 404
        activity = conn.query(
            'SELECT ActID AS [id], ActName AS [name], ClubID AS [clubId] FROM Activity WHERE ActID = ?',
            (act_id,))[0]
        if not can_manage_club(activity['clubId']):
            conn.rollback()
            return jsonify(code=403, message='只能删除自己负责社团的活动'), 403
        enrollment_count = conn.query(
            'SELECT COUNT(*) AS [value] FROM JoinActivity WHERE ActID = ?',
            (act_id,))[0]['value']
        notice_count = conn.query(
            'SELECT COUNT(*) AS [value] FROM Notice WHERE ActID = ?',
            (act_id,))[0]['value']
        conn.execute('DELETE FROM Notice WHERE ActID = ?', (act_id,))
        conn.execute('DELETE FROM JoinActivity WHERE ActID = ?', (act_id,))
        affected = conn.execute('DELETE FROM Activity WHERE ActID = ?', (act_id,))
        if affected == 0:
            conn.rollback()
            return jsonify(code=404, message='活动不存在'), 404
        conn.commit()
        return jsonify(
            code=0,
            message='活动已删除',
            data={
                'id': activity['id'],
                'name': activity['name'],
                'enrollmentsDeleted': enrollment_count,
                'noticesDeleted': notice_count})
    except Exception as exc:
        conn.rollback()
        log.exception('admin activity 删除失败')
        return jsonify(code=500, message='活动删除失败：%s' % exc), 500


@app.route('/api/admin/activities/<act_id>/enrollments', methods=['GET'])
@admin_required()
def api_admin_activity_enrollments(act_id):
    conn = get_db()
    try:
        activity = conn.query(
            'SELECT ActID AS [id], ActName AS [name], ClubID AS [clubId] FROM Activity WHERE ActID = ?',
            (act_id,))
        if not activity:
            return jsonify(code=404, message='活动不存在'), 404
        if not can_manage_club(activity[0]['clubId']):
            return jsonify(code=403, message='只能查看自己负责社团的报名名单'), 403
        rows = conn.query(
            'SELECT e.EmpID AS [id], e.EName AS [name], e.EDept AS [dept], '
            '       j.EnrollTime AS [enrollTime], j.JAStatus AS [status], '
            '       j.AttendStatus AS [attendStatus], j.CheckinTime AS [checkinTime] '
            'FROM JoinActivity j INNER JOIN Employee e ON e.EmpID = j.EmpID '
            'WHERE j.ActID = ? AND j.JAStatus IN (?, ?) '
            'ORDER BY j.EnrollTime DESC', (act_id, STATUS_ACCEPTED, STATUS_PENDING))
        return jsonify(code=0, data={'activity': activity[0], 'enrollments': rows})
    except Exception as exc:
        log.exception('admin enrollments 查询失败')
        return jsonify(code=500, message='报名名单读取失败：%s' % exc), 500


@app.route('/api/admin/activities/<act_id>/enrollments/<emp_id>', methods=['PUT'])
@admin_required()
def api_admin_activity_attendance(act_id, emp_id):
    act_id = str(act_id or '').strip()
    emp_id = str(emp_id or '').strip()
    if not re.fullmatch(r'A\d{5}', act_id):
        return jsonify(code=400, message='活动编号格式不正确'), 400
    if not re.fullmatch(r'\d{6}', emp_id):
        return jsonify(code=400, message='职工号格式不正确'), 400
    body = request.get_json(silent=True) or {}
    attend_status = str(body.get('attendStatus') or '').strip()
    if attend_status not in ATTEND_STATUSES:
        return jsonify(code=400, message='考勤状态不正确'), 400

    now = datetime.datetime.now()
    conn = get_db()
    try:
        locked = conn.execute('UPDATE Activity SET ActName = ActName WHERE ActID = ?', (act_id,))
        if locked == 0:
            conn.rollback()
            return jsonify(code=404, message='活动不存在'), 404
        activity = conn.query(
            'SELECT ActID AS [id], ClubID AS [clubId], ActStatus AS [status] '
            'FROM Activity WHERE ActID = ?', (act_id,))[0]
        if not can_manage_club(activity['clubId']):
            conn.rollback()
            return jsonify(code=403, message='只能维护自己负责社团活动的考勤'), 403
        if activity['status'] == '已取消':
            conn.rollback()
            return jsonify(code=409, message='已取消的活动不能维护考勤'), 409
        rows = conn.query(
            'SELECT JAStatus AS [status], AttendStatus AS [attendStatus], '
            'CheckinTime AS [checkinTime] FROM JoinActivity '
            'WHERE EmpID = ? AND ActID = ?', (emp_id, act_id))
        if not rows:
            conn.rollback()
            return jsonify(code=404, message='报名记录不存在'), 404
        current = rows[0]
        if current['status'] != STATUS_ACCEPTED:
            conn.rollback()
            return jsonify(code=409, message='仅已确认的报名可以维护考勤'), 409
        if current['attendStatus'] == attend_status:
            conn.commit()
            return jsonify(code=0, message='考勤状态未变化', data={
                'empId': emp_id, 'actId': act_id,
                'attendStatus': attend_status,
                'checkinTime': current['checkinTime']})
        checkin_time = now if attend_status == '已签到' else None
        affected = conn.execute(
            'UPDATE JoinActivity SET AttendStatus = ?, CheckinTime = ? '
            'WHERE EmpID = ? AND ActID = ? AND JAStatus = ?',
            (attend_status, checkin_time, emp_id, act_id, STATUS_ACCEPTED))
        if affected == 0:
            conn.rollback()
            return jsonify(code=409, message='报名状态已变化，请刷新名单'), 409
        conn.commit()
        return jsonify(code=0, message='考勤状态已更新', data={
            'empId': emp_id, 'actId': act_id,
            'attendStatus': attend_status,
            'checkinTime': (checkin_time.strftime('%Y-%m-%d %H:%M:%S')
                            if checkin_time else None)})
    except Exception as exc:
        conn.rollback()
        log.exception('admin attendance 更新失败')
        return jsonify(code=500, message='考勤更新失败：%s' % exc), 500


@app.route('/api/dashboard', methods=['GET'])
@admin_required()
def api_dashboard():
    """看板顶部四个统计卡片：社团数 / 职工数 / 待审批人数 / 本月活动场次。"""
    m_start, m_end = month_range()
    user = get_auth_user()
    conn = get_db()
    try:
        scope_sql, scope_params = club_scope('c')
        clubs = conn.query(
            'SELECT COUNT(*) AS [value] FROM Club c WHERE 1 = 1' + scope_sql,
            scope_params)[0]['value']
        if user['role'] == 'admin':
            employees = conn.query('SELECT COUNT(*) AS [value] FROM Employee')[0]['value']
        else:
            employees = conn.query(
                'SELECT COUNT(*) AS [value] FROM ('
                'SELECT j.EmpID AS [empId] FROM JoinClub j '
                'INNER JOIN Club c ON c.ClubID = j.ClubID WHERE j.JoinStatus = ?'
                + scope_sql +
                ' UNION SELECT c.LeaderID AS [empId] FROM Club c WHERE 1 = 1'
                + scope_sql + ') u',
                [STATUS_ACCEPTED] + scope_params + scope_params)[0]['value']
        pending = conn.query(
            'SELECT COUNT(*) AS [value] FROM JoinClub j INNER JOIN Club c ON c.ClubID = j.ClubID '
            'WHERE j.JoinStatus = ?' + scope_sql,
            [STATUS_PENDING] + scope_params)[0]['value']
        acts = conn.query(
            'SELECT COUNT(*) AS [value] FROM Activity a INNER JOIN Club c ON c.ClubID = a.ClubID '
            'WHERE a.ActTime >= ? AND a.ActTime < ?' + scope_sql,
            [m_start, m_end] + scope_params)[0]['value']
        return jsonify(code=0, data={
            'clubCount': clubs,
            'employeeCount': employees,
            'pendingCount': pending,
            'activityCount': acts,
            'month': m_start[:7],
            'role': user['role'],
            'scopeLabel': '全系统' if user['role'] == 'admin' else '、'.join(
                club['name'] for club in user['clubs']) or '暂无负责社团',
        })
    except Exception as exc:
        log.exception('dashboard 查询失败')
        return jsonify(code=500, message='数据库连接或查询失败：%s' % exc), 500


@app.route('/api/admin/dashboard/<kind>', methods=['GET'])
@admin_required()
def api_admin_dashboard_detail(kind):
    if kind not in ('clubs', 'employees', 'pending', 'activities'):
        return jsonify(code=404, message='统计明细类型不存在'), 404
    user = get_auth_user()
    conn = get_db()
    scope_sql, scope_params = club_scope('c')
    try:
        if kind == 'clubs':
            rows = conn.query(
                'SELECT c.ClubID AS [id], c.ClubName AS [name], c.ClubType AS [type], '
                'e.EName AS [leader], c.ClubStatus AS [status], '
                + CLUB_MEMBER_COUNT_SQL + ' AS [memberCount], '
                '(SELECT COUNT(*) FROM Activity a WHERE a.ClubID = c.ClubID) AS [activityCount] '
                'FROM Club c INNER JOIN Employee e ON e.EmpID = c.LeaderID '
                'WHERE 1 = 1' + scope_sql + ' ORDER BY c.ClubName',
                [STATUS_ACCEPTED] + scope_params)
            columns = [('name', '社团'), ('type', '类别'), ('leader', '负责人'),
                       ('memberCount', '成员人数'), ('activityCount', '活动场次'), ('status', '状态')]
            title = '负责社团' if user['role'] == 'leader' else '累计社团'
        elif kind == 'employees':
            if user['role'] == 'admin':
                rows = conn.query(
                    'SELECT EmpID AS [id], EName AS [name], EDept AS [dept], EPhone AS [phone], '
                    'EEmployStatus AS [status] FROM Employee ORDER BY EDept, EName, EmpID')
            else:
                member_sql = (
                    'SELECT j.EmpID AS [empId], c.ClubName AS [clubName] '
                    'FROM JoinClub j INNER JOIN Club c ON c.ClubID = j.ClubID '
                    'WHERE j.JoinStatus = ?' + scope_sql +
                    ' UNION SELECT c.LeaderID AS [empId], c.ClubName AS [clubName] '
                    'FROM Club c WHERE 1 = 1' + scope_sql)
                rows = conn.query(
                    'SELECT DISTINCT e.EmpID AS [id], e.EName AS [name], e.EDept AS [dept], '
                    'e.EPhone AS [phone], e.EEmployStatus AS [status] '
                    'FROM Employee e INNER JOIN (' + member_sql + ') m ON m.empId = e.EmpID '
                    'ORDER BY e.EDept, e.EName, e.EmpID',
                    [STATUS_ACCEPTED] + scope_params + scope_params)
                memberships = conn.query(
                    member_sql, [STATUS_ACCEPTED] + scope_params + scope_params)
                club_map = {}
                for item in memberships:
                    club_map.setdefault(item['empId'], []).append(item['clubName'])
                for row in rows:
                    row['clubs'] = '、'.join(club_map.get(row['id'], []))
            columns = [('name', '职工'), ('id', '职工号'), ('dept', '部门'),
                       ('phone', '联系电话'), ('status', '状态')]
            if user['role'] == 'leader':
                columns.insert(4, ('clubs', '所属社团'))
            title = '社团职工（含负责人）' if user['role'] == 'leader' else '总职工人数'
        elif kind == 'pending':
            rows = conn.query(
                'SELECT e.EName AS [name], e.EmpID AS [empId], c.ClubName AS [club], '
                'j.JoinDate AS [joinDate] FROM JoinClub j '
                'INNER JOIN Employee e ON e.EmpID = j.EmpID '
                'INNER JOIN Club c ON c.ClubID = j.ClubID '
                'WHERE j.JoinStatus = ?' + scope_sql + ' ORDER BY j.JoinDate DESC',
                [STATUS_PENDING] + scope_params)
            columns = [('name', '申请职工'), ('empId', '职工号'), ('club', '申请社团'), ('joinDate', '申请时间')]
            title = '待审批申请'
        else:
            m_start, m_end = month_range()
            rows = conn.query(
                'SELECT a.ActName AS [name], c.ClubName AS [club], a.ActTime AS [time], '
                'a.ActStatus AS [status], '
                '(SELECT COUNT(*) FROM JoinActivity j WHERE j.ActID = a.ActID AND j.JAStatus = ?) AS [enrolled] '
                'FROM Activity a INNER JOIN Club c ON c.ClubID = a.ClubID '
                'WHERE a.ActTime >= ? AND a.ActTime < ?' + scope_sql + ' ORDER BY a.ActTime',
                [STATUS_ACCEPTED, m_start, m_end] + scope_params)
            columns = [('name', '活动'), ('club', '主办社团'), ('time', '活动时间'),
                       ('enrolled', '已确认报名'), ('status', '状态')]
            title = m_start[:7] + ' 本月活动'
        return jsonify(code=0, data={
            'title': title, 'scope': user['roleLabel'],
            'columns': [{'key': key, 'label': label} for key, label in columns],
            'rows': rows, 'total': len(rows)})
    except Exception as exc:
        log.exception('统计明细查询失败')
        return jsonify(code=500, message='统计明细读取失败：%s' % exc), 500


@app.route('/api/applications', methods=['GET'])
@admin_required()
def api_applications():
    """入社申请列表。status=待确认 / 已确认 / 已拒绝 / 全部；keyword 按姓名或社团名称模糊匹配。"""
    status  = request.args.get('status', STATUS_PENDING)
    keyword = (request.args.get('keyword') or '').strip()[:30]
    # 状态走白名单校验：非法值一律回落到"待确认"，避免把任意字符串带进查询条件
    if status not in (STATUS_PENDING, STATUS_ACCEPTED, STATUS_REJECTED, '全部'):
        status = STATUS_PENDING

    sql = (
        "SELECT j.EmpID AS [职工号], e.EName AS [姓名], e.EDept AS [部门], "
        "       j.ClubID AS [社团编号], c.ClubName AS [社团名称], c.LeaderID AS [负责人编号], l.EName AS [负责人], "
        "       j.JoinDate AS [申请日期], j.JoinStatus AS [状态], j.AuditTime AS [审批时间], "
        "       j.AuditRemark AS [审批意见], a.EName AS [审批人] "
        "FROM JoinClub j "
        "INNER JOIN Employee e ON e.EmpID = j.EmpID "
        "INNER JOIN Club c ON c.ClubID = j.ClubID "
        "LEFT  JOIN Employee l ON l.EmpID = c.LeaderID "
        "LEFT  JOIN Employee a ON a.EmpID = j.AuditorID "
        "WHERE 1 = 1")
    scope_sql, scope_params = club_scope('c')
    sql += scope_sql
    params = list(scope_params)

    if status != '全部':
        sql += " AND j.JoinStatus = ?"
        params.append(status)
    if keyword:
        # 通配符放在参数值里，SQL 文本中不出现字面量 %，兼容 pymssql 的 %s 风格
        sql += " AND (e.EName LIKE ? OR c.ClubName LIKE ?)"
        params.extend([f'%{keyword}%', f'%{keyword}%'])
    sql += " ORDER BY j.JoinDate DESC"

    conn = get_db()
    try:
        rows = conn.query(sql, params)
        return jsonify(code=0, data=rows, total=len(rows))
    except Exception as exc:
        log.exception('applications 查询失败')
        return jsonify(code=500, message='查询失败：%s' % exc), 500


@app.route('/api/approve', methods=['POST', 'OPTIONS'])
@admin_required()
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

    # ---- 参数校验：白名单 + 长度限制，绝不信任前端 ----
    if result not in (STATUS_ACCEPTED, STATUS_REJECTED):
        return jsonify(code=400, message='审批结果非法，只允许"已确认"或"已拒绝"'), 400
    if not emp_id or not club_id:
        return jsonify(code=400, message='缺少职工号或社团编号'), 400
    if len(emp_id) > 20 or len(club_id) > 20:
        return jsonify(code=400, message='参数长度超限'), 400
    if not can_manage_club(club_id):
        return jsonify(code=403, message='只能审批自己负责社团的申请'), 403

    now = datetime.datetime.now()
    conn = get_db()
    try:
        conn.execute('UPDATE Club SET ClubName = ClubName WHERE ClubID = ?', (club_id,))
        # 1) 读取当前记录与社团信息
        rows = conn.query(
            "SELECT j.JoinStatus AS [状态], c.LeaderID AS [负责人编号], c.MaxMembers AS [人数上限], "
            "       " + CLUB_MEMBER_COUNT_SQL + " AS [现有] "
            "FROM JoinClub j "
            "INNER JOIN Club c ON c.ClubID = j.ClubID "
            "WHERE j.EmpID = ? AND j.ClubID = ?",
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

        # 3) 审批人始终取当前登录账号，不能由前端伪造
        final_auditor = get_auth_user()['id']

        # 4) 更新审批结果
        affected = conn.execute(
            "UPDATE JoinClub SET JoinStatus = ?, AuditorID = ?, AuditTime = ?, AuditRemark = ? "
            "WHERE EmpID = ? AND ClubID = ? AND JoinStatus = ?",
            (result, final_auditor, now,
             remark or ('欢迎加入本社团' if result == STATUS_ACCEPTED else '暂不符合条件'),
             emp_id, club_id, STATUS_PENDING))
        if affected == 0:
            conn.rollback()
            return jsonify(code=409, message='该申请已被他人处理，请刷新列表'), 409

        # 5) 写入一条"审批结果"通知（发送人必须存在于职工表，否则违反外键约束）
        if final_auditor:
            conn.execute(
                "INSERT INTO Notice "
                "(NoticeType, NTitle, NContent, SenderID, SendTime, "
                " ClubID, ReceiverID, IsRead) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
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
@admin_required()
def api_stats():
    """图表数据：饼图（各社团成员人数）+ 柱状图（各社团活动场次）。

    成员人数按“已确认社员 + 负责人”统计；负责人同时具有已确认入社记录时只计一次。
    柱状图使用 LEFT JOIN，保证尚未开展活动的社团仍出现在图上（取值为 0）。"""
    scope_sql, scope_params = club_scope('c')
    pie_sql = (
        "SELECT c.ClubName AS [name], " + CLUB_MEMBER_COUNT_SQL + " AS [value] "
        "FROM Club c WHERE 1 = 1" + scope_sql + " "
        "ORDER BY [value] DESC")
    bar_sql = (
        "SELECT c.ClubName AS [name], COUNT(a.ActID) AS [value] "
        "FROM Club c "
        "LEFT JOIN Activity a ON a.ClubID = c.ClubID "
        "WHERE 1 = 1" + scope_sql + " "
        "GROUP BY c.ClubName "
        "ORDER BY COUNT(a.ActID) DESC")
    conn = get_db()
    try:
        return jsonify(code=0, data={
            'pie': conn.query(pie_sql, [STATUS_ACCEPTED] + scope_params),
            'bar': conn.query(bar_sql, scope_params),
            'generatedAt': datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        })
    except Exception as exc:
        log.exception('stats 查询失败')
        return jsonify(code=500, message='统计查询失败：%s' % exc), 500


@app.route('/api/notices', methods=['GET'])
@admin_required()
def api_notices():
    """最近通知列表（看板滚动区数据源）。"""
    limit = safe_int(request.args.get('limit'), 8, 1, 50)
    scope_sql, scope_params = club_scope('n')
    sql = (
        "SELECT n.NoticeID AS [通知编号], n.NoticeType AS [通知类型], n.NTitle AS [标题], "
        "       n.NContent AS [内容], n.SendTime AS [发送时间], e.EName AS [发送人], c.ClubName AS [社团名称] "
        "FROM Notice n "
        "LEFT JOIN Employee e ON e.EmpID = n.SenderID "
        "LEFT JOIN Club c ON c.ClubID = n.ClubID "
        "WHERE 1 = 1" + scope_sql + " "
        "ORDER BY n.SendTime DESC")
    conn = get_db()
    try:
        rows = conn.query(sql, scope_params, limit=limit)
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
        conn = sqlite3.connect(SQLITE_PATH)
        try:
            columns = {row[1] for row in conn.execute('PRAGMA table_info(Employee)')}
            if 'PasswordHash' not in columns:
                conn.execute('ALTER TABLE Employee ADD COLUMN PasswordHash TEXT')
            if 'MustChangePassword' not in columns:
                conn.execute('ALTER TABLE Employee ADD COLUMN MustChangePassword INTEGER NOT NULL DEFAULT 0')
            conn.execute('UPDATE Employee SET MustChangePassword = 0')
            conn.commit()
        finally:
            conn.close()
        return
    log.info('未发现演示库，正在创建 %s', SQLITE_PATH)
    conn = sqlite3.connect(SQLITE_PATH)
    cur = conn.cursor()
    cur.executescript("""
        PRAGMA foreign_keys = ON;
        CREATE TABLE Employee (
            EmpID TEXT PRIMARY KEY, EName TEXT NOT NULL, EGender TEXT,
            EBirthDate TEXT NOT NULL, EDept TEXT, EPhone TEXT, EEmail TEXT,
            HireDate TEXT, EEmployStatus TEXT NOT NULL DEFAULT '在职',
            PasswordHash TEXT, MustChangePassword INTEGER NOT NULL DEFAULT 0
        );
        CREATE UNIQUE INDEX UQ_Employee_Email ON Employee(EEmail) WHERE EEmail IS NOT NULL;
        CREATE TABLE Club (
            ClubID TEXT PRIMARY KEY, ClubName TEXT NOT NULL UNIQUE, ClubType TEXT NOT NULL,
            LeaderID TEXT NOT NULL REFERENCES Employee(EmpID), ClubPlace TEXT,
            FoundDate TEXT NOT NULL, MaxMembers INTEGER NOT NULL, ClubDesc TEXT,
            ClubStatus TEXT NOT NULL DEFAULT '正常'
        );
        CREATE TABLE JoinClub (
            EmpID TEXT NOT NULL REFERENCES Employee(EmpID),
            ClubID TEXT NOT NULL REFERENCES Club(ClubID),
            JoinDate TEXT NOT NULL, JoinStatus TEXT NOT NULL DEFAULT '待确认',
            AuditorID TEXT REFERENCES Employee(EmpID), AuditTime TEXT, AuditRemark TEXT,
            PRIMARY KEY (EmpID, ClubID)
        );
        CREATE TABLE Activity (
            ActID TEXT PRIMARY KEY, ActName TEXT NOT NULL,
            ClubID TEXT NOT NULL REFERENCES Club(ClubID),
            LeaderID TEXT REFERENCES Employee(EmpID), ActPlace TEXT,
            ActTime TEXT NOT NULL, EnrollDeadline TEXT, MaxNum INTEGER,
            ActStatus TEXT NOT NULL DEFAULT '报名中', ActDesc TEXT
        );
        CREATE TABLE JoinActivity (
            EmpID TEXT NOT NULL REFERENCES Employee(EmpID),
            ActID TEXT NOT NULL REFERENCES Activity(ActID),
            EnrollTime TEXT NOT NULL, JAStatus TEXT NOT NULL DEFAULT '待确认',
            AttendStatus TEXT NOT NULL DEFAULT '未签到', CheckinTime TEXT,
            PRIMARY KEY (EmpID, ActID)
        );
        CREATE TABLE Notice (
            NoticeID INTEGER PRIMARY KEY AUTOINCREMENT, NoticeType TEXT NOT NULL,
            NTitle TEXT NOT NULL, NContent TEXT, SenderID TEXT REFERENCES Employee(EmpID),
            SendTime TEXT NOT NULL, ActID TEXT REFERENCES Activity(ActID),
            ClubID TEXT REFERENCES Club(ClubID), ReceiverID TEXT REFERENCES Employee(EmpID),
            IsRead INTEGER NOT NULL DEFAULT 0
        );
        CREATE VIEW 职工表 AS
            SELECT EmpID AS 职工号, EName AS 姓名, EGender AS 性别, NULL AS 年龄,
                   EDept AS 部门, EPhone AS 联系电话 FROM Employee;
        CREATE VIEW 社团表 AS
            SELECT ClubID AS 社团编号, ClubName AS 社团名称, LeaderID AS 负责人编号,
                   MaxMembers AS 人数上限, ClubStatus AS 状态 FROM Club;
        CREATE VIEW 参加表 AS
            SELECT EmpID AS 职工号, ClubID AS 社团编号, JoinDate AS 申请日期,
                   JoinStatus AS 状态, AuditorID AS 审批人编号, AuditTime AS 审批时间,
                   AuditRemark AS 审批意见 FROM JoinClub;
        CREATE VIEW 活动表 AS
            SELECT ActID AS 活动编号, ActName AS 活动名称, ClubID AS 社团编号,
                   ActTime AS 活动时间, ActPlace AS 活动地点, ActStatus AS 状态 FROM Activity;
        CREATE VIEW 通知表 AS
            SELECT NoticeID AS 通知编号, NoticeType AS 通知类型, NTitle AS 标题,
                   NContent AS 内容, SenderID AS 发送人编号, SendTime AS 发送时间,
                   ClubID AS 社团编号, ReceiverID AS 接收职工编号, IsRead AS 是否已读 FROM Notice;
    """)

    emps = [('100001', '张伟', '男', '教务处', '13800000001'),
            ('100002', '李娜', '女', '计算机学院', '13800000002'),
            ('100003', '王强', '男', '机械学院', '13800000003'),
            ('100004', '赵敏', '女', '外国语学院', '13800000004'),
            ('100005', '陈刚', '男', '总务处', '13800000005'),
            ('100006', '刘芳', '女', '财务处', '13800000006'),
            ('100007', '孙浩', '男', '体育学院', '13800000007'),
            ('100008', '周雪', '女', '图书馆', '13800000008'),
            ('100009', '吴磊', '男', '计算机学院', '13800000009'),
            ('100010', '郑洁', '女', '学工处', '13800000010')]
    clubs = [('C001', '篮球社', '体育类', '100007', '西区体育馆', 30, '篮球训练与友谊赛'),
             ('C002', '摄影协会', '文艺类', '100002', '艺术楼205', 25, '校园摄影与外拍实践'),
             ('C003', '读书社', '学术类', '100004', '图书馆报告厅', 40, '阅读分享与读书交流'),
             ('C004', '志愿者服务队', '公益类', '100001', '行政楼101', 50, '社区服务与公益活动'),
             ('C005', '羽毛球社', '体育类', '100005', '东区风雨球馆', 20, '羽毛球锻炼与交流'),
             ('C006', '合唱团', '文艺类', '100006', '音乐厅', 35, '合唱排练与演出')]

    now = datetime.datetime.now().replace(second=0, microsecond=0)
    stamp = lambda days, hour=0, minute=0: (now + datetime.timedelta(days=days)).replace(
        hour=hour, minute=minute).strftime('%Y-%m-%d %H:%M:%S')
    acts = [
        ('A00001', '春季师生篮球友谊赛', 'C001', '100007', '西区体育馆', stamp(-10, 15), stamp(-11, 18), 20, '已结束', '师生篮球交流赛'),
        ('A00002', '校园秋色外拍活动', 'C002', '100002', '校门集合', stamp(-3, 8, 30), stamp(-4, 17), 15, '已结束', '校园秋色摄影实践'),
        ('A00003', '《乡土中国》读书会', 'C003', '100004', '图书馆报告厅', stamp(5, 19), stamp(4, 17), 30, '报名中', '共同阅读与讨论'),
        ('A00004', '社区敬老志愿服务', 'C004', '100001', '南湖社区', stamp(8, 9), stamp(7, 17), 25, '报名中', '社区陪伴与志愿服务'),
        ('A00005', '迎新年长跑活动', 'C001', '100007', '南校区操场', stamp(12, 7, 30), stamp(11, 17), 50, '报名中', '五公里健康跑'),
        ('A00006', '红歌合唱排练', 'C006', '100006', '音乐厅', stamp(0, 19), stamp(-1, 17), 20, '进行中', '合唱排练与声部练习'),
        ('A00007', '教职工趣味运动会', 'C004', '100001', '北校区田径场', stamp(-20, 8, 30), stamp(-21, 17), 60, '已结束', '趣味运动与团队协作')]
    joins = [('100001', 'C001', '2026-03-05 09:12:00', '已确认', '100007', '2026-03-06 10:00:00', '欢迎加入'),
             ('100002', 'C001', '2026-03-06 14:20:00', '已拒绝', '100007', '2026-03-07 09:30:00', '名额已满'),
             ('100003', 'C001', '2026-03-08 16:05:00', '已确认', '100007', '2026-03-09 08:40:00', ''),
             ('100004', 'C002', '2026-04-02 10:00:00', '已确认', '100002', '2026-04-03 11:00:00', '有基础'),
             ('100005', 'C002', stamp(-1, 15, 30), '待确认', None, None, None),
             ('100006', 'C003', '2026-05-06 09:00:00', '已确认', '100004', '2026-05-07 10:10:00', ''),
             ('100007', 'C003', stamp(-1, 11, 25), '待确认', None, None, None),
             ('100008', 'C004', '2026-06-01 08:30:00', '已确认', '100001', '2026-06-02 09:00:00', ''),
             ('100009', 'C004', stamp(-1, 13, 40), '待确认', None, None, None),
             ('100010', 'C005', stamp(-1, 17), '待确认', None, None, None),
             ('100001', 'C003', stamp(-1, 9, 15), '待确认', None, None, None),
             ('100002', 'C006', '2026-09-10 10:20:00', '已确认', '100006', '2026-09-11 09:00:00', '音色条件符合')]
    activity_joins = [
        ('100001', 'A00001', stamp(-12), '已确认', '已签到', stamp(-10, 16)),
        ('100001', 'A00004', stamp(-1), '已确认', '未签到', None),
        ('100003', 'A00001', stamp(-12), '已确认', '已签到', stamp(-10, 16)),
        ('100004', 'A00003', stamp(-2), '已确认', '未签到', None),
        ('100006', 'A00003', stamp(-2), '已确认', '未签到', None),
        ('100008', 'A00004', stamp(-1), '已确认', '未签到', None),
        ('100009', 'A00004', stamp(-1), '待确认', '未签到', None),
        ('100002', 'A00002', stamp(-5), '已确认', '已签到', stamp(-3, 9)),
        ('100001', 'A00007', stamp(-22), '已确认', '请假', None)]
    notices = [('活动通知', '趣味运动会圆满结束', '感谢各位职工的参与。',
                '100001', stamp(-20, 18), 'A00007', 'C004', None),
               ('活动通知', '迎新年长跑活动报名中', '欢迎报名参加五公里健康跑。',
                '100007', stamp(-1, 9), 'A00005', 'C001', None),
               ('社团公告', '敬老志愿服务集合通知', '请携带工作证，按时集合。',
                '100001', stamp(-1, 16), 'A00004', 'C004', None),
               ('活动通知', '乡土中国读书会预告', '欢迎参加阅读分享。',
                '100004', stamp(-1, 10), 'A00003', 'C003', None),
               ('审批结果', '入社申请已通过', '您申请加入合唱团已通过审核。',
                '100006', '2026-09-11 09:05:00', None, 'C006', '100002'),
               ('社团公告', '摄影协会影展征稿', '欢迎提交校园摄影作品。',
                '100002', stamp(-1, 14), None, 'C002', None)]

    cur.executemany(
        'INSERT INTO Employee '
        '(EmpID,EName,EGender,EBirthDate,EDept,EPhone,EEmail,HireDate,EEmployStatus) '
        'VALUES(?,?,?,?,?,?,?,?,?)',
        [row[:3] + ('1990-01-01', row[3], row[4], None, '2015-09-01', '在职')
         for row in emps])
    cur.executemany(
        'INSERT INTO Club VALUES(?,?,?,?,?,?,?,?,?)',
        [row[:5] + ('2020-09-01', row[5], row[6], '正常') for row in clubs])
    cur.executemany('INSERT INTO JoinClub VALUES(?,?,?,?,?,?,?)', joins)
    cur.executemany('INSERT INTO Activity VALUES(?,?,?,?,?,?,?,?,?,?)', acts)
    cur.executemany('INSERT INTO JoinActivity VALUES(?,?,?,?,?,?)', activity_joins)
    cur.executemany(
        'INSERT INTO Notice(NoticeType,NTitle,NContent,SenderID,SendTime,ActID,ClubID,ReceiverID)'
        ' VALUES(?,?,?,?,?,?,?,?)', notices)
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
