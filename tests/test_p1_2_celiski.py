"""P1-2 testleri: ağırlıklı çelişki matrisi, unisex isim güveni ve ham cinsiyet."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

import pytest

import config
import db
from modules import bio_parser, classifier_v2, profil, quality, vlm_analyzer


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


def _sinyal(cinsiyet: str, guven: float, bagimsiz: bool = True) -> dict[str, Any]:
    return {"cinsiyet": cinsiyet, "guven": guven, "bagimsiz": bagimsiz}


def _celiski(sinyaller: dict[str, dict[str, Any]]) -> dict[str, Any]:
    return quality.celiski_matrisi_hesapla(sinyaller)


def test_min_guven_altindaki_cift_sayilmaz():
    zayif = _celiski(
        {
            "isim": _sinyal("kadin", config.CELISKI_MIN_GUVEN - 0.01),
            "pp": _sinyal("erkek", 0.95, bagimsiz=False),
        }
    )
    assert zayif["celiski_skoru"] == 0.0
    assert zayif["celiski_var"] is False

    esikte = _celiski(
        {
            "isim": _sinyal("kadin", config.CELISKI_MIN_GUVEN),
            "pp": _sinyal("erkek", 0.95, bagimsiz=False),
        }
    )
    beklenen = round(0.40 * 0.5 * config.CELISKI_MIN_GUVEN, 3)
    assert esikte["celiski_skoru"] == pytest.approx(beklenen)
    assert esikte["celiski_var"] is False


def test_katki_agirlik_carpi_min_guven():
    sonuc = _celiski(
        {
            "isim": _sinyal("kadin", 0.80),
            "pp": _sinyal("erkek", 1.0),
        }
    )
    assert sonuc["celiski_skoru"] == pytest.approx(0.32)
    assert sonuc["celiski_var"] is True
    assert "İsim vs PP" in sonuc["celiski_notu"]


def test_bagimsiz_olmayan_sinyal_agirligi_yarilar():
    bagimli = _celiski(
        {
            "isim": _sinyal("kadin", 0.80),
            "pp": _sinyal("erkek", 1.0, bagimsiz=False),
        }
    )
    assert bagimli["celiski_skoru"] == pytest.approx(0.16)
    assert bagimli["celiski_var"] is False

    post_bagimli = _celiski(
        {
            "pp": _sinyal("kadin", 1.0, bagimsiz=False),
            "postlar": _sinyal("erkek", 1.0),
        }
    )
    assert post_bagimli["celiski_skoru"] == pytest.approx(0.15)


def test_kaldirilan_bio_isim_ve_network_pp_ciftleri_sayilmaz():
    bio_isim = _celiski(
        {
            "bio": _sinyal("kadin", 1.0),
            "isim": _sinyal("erkek", 1.0),
        }
    )
    assert bio_isim["celiski_skoru"] == 0.0
    assert bio_isim["celiski_var"] is False

    network_pp = _celiski(
        {
            "network": _sinyal("kadin", 1.0),
            "pp": _sinyal("erkek", 1.0),
        }
    )
    assert network_pp["celiski_skoru"] == 0.0
    assert network_pp["celiski_var"] is False


def test_esik_030_ve_yuvarlama_tutarlidir():
    tam_esik = _celiski(
        {
            "pp": _sinyal("erkek", 1.0),
            "postlar": _sinyal("kadin", 1.0),
        }
    )
    assert tam_esik["celiski_skoru"] == pytest.approx(0.30)
    assert tam_esik["celiski_var"] is True

    yuvarlanan = _celiski(
        {
            "isim": _sinyal("kadin", 0.749),
            "pp": _sinyal("erkek", 1.0),
        }
    )
    assert yuvarlanan["celiski_skoru"] == pytest.approx(0.30)
    assert yuvarlanan["celiski_var"] is True

    altinda = _celiski(
        {
            "isim": _sinyal("kadin", 0.74),
            "pp": _sinyal("erkek", 1.0),
        }
    )
    assert altinda["celiski_skoru"] == pytest.approx(0.296)
    assert altinda["celiski_var"] is False


@pytest.mark.parametrize("isim", ["Deniz", "Deniz Yılmaz", "Ege", "Yağmur", "Cem"])
def test_unisex_isimler_belirsiz_ve_dusuk_guven(isim):
    sinyal = bio_parser.isim_sinyali(isim)
    assert sinyal["isim_cinsiyet"] == "belirsiz"
    assert sinyal["isim_guven"] == pytest.approx(0.35)
    assert sinyal["eslesen_isimler"]


@pytest.mark.parametrize(
    ("isim", "cinsiyet"),
    [("Ayşe", "kadin"), ("Zeynep", "kadin"), ("Mehmet", "erkek"), ("Ahmet", "erkek")],
)
def test_net_isimler_080_guven(isim, cinsiyet):
    sinyal = bio_parser.isim_sinyali(isim)
    assert sinyal["isim_cinsiyet"] == cinsiyet
    assert sinyal["isim_guven"] == pytest.approx(0.80)


def test_username_unisex_ve_bilinmeyen_isim_guveni():
    unisex = bio_parser.isim_sinyali("", "deniz_35")
    assert unisex["isim_cinsiyet"] == "belirsiz"
    assert unisex["isim_guven"] == pytest.approx(0.35)

    bilinmeyen = bio_parser.isim_sinyali("Xyzlq", "xyzlq42")
    assert bilinmeyen["isim_cinsiyet"] == "belirsiz"
    assert bilinmeyen["isim_guven"] == 0.0


def test_sinyaller_topla_bagimsiz_bayraklarini_ve_isim_guvenini_kullanir(izole_profiller):
    profil.baglam_ile(
        profil.PROFIL1_ID,
        db.kullanici_upsert,
        {
            "username": "sinyal_test",
            "full_name": "Ayşe",
            "bio": "merhaba",
            "vlm_cinsiyet": "erkek",
            "vlm_cinsiyet_guven": 0.9,
        },
    )
    kullanici = profil.baglam_ile(profil.PROFIL1_ID, db.kullanici_al, "sinyal_test")
    assert kullanici is not None

    sinyaller = classifier_v2._sinyaller_topla(kullanici, post_cinsiyet="kadin", post_guven=0.8)
    assert sinyaller["isim"]["guven"] == pytest.approx(0.80)
    assert sinyaller["isim"]["bagimsiz"] is True
    assert sinyaller["pp"]["bagimsiz"] is False
    assert sinyaller["postlar"]["bagimsiz"] is True
    assert sinyaller["network"]["bagimsiz"] is True
    assert sinyaller["bio"]["bagimsiz"] is True


def test_sinyaller_topla_ham_cinsiyeti_sadece_belirsizken_kullanir(izole_profiller):
    profil.baglam_ile(
        profil.PROFIL1_ID,
        db.kullanici_upsert,
        {
            "username": "ham_pp",
            "full_name": "",
            "vlm_cinsiyet": "belirsiz",
            "vlm_cinsiyet_ham": "kadin",
            "vlm_cinsiyet_guven": 0.9,
        },
    )
    kullanici = profil.baglam_ile(profil.PROFIL1_ID, db.kullanici_al, "ham_pp")
    sinyaller = classifier_v2._sinyaller_topla(kullanici)
    assert sinyaller["pp"]["cinsiyet"] == "kadin"


def test_pass1_celiski_ham_cinsiyeti_kaydeder(izole_profiller, monkeypatch):
    kullanici = {
        "username": "p1_ham",
        "full_name": "Ayşe",
        "bio": "",
        "hesap_tipi": "gercek_kisi",
        "hesap_tipi_guven": 0.9,
        "vlm_cinsiyet": "erkek",
        "vlm_cinsiyet_guven": 0.80,
    }
    kaydedilen: dict[str, Any] = {}

    monkeypatch.setattr(vlm_analyzer, "_kullanici_meta_al", lambda client, username: dict(kullanici))
    monkeypatch.setattr(
        vlm_analyzer,
        "temel_analiz",
        lambda *a, **kw: {
            "hesap_tipi": "gercek_kisi",
            "hesap_tipi_guven": 0.9,
            "cinsiyet": "erkek",
            "cinsiyet_guven": 0.80,
            "prompt_hash": "abc",
            "model": "m",
        },
    )
    monkeypatch.setattr(db, "kullanici_al", lambda username: dict(kullanici))
    monkeypatch.setattr(db, "kullanici_upsert", lambda veri: kaydedilen.update(veri))
    monkeypatch.setattr(
        classifier_v2.quality,
        "bot_skoru_hesapla",
        lambda *a, **kw: {"bot_skoru": 0.0, "bot_etiket": "gercek_kisi", "nedenler": []},
    )
    monkeypatch.setattr(
        classifier_v2,
        "_sinyaller_topla",
        lambda k: {
            "isim": _sinyal("kadin", 1.0),
            "pp": _sinyal("erkek", 1.0, bagimsiz=False),
            "postlar": _sinyal("kadin", 1.0),
        },
    )
    monkeypatch.setattr(classifier_v2.location_engine, "analiz_et", lambda *a, **kw: {})

    sonuc = profil.baglam_ile(
        profil.PROFIL1_ID,
        classifier_v2.pass1_analiz,
        None,
        "p1_ham",
        model="m",
    )

    assert sonuc["celiski_skoru"] >= config.CELISKI_ESIK
    assert kaydedilen["vlm_cinsiyet"] == "belirsiz"
    assert kaydedilen["vlm_cinsiyet_ham"] == "erkek"
    assert kaydedilen["vlm_cinsiyet_guven"] == pytest.approx(0.45)


def test_pass1_celiskisiz_kayitta_ham_cinsiyet_yazilmaz(izole_profiller, monkeypatch):
    kullanici = {
        "username": "p1_temiz",
        "full_name": "Ayşe",
        "bio": "",
        "hesap_tipi": "gercek_kisi",
        "hesap_tipi_guven": 0.9,
        "vlm_cinsiyet": "kadin",
        "vlm_cinsiyet_guven": 0.80,
    }
    kaydedilen: dict[str, Any] = {}

    monkeypatch.setattr(vlm_analyzer, "_kullanici_meta_al", lambda client, username: dict(kullanici))
    monkeypatch.setattr(
        vlm_analyzer,
        "temel_analiz",
        lambda *a, **kw: {
            "hesap_tipi": "gercek_kisi",
            "hesap_tipi_guven": 0.9,
            "cinsiyet": "kadin",
            "cinsiyet_guven": 0.80,
        },
    )
    monkeypatch.setattr(db, "kullanici_al", lambda username: dict(kullanici))
    monkeypatch.setattr(db, "kullanici_upsert", lambda veri: kaydedilen.update(veri))
    monkeypatch.setattr(
        classifier_v2.quality,
        "bot_skoru_hesapla",
        lambda *a, **kw: {"bot_skoru": 0.0, "bot_etiket": "gercek_kisi", "nedenler": []},
    )
    monkeypatch.setattr(
        classifier_v2,
        "_sinyaller_topla",
        lambda k: {
            "isim": _sinyal("kadin", 0.80),
            "pp": _sinyal("kadin", 0.80, bagimsiz=False),
        },
    )
    monkeypatch.setattr(classifier_v2.location_engine, "analiz_et", lambda *a, **kw: {})

    profil.baglam_ile(
        profil.PROFIL1_ID,
        classifier_v2.pass1_analiz,
        None,
        "p1_temiz",
        model="m",
    )

    assert "vlm_cinsiyet_ham" not in kaydedilen
    assert "vlm_cinsiyet" not in kaydedilen


def _pass2_mocklari(monkeypatch, kaydedilen: dict[str, Any], veri: dict[str, Any]) -> None:
    monkeypatch.setattr(
        vlm_analyzer,
        "_fal_cagri_hesapli",
        lambda *a, **kw: {"output": json.dumps(veri, ensure_ascii=False)},
    )
    monkeypatch.setattr(
        classifier_v2.quality,
        "bot_skoru_hesapla",
        lambda *a, **kw: {"bot_skoru": 0.0, "bot_etiket": "gercek_kisi", "nedenler": []},
    )
    monkeypatch.setattr(
        classifier_v2,
        "_sinyaller_topla",
        lambda *a, **kw: {
            "isim": _sinyal("kadin", 1.0),
            "pp": _sinyal("erkek", 1.0, bagimsiz=False),
            "postlar": _sinyal("kadin", 1.0),
        },
    )
    monkeypatch.setattr(classifier_v2.location_engine, "analiz_et", lambda *a, **kw: {})
    monkeypatch.setattr(classifier_v2.interpreter, "anlati_uret", lambda *a, **kw: {})
    monkeypatch.setattr(db, "kullanici_upsert", lambda veri_: kaydedilen.update(veri_))


def test_pass2_celiski_ham_cinsiyeti_kaydeder(izole_profiller, monkeypatch):
    profil.baglam_ile(
        profil.PROFIL1_ID,
        db.kullanici_upsert,
        {"username": "p2_ham", "full_name": "Test Kişi", "bio": "", "hesap_tipi": "gercek_kisi"},
    )
    kaydedilen: dict[str, Any] = {}
    _pass2_mocklari(
        monkeypatch,
        kaydedilen,
        {
            "hesap_tipi": "gercek_kisi",
            "hesap_tipi_guven": 0.7,
            "cinsiyet": "kadin",
            "cinsiyet_guven": 0.90,
            "yas_araligi": "belirsiz",
            "yas_guven": 0.0,
            "postlar_cinsiyet": "belirsiz",
            "postlar_guven": 0.0,
        },
    )

    sonuc = profil.baglam_ile(
        profil.PROFIL1_ID,
        classifier_v2.pass2_analiz,
        None,
        "p2_ham",
        model="p2-model",
    )

    assert sonuc["cinsiyet"] == "belirsiz"
    assert sonuc["guven"] == pytest.approx(0.45)
    assert kaydedilen["vlm_cinsiyet"] == "belirsiz"
    assert kaydedilen["vlm_cinsiyet_ham"] == "kadin"
    assert kaydedilen["vlm_cinsiyet_guven"] == pytest.approx(0.45)


def test_pass2_belirsiz_cinsiyette_onceki_ham_degeri_korur(izole_profiller, monkeypatch):
    profil.baglam_ile(
        profil.PROFIL1_ID,
        db.kullanici_upsert,
        {
            "username": "p2_koruma",
            "full_name": "Test Kişi",
            "bio": "",
            "hesap_tipi": "gercek_kisi",
            "vlm_cinsiyet": "belirsiz",
            "vlm_cinsiyet_ham": "erkek",
        },
    )
    kaydedilen: dict[str, Any] = {}
    _pass2_mocklari(
        monkeypatch,
        kaydedilen,
        {
            "hesap_tipi": "gercek_kisi",
            "hesap_tipi_guven": 0.7,
            "cinsiyet": "belirsiz",
            "cinsiyet_guven": 0.20,
            "yas_araligi": "belirsiz",
            "yas_guven": 0.0,
            "postlar_cinsiyet": "belirsiz",
            "postlar_guven": 0.0,
        },
    )

    profil.baglam_ile(
        profil.PROFIL1_ID,
        classifier_v2.pass2_analiz,
        None,
        "p2_koruma",
        model="p2-model",
    )

    assert kaydedilen["vlm_cinsiyet"] == "belirsiz"
    assert kaydedilen["vlm_cinsiyet_ham"] == "erkek"


def _pass3_mocklari(monkeypatch, veri: dict[str, Any]) -> None:
    monkeypatch.setattr(
        vlm_analyzer,
        "_fal_cagri_hesapli",
        lambda *a, **kw: {"output": json.dumps(veri, ensure_ascii=False)},
    )
    monkeypatch.setattr(classifier_v2.location_engine, "analiz_et", lambda *a, **kw: {})
    monkeypatch.setattr(classifier_v2.interpreter, "anlati_uret", lambda *a, **kw: {})


def _pass3_kullanici_ekle(username: str, celiski: float) -> None:
    profil.baglam_ile(
        profil.PROFIL1_ID,
        db.kullanici_upsert,
        {
            "username": username,
            "full_name": "Test Kişi",
            "hesap_tipi": "gercek_kisi",
            "sinyal_json": "{}",
            "post_gorsel_vlm": "{}",
            "top_hashtagler": "[]",
            "dil_orani": "{}",
            "celiski_skoru": celiski,
        },
    )


def test_pass3_celiski_guven_tavanini_uygular(izole_profiller, monkeypatch):
    _pass3_kullanici_ekle("p3_tavan", 0.30)
    _pass3_mocklari(
        monkeypatch,
        {
            "hesap_tipi": "gercek_kisi",
            "hesap_tipi_guven": 0.8,
            "cinsiyet": "kadin",
            "cinsiyet_guven": 0.90,
            "yas_araligi": "belirsiz",
            "yas_guven": 0.0,
            "gerekce": "test",
        },
    )

    sonuc = profil.baglam_ile(
        profil.PROFIL1_ID,
        classifier_v2.pass3_uzman_analiz,
        None,
        "p3_tavan",
        model="p3-model",
    )

    assert sonuc["cinsiyet_guven"] == pytest.approx(0.45)
    kayit = profil.baglam_ile(profil.PROFIL1_ID, db.kullanici_al, "p3_tavan")
    assert kayit["vlm_cinsiyet_guven"] == pytest.approx(0.45)


def test_pass3_cikti_celiski_skoru_db_degerini_ezer(izole_profiller, monkeypatch):
    _pass3_kullanici_ekle("p3_cikti", 0.30)
    _pass3_mocklari(
        monkeypatch,
        {
            "hesap_tipi": "gercek_kisi",
            "hesap_tipi_guven": 0.8,
            "cinsiyet": "kadin",
            "cinsiyet_guven": 0.90,
            "yas_araligi": "belirsiz",
            "yas_guven": 0.0,
            "celiski_skoru": 0.0,
            "gerekce": "test",
        },
    )

    sonuc = profil.baglam_ile(
        profil.PROFIL1_ID,
        classifier_v2.pass3_uzman_analiz,
        None,
        "p3_cikti",
        model="p3-model",
    )

    assert sonuc["cinsiyet_guven"] == pytest.approx(0.90)


def test_pass3_celiskisiz_kayitta_guven_korunur(izole_profiller, monkeypatch):
    _pass3_kullanici_ekle("p3_temiz", 0.29)
    _pass3_mocklari(
        monkeypatch,
        {
            "hesap_tipi": "gercek_kisi",
            "hesap_tipi_guven": 0.8,
            "cinsiyet": "kadin",
            "cinsiyet_guven": 0.90,
            "yas_araligi": "belirsiz",
            "yas_guven": 0.0,
            "gerekce": "test",
        },
    )

    sonuc = profil.baglam_ile(
        profil.PROFIL1_ID,
        classifier_v2.pass3_uzman_analiz,
        None,
        "p3_temiz",
        model="p3-model",
    )

    assert sonuc["cinsiyet_guven"] == pytest.approx(0.90)


def test_migration_vlm_cinsiyet_ham_tum_alanlarda_ve_arsivde(izole_profiller):
    b = profil.olustur("B")
    b_id = b["id"]
    c = profil.olustur("C")
    c_id = c["id"]
    profil.aktif_yap(profil.PROFIL1_ID)
    arsiv_dizin = profil.arsivle(c_id)
    arsiv_db = arsiv_dizin / "app.db"
    b_db = profil.dizin(b_id) / "app.db"
    a_db = profil.dizin(profil.PROFIL1_ID) / "app.db"

    for yol in (a_db, b_db, arsiv_db):
        conn = sqlite3.connect(yol)
        try:
            conn.execute("ALTER TABLE kullanicilar DROP COLUMN vlm_cinsiyet_ham")
            conn.execute(
                "INSERT INTO kullanicilar(username, full_name, vlm_cinsiyet) VALUES (?, ?, ?)",
                (f"eski_{yol.parent.name}", "Eski", "kadin"),
            )
            conn.commit()
        finally:
            conn.close()

    profil.baglam_ile(profil.PROFIL1_ID, db.kur)
    profil.baglam_ile(b_id, db.kur)
    db.kur(arsiv_db)

    for yol in (a_db, b_db, arsiv_db):
        assert len(list(yol.parent.glob("app.db.bak_*"))) == 1
        conn = sqlite3.connect(yol)
        try:
            kolonlar = {r[1] for r in conn.execute("PRAGMA table_info(kullanicilar)")}
            assert "vlm_cinsiyet_ham" in kolonlar
            satir = conn.execute(
                "SELECT vlm_cinsiyet FROM kullanicilar WHERE username=?",
                (f"eski_{yol.parent.name}",),
            ).fetchone()
            assert satir == ("kadin",)
        finally:
            conn.close()

    # İkinci kur() idempotent olmalı ve yeni yedek üretmemeli.
    for pid, yol in ((profil.PROFIL1_ID, a_db), (b_id, b_db)):
        profil.baglam_ile(pid, db.kur)
        assert len(list(yol.parent.glob("app.db.bak_*"))) == 1


def test_inceleme_kuyrugu_030_sinirini_yuvarlayarak_uygular(izole_profiller):
    for username, celiski in (("kuyruk_030", 0.30), ("kuyruk_0299", 0.299)):
        profil.baglam_ile(
            profil.PROFIL1_ID,
            db.kullanici_upsert,
            {
                "username": username,
                "hesap_tipi": "gercek_kisi",
                "vlm_cinsiyet": "kadin",
                "vlm_cinsiyet_guven": 0.90,
                "vlm_ts": db.utc_simdi(),
                "celiski_skoru": celiski,
            },
        )

    kuyruk = profil.baglam_ile(profil.PROFIL1_ID, db.inceleme_kuyrugu_listele)
    isimler = {k["username"] for k in kuyruk}
    assert "kuyruk_030" in isimler
    assert "kuyruk_0299" not in isimler


def test_sinyal_saglik_ozeti_030_sinirini_yuvarlayarak_uygular(izole_profiller):
    for username, celiski in (("saglik_030", 0.30), ("saglik_0299", 0.299)):
        profil.baglam_ile(
            profil.PROFIL1_ID,
            db.kullanici_upsert,
            {
                "username": username,
                "hesap_tipi": "gercek_kisi",
                "vlm_cinsiyet": "kadin",
                "vlm_cinsiyet_guven": 0.90,
                "vlm_ts": db.utc_simdi(),
                "celiski_skoru": celiski,
            },
        )

    ozet = profil.baglam_ile(profil.PROFIL1_ID, quality.sinyal_saglik_ozeti)
    assert ozet["celiskili_sayisi"] == 1
