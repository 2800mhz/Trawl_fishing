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


def oturum_hatasi_mi(exc: BaseException) -> bool:
    """Hatanın oturum (login_required) kaynaklı olup olmadığını söyler.

    Oturum hataları oran sınırı gibi kalıcı bir devre kesici açmaz; sorun
    geçiciyse sonraki istek kendiliğinden düzelir, kalıcıysa session yenilenir.
    """

    if type(exc).__name__ in {"LoginRequired", "ClientLoginRequired"}:
        return True
    return "login_required" in str(exc).lower()


def neden_oturum_mu(neden: str | None) -> bool:
    """Devre kesici nedeninin oturum kaynaklı olduğunu söyler."""

    return "login_required" in str(neden or "").lower()


def ig_cagri(
    fn: Callable[..., _T],
    *args: Any,
    session_yolu: str | Path | None = None,
    **kwargs: Any,
) -> _T:
    """Tüm Instagram API çağrılarını global throttle ve devre kesici üzerinden geçirir."""

    durum = _durum_al(session_yolu)
    with durum.kilit:
        if durum.dur_bayragi.is_set() and not neden_oturum_mu(durum.dur_nedeni):
            raise IGDurduruldu(durum.dur_nedeni or "Instagram devre kesicisi aktif.")
        # Oturum kaynaklı kilit kalıcı değildir: çağrıya izin verilir, başarılı
        # bir istek devre kesiciyi kendiliğinden kapatır.

        min_aralik = float(getattr(config, "IG_MIN_ARALIK_SN", 3.0) or 3.0)
        hedef_aralik = min_aralik * random.uniform(0.6, 1.4)
        simdi = time.monotonic()
        if durum.son_istek_ts > 0:
            bekle = hedef_aralik - (simdi - durum.son_istek_ts)
            if bekle > 0:
                time.sleep(bekle)

        durum.son_istek_ts = time.monotonic()
        try:
            sonuc = fn(*args, **kwargs)
        except BaseException as exc:
            if _devre_kesici_hatasi_mi(exc):
                yeni_neden = f"{type(exc).__name__}: {exc}"
                tekrar = durum.dur_bayragi.is_set() and durum.dur_nedeni == yeni_neden
                durum.dur_nedeni = yeni_neden
                durum.dur_bayragi.set()
                if not tekrar:  # aynı neden tekrarlanıyorsa log şişirmeyiz
                    try:
                        db.log_yaz("UYARI", "ig_throttle", f"IG devre kesicisi tetiklendi: {yeni_neden}")
                    except sqlite3.Error as log_exc:
                        print(f"Log yazılamadı: {log_exc}")
                raise IGDurduruldu(yeni_neden) from exc
            raise
        if durum.dur_bayragi.is_set() and neden_oturum_mu(durum.dur_nedeni):
            durum.dur_bayragi.clear()
            durum.dur_nedeni = ""
            try:
                db.log_yaz(
                    "INFO",
                    "ig_throttle",
                    "Oturum kaynaklı devre kesici, başarılı istekle otomatik kapandı.",
                )
            except sqlite3.Error as log_exc:
                print(f"Log yazılamadı: {log_exc}")
        return sonuc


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
