"""Owner-isolated simulated loans; register ``bp`` on the host Flask app.

LOANS_DB_PATH (Flask config), or DB_PATH outside an app, selects the SQLite file.
Inventory is the catalogue baseline plus only this owner's active loans.
"""
import copy
import secrets
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from flask import Blueprint, current_app, has_app_context, jsonify, request, session

import library_agent

bp = Blueprint('loans', __name__)
DB_PATH = Path(__file__).with_name('loans.sqlite3')
TOKEN_TTL = 300
LABELS = {'borrow': '借阅', 'return': '归还', 'renew': '续借'}


@contextmanager
def _db():
    path = current_app.config.get('LOANS_DB_PATH', DB_PATH) if has_app_context() else DB_PATH
    db = sqlite3.connect(str(path), timeout=15)
    db.row_factory = sqlite3.Row
    try:
        db.executescript('''
            CREATE TABLE IF NOT EXISTS loans (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner TEXT NOT NULL, title TEXT NOT NULL,
                borrowed_at TEXT NOT NULL, due TEXT NOT NULL,
                renewed INTEGER NOT NULL DEFAULT 0,
                UNIQUE(owner, title));
            CREATE TABLE IF NOT EXISTS proposals (
                token TEXT PRIMARY KEY, owner TEXT NOT NULL,
                action TEXT NOT NULL, title TEXT NOT NULL,
                loan_id INTEGER, expires REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner TEXT NOT NULL, action TEXT NOT NULL,
                title TEXT NOT NULL, time TEXT NOT NULL, message TEXT NOT NULL);
        ''')
        import catalog
        catalog.ensure_schema(db)
        db.execute('BEGIN IMMEDIATE')
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _owner(owner):
    if not isinstance(owner, str) or not owner.strip():
        raise ValueError('读者会话无效，请刷新页面。')
    return owner


def _today():
    return datetime.now(timezone.utc).date()


def _validate(db, owner, action, title):
    if not isinstance(action, str) or action not in LABELS:
        raise ValueError('请选择借阅、归还或续借。')
    if not isinstance(title, str) or not title.strip():
        raise ValueError('请提供完整书名。')
    import catalog
    books = catalog.inventory(db, library_agent.books_data)
    book = next((b for b in books if b['title'] == title), None)
    if book is None:
        raise ValueError('未找到该图书，请使用馆藏中的完整书名。')
    loan = db.execute('SELECT * FROM loans WHERE owner=? AND title=?', (owner, title)).fetchone()
    owner_borrowed = db.execute('SELECT COUNT(*) FROM loans WHERE owner=? AND title=?', (owner, title)).fetchone()[0]
    baseline = next((b for b in library_agent.books_data if b['title'] == title), None)
    if baseline is not None:
        book['available_copies'] = min(book['available_copies'], max(0, baseline['available_copies'] - owner_borrowed))
    if action == 'borrow':
        if loan:
            raise ValueError('你已借阅这本书，请先归还。')
        if book['status'] != 'normal' or book['available_copies'] <= 0:
            raise ValueError(book.get('nonborrowable_reason', '该图书目前无可借副本。'))
        count = db.execute('SELECT COUNT(*) FROM loans WHERE owner=?', (owner,)).fetchone()[0]
        if count >= 10:
            raise ValueError('最多同时借阅 10 本，请先归还部分图书。')
    elif loan is None:
        raise ValueError('你尚未借阅这本书。')
    elif action == 'renew' and book['status'] != 'normal':
        raise ValueError(book.get('nonborrowable_reason', '该图书目前不可续借。'))
    elif action == 'renew' and loan['renewed']:
        raise ValueError('每本图书只能续借一次。')
    return loan


def _snapshot(db, owner):
    rows = db.execute('SELECT * FROM loans WHERE owner=? ORDER BY id', (owner,)).fetchall()
    import catalog
    books = catalog.inventory(db, library_agent.books_data)
    overrides = {row['title']: row for row in db.execute(
        'SELECT title,status,note,total_copies FROM catalog_books')}
    owned = {}
    for row in rows:
        owned[row['title']] = owned.get(row['title'], 0) + 1
    baseline_titles = {book['title'] for book in library_agent.books_data}
    baseline_by_title = {book['title']: book for book in library_agent.books_data}
    for book in books:
        override = overrides.get(book['title'])
        owner_count = owned.get(book['title'], 0)
        status = book.get('status', 'normal')
        if book['title'] in baseline_titles:
            baseline = baseline_by_title[book['title']]
            if override is None:
                book.pop('status', None)
                book.pop('status_label', None)
                book.pop('nonborrowable_reason', None)
                book['total_copies'] = baseline['total_copies']
            book['borrowed'] = baseline['borrowed'] + owner_count
            book['available_copies'] = max(0, min(book['total_copies'] - book['borrowed'],
                                                  baseline['available_copies'] - owner_count)) if (override is None or status == 'normal') else 0
        else:
            book['borrowed'] = owner_count
            book['available_copies'] = max(0, book['total_copies'] - owner_count) if status == 'normal' else 0
        if status != 'normal':
            book['nonborrowable_reason'] = book.get('nonborrowable_reason') or book['status_label']
    loans = [dict(id=r['id'], title=r['title'], borrowed_at=r['borrowed_at'],
                  due=r['due'], renewed=bool(r['renewed'])) for r in rows]
    events = [dict(r) for r in db.execute(
        'SELECT id, action, title, time, message FROM events WHERE owner=? ORDER BY id DESC', (owner,))]
    return dict(books=books, loans=loans, events=events)


def snapshot(owner):
    """Return a detached, complete catalogue, active loans and newest-first events."""
    _owner(owner)
    with _db() as db:
        return _snapshot(db, owner)


def propose(owner, action, title):
    """Validate and issue a five-minute owner-bound token; never change inventory."""
    _owner(owner)
    with _db() as db:
        loan = _validate(db, owner, action, title)
        token = secrets.token_urlsafe(32)
        db.execute('DELETE FROM proposals WHERE expires<=?', (time.time(),))
        db.execute('INSERT INTO proposals VALUES (?,?,?,?,?,?)',
                   (token, owner, action, title, loan['id'] if loan else None, time.time() + TOKEN_TTL))
    suffix = '，借期 30 天' if action == 'borrow' else '，到期日延长 15 天（仅一次）' if action == 'renew' else ''
    return dict(token=token, title=title, action=action,
                message=f'请确认{LABELS[action]}《{title}》{suffix}。')


def _confirm(owner, token):
    _owner(owner)
    if not isinstance(token, str) or not token:
        raise ValueError('缺少确认凭证，请重新发起操作。')
    with _db() as db:
        proposal = db.execute('SELECT * FROM proposals WHERE token=? AND owner=?', (token, owner)).fetchone()
        if proposal is None or proposal['expires'] <= time.time():
            raise ValueError('确认凭证无效、已使用或已过期，请重新发起操作。')
        action, title = proposal['action'], proposal['title']
        loan = _validate(db, owner, action, title)
        if (loan['id'] if loan else None) != proposal['loan_id']:
            raise ValueError('借阅记录已变化，请重新发起操作。')
        if action == 'borrow':
            db.execute('INSERT INTO loans(owner,title,borrowed_at,due) VALUES (?,?,?,?)',
                       (owner, title, _today().isoformat(), (_today() + timedelta(days=30)).isoformat()))
        elif action == 'return':
            db.execute('DELETE FROM loans WHERE owner=? AND title=?', (owner, title))
        else:
            due = datetime.strptime(loan['due'], '%Y-%m-%d').date() + timedelta(days=15)
            db.execute('UPDATE loans SET renewed=1, due=? WHERE owner=? AND title=?',
                       (due.isoformat(), owner, title))
        db.execute('DELETE FROM proposals WHERE token=?', (token,))
        message = f'已{LABELS[action]}《{title}》（模拟操作）。'
        db.execute('INSERT INTO events(owner,action,title,time,message) VALUES (?,?,?,?,?)',
                   (owner, action, title, datetime.now(timezone.utc).isoformat(timespec='seconds'), message))
        result = _snapshot(db, owner)
        result.update(message=message, action=action, title=title)
        return result


def _body():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        raise ValueError('请求必须是 JSON 对象。')
    return body


@bp.errorhandler(ValueError)
def _bad_input(error):
    return jsonify(error=str(error)), 400


@bp.get('/api/loans')
def get_loans():
    return jsonify(snapshot(session.get('user')))


@bp.post('/api/loans/confirm')
def confirm_loans():
    return jsonify(_confirm(session.get('user'), _body().get('token')))


@bp.post('/api/loans/reset')
def reset_loans():
    body = _body()
    if body.get('confirm') is not True:
        raise ValueError('请明确确认重置模拟借阅记录。')
    owner = _owner(session.get('user'))
    with _db() as db:
        for table in ('loans', 'proposals', 'events'):
            db.execute(f'DELETE FROM {table} WHERE owner=?', (owner,))
        result = _snapshot(db, owner)
        result['message'] = '已重置当前读者的模拟借阅记录。'
        return jsonify(result)
