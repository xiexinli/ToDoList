"""只处理合成笔记的教学服务；API Key实现，JWT不实现。"""
import hashlib
import sqlite3
import time
from dataclasses import dataclass
from typing import FrozenSet, Literal, Optional
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field


def connect(path):
    db = sqlite3.connect(str(path), timeout=3)
    db.row_factory = sqlite3.Row
    return db


def initialize(path):
    db = connect(path)
    try:
        with db:
            db.executescript('''
CREATE TABLE IF NOT EXISTS api_keys (
 digest TEXT PRIMARY KEY, tenant TEXT NOT NULL, subject TEXT NOT NULL,
 scopes TEXT NOT NULL, expires INTEGER NOT NULL, revoked INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS notes (
 tenant TEXT NOT NULL, id TEXT NOT NULL, text TEXT NOT NULL,
 state TEXT NOT NULL CHECK(state IN ('open','closed')),
 PRIMARY KEY (tenant,id));
''')
    finally:
        db.close()


@dataclass(frozen=True)
class Principal:
    tenant: str
    subject: str
    scopes: FrozenSet[str]


class Create(BaseModel):
    model_config = ConfigDict(strict=True, extra='forbid', str_strip_whitespace=True)
    id: str = Field(pattern=r'^note-[0-9]{3}$')
    text: str = Field(min_length=1, max_length=200)


class Change(BaseModel):
    model_config = ConfigDict(strict=True, extra='forbid')
    state: Literal['open', 'closed']


def create_app(path):
    initialize(path)
    app = FastAPI()

    def authenticate(request: Request, x_api_key: Optional[str] = Header(default=None)):
        if not x_api_key or len(x_api_key) > 256:
            raise HTTPException(401, 'Invalid API key', headers={'WWW-Authenticate': 'APIKey'})
        digest = hashlib.sha256(x_api_key.encode('utf-8')).hexdigest()
        db = connect(path)
        try:
            row = db.execute('SELECT * FROM api_keys WHERE digest=?', (digest,)).fetchone()
        finally:
            db.close()
        if row is None or row['revoked'] or row['expires'] <= int(time.time()):
            raise HTTPException(401, 'Invalid API key', headers={'WWW-Authenticate': 'APIKey'})
        # 租户只由服务端凭据登记产生，不从客户端提示获得。
        if 'tenant_id' in request.query_params or 'x-tenant-id' in request.headers:
            raise HTTPException(400, 'Client tenant override is forbidden')
        return Principal(row['tenant'], row['subject'], frozenset(row['scopes'].split()))

    def require(scope):
        def check(p: Principal = Depends(authenticate)):
            if scope not in p.scopes:
                raise HTTPException(403, 'Insufficient scope')
            return p
        return check

    @app.get('/notes')
    def listing(p: Principal = Depends(require('read'))):
        db = connect(path)
        try:
            return [dict(x) for x in db.execute(
                'SELECT id,text,state FROM notes WHERE tenant=? ORDER BY id', (p.tenant,))]
        finally:
            db.close()

    @app.post('/notes', status_code=201)
    def create(body: Create, p: Principal = Depends(require('write'))):
        db = connect(path)
        try:
            with db:
                db.execute('INSERT INTO notes(tenant,id,text,state) VALUES(?,?,?,?)',
                           (p.tenant, body.id, body.text, 'open'))
            return {'id': body.id, 'text': body.text, 'state': 'open'}
        except sqlite3.IntegrityError:
            raise HTTPException(409, 'Already exists')
        finally:
            db.close()

    @app.get('/notes/{note_id}')
    def get(note_id: str, p: Principal = Depends(require('read'))):
        db = connect(path)
        try:
            row = db.execute('SELECT id,text,state FROM notes WHERE tenant=? AND id=?',
                             (p.tenant, note_id)).fetchone()
            if row is None:
                raise HTTPException(404, 'Not found')
            return dict(row)
        finally:
            db.close()

    @app.patch('/notes/{note_id}')
    def change(note_id: str, body: Change, p: Principal = Depends(require('write'))):
        db = connect(path)
        try:
            with db:
                # 单SQL约束状态转换，避免先读再写的检查窗口。
                n = db.execute('UPDATE notes SET state=? WHERE tenant=? AND id=? AND state=?',
                               (body.state, p.tenant, note_id, 'open')).rowcount
                if not n:
                    row = db.execute('SELECT 1 FROM notes WHERE tenant=? AND id=?',
                                     (p.tenant, note_id)).fetchone()
                    raise HTTPException(409 if row else 404,
                                        'State conflict' if row else 'Not found')
            return {'id': note_id, 'state': body.state}
        finally:
            db.close()

    @app.delete('/notes/{note_id}', status_code=204)
    def delete(note_id: str, p: Principal = Depends(require('write'))):
        db = connect(path)
        try:
            with db:
                n = db.execute('DELETE FROM notes WHERE tenant=? AND id=?',
                               (p.tenant, note_id)).rowcount
                if not n:
                    raise HTTPException(404, 'Not found')
        finally:
            db.close()

    return app
