"""다른 기기 연결 (2026-11-28 · 트래커 2.3.0~) — 두 트래커 공용 (promilia-tracker2 화면 인식 · promilia-tracker 메모리)

사이트 서버(wss://azprguide.xyz/api/live/ws · Cloudflare Durable Object 중계)로 위치 메시지를 보내, 같은 연결 코드를 입력한
태블릿 · 휴대폰의 맵스(내 위치 → 외부 기기 연결)가 받게 함. 서버는 전달만 하고 저장하지 않음.
- 코드 6자리 = 영문 대문자(I · O 빼고) + 숫자(0 · 1 빼고) · 영문과 숫자가 섞임 (사이트 _worker.js 와 같은 규칙)
- 다른 기기가 보고 있을 때(서버가 알려 주는 viewers > 0)만, 바뀐 것만, 초당 최대 2번 보냄 · 30초마다 ping(서버 요금에 들어가지 않음)
- 끊기면 3초 → 최대 30초 간격으로 다시 연결 · 시험용 주소: 환경 변수 PG_RELAY=ws://127.0.0.1:8791
쓰는 법: relay.start(St, pos_msg, ver, log) — St.cfg['remote'](켜기) · St.cfg['remote_code'] 를 보고 St.remote(off · wait · on · error) · St.viewers · St.remote_msg 를 채움
         St.remote_restart = True 이면 지금 연결을 끊고 새 코드로 다시 붙음 · 화면은 gui.py 의 '다른 기기 연결' 카드(meta['remote'] = {'new_code': relay.new_code})
"""
import asyncio, base64, json, os, secrets, ssl, struct, threading, time, urllib.parse
import tls as _tls   # 12-02: 인증서 목록(Windows + 최신 certifi) — 공용 tls.py

RELAY = os.environ.get('PG_RELAY') or 'wss://azprguide.xyz'
CODE_CH = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'
SEND_GAP = 0.5


def new_code():
    while True:
        c = ''.join(secrets.choice(CODE_CH) for _ in range(6))
        if any(ch.isdigit() for ch in c) and any(ch.isalpha() for ch in c):
            return c


def cframe(op, payload=b''):
    """클라이언트가 보내는 웹소켓 프레임 (가림 키 필수)"""
    n = len(payload); key = os.urandom(4)
    hdr = bytes([0x80 | op]) + (bytes([0x80 | n]) if n < 126 else bytes([0x80 | 126]) + struct.pack('>H', n) if n < 65536 else bytes([0x80 | 127]) + struct.pack('>Q', n))
    return hdr + key + bytes(b ^ key[i % 4] for i, b in enumerate(payload))


async def read_frame(r):
    h = await r.readexactly(2); op = h[0] & 0x0F; n = h[1] & 0x7F
    if n == 126:
        n = struct.unpack('>H', await r.readexactly(2))[0]
    elif n == 127:
        n = struct.unpack('>Q', await r.readexactly(8))[0]
    mask = await r.readexactly(4) if h[1] & 0x80 else b'\0\0\0\0'
    data = bytearray(await r.readexactly(n))
    for i in range(n):
        data[i] ^= mask[i % 4]
    return op, bytes(data)


async def _once(St, pos_msg, ver, log, code):
    u = urllib.parse.urlsplit(RELAY); tls = u.scheme == 'wss'; host = u.hostname; port = u.port or (443 if tls else 80)
    r, w = await asyncio.wait_for(asyncio.open_connection(host, port, ssl=_tls.context() if tls else None, server_hostname=host if tls else None), 12)
    try:
        key = base64.b64encode(os.urandom(16)).decode()
        w.write(f'GET /api/live/ws?role=pc&code={code} HTTP/1.1\r\nHost: {u.netloc}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n'
                f'Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\nUser-Agent: PromiliaTracker/{ver}\r\n\r\n'.encode())
        await w.drain()
        head = (await asyncio.wait_for(r.readuntil(b'\r\n\r\n'), 12)).decode('latin-1').split('\r\n')[0]
        if ' 101 ' not in head + ' ':
            raise RuntimeError('서버가 연결을 받지 않았어요 (' + head.split(' ', 1)[-1][:40] + ')')
        St.remote = 'on'; St.remote_msg = ''; St.viewers = 0; log('relay', ok=True)

        async def rx():
            while True:
                op, data = await read_frame(r)
                if op == 8:
                    return
                if op == 9:
                    w.write(cframe(10, data)); await w.drain()
                elif op == 1:
                    try:
                        d = json.loads(data)
                        if d.get('t') == 'viewers':
                            St.viewers = int(d.get('n') or 0)
                    except Exception:
                        pass
        task = asyncio.create_task(rx()); last = None; t_send = 0.0; t_ping = time.time()
        while not task.done() and not St.quit and St.cfg.get('remote') and St.cfg.get('remote_code') == code and not St.remote_restart:
            now = time.time()
            if St.viewers and now - t_send >= SEND_GAP:
                s = pos_msg()
                if s != last:
                    w.write(cframe(1, s.encode())); await w.drain(); last = s; t_send = now
            elif not St.viewers:
                last = None                                                   # 다시 보기 시작하면 지금 상태를 바로 보냄
            if now - t_ping > 30:
                w.write(cframe(9)); await w.drain(); t_ping = now
            await asyncio.sleep(0.1)
        if not task.done():
            try:
                w.write(cframe(8, struct.pack('>H', 1000))); await w.drain()
            except Exception:
                pass
            task.cancel()
    finally:
        St.viewers = 0
        try:
            w.close()
        except Exception:
            pass


def start(St, pos_msg, ver, log=None):
    """다른 기기 연결 스레드 시작 (켜 두었을 때만 사이트 서버에 붙음)"""
    log = log or (lambda *a, **k: None)
    for k, v in (('remote', 'off'), ('viewers', 0), ('remote_msg', ''), ('remote_restart', False)):
        if not hasattr(St, k):
            setattr(St, k, v)

    async def run():
        wait = 3
        while not St.quit:
            code = St.cfg.get('remote_code') or ''
            if not St.cfg.get('remote') or not code:
                St.remote = 'off'; St.remote_restart = False; await asyncio.sleep(0.3); continue
            St.remote_restart = False; St.remote = 'wait'
            try:
                await _once(St, pos_msg, ver, log, code); wait = 3
            except Exception as e:
                St.remote = 'error'; St.remote_msg = f'사이트 서버에 연결하지 못했어요 — {wait}초 뒤 다시 시도해요 ({type(e).__name__})'; log('relay', ok=False, err=f'{type(e).__name__}: {e}')
                t = time.time()
                while time.time() - t < wait and not St.quit and St.cfg.get('remote') and not St.remote_restart:
                    await asyncio.sleep(0.3)
                wait = min(30, wait * 2)
    threading.Thread(target=lambda: asyncio.run(run()), daemon=True).start()
