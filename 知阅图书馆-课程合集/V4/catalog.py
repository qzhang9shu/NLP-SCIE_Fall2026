"""Administrator-managed shared catalogue and inventory status."""
import copy
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from flask import Blueprint, abort, current_app, has_app_context, jsonify, request, session
from werkzeug.security import check_password_hash, generate_password_hash

bp = Blueprint('catalog', __name__)
DB_PATH = Path(__file__).with_name('loans.sqlite3')
STATUSES = {'normal': '正常', 'damaged': '破损', 'repair': '维修中', 'reference': '仅供阅览'}


@contextmanager
def _db():
    path = current_app.config.get('LOANS_DB_PATH', DB_PATH) if has_app_context() else DB_PATH
    db = sqlite3.connect(str(path), timeout=15)
    db.row_factory = sqlite3.Row
    try:
        ensure_schema(db)
        db.execute('BEGIN IMMEDIATE')
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def ensure_schema(db):
    db.executescript('''
        CREATE TABLE IF NOT EXISTS admin_credentials (
            id INTEGER PRIMARY KEY CHECK(id=1), password_hash TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS catalog_books (
            title TEXT PRIMARY KEY, author TEXT NOT NULL, tags TEXT NOT NULL,
            total_copies INTEGER NOT NULL CHECK(total_copies >= 0),
            status TEXT NOT NULL, note TEXT NOT NULL DEFAULT '');
        CREATE TABLE IF NOT EXISTS catalog_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
            action TEXT NOT NULL, note TEXT NOT NULL, time TEXT NOT NULL);
    ''')


def require_admin():
    if not session.get('admin'):
        abort(403)
    return None


def configured():
    with _db() as db:
        return db.execute('SELECT 1 FROM admin_credentials WHERE id=1').fetchone() is not None


def inventory(db, baseline):
    """Combine immutable baseline titles and persisted additions/statuses."""
    overrides = {r['title']: r for r in db.execute('SELECT * FROM catalog_books')}
    books = []
    known = set()
    for original in baseline:
        book = copy.deepcopy(original)
        known.add(book['title'])
        override = overrides.get(book['title'])
        status = override['status'] if override else 'normal'
        total = int(override['total_copies']) if override else int(book['total_copies'])
        book.update(status=status, status_label=STATUSES[status], total_copies=total)
        # Borrowed counts are populated by loans.snapshot after this call.
        book['available_copies'] = max(0, total - int(book.get('borrowed', 0))) if status == 'normal' else 0
        if status != 'normal':
            book['nonborrowable_reason'] = override['note'] if override and override['note'] else STATUSES[status]
        else:
            book.pop('nonborrowable_reason', None)
        books.append(book)
    for title, row in overrides.items():
        if title in known:
            continue
        tags = [tag for tag in row['tags'].split('\n') if tag]
        status = row['status']
        books.append(dict(title=title, author=row['author'], tags=tags,
                          total_copies=int(row['total_copies']), borrowed=0,
                          available_copies=int(row['total_copies']) if status == 'normal' else 0,
                          status=status, status_label=STATUSES[status],
                          **({'nonborrowable_reason': row['note'] or STATUSES[status]}
                             if status != 'normal' else {})))
    return books


def _body():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        raise ValueError('请求必须是 JSON 对象。')
    return body


@bp.errorhandler(ValueError)
def _bad_input(error):
    return jsonify(error=str(error)), 400


@bp.get('/api/admin/status')
def admin_status():
    with _db() as db:
        configured_now = db.execute('SELECT 1 FROM admin_credentials WHERE id=1').fetchone() is not None
    return jsonify(configured=configured_now, admin=bool(session.get('admin')))


@bp.post('/api/admin/setup')
def setup_admin():
    body = _body()
    password = body.get('password')
    if not isinstance(password, str) or len(password) < 8 or len(password) > 1024:
        raise ValueError('管理员密码至少 8 位。')
    with _db() as db:
        if db.execute('SELECT 1 FROM admin_credentials WHERE id=1').fetchone():
            return jsonify(error='管理员已完成设置。'), 409
        db.execute('INSERT INTO admin_credentials(id,password_hash) VALUES (1,?)',
                   (generate_password_hash(password),))
    session['admin'] = True
    return jsonify(ok=True)


@bp.post('/api/admin/login')
def login_admin():
    password = _body().get('password')
    with _db() as db:
        row = db.execute('SELECT password_hash FROM admin_credentials WHERE id=1').fetchone()
    if not isinstance(password, str) or row is None or not check_password_hash(row['password_hash'], password):
        return jsonify(error='管理员密码错误。'), 401
    session['admin'] = True
    return jsonify(ok=True)


@bp.post('/api/admin/logout')
def logout_admin():
    session.pop('admin', None)
    return jsonify(ok=True)


@bp.get('/api/admin/catalog')
def get_catalog():
    require_admin()
    import library_agent
    import loans
    owner = session.get('user')
    data = loans.snapshot(owner) if owner else None
    if data is None:
        with _db() as db:
            books = inventory(db, library_agent.books_data)
    else:
        books = data['books']
    with _db() as db:
        notes = dict(db.execute('SELECT title,note FROM catalog_books'))
        for book in books:
            book['note'] = notes.get(book['title'],'')
            book.setdefault('status','normal')
            book.setdefault('status_label',STATUSES[book['status']])
        events = [dict(r) for r in db.execute(
            'SELECT title,action,note,time FROM catalog_events ORDER BY id DESC')]
    return jsonify(books=books, events=events)


def _validate_status(status):
    if not isinstance(status,str) or status not in STATUSES:
        raise ValueError('状态必须为 normal、damaged、repair 或 reference。')


@bp.post('/api/admin/books')
def add_book():
    require_admin()
    body = _body()
    title, author, tags = body.get('title'), body.get('author'), body.get('tags')
    total, status, note = body.get('total_copies'), body.get('status', 'normal'), body.get('note', '')
    if not isinstance(title, str) or not title.strip() or len(title.strip()) > 200:
        raise ValueError('请提供有效书名。')
    if not isinstance(author, str) or not author.strip() or len(author.strip()) > 200:
        raise ValueError('请提供有效作者。')
    if not isinstance(tags, list) or any(not isinstance(t, str) or len(t) > 80 for t in tags):
        raise ValueError('分类标签必须为字符串列表。')
    if isinstance(total, bool) or not isinstance(total, int) or not 0 <= total <= 100000:
        raise ValueError('副本数必须为 0 到 100000 的整数。')
    _validate_status(status)
    if not isinstance(note, str) or len(note) > 1000:
        raise ValueError('备注不能超过 1000 字。')
    title = title.strip()
    import library_agent
    if any(b['title'] == title for b in library_agent.books_data):
        raise ValueError('该书名已存在。')
    with _db() as db:
        try:
            db.execute('INSERT INTO catalog_books VALUES (?,?,?,?,?,?)',
                       (title, author.strip(), '\n'.join(dict.fromkeys(t.strip() for t in tags if t.strip())), total, status, note))
        except sqlite3.IntegrityError:
            raise ValueError('该书名已存在。')
        db.execute('INSERT INTO catalog_events(title,action,note,time) VALUES (?,?,?,?)',
                   (title, 'add', note, datetime.now(timezone.utc).isoformat(timespec='seconds')))
    return jsonify(ok=True)


@bp.post('/api/admin/status')
def edit_status():
    require_admin()
    body = _body()
    title, status, note = body.get('title'), body.get('status'), body.get('note', '')
    if not isinstance(title, str) or not title.strip():
        raise ValueError('请提供完整书名。')
    _validate_status(status)
    if not isinstance(note, str) or len(note) > 1000:
        raise ValueError('备注不能超过 1000 字。')
    import library_agent
    if not any(b['title'] == title for b in library_agent.books_data):
        with _db() as db:
            exists = db.execute('SELECT 1 FROM catalog_books WHERE title=?', (title,)).fetchone()
        if not exists:
            raise ValueError('未找到该图书。')
    with _db() as db:
        current = db.execute('SELECT * FROM catalog_books WHERE title=?', (title,)).fetchone()
        if current:
            db.execute('UPDATE catalog_books SET status=?,note=? WHERE title=?', (status, note, title))
        else:
            original = next(b for b in library_agent.books_data if b['title'] == title)
            db.execute('INSERT INTO catalog_books VALUES (?,?,?,?,?,?)',
                       (title, original['author'], '\n'.join(original['tags']), original['total_copies'], status, note))
        db.execute('INSERT INTO catalog_events(title,action,note,time) VALUES (?,?,?,?)',
                   (title, status, note, datetime.now(timezone.utc).isoformat(timespec='seconds')))
    return jsonify(ok=True)
