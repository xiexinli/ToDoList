"""仅测试使用；内存生成随机API Key，不输出或保存明文。"""
import hashlib
import secrets
import time
from app import connect, initialize


def seed(path):
    initialize(path)
    specs = {'a': ('a', 'read write', 3600, 0),
             'b': ('b', 'read write', 3600, 0),
             'reader': ('a', 'read', 3600, 0),
             'expired': ('a', 'read write', -10, 0),
             'revoked': ('a', 'read write', 3600, 1)}
    keys = {name: secrets.token_urlsafe(32) for name in specs}
    db = connect(path)
    try:
        with db:
            for name, (tenant, scopes, ttl, revoked) in specs.items():
                db.execute('INSERT INTO api_keys VALUES(?,?,?,?,?,?)',
                    (hashlib.sha256(keys[name].encode()).hexdigest(), tenant,
                     'fixture-' + name, scopes, int(time.time()) + ttl, revoked))
    finally:
        db.close()
    return keys
