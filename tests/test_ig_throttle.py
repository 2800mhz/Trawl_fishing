"""P0-1 testleri: merkezi IG throttle ve devre kesici."""

from __future__ import annotations

import itertools
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

import config
from modules import ig_throttle


class _Mock429(Exception):
    def __init__(self) -> None:
        super().__init__("429 Too Many Requests")
        self.status_code = 429


def test_throttle_5_threads_min_interval(monkeypatch, tmp_path):
    sess = tmp_path / "sess.json"
    ig_throttle.sifirla(sess)
    monkeypatch.setattr(config, "IG_MIN_ARALIK_SN", 0.05)

    timestamps: list[float] = []
    lock = threading.Lock()

    def fake_call(i: int) -> int:
        with lock:
            timestamps.append(time.monotonic())
        return i

    with ThreadPoolExecutor(max_workers=5) as ex:
        res = list(ex.map(lambda i: ig_throttle.ig_cagri(fake_call, i, session_yolu=sess), range(20)))

    assert len(res) == 20
    timestamps.sort()
    diffs = [b - a for a, b in itertools.pairwise(timestamps)]
    assert min(diffs) >= 0.05 * 0.6 * 0.85  # zamanlayıcı toleransı dahil


def test_circuit_breaker_stops_on_429(monkeypatch, tmp_path):
    sess = tmp_path / "sess_429.json"
    ig_throttle.sifirla(sess)
    monkeypatch.setattr(config, "IG_MIN_ARALIK_SN", 0.0)
    monkeypatch.setattr(ig_throttle.db, "log_yaz", lambda *a, **kw: None)

    calls = 0

    def fail_on_first():
        nonlocal calls
        calls += 1
        raise _Mock429()

    with pytest.raises(ig_throttle.IGDurduruldu):
        ig_throttle.ig_cagri(fail_on_first, session_yolu=sess)

    # Devre kesici açıkken sonraki çağrılar client'a hiç ulaşmamalı
    for _ in range(5):
        with pytest.raises(ig_throttle.IGDurduruldu):
            ig_throttle.ig_cagri(fail_on_first, session_yolu=sess)

    assert calls == 1
    assert ig_throttle.durum(sess)["durduruldu"] is True

    ig_throttle.sifirla(sess)
    assert ig_throttle.durum(sess)["durduruldu"] is False


class _MockLoginRequired(Exception):
    def __init__(self) -> None:
        super().__init__("login_required")


def test_oturum_hatasi_kalici_kilitlemez(monkeypatch, tmp_path):
    """login_required devre kesiciyi kalıcı açmaz; başarılı istek kendiliğinden kapatır."""

    sess = tmp_path / "sess_login.json"
    ig_throttle.sifirla(sess)
    monkeypatch.setattr(config, "IG_MIN_ARALIK_SN", 0.0)
    monkeypatch.setattr(ig_throttle.db, "log_yaz", lambda *a, **kw: None)

    def basarisiz():
        raise _MockLoginRequired()

    with pytest.raises(ig_throttle.IGDurduruldu):
        ig_throttle.ig_cagri(basarisiz, session_yolu=sess)
    assert ig_throttle.durum(sess)["durduruldu"] is True

    # Oturum kaynaklı kilit açıktır: çağrı client'a ulaşır ve başarılı olunca kapanır
    assert ig_throttle.ig_cagri(lambda: "ok", session_yolu=sess) == "ok"
    assert ig_throttle.durum(sess)["durduruldu"] is False

    assert ig_throttle.oturum_hatasi_mi(
        ig_throttle.IGDurduruldu("LoginRequired: login_required")
    )
    assert not ig_throttle.oturum_hatasi_mi(
        ig_throttle.IGDurduruldu("_Mock429: 429 Too Many Requests")
    )
