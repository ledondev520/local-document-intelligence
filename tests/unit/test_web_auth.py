from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from ldi.config import Principal
from ldi.review_ui import create_review_app
from ldi.web_auth import AuthStore, install_auth


def test_setup_login_shared_session_logout_and_csrf(env):
    cfg, sessions = env
    p = Principal(actor='review', role='review', token=SecretStr('r'*32), domains={'unclassified'})
    cfg.principals = [p]
    app = install_auth(create_review_app(cfg, sessions, 'legacy-secret', p), cfg, 'legacy-secret')
    c = TestClient(app, base_url='http://127.0.0.1:8092')
    store = AuthStore(cfg.data_root)
    assert c.get('/login').status_code == 200  # before catch-all mount
    assert c.get('/', headers={'Accept':'text/html'}, follow_redirects=False).status_code == 303
    assert c.get('/backend/v1/reviews', headers={'X-LDI-Review-Session':'legacy-secret'}).status_code == 401
    assert c.post('/auth/login', json={'password':'synthetic-password'}).status_code == 403
    headers = {'Origin':'http://127.0.0.1:8092'}
    setup = store.read()['setup']
    assert c.post('/auth/login', json={'password':'synthetic-password', 'setup':'invalid'}, headers=headers).status_code == 401
    r = c.post('/auth/login', json={'password':'synthetic-password', 'setup':setup}, headers=headers)
    assert r.status_code == 200
    assert 'HttpOnly' in r.headers['set-cookie'] and 'SameSite=strict' in r.headers['set-cookie']
    assert 'setup' not in store.read() and 'synthetic-password' not in store.path.read_text()
    assert c.get('/backend/v1/reviews').status_code == 200
    assert c.post('/backend/v1/control/pause').status_code == 403
    assert c.get('/v1/knowledge/documents').status_code == 401  # no agent privilege via cookie
    other = FastAPI()
    @other.get('/')
    def home():
        return {'ok':True}
    other = TestClient(install_auth(other, cfg), base_url='http://127.0.0.1:8091')
    other.cookies.update(c.cookies)
    assert other.get('/').status_code == 200
    assert c.post('/auth/logout', headers=headers).status_code == 200
    assert other.get('/').status_code == 401
    assert c.get('/backend/v1/reviews').status_code == 401
    assert c.post('/auth/login', json={'password':'synthetic-password'}, headers=headers).status_code == 200
    assert c.get('/login', headers={'Host':'evil.example'}).status_code == 400
    assert store.path.stat().st_mode & 0o777 == 0o600


def test_password_throttle_expiry_and_setup_replay(env):
    cfg, _ = env
    store = AuthStore(cfg.data_root)
    setup = store.read()['setup']
    assert store.login('short', setup)[1] == 422
    token, status = store.login('synthetic-password', setup)
    assert status == 200 and store.valid(token)
    assert store.login('replacement-password', setup)[1] == 401
    with store.lock:
        data = store.read()
        data['sessions'] = {key:0 for key in data['sessions']}
        store.save(data)
    assert not store.valid(token)
    for _ in range(4):
        assert store.login('wrong')[1] == 401
    assert store.login('synthetic-password')[1] == 429
