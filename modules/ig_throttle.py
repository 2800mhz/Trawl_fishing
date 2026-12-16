"""Instagram istekleri için process-global merkezi throttle ve devre kesici."""

from __future__ import annotations

import random
import sqlite3
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeVar

import config
import db

_T = TypeVar("_T")

try:
    from instagrapi.exceptions import (
        ChallengeRequired,
        ClientLoginRequired,
        ClientThrottledError,
        FeedbackRequired,
        LoginRequired,
        PleaseWaitFewMinutes,
        RateLimitError,
    )

    _DEVRE_HATALARI: tuple[type[BaseException], ...] = (
        LoginRequired,
        ClientLoginRequired,
        ChallengeRequired,
        FeedbackRequired,
        PleaseWaitFewMinutes,
        RateLimitError,
        ClientThrottledError,
    )
except ImportError:  # pragma: no cover - instagrapi kurulu değilse
    _DEVRE_HATALARI = ()


class IGDurduruldu(RuntimeError):
    """Instagram devre kesicisi açıkken tüm yeni istekleri durdurur."""


class _ThrottleDurum:
    def __init__(self) -> None:
        self.kilit = threading.Lock()
        self.son_istek_ts: float = 0.0
        self.dur_bayragi = threading.Event()
        self.dur_nedeni: str = ""


_KAYIT_KILIDI = threading.Lock()
_DURUMLAR: dict[str, _ThrottleDurum] = {}


def _anahtar(session_yolu: str | Path | None = None) -> str:
    yol = session_yolu if session_yolu is not None else config.SESSION_FILE
    try:
        return str(Path(yol).resolve())
    except OSError:
        return str(yol or "default")


def _durum_al(session_yolu: str | Path | None = None) -> _ThrottleDurum:
    anahtar = _anahtar(session_yolu)
    with _KAYIT_KILIDI:
        durum = _DURUMLAR.get(anahtar)
        if durum is None:
            durum = _ThrottleDurum()
            _DURUMLAR[anahtar] = durum
        return durum


def _devre_kesici_hatasi_mi(exc: BaseException) -> bool:
    if _DEVRE_HATALARI and isinstance(exc, _DEVRE_HATALARI):
        return True
    isim = type(exc).__name__
    if isim in {
        "LoginRequired",
        "ClientLoginRequired",
        "ChallengeRequired",
        "FeedbackRequired",
        "PleaseWaitFewMinutes",
        "RateLimitError",
        "ClientThrottledError",
    }:
        return True
    yanit = getattr(exc, "response", None)
    status = getattr(yanit, "status_code", None) or getattr(exc, "status_code", None)
    metin = str(exc).lower()
    if status == 429:
        return True
    if status == 400 and "feedback_required" in metin:
        return True
    return any(
        anahtar in metin
        for anahtar in ("429", "too many requests", "feedback_required", "please wait a few minutes", "challenge_required", "login_required")
    )


def ig_cagri(
    fn: Callable[..., _T],
    *args: Any,
    session_yolu: str | Path | None = None,
    **kwargs: Any,
) -> _T:
    """Tüm Instagram API çağrılarını global throttle ve devre kesici üzerinden geçirir."""

    durum = _durum_al(session_yolu)
    with durum.kilit:
        if durum.dur_bayragi.is_set():
            raise IGDurduruldu(durum.dur_nedeni or "Instagram devre kesicisi aktif.")

        min_aralik = float(getattr(config, "IG_MIN_ARALIK_SN", 3.0) or 3.0)
        hedef_aralik = min_aralik * random.uniform(0.6, 1.4)
        simdi = time.monotonic()
        if durum.son_istek_ts > 0:
            bekle = hedef_aralik - (simdi - durum.son_istek_ts)
            if bekle > 0:
                time.sleep(bekle)

        durum.son_istek_ts = time.monotonic()
        try:
            return fn(*args, **kwargs)
        except BaseException as exc:
            if _devre_kesici_hatasi_mi(exc):
                durum.dur_nedeni = f"{type(exc).__name__}: {exc}"
                durum.dur_bayragi.set()
                try:
                    db.log_yaz("UYARI", "ig_throttle", f"IG devre kesicisi tetiklendi: {durum.dur_nedeni}")
                except sqlite3.Error as log_exc:
                    print(f"Log yazılamadı: {log_exc}")
                raise IGDurduruldu(durum.dur_nedeni) from exc
            raise


def sifirla(session_yolu: str | Path | None = None) -> None:
    """Devre kesici bayrağını yalnızca manuel istekle sıfırlar."""

    durum = _durum_al(session_yolu)
    with durum.kilit:
        durum.dur_bayragi.clear()
        durum.dur_nedeni = ""
        durum.son_istek_ts = 0.0
    try:
        db.log_yaz("INFO", "ig_throttle", "IG devre kesicisi manuel olarak sıfırlandı.")
    except sqlite3.Error as log_exc:
        print(f"Log yazılamadı: {log_exc}")


def durum(session_yolu: str | Path | None = None) -> dict[str, Any]:
    """Devre kesici ve throttle durumunu döner."""

    d = _durum_al(session_yolu)
    return {
        "durduruldu": d.dur_bayragi.is_set(),
        "neden": d.dur_nedeni,
        "anahtar": _anahtar(session_yolu),
    }
