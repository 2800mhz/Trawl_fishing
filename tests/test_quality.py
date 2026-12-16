"""P0-5 testleri: bot ön elemesi, bilinmeyen veri, bos_profil, on_eleme ve yeniden değerlendirme."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import types
from pathlib import Path
from typing import Any

import pytest

import config
import db
from modules import bio_intel, classifier_v2, profil, quality, vlm_analyzer
from scripts import reeval_on_eleme


@pytest.fixture()
def izole_profiller(monkeypatch, tmp_path):
    """Profil 1 ve diğer çalışma alanlarını geçici dizin altında kurar."""

    base = tmp_path / "proj"
    data = base / "data"
    profiler_dir = data / "profiller"
    profiler_dir.mkdir(parents=True)

    monkeypatch.setattr(profil, "BASE_DIR", base)
    monkeypatch.setattr(profil, "DATA_DIR", data)
    monkeypatch.setattr(profil, "PROFILER_DIR", profiler_dir)
    monkeypatch.setattr(profil, "REGISTRY_PATH", profiler_dir / "registry.json")
    monkeypatch.setattr(profil, "ACTIVE_PATH", profiler_dir / "aktif.json")
    monkeypatch.setattr(profil, "ARSIV_DIR", profiler_dir / "_arsiv")
    monkeypatch.setattr(profil, "_CACHE", None)
    monkeypatch.setattr(db, "bugun_token_toplam_global", lambda *a, **kw: 0)

    token = profil._AKTIF.set(None)
    profil.kur()
    profil.baglam_ile(profil.PROFIL1_ID, db.kur)
    try:
        yield base
    finally:
        profil._AKTIF.reset(token)


def _ekle(pid: str, username: str, **alanlar: Any) -> None:
    profil.baglam_ile(pid, db.kullanici_upsert, {"username": username, **alanlar})


def _kullanici(pid: str, username: str) -> dict[str, Any] | None:
    return profil.baglam_ile(pid, db.kullanici_al, username)


def _db_checksum(db_yolu: Path) -> dict[str, str]:
    conn = sqlite3.connect(db_yolu)
    try:
        tablolar = [
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            ).fetchall()
        ]
        sonuc: dict[str, str] = {}
        for tablo in tablolar:
            satirlar = conn.execute(f'SELECT * FROM "{tablo}"').fetchall()
            satirlar.sort(key=lambda r: repr(r))
            ham = json.dumps(satirlar, ensure_ascii=False, default=str)
            sonuc[tablo] = hashlib.sha256(ham.encode("utf-8")).hexdigest()
        return sonuc
    finally:
        conn.close()


def test_followback_varsayilan_avatar_emoji_bio_bot_supheli_degil():
    kullanici = {
        "username": "emoji",
        "full_name": "",
        "bio": "🖤",
        "pp_url": "",
        "pp_tipi": "bos_varsayilan",
        "follower_count": 30,
        "following_count": 800,
        "is_private": 0,
    }
    sonuc = quality.bot_skoru_hesapla(kullanici, postlar=None, meta_cekildi=True)
    assert sonuc["bot_etiket"] != "bot_supheli"
    assert sonuc["bot_skoru"] < 0.60
    assert sonuc["kategori_puanlari"]["davranissal"] == pytest.approx(0.30)
    assert sonuc["kategori_puanlari"]["gorsel"] == pytest.approx(0.25)
    assert sonuc["kategori_puanlari"]["dilsel"] == 0.0


def test_tek_kategori_kripto_ve_tavan_bot_supheli_yapmaz():
    tek = quality.bot_skoru_hesapla(
        {"username": "kripto", "bio": "kripto"},
        postlar=None,
        meta_cekildi=False,
    )
    assert tek["kategori_puanlari"]["dilsel"] == pytest.approx(0.40)
    assert sum(1 for deger in tek["kategori_puanlari"].values() if deger > 0) == 1
    assert tek["bot_etiket"] != "bot_supheli"
    assert tek["bot_skoru"] < 0.60

    tavan = quality.bot_skoru_hesapla(
        {
            "username": "tavan",
            "full_name": "",
            "bio": "",
            "pp_tipi": "bos_varsayilan",
            "pp_url": "",
        },
        postlar=None,
        meta_cekildi=True,
        stok_foto_ipucu=True,
    )
    assert tavan["kategori_puanlari"]["gorsel"] >= 0.60
    assert tavan["bot_skoru"] == 0.59
    assert tavan["bot_etiket"] != "bot_supheli"


def test_kripto_followback_rastgele_isim_bot_supheli():
    sonuc = quality.bot_skoru_hesapla(
        {
            "username": "bot_hesap",
            "full_name": "user12345678",
            "bio": "kripto",
            "follower_count": 30,
            "following_count": 800,
        },
        postlar=None,
    )
    assert sonuc["bot_etiket"] == "bot_supheli"
    assert sonuc["bot_skoru"] >= 0.60
    assert sum(1 for deger in sonuc["kategori_puanlari"].values() if deger > 0) >= 2


@pytest.mark.parametrize("isim", ["Ahmet 1905", "Mehmet 35", "Ayşe 1923"])
def test_isimde_yil_ve_plaka_puan_vermez(isim):
    sonuc = quality.bot_skoru_hesapla(
        {"username": "isim", "full_name": isim},
        postlar=None,
        meta_cekildi=False,
    )
    assert sonuc["kategori_puanlari"]["isim"] == 0.0
    assert sonuc["bot_skoru"] == 0.0


def test_isimde_rastgele_rakam_yogunlugu_puan_verir():
    sonuc = quality.bot_skoru_hesapla(
        {"username": "isim", "full_name": "Ahmet 928374"},
        postlar=None,
        meta_cekildi=False,
    )
    assert sonuc["kategori_puanlari"]["isim"] == pytest.approx(0.30)


def test_isimsiz_biyosuz_varsayilan_avatar_bos_profil_ve_cift_sayim_yok():
    sonuc = quality.bot_skoru_hesapla(
        {
            "username": "bos",
            "full_name": "",
            "bio": "",
            "pp_url": "",
            "pp_tipi": "bos_varsayilan",
        },
        postlar=None,
        meta_cekildi=True,
    )
    assert sonuc["bot_etiket"] == "bos_profil"
    assert sonuc["bos_profil"] is True
    assert sonuc["bot_skoru"] == pytest.approx(0.40)
    assert sonuc["kategori_puanlari"]["gorsel"] == pytest.approx(0.40)
    assert sum("İsim, bio ve PP" in neden for neden in sonuc["nedenler"]) == 1
    assert not any("Varsayılan/boş" in neden for neden in sonuc["nedenler"])


def test_bilinmeyen_veri_kanit_sayilmaz():
    bilinmeyen = {
        "username": "u",
        "full_name": None,
        "bio": None,
        "pp_url": None,
        "hesap_yasi_tahmini": 400,
        "is_private": 0,
    }
    sonuc = quality.bot_skoru_hesapla(bilinmeyen, postlar=None, meta_cekildi=False)
    assert sonuc["bot_skoru"] == 0.0
    assert sonuc["kategori_puanlari"] == {
        "davranissal": 0.0,
        "gorsel": 0.0,
        "dilsel": 0.0,
        "isim": 0.0,
    }
    assert sonuc["bos_profil"] is False
    assert sonuc["bot_etiket"] == "gercek_kisi"


def test_bilinmeyen_pp_tipi_ve_meta_olmadan_bos_pp_url_puan_vermez():
    kullanici = {
        "username": "u",
        "full_name": "Ayşe",
        "bio": "merhaba",
        "pp_url": "",
    }
    for pp_tipi in (None, "belirsiz"):
        sonuc = quality.bot_skoru_hesapla(
            kullanici,
            postlar=None,
            pp_tipi=pp_tipi,
            meta_cekildi=False,
        )
        assert sonuc["kategori_puanlari"]["gorsel"] == 0.0
        assert sonuc["bot_skoru"] == 0.0

    meta_yok = quality.bot_skoru_hesapla(kullanici, postlar=None, meta_cekildi=False)
    assert meta_yok["kategori_puanlari"]["gorsel"] == 0.0
    meta_var = quality.bot_skoru_hesapla(kullanici, postlar=None, meta_cekildi=True)
    assert meta_var["kategori_puanlari"]["gorsel"] == pytest.approx(0.25)


def test_postlar_none_az_post_kuralini_atlar_bos_liste_kanittir():
    kullanici = {
        "username": "u",
        "full_name": "Ayşe",
        "bio": "merhaba",
        "hesap_yasi_tahmini": 500,
        "is_private": 0,
    }
    bilinmiyor = quality.bot_skoru_hesapla(kullanici, postlar=None, meta_cekildi=False)
    assert bilinmiyor["kategori_puanlari"]["davranissal"] == 0.0
    assert not any("az postlu" in neden for neden in bilinmiyor["nedenler"])

    bos_liste = quality.bot_skoru_hesapla(kullanici, postlar=[], meta_cekildi=False)
    assert bos_liste["kategori_puanlari"]["davranissal"] == pytest.approx(0.20)
    assert any("az postlu" in neden for neden in bos_liste["nedenler"])


def test_bos_profil_icin_davranis_kaniti_olmamali():
    sakin = quality.bot_skoru_hesapla(
        {
            "username": "bos_sakin",
            "full_name": "",
            "bio": "",
            "pp_url": "",
            "pp_tipi": "bos_varsayilan",
            "follower_count": 0,
            "following_count": 0,
        },
        postlar=None,
        meta_cekildi=True,
    )
    assert sakin["bot_etiket"] == "bos_profil"

    aktif = quality.bot_skoru_hesapla(
        {
            "username": "bos_aktif",
            "full_name": "",
            "bio": "",
            "pp_url": "",
            "pp_tipi": "bos_varsayilan",
            "follower_count": 30,
            "following_count": 800,
        },
        postlar=None,
        meta_cekildi=True,
    )
    assert aktif["bos_profil"] is False
    assert aktif["bot_etiket"] == "bot_supheli"
    assert aktif["bot_skoru"] >= 0.60


def test_bos_profil_sema_prompt_enum_ve_secim():
    assert "bos_profil" in config.ZORUNLU_SEMA_EKI
    assert "bos_profil" in vlm_analyzer.VARSAYILAN_PROMPTLAR["temel_system"]
    assert "bos_profil" in classifier_v2.PASS2_SYSTEM_PROMPT
    assert "bos_profil" in classifier_v2.PASS3_SYSTEM_PROMPT

    sonuc = vlm_analyzer._temel_dogrula(
        json.dumps(
            {
                "hesap_tipi": "bos_profil",
                "hesap_tipi_guven": 0.0,
                "cinsiyet": "belirsiz",
                "cinsiyet_guven": 0.0,
                "yas_araligi": "belirsiz",
                "yas_guven": 0.0,
            }
        )
    )
    assert sonuc.hesap_tipi == "bos_profil"

    kalibre = bio_intel.kalibre_et(
        {
            "hesap_tipi": "bos_profil",
            "hesap_tipi_guven": 0.9,
            "pp_tipi": "bos_varsayilan",
            "cinsiyet": "kadin",
            "cinsiyet_guven": 0.8,
            "yas_araligi": "belirsiz",
            "yas_guven": 0.0,
            "gerceklik_skoru": 0.2,
        },
        {"username": "test_bos", "full_name": "", "bio": "", "follower_count": 0, "following_count": 0},
    )
    assert kalibre["hesap_tipi"] == "bos_profil"
    assert kalibre["cinsiyet"] == "belirsiz"
    assert kalibre["cinsiyet_guven"] <= 0.25

    elenen = vlm_analyzer.yerel_kriter_ayikla(
        "gerçek kişi",
        [{"username": "test_bos", "hesap_tipi": "bos_profil", "full_name": "", "bio": ""}],
    )
    assert len(elenen) == 1
    assert elenen[0]["karar"] == "ELENDI"
    assert "bos_profil" in elenen[0]["neden"]


def test_kullanici_meta_al_meta_cekildi_bayragi_ve_kalici_olmamasi(izole_profiller, monkeypatch):
    pid = profil.PROFIL1_ID
    _ekle(pid, "eski_kayit", hesap_tipi="bot_supheli", bot_skoru=0.65)

    eski = profil.baglam_ile(pid, vlm_analyzer._kullanici_meta_al, None, "eski_kayit")
    assert eski["meta_cekildi"] is False
    assert eski["hesap_tipi"] == "bot_supheli"

    cagrilar: list[str] = []

    def sahte_ig_cagri(fn, *args, **kwargs):
        cagrilar.append("ig")
        return fn(*args, **kwargs)

    monkeypatch.setattr(vlm_analyzer.ig_throttle, "ig_cagri", sahte_ig_cagri)
    info = types.SimpleNamespace(
        username="meta_hesap",
        full_name="Meta Kişi",
        biography="bio metni",
        profile_pic_url="https://example.invalid/pp.jpg",
        is_private=False,
        is_verified=False,
        is_business=False,
        business_category="",
        follower_count=12,
        following_count=34,
        external_url="",
    )
    client = types.SimpleNamespace(user_info_by_username=lambda _u: info)
    fresh = profil.baglam_ile(pid, vlm_analyzer._kullanici_meta_al, client, "meta_hesap")
    assert fresh["meta_cekildi"] is True
    assert fresh["full_name"] == "Meta Kişi"
    assert fresh["follower_count"] == 12
    assert fresh["following_count"] == 34
    assert cagrilar == ["ig"]

    kayit = _kullanici(pid, "meta_hesap")
    assert kayit is not None
    assert "meta_cekildi" not in kayit
    assert kayit["pp_url"] == "https://example.invalid/pp.jpg"

    def patlayan_client(_u):
        raise AssertionError("DB'de meta varken IG çağrılmamalı")

    tekrar = profil.baglam_ile(
        pid,
        vlm_analyzer._kullanici_meta_al,
        types.SimpleNamespace(user_info_by_username=patlayan_client),
        "meta_hesap",
    )
    assert tekrar["meta_cekildi"] is True
    assert tekrar["full_name"] == "Meta Kişi"

    def hatali_client(_u):
        raise RuntimeError("ağ hatası")

    basarisiz = profil.baglam_ile(
        pid,
        vlm_analyzer._kullanici_meta_al,
        types.SimpleNamespace(user_info_by_username=hatali_client),
        "yeni_hata",
    )
    assert basarisiz["username"] == "yeni_hata"
    assert basarisiz["meta_cekildi"] is False


def test_pass1_bos_profil_vlm_harcamadan_erken_cikar(izole_profiller, monkeypatch):
    pid = profil.PROFIL1_ID
    vlm_cagrildi = {"sayi": 0}
    meta = {
        "username": "bos_hesap",
        "full_name": "",
        "bio": "",
        "pp_url": "",
        "pp_tipi": None,
        "follower_count": 0,
        "following_count": 0,
        "is_private": 0,
        "meta_cekildi": True,
    }
    monkeypatch.setattr(vlm_analyzer, "_kullanici_meta_al", lambda client, username: dict(meta))

    def sahte_temel(*args, **kwargs):
        vlm_cagrildi["sayi"] += 1
        return {}

    monkeypatch.setattr(vlm_analyzer, "temel_analiz", sahte_temel)
    monkeypatch.setattr(classifier_v2.location_engine, "analiz_et", lambda *a, **kw: {})

    sonuc = profil.baglam_ile(pid, classifier_v2.pass1_analiz, None, "bos_hesap")
    assert sonuc["erken_bos_profil_cikis"] is True
    assert sonuc["bot_etiket"] == "bos_profil"
    assert sonuc["hesap_tipi"] == "bos_profil"
    assert "kategori_puanlari" in sonuc
    assert vlm_cagrildi["sayi"] == 0

    kayit = _kullanici(pid, "bos_hesap")
    assert kayit is not None
    assert kayit["hesap_tipi"] == "bos_profil"
    assert kayit["on_eleme"] == 1
    assert kayit["pass1_ts"]
    assert kayit["vlm_ts"]
    assert kayit["prompt_hash"] is None
    assert kayit["model"] is None
    assert kayit["siniflandirma_gerekcesi"].startswith("Ön eleme boş profil")
    bot_alt = json.loads(kayit["bot_alt_sinyaller"])
    assert bot_alt["bot_etiket"] == "bos_profil"
    assert "kategori_puanlari" in bot_alt


def test_toplu_siniflandir_bos_profil_erken_cikista_pass2_pass3_calismaz(izole_profiller, monkeypatch):
    pid = profil.PROFIL1_ID
    cagrilar = {"meta": 0, "temel": 0, "pass2": 0, "pass3": 0}

    def meta_al(client, username):
        cagrilar["meta"] += 1
        return {
            "username": username,
            "full_name": "",
            "bio": "",
            "pp_url": "",
            "pp_tipi": "bos_varsayilan",
            "follower_count": 0,
            "following_count": 0,
            "meta_cekildi": True,
        }

    def temel(*args, **kwargs):
        cagrilar["temel"] += 1
        return {}

    def pass2(*args, **kwargs):
        cagrilar["pass2"] += 1
        return {}

    def pass3(*args, **kwargs):
        cagrilar["pass3"] += 1
        return {}

    monkeypatch.setattr(vlm_analyzer, "_kullanici_meta_al", meta_al)
    monkeypatch.setattr(vlm_analyzer, "temel_analiz", temel)
    monkeypatch.setattr(classifier_v2, "pass2_analiz", pass2)
    monkeypatch.setattr(classifier_v2, "pass3_uzman_analiz", pass3)
    monkeypatch.setattr(classifier_v2.location_engine, "analiz_et", lambda *a, **kw: {})

    sonuclar = profil.baglam_ile(
        pid,
        classifier_v2.toplu_siniflandir_v2,
        ["bos_toplu"],
        mod="derin",
    )
    assert len(sonuclar) == 1
    assert sonuclar[0]["erken_bos_profil_cikis"] is True
    assert cagrilar == {"meta": 1, "temel": 0, "pass2": 0, "pass3": 0}
    kayit = _kullanici(pid, "bos_toplu")
    assert kayit is not None
    assert kayit["hesap_tipi"] == "bos_profil"
    assert kayit["on_eleme"] == 1


def test_pass1_bot_erken_cikisi_on_eleme_ve_kategori_kaydeder(izole_profiller, monkeypatch):
    pid = profil.PROFIL1_ID
    meta = {
        "username": "bot_hesap",
        "full_name": "user12345678",
        "bio": "kripto",
        "pp_url": "",
        "pp_tipi": None,
        "follower_count": 30,
        "following_count": 800,
        "is_private": 0,
        "meta_cekildi": True,
    }
    monkeypatch.setattr(vlm_analyzer, "_kullanici_meta_al", lambda client, username: dict(meta))

    def patlayan_temel(*args, **kwargs):
        raise AssertionError("Erken bot çıkışında VLM çağrılmamalı")

    monkeypatch.setattr(vlm_analyzer, "temel_analiz", patlayan_temel)
    monkeypatch.setattr(classifier_v2.location_engine, "analiz_et", lambda *a, **kw: {})

    sonuc = profil.baglam_ile(pid, classifier_v2.pass1_analiz, None, "bot_hesap")
    assert sonuc["erken_bot_cikis"] is True
    assert sonuc["hesap_tipi"] == "bot_supheli"
    assert sonuc["bot_etiket"] == "bot_supheli"
    assert sonuc["bot_skoru"] >= 0.60
    assert sum(1 for deger in sonuc["kategori_puanlari"].values() if deger > 0) >= 2

    kayit = _kullanici(pid, "bot_hesap")
    assert kayit is not None
    assert kayit["hesap_tipi"] == "bot_supheli"
    assert kayit["on_eleme"] == 1
    assert kayit["pass1_ts"]
    assert kayit["vlm_ts"]
    assert kayit["prompt_hash"] is None
    assert kayit["model"] is None
    assert kayit["siniflandirma_gerekcesi"].startswith("Ön eleme bot tespiti")
    assert "kategori_puanlari" in json.loads(kayit["bot_alt_sinyaller"])


def test_pass1_bilinmeyen_meta_erken_cikis_yapmaz(izole_profiller, monkeypatch):
    pid = profil.PROFIL1_ID
    _ekle(
        pid,
        "legacy_pass1",
        hesap_tipi="bot_supheli",
        bot_skoru=0.65,
        siniflandirma_gerekcesi="Ön eleme bot tespiti: eski",
        pass1_ts="2026-01-01",
        vlm_ts="2026-01-01",
    )
    vlm_cagrildi = {"sayi": 0}

    def sahte_temel(client, username, model=None, force=False):
        vlm_cagrildi["sayi"] += 1
        return {
            "hesap_tipi": "gercek_kisi",
            "hesap_tipi_guven": 0.7,
            "cinsiyet": "belirsiz",
            "cinsiyet_guven": 0.0,
            "prompt_hash": "h",
            "model": "m",
        }

    monkeypatch.setattr(vlm_analyzer, "temel_analiz", sahte_temel)
    monkeypatch.setattr(classifier_v2, "_sinyaller_topla", lambda *a, **kw: {})
    monkeypatch.setattr(
        classifier_v2.quality,
        "celiski_matrisi_hesapla",
        lambda sinyaller: {"celiski_skoru": 0.0, "celiski_var": False, "celiski_notu": ""},
    )
    monkeypatch.setattr(classifier_v2.location_engine, "analiz_et", lambda *a, **kw: {})

    sonuc = profil.baglam_ile(pid, classifier_v2.pass1_analiz, None, "legacy_pass1")
    assert vlm_cagrildi["sayi"] == 1
    assert "erken_bot_cikis" not in sonuc
    assert "erken_bos_profil_cikis" not in sonuc
    assert sonuc["hesap_tipi"] == "gercek_kisi"

    kayit = _kullanici(pid, "legacy_pass1")
    assert kayit is not None
    assert kayit["hesap_tipi"] == "gercek_kisi"
    assert kayit["on_eleme"] == 0


def test_on_eleme_migration_tum_calisma_alanlari_ve_arsiv_yedekli(izole_profiller):
    profil1_db = profil.dizin(profil.PROFIL1_ID) / "app.db"
    b = profil.olustur("B")
    b_id = b["id"]
    b_db = profil.dizin(b_id) / "app.db"
    c = profil.olustur("C")
    c_id = c["id"]
    profil.aktif_yap(profil.PROFIL1_ID)
    arsiv_dir = profil.arsivle(c_id)
    arsiv_db = arsiv_dir / "app.db"

    for yol in (profil1_db, b_db, arsiv_db):
        conn = sqlite3.connect(yol)
        try:
            conn.execute("ALTER TABLE kullanicilar DROP COLUMN on_eleme")
            conn.execute(
                "INSERT INTO kullanicilar(username, siniflandirma_gerekcesi, hesap_tipi, bot_skoru, vlm_ts) "
                "VALUES ('eski_oneleme', 'Ön eleme bot tespiti: eski', 'bot_supheli', 0.65, '2026-01-01')"
            )
            conn.commit()
        finally:
            conn.close()

    profil.baglam_ile(profil.PROFIL1_ID, db.kur)
    profil.baglam_ile(b_id, db.kur)
    db.kur(arsiv_db)

    for yol in (profil1_db, b_db, arsiv_db):
        assert len(list(yol.parent.glob("app.db.bak_*"))) == 1
        conn = sqlite3.connect(yol)
        try:
            kolonlar = {r[1] for r in conn.execute("PRAGMA table_info(kullanicilar)")}
            assert "on_eleme" in kolonlar
            satir = conn.execute(
                "SELECT siniflandirma_gerekcesi, hesap_tipi, bot_skoru, on_eleme "
                "FROM kullanicilar WHERE username='eski_oneleme'"
            ).fetchone()
            assert satir == ("Ön eleme bot tespiti: eski", "bot_supheli", 0.65, 0)
        finally:
            conn.close()

    # İkinci kur() idempotent olmalı ve yeni yedek üretmemeli.
    profil.baglam_ile(profil.PROFIL1_ID, db.kur)
    profil.baglam_ile(b_id, db.kur)
    db.kur(arsiv_db)
    for yol in (profil1_db, b_db, arsiv_db):
        assert len(list(yol.parent.glob("app.db.bak_*"))) == 1


def test_sinyal_saglik_ozeti_bos_profili_bot_saymaz(izole_profiller):
    pid = profil.PROFIL1_ID
    _ekle(pid, "bos", hesap_tipi="bos_profil", bot_skoru=0.40, vlm_ts="2026-01-01")
    _ekle(pid, "bot", hesap_tipi="bot_supheli", bot_skoru=0.75, vlm_ts="2026-01-01")
    _ekle(pid, "kisi", hesap_tipi="gercek_kisi", bot_skoru=0.10, vlm_ts="2026-01-01")
    ozet = profil.baglam_ile(pid, quality.sinyal_saglik_ozeti)
    assert ozet["bot_sayisi"] == 1
    assert ozet["bos_profil_sayisi"] == 1
    assert ozet["siniflandirilan"] == 3


def _script_kayitlari_ekle(pid: str) -> None:
    ts = "2026-12-14T09:23:20+00:00"
    _ekle(
        pid,
        "legacy_kuyruk",
        hesap_tipi="bot_supheli",
        bot_skoru=0.65,
        siniflandirma_gerekcesi="Ön eleme bot tespiti: eski",
        pass1_ts=ts,
        vlm_ts=ts,
        on_eleme=0,
    )
    _ekle(
        pid,
        "bilgi_kuyruk",
        full_name="Ayşe",
        bio="🖤",
        pp_url="https://example.invalid/p.jpg",
        pp_tipi="tek_kisi_yuz",
        is_private=0,
        follower_count=100,
        following_count=100,
        hesap_tipi="bot_supheli",
        bot_skoru=0.65,
        siniflandirma_gerekcesi="Ön eleme bot tespiti: yanlış pozitif",
        pass1_ts=ts,
        vlm_ts=ts,
        on_eleme=1,
    )
    _ekle(
        pid,
        "bos_aday",
        full_name="",
        bio="",
        pp_url="",
        pp_tipi="bos_varsayilan",
        is_private=0,
        follower_count=0,
        following_count=0,
        external_url="",
        hesap_tipi="bot_supheli",
        bot_skoru=0.65,
        siniflandirma_gerekcesi="Ön eleme bot tespiti: boş",
        pass1_ts=ts,
        vlm_ts=ts,
        on_eleme=1,
    )
    _ekle(
        pid,
        "bot_kalan",
        full_name="user12345678",
        bio="kripto",
        pp_url="https://example.invalid/a.jpg",
        pp_tipi="tek_kisi_yuz",
        is_private=0,
        follower_count=10,
        following_count=900,
        hesap_tipi="bot_supheli",
        bot_skoru=0.65,
        siniflandirma_gerekcesi="Ön eleme bot tespiti: spam",
        pass1_ts=ts,
        vlm_ts=ts,
        on_eleme=1,
    )


def test_reeval_dry_run_eski_semada_calisir_ve_veriye_yazmaz(izole_profiller, capsys):
    pid = profil.PROFIL1_ID
    db_yolu = profil.dizin(pid) / "app.db"
    conn = sqlite3.connect(db_yolu)
    try:
        conn.execute("ALTER TABLE kullanicilar DROP COLUMN on_eleme")
        conn.execute(
            "INSERT INTO kullanicilar(username, full_name, bio, pp_url, hesap_tipi, bot_skoru, "
            "siniflandirma_gerekcesi, pass1_ts, vlm_ts) "
            "VALUES ('eski_a', NULL, NULL, NULL, 'bot_supheli', 0.65, "
            "'Ön eleme bot tespiti: a', '2026-01-01', '2026-01-01')"
        )
        conn.execute(
            "INSERT INTO kullanicilar(username, full_name, bio, pp_url, hesap_tipi, bot_skoru, "
            "siniflandirma_gerekcesi, pass1_ts, vlm_ts) "
            "VALUES ('eski_b', NULL, NULL, NULL, 'bot_supheli', 0.65, "
            "'Ön eleme boş profil: b', '2026-01-01', '2026-01-01')"
        )
        conn.commit()
    finally:
        conn.close()

    onceki = _db_checksum(db_yolu)
    kod = reeval_on_eleme.main(["--profil", pid])
    assert kod == 0
    cikti = capsys.readouterr().out
    assert "Hedef kayıt: 2" in cikti
    assert "bos_profil: 0" in cikti
    assert "VLM kuyruğuna dönecek: 2" in cikti
    assert "Bot olarak kalacak: 0" in cikti
    assert _db_checksum(db_yolu) == onceki
    assert list(db_yolu.parent.glob("app.db.bak_*")) == []

    conn = sqlite3.connect(db_yolu)
    try:
        kolonlar = {r[1] for r in conn.execute("PRAGMA table_info(kullanicilar)")}
    finally:
        conn.close()
    assert "on_eleme" not in kolonlar


def test_reeval_apply_yedek_alir_ve_sadece_hedef_alani_gunceller(izole_profiller, capsys):
    pid = profil.PROFIL1_ID
    b = profil.olustur("B")
    b_id = b["id"]
    b_db = profil.dizin(b_id) / "app.db"
    _ekle(
        b_id,
        "b_eski",
        hesap_tipi="bot_supheli",
        bot_skoru=0.65,
        siniflandirma_gerekcesi="Ön eleme bot tespiti: B",
        pass1_ts="2026-01-01",
        vlm_ts="2026-01-01",
        on_eleme=1,
    )
    b_onceki = _db_checksum(b_db)
    _script_kayitlari_ekle(pid)
    db_yolu = profil.dizin(pid) / "app.db"
    onceki = _db_checksum(db_yolu)

    assert reeval_on_eleme.main(["--profil", pid]) == 0
    cikti = capsys.readouterr().out
    assert "Hedef kayıt: 4" in cikti
    assert "bos_profil: 1" in cikti
    assert "VLM kuyruğuna dönecek: 2" in cikti
    assert "Bot olarak kalacak: 1" in cikti
    assert _db_checksum(db_yolu) == onceki
    assert _db_checksum(b_db) == b_onceki

    assert reeval_on_eleme.main(["--profil", pid, "--apply"]) == 0
    cikti = capsys.readouterr().out
    assert "Uygulandı: 4 kayıt güncellendi." in cikti
    assert _db_checksum(b_db) == b_onceki
    yedekler = list(db_yolu.parent.glob("app.db.bak_*"))
    assert len(yedekler) == 1
    yedek = yedekler[0]
    assert str(yedek) in cikti

    conn = sqlite3.connect(yedek)
    conn.row_factory = sqlite3.Row
    try:
        eski_bos = conn.execute(
            "SELECT hesap_tipi, siniflandirma_gerekcesi, on_eleme "
            "FROM kullanicilar WHERE username='bos_aday'"
        ).fetchone()
        assert tuple(eski_bos) == ("bot_supheli", "Ön eleme bot tespiti: boş", 1)
        eski_legacy = conn.execute(
            "SELECT hesap_tipi, vlm_ts, on_eleme FROM kullanicilar WHERE username='legacy_kuyruk'"
        ).fetchone()
        assert eski_legacy["hesap_tipi"] == "bot_supheli"
        assert eski_legacy["vlm_ts"] == "2026-12-14T09:23:20+00:00"
        assert eski_legacy["on_eleme"] == 0
    finally:
        conn.close()

    legacy = _kullanici(pid, "legacy_kuyruk")
    assert legacy is not None
    assert legacy["pass1_ts"] is None
    assert legacy["vlm_ts"] is None
    assert legacy["hesap_tipi"] is None
    assert legacy["hesap_tipi_guven"] is None
    assert legacy["gerceklik_skoru"] is None
    assert legacy["siniflandirma_gerekcesi"] is None
    assert legacy["on_eleme"] == 0

    bilgi = _kullanici(pid, "bilgi_kuyruk")
    assert bilgi is not None
    assert bilgi["pass1_ts"] is None
    assert bilgi["vlm_ts"] is None
    assert bilgi["hesap_tipi"] is None
    assert bilgi["on_eleme"] == 0

    bos = _kullanici(pid, "bos_aday")
    assert bos is not None
    assert bos["hesap_tipi"] == "bos_profil"
    assert bos["on_eleme"] == 1
    assert bos["siniflandirma_gerekcesi"].startswith("Ön eleme boş profil")
    assert bos["vlm_ts"] == "2026-12-14T09:23:20+00:00"
    bot_alt = json.loads(bos["bot_alt_sinyaller"])
    assert bot_alt["bot_etiket"] == "bos_profil"
    assert "kategori_puanlari" in bot_alt

    kalan = _kullanici(pid, "bot_kalan")
    assert kalan is not None
    assert kalan["hesap_tipi"] == "bot_supheli"
    assert kalan["bot_skoru"] == 0.65
    assert kalan["siniflandirma_gerekcesi"] == "Ön eleme bot tespiti: spam"
    assert kalan["on_eleme"] == 1


def test_reeval_profil_zorunlu_ve_gecersiz_profil_hata_verir(izole_profiller, capsys):
    with pytest.raises(SystemExit):
        reeval_on_eleme.main([])
    capsys.readouterr()

    kod = reeval_on_eleme.main(["--profil", "olmayan_profil"])
    assert kod == 1
    hata = capsys.readouterr().err
    assert "Profil bulunamadı" in hata
