"""Ağ çekiminde login_required sonrası otomatik toparlanma testleri."""

from __future__ import annotations

import pytest

import config
from modules import ig_throttle, network_intel


class _LoginRequired(Exception):
    def __init__(self) -> None:
        super().__init__("login_required")


class _SahteClient:
    """İlk takipçi isteğinde login_required veren, sonrasında çalışan sahte client."""

    def __init__(self, ilk_hata: Exception | None = None) -> None:
        self.ilk_hata = ilk_hata
        self.chunk_sayisi = 0

    def user_followers_v1_chunk(self, user_id, max_amount=0, max_id="", order=None):
        self.chunk_sayisi += 1
        if self.ilk_hata is not None:
            hata, self.ilk_hata = self.ilk_hata, None
            raise hata
        kayitlar = [
            {"username": f"uye{i}", "pk": str(1000 + i), "full_name": ""}
            for i in range(3)
        ]
        return kayitlar, ""

    def user_followers(self, uid, amount=0):
        # Yedek GQL yolu da oturum hatası verir; asıl yöntem düzelene kadar kullanılmaz.
        raise _LoginRequired()


def _durum(username: str = "aprilizmm") -> dict:
    return {
        "username": username,
        "user_id": 123,
        "erisilebilir": True,
        "follower_count": 818,
        "following_count": 433,
        "is_private": False,
    }


@pytest.fixture
def _temiz(monkeypatch):
    """Log ve ağ tablolarına yazmayı engeller, throttle aralığını kaldırır."""
    monkeypatch.setattr(config, "IG_MIN_ARALIK_SN", 0.0)
    monkeypatch.setattr(ig_throttle.db, "log_yaz", lambda *a, **kw: None)
    monkeypatch.setattr(network_intel.db, "network_degistir", lambda *a, **kw: None)
    monkeypatch.setattr(network_intel.db, "network_ekle_toplu", lambda *a, **kw: None)
    monkeypatch.setattr(network_intel.db, "ag_uyeleri_kaydet", lambda *a, **kw: None)
    ig_throttle.sifirla()
    yield
    ig_throttle.sifirla()


def test_login_required_sonra_otomatik_toparlanir(_temiz, monkeypatch):
    """Session yenilenince çekim aynı çalıştırma içinde tamamlanır."""

    client = _SahteClient(ilk_hata=_LoginRequired())
    monkeypatch.setattr(network_intel, "_oturum_yenile", lambda: _SahteClient())

    sonuc = network_intel.ag_cek(
        client, "aprilizmm", iliski="follower", limit=250, durum=_durum()
    )

    assert sonuc["follower"] == 3
    assert sonuc["hatalar"] == []


def test_oturum_yenilenemezse_tek_net_hata(_temiz, monkeypatch):
    """Session düzeltilemezse sayfada tek, anlaşılır bir hata fırlatılır."""

    monkeypatch.setattr(network_intel, "_oturum_yenile", lambda: None)

    with pytest.raises(network_intel.OturumGerekli) as yakalan:
        network_intel.ag_cek(
            _SahteClient(ilk_hata=_LoginRequired()),
            "aprilizmm",
            iliski="follower",
            limit=250,
            durum=_durum(),
        )

    assert "login_required" in str(yakalan.value)
