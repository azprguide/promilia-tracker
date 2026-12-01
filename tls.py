"""인터넷 접속(HTTPS · WSS) 인증서 검사 — 두 트래커 공용 (12-02 사용자 지시).

문제: 어떤 PC 는 Windows 인증서 목록에 Let's Encrypt 의 최신 루트(ISRG Root X1)가 없어
      azur-promilia.pages.dev(지도 자료 · 관측 표) 접속이 'certificate has expired' 로 실패했음
      (파이썬은 Windows 목록을 그대로 쓰고, Windows 처럼 빠진 루트를 스스로 받아 오지 않음).
대책: Windows 목록 + exe 에 넣어 둔 최신 목록(certifi)을 함께 씀. 그래도 검사에 실패하면 최신 목록만으로 한 번 더 시도.
      (회사 · 학교 보안 프로그램이 넣은 루트는 Windows 목록에 있으므로 함께 쓰는 쪽을 먼저 시도)

  ctx = tls.context()                 # ssl.SSLContext (웹소켓 · urlopen 에 넘김)
  data = tls.get(url, timeout, ua)    # 내용(bytes) — 인증서 검사 실패면 최신 목록만으로 다시 시도
  with tls.urlopen(req, timeout) as r # urllib.request.urlopen 대신
"""
import ssl, urllib.request

_ctx = {}


def _certifi():
    try:
        import certifi                   # PyInstaller 가 cacert.pem 을 exe 에 함께 넣음 (hook-certifi)
        return certifi.where()
    except Exception:
        return None


def context(only_bundle=False):
    """only_bundle=False: Windows 목록 + 최신 목록 · True: 최신 목록만 (없으면 Windows 목록)"""
    k = 'b' if only_bundle else 'w'
    if k not in _ctx:
        ca = _certifi()
        if only_bundle and ca:
            c = ssl.create_default_context(cafile=ca)
        else:
            c = ssl.create_default_context()
            if ca:
                try:
                    c.load_verify_locations(cafile=ca)
                except Exception:
                    pass
        _ctx[k] = c
    return _ctx[k]


def _is_cert_err(e):
    r = getattr(e, 'reason', e)
    return isinstance(r, ssl.SSLCertVerificationError) or 'CERTIFICATE_VERIFY_FAILED' in str(r)


def urlopen(req, timeout=30):
    try:
        return urllib.request.urlopen(req, timeout=timeout, context=context())
    except Exception as e:
        if not _is_cert_err(e) or not _certifi():
            raise
        return urllib.request.urlopen(req, timeout=timeout, context=context(True))


def get(url, timeout=30, ua='PromiliaTracker'):
    with urlopen(urllib.request.Request(url, headers={'User-Agent': ua}), timeout) as r:
        return r.read()
