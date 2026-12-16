"""P0-2 testleri: IG login/session güvenliği (ağ çağrısı yok)."""

from __future__ import annotations

import time
from pathlib import Path
from typing import ClassVar

import pytest

import ig_client


class MockClient:
    """instagrapi.Client yerine kullanılan ağsız test istemcisi."""

    instances: ClassVar[list[MockClient]] = []
    feed_error: Exception | None = None
    login_error: Exception | None = None
    require_code: bool = False

    def __init__(self) -> None:
        self.login_calls: list[tuple[tuple[object, ...], dict[str, object]]] = []
        self.feed_calls = 0
        self.dump_calls = 0
        self.load_calls = 0
        self.challenge_code_handler = None
        self.username = "test_user"
        self.user_id = "123"
        self.authorization_data = {"ds_user_id": "123"}
        MockClient.instances.append(self)

    def login(self, *args: object, **kwargs: object) -> bool:
        self.login_calls.append((args, kwargs))
        if MockClient.login_error is not None:
            raise MockClient.login_error
        if MockClient.require_code and not kwargs.get("verification_code") and self.challenge_code_handler:
            self.challenge_code_handler("test_user", "choice")
        return True

    def get_timeline_feed(self) -> list[object]:
        self.feed_calls += 1
        if MockClient.feed_error is not None:
            raise MockClient.feed_error
        return []

    def dump_settings(self, path: str) -> None:
        self.dump_calls += 1
        Path(path).write_text("{}", encoding="utf-8")

    def load_settings(self, path: str) -> None:
        self.load_calls += 1


@pytest.fixture()
def ortam(monkeypatch, tmp_path):
    session = tmp_path / "session.json"
    monkeypatch.setattr(ig_client, "SESSION_FILE", session)
    monkeypatch.setattr(ig_client, "Client", MockClient)
    monkeypatch.setattr(ig_client.db, "log_yaz", lambda *a, **kw: None)
    monkeypatch.setattr(ig_client.config, "SESSION_BASARISIZ_COOLDOWN_SN", 60)
    monkeypatch.setattr(ig_client.config, "SESSION_DOGRULAMA_ARALIK_DK", 30)

    ig_client._CLIENTLER.clear()
    ig_client._SON_DOGRULAMA_TS.clear()
    ig_client._BASARISIZ_COOLDOWN_TS.clear()
    ig_client._CLIENT = None
    ig_client._SON_HATA = ""
    ig_client._SON_HATA_TIPI = ""
    ig_client._SON_KONTROL = ""
    MockClient.instances = []
    MockClient.feed_error = None
    MockClient.login_error = None
    MockClient.require_code = False
    yield session
    ig_client._CLIENTLER.clear()
    ig_client._SON_DOGRULAMA_TS.clear()
    ig_client._BASARISIZ_COOLDOWN_TS.clear()


def test_giris_feed_hatasinda_session_yazilmaz(ortam):
    MockClient.feed_error = RuntimeError("429 Too Many Requests")

    assert ig_client.giris_yap("test_user", "sifre") is None

    istemci = MockClient.instances[0]
    assert len(istemci.login_calls) == 1
    assert istemci.feed_calls == 1
    assert istemci.dump_calls == 0
    assert not ortam.exists()
    assert ig_client._SON_HATA_TIPI == "RATE_LIMIT"


def test_login_typeerror_ikinci_deneme_yapmaz(ortam):
    MockClient.login_error = TypeError("beklenmeyen argüman")

    assert ig_client.giris_yap("test_user", "sifre") is None

    istemci = MockClient.instances[0]
    assert len(istemci.login_calls) == 1
    assert not ortam.exists()


def test_session_cooldown_ag_cagrisini_tekrarlamaz(ortam):
    ortam.write_text("{}", encoding="utf-8")
    MockClient.feed_error = RuntimeError("429 Too Many Requests")

    assert ig_client.session_yukle() is None
    istemci = MockClient.instances[0]
    assert istemci.feed_calls == 1

    assert ig_client.session_yukle() is None
    assert istemci.feed_calls == 1

    durum = ig_client.oturum_durumu()
    assert durum["bagli"] is False
    assert durum["hata_tipi"] == "RATE_LIMIT"
    assert istemci.feed_calls == 1


def test_session_dogrulama_30_dakikada_bir(ortam):
    ortam.write_text("{}", encoding="utf-8")

    istemci = ig_client.session_yukle()
    assert istemci is not None
    assert istemci.feed_calls == 1

    assert ig_client.session_yukle() is istemci
    assert istemci.feed_calls == 1

    anahtar = ig_client._anahtar(ortam)
    ig_client._SON_DOGRULAMA_TS[anahtar] = time.monotonic() - 31 * 60
    assert ig_client.session_yukle() is istemci
    assert istemci.feed_calls == 2


def test_challenge_kodu_istenir_ve_bir_kez_kullanilir(ortam):
    MockClient.require_code = True
    assert ig_client.giris_yap("test_user", "sifre") is None
    istemci = MockClient.instances[0]
    assert istemci.dump_calls == 0
    assert not ortam.exists()
    assert ig_client._SON_HATA_TIPI == "CHALLENGE"

    assert ig_client.giris_yap("test_user", "sifre", "123456") is not None
    assert ortam.exists()
    istemci = MockClient.instances[-1]
    assert istemci.dump_calls == 1

    handler = istemci.challenge_code_handler
    assert handler is not None
    assert handler("test_user", "choice") == "123456"
    with pytest.raises(ig_client.DogrulamaKoduGerekli):
        handler("test_user", "choice")


def test_istemci_kopyasi_yetki_yoksa_hata_verir(ortam, monkeypatch):
    ortam.write_text("{}", encoding="utf-8")

    class YetkisizClient(MockClient):
        def __init__(self) -> None:
            super().__init__()
            self.user_id = None
            self.authorization_data = {}

    monkeypatch.setattr(ig_client, "Client", YetkisizClient)
    with pytest.raises(RuntimeError, match="yetkilendirme"):
        ig_client.istemci_kopyasi()
