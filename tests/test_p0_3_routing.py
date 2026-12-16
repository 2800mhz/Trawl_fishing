"""P0-3 testleri: yönlendirme, izleme, migration, prompt eki ve çalışma alanı bağlamı."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

import pytest

import config
import db
from modules import bio_intel, classifier_v2, network_intel, profil, vlm_analyzer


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


def _kullanici_ekle(pid: str, username: str, **alanlar: Any) -> None:
    veri = {"username": username, **alanlar}
    profil.baglam_ile(pid, db.kullanici_upsert, veri)


def _tablo_checksumlari(db_yolu: Path) -> dict[str, str]:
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


def test_migration_yeni_kolonlari_ekler_ve_yedek_alir(izole_profiller):
    db_yolu = profil.dizin(profil.PROFIL1_ID) / "app.db"
    eski = sqlite3.connect(db_yolu)
    try:
        for kolon in ("hesap_tipi_guven", "prompt_hash", "model"):
            eski.execute(f"ALTER TABLE kullanicilar DROP COLUMN {kolon}")
        eski.execute(
            "INSERT INTO kullanicilar(username, full_name, hesap_tipi) "
            "VALUES ('eski', 'Eski Kullanıcı', 'gercek_kisi')"
        )
        eski.commit()
    finally:
        eski.close()

    profil.baglam_ile(profil.PROFIL1_ID, db.kur)

    yedekler = list(db_yolu.parent.glob("app.db.bak_*"))
    assert len(yedekler) == 1
    yedek_conn = sqlite3.connect(yedekler[0])
    try:
        yedek_kolonlar = {r[1] for r in yedek_conn.execute("PRAGMA table_info(kullanicilar)")}
        assert "hesap_tipi_guven" not in yedek_kolonlar
    finally:
        yedek_conn.close()

    conn = sqlite3.connect(db_yolu)
    try:
        kolonlar = {r[1] for r in conn.execute("PRAGMA table_info(kullanicilar)")}
        assert {"hesap_tipi_guven", "prompt_hash", "model"}.issubset(kolonlar)
        satir = conn.execute(
            "SELECT username, full_name, hesap_tipi FROM kullanicilar WHERE username='eski'"
        ).fetchone()
        assert satir == ("eski", "Eski Kullanıcı", "gercek_kisi")
    finally:
        conn.close()

    # İkinci kur() idempotent olmalı ve yeni yedek üretmemeli.
    profil.baglam_ile(profil.PROFIL1_ID, db.kur)
    assert len(list(db_yolu.parent.glob("app.db.bak_*"))) == 1


def test_migration_calisma_alanlari_ve_arsivde_calisir(izole_profiller):
    b = profil.olustur("B")
    b_id = b["id"]
    c = profil.olustur("C")
    c_id = c["id"]
    c_db = profil.dizin(c_id) / "app.db"
    profil.aktif_yap(profil.PROFIL1_ID)
    arsiv_dizin = profil.arsivle(c_id)
    arsiv_db = arsiv_dizin / "app.db"
    b_db = profil.dizin(b_id) / "app.db"
    assert c_db.exists() is False
    assert arsiv_db.exists()

    for yol, kullanici in ((b_db, "b_eski"), (arsiv_db, "c_eski")):
        conn = sqlite3.connect(yol)
        try:
            for kolon in ("hesap_tipi_guven", "prompt_hash", "model"):
                conn.execute(f"ALTER TABLE kullanicilar DROP COLUMN {kolon}")
            conn.execute(
                "INSERT INTO kullanicilar(username, full_name, hesap_tipi) VALUES (?, ?, ?)",
                (kullanici, kullanici, "gercek_kisi"),
            )
            conn.commit()
        finally:
            conn.close()

    yollar = profil.veritabani_yollari()
    assert set(yollar) >= {b_db, arsiv_db, profil.dizin(profil.PROFIL1_ID) / "app.db"}

    profil.baglam_ile(b_id, db.kur)
    db.kur(arsiv_db)

    for yol, kullanici in ((b_db, "b_eski"), (arsiv_db, "c_eski")):
        assert len(list(yol.parent.glob("app.db.bak_*"))) == 1
        conn = sqlite3.connect(yol)
        try:
            kolonlar = {r[1] for r in conn.execute("PRAGMA table_info(kullanicilar)")}
            assert {"hesap_tipi_guven", "prompt_hash", "model"}.issubset(kolonlar)
            satir = conn.execute(
                "SELECT username, hesap_tipi FROM kullanicilar WHERE username=?",
                (kullanici,),
            ).fetchone()
            assert satir == (kullanici, "gercek_kisi")
        finally:
            conn.close()

    # Arşiv DB'si artık kayıt defterinde olmasa da yedekli migrate edildi.
    assert profil.profil_al(c_id) is None


def test_prompt_hash_persona_ve_sema_ekine_gore_degisir():
    temel = "SISTEM PROMPTU"
    h1 = vlm_analyzer.prompt_hash_hesapla(temel, "persona A\nşablon")
    h2 = vlm_analyzer.prompt_hash_hesapla(temel, "persona B\nşablon")
    assert h1 != h2
    etkin = (
        f"{temel}\n\n{config.YASAKLI_CIKARIM_PROMPT}\n\n"
        f"{config.ZORUNLU_SEMA_EKI}"
    )
    assert h1 == vlm_analyzer.prompt_hash_hesapla(etkin, "persona A\nşablon")


def test_pass_promptlarinda_hesap_tipi_guven_alani_var():
    assert '"hesap_tipi_guven"' in vlm_analyzer.VARSAYILAN_PROMPTLAR["temel_system"]
    assert '"hesap_tipi_guven"' in classifier_v2.PASS2_SYSTEM_PROMPT
    assert '"hesap_tipi_guven"' in classifier_v2.PASS3_SYSTEM_PROMPT


def test_hesap_tipi_guven_sema_ve_kalibrasyon():
    eksik = vlm_analyzer._temel_dogrula(
        json.dumps(
            {
                "hesap_tipi": "gercek_kisi",
                "cinsiyet": "belirsiz",
                "yas_araligi": "belirsiz",
            }
        )
    )
    assert eksik.hesap_tipi_guven == 0.0

    dolu = vlm_analyzer._temel_dogrula(
        json.dumps(
            {
                "hesap_tipi": "isletme_marka",
                "hesap_tipi_guven": 0.9,
                "cinsiyet": "belirsiz",
                "cinsiyet_guven": 0.0,
                "yas_araligi": "belirsiz",
                "yas_guven": 0.0,
            }
        )
    )
    assert dolu.hesap_tipi_guven == 0.9

    sonuc = bio_intel.kalibre_et(
        {
            "hesap_tipi": "isletme_marka",
            "hesap_tipi_guven": 0.9,
            "pp_tipi": "logo_metin",
            "cinsiyet": "belirsiz",
            "cinsiyet_guven": 0.0,
            "yas_araligi": "belirsiz",
            "yas_guven": 0.0,
            "gerceklik_skoru": 0.4,
        },
        {"username": "test_marka", "full_name": "", "bio": ""},
    )
    assert sonuc["hesap_tipi_guven"] == 0.9
    assert sonuc["hesap_tipi"] == "isletme_marka"


def test_sistem_promptu_eki_uygulanir_ve_dosya_degismez(izole_profiller, monkeypatch):
    profil.baglam_ile(profil.PROFIL1_ID, vlm_analyzer.prompt_yukle)
    prompt_yolu = profil.prompts_yolu()
    onceki_bytes = prompt_yolu.read_bytes()

    yakalanan: list[str] = []

    def sahte_tek(model, system_prompt, user_prompt, image_urls, max_tokens):
        yakalanan.append(system_prompt)
        return {"output": "{}", "usage": {"input_tokens": 1, "output_tokens": 1}}

    monkeypatch.setattr(vlm_analyzer, "_fal_cagri_tek", sahte_tek)
    monkeypatch.setattr(vlm_analyzer, "FAL_RETRY_SAYISI", 0)
    monkeypatch.setattr(db, "api_kullanim_ekle", lambda **kw: None)

    profil.baglam_ile(
        profil.PROFIL1_ID,
        vlm_analyzer._fal_cagri_hesapli,
        "test-model",
        "KULLANICI SISTEM PROMPTU",
        "Kullanici istegi",
        [],
    )

    assert len(yakalanan) == 1
    assert "KULLANICI SISTEM PROMPTU" in yakalanan[0]
    assert config.YASAKLI_CIKARIM_PROMPT in yakalanan[0]
    assert config.ZORUNLU_SEMA_EKI in yakalanan[0]
    assert yakalanan[0].count(config.ZORUNLU_SEMA_EKI) == 1
    assert prompt_yolu.read_bytes() == onceki_bytes

    # Etkin prompt tekrar verilirse son ek ikinci kez eklenmez.
    etkin = vlm_analyzer.sistem_promptu_etkin("KULLANICI SISTEM PROMPTU")
    assert vlm_analyzer.sistem_promptu_etkin(etkin) == etkin


def test_temel_analiz_prompt_hash_model_ve_guven_kaydeder(izole_profiller, monkeypatch):
    profil.baglam_ile(profil.PROFIL1_ID, vlm_analyzer.prompt_yukle)
    prompt_yolu = profil.prompts_yolu()
    onceki_bytes = prompt_yolu.read_bytes()
    prompt_veri = profil.baglam_ile(profil.PROFIL1_ID, vlm_analyzer.prompt_yukle)
    onceki_versiyon = prompt_veri["prompt_versiyon"]

    yakalanan: dict[str, Any] = {}

    def sahte_cagri(model, system_prompt, user_prompt, image_urls, **kwargs):
        yakalanan["model"] = model
        yakalanan["system_prompt"] = system_prompt
        return {
            "output": json.dumps(
                {
                    "hesap_tipi": "isletme_marka",
                    "hesap_tipi_guven": 0.9,
                    "pp_tipi": "logo_metin",
                    "gerceklik_skoru": 0.4,
                    "cinsiyet": "belirsiz",
                    "cinsiyet_guven": 0.0,
                    "yas_araligi": "belirsiz",
                    "yas_guven": 0.0,
                    "siniflandirma_gerekcesi": "logo",
                    "ilgi_alanlari": [],
                    "hayat_tarzi": [],
                    "meslek_ipuclari": [],
                    "bio_analiz": "",
                    "kisisel_not": "",
                }
            ),
            "usage": {"input_tokens": 10, "output_tokens": 10},
        }

    monkeypatch.setattr(vlm_analyzer, "_fal_cagri_hesapli", sahte_cagri)
    monkeypatch.setattr(vlm_analyzer, "CONFIG_OVERRIDES_PATH", profil.dizin(profil.PROFIL1_ID) / "yok.json")

    sonuc = profil.baglam_ile(
        profil.PROFIL1_ID,
        vlm_analyzer.temel_analiz,
        None,
        "marka_test",
        model="test-model",
        force=True,
    )

    assert sonuc["hesap_tipi"] == "isletme_marka"
    assert sonuc["hesap_tipi_guven"] == 0.9
    assert sonuc["model"] == "test-model"
    assert len(sonuc["prompt_hash"]) == 64
    assert config.YASAKLI_CIKARIM_PROMPT in yakalanan["system_prompt"]
    assert config.ZORUNLU_SEMA_EKI in yakalanan["system_prompt"]
    assert prompt_yolu.read_bytes() == onceki_bytes

    kayit = profil.baglam_ile(profil.PROFIL1_ID, db.kullanici_al, "marka_test")
    assert kayit is not None
    assert kayit["hesap_tipi"] == "isletme_marka"
    assert kayit["hesap_tipi_guven"] == 0.9
    assert kayit["prompt_hash"] == sonuc["prompt_hash"]
    assert kayit["model"] == "test-model"
    assert kayit["vlm_model"] == "test-model"
    tekrar = profil.baglam_ile(profil.PROFIL1_ID, vlm_analyzer.prompt_yukle)
    assert tekrar["prompt_versiyon"] == onceki_versiyon


def test_pass2_prompt_eki_ve_izlenebilirlik_kaydedilir(izole_profiller, monkeypatch):
    _kullanici_ekle(
        profil.PROFIL1_ID,
        "p2_test",
        full_name="Test Kişi",
        bio="",
        hesap_tipi="gercek_kisi",
        hesap_tipi_guven=0.2,
        vlm_cinsiyet="belirsiz",
    )
    yakalanan: dict[str, Any] = {}

    def sahte_cagri(model, system_prompt, user_prompt, image_urls, **kwargs):
        yakalanan.update(
            model=model,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            kwargs=kwargs,
        )
        return {
            "output": json.dumps(
                {
                    "hesap_tipi": "tema_sayfasi",
                    "hesap_tipi_guven": 0.88,
                    "cinsiyet": "belirsiz",
                    "cinsiyet_guven": 0.0,
                    "yas_araligi": "belirsiz",
                    "yas_guven": 0.0,
                    "postlar_cinsiyet": "belirsiz",
                    "postlar_guven": 0.0,
                    "ilgi_alanlari": [],
                    "mekan_tipleri": [],
                    "marka_ipuclari": [],
                }
            )
        }

    monkeypatch.setattr(vlm_analyzer, "_fal_cagri_hesapli", sahte_cagri)
    monkeypatch.setattr(classifier_v2, "_sinyaller_topla", lambda *a, **kw: {})
    monkeypatch.setattr(
        classifier_v2.quality,
        "celiski_matrisi_hesapla",
        lambda sinyaller: {"celiski_skoru": 0.0, "celiski_var": False, "celiski_notu": ""},
    )
    monkeypatch.setattr(
        classifier_v2.quality,
        "bot_skoru_hesapla",
        lambda *a, **kw: {"bot_skoru": 0.0, "bot_etiket": "gercek_kisi", "nedenler": []},
    )
    monkeypatch.setattr(
        classifier_v2.location_engine,
        "analiz_et",
        lambda *a, **kw: {},
    )
    monkeypatch.setattr(
        classifier_v2.interpreter,
        "anlati_uret",
        lambda *a, **kw: {},
    )

    sonuc = profil.baglam_ile(
        profil.PROFIL1_ID,
        classifier_v2.pass2_analiz,
        None,
        "p2_test",
        model="p2-model",
    )
    persona = profil.baglam_ile(profil.PROFIL1_ID, vlm_analyzer.persona_ayari_al)
    beklenen_hash = vlm_analyzer.prompt_hash_hesapla(
        classifier_v2.PASS2_SYSTEM_PROMPT, persona["prompt"]
    )

    assert yakalanan["model"] == "p2-model"
    assert config.YASAKLI_CIKARIM_PROMPT in yakalanan["system_prompt"]
    assert config.ZORUNLU_SEMA_EKI in yakalanan["system_prompt"]
    assert sonuc["prompt_hash"] == beklenen_hash
    assert sonuc["model"] == "p2-model"
    assert sonuc["hesap_tipi"] == "tema_sayfasi"
    assert sonuc["hesap_tipi_guven"] == 0.88

    kayit = profil.baglam_ile(profil.PROFIL1_ID, db.kullanici_al, "p2_test")
    assert kayit is not None
    assert kayit["prompt_hash"] == beklenen_hash
    assert kayit["model"] == "p2-model"
    assert kayit["hesap_tipi"] == "tema_sayfasi"
    assert kayit["hesap_tipi_guven"] == 0.88


def test_pass3_prompt_eki_ve_izlenebilirlik_kaydedilir(izole_profiller, monkeypatch):
    _kullanici_ekle(
        profil.PROFIL1_ID,
        "p3_test",
        full_name="Test Kişi",
        bio="",
        hesap_tipi="gercek_kisi",
        hesap_tipi_guven=0.3,
        sinyal_json="{}",
        post_gorsel_vlm="{}",
        top_hashtagler="[]",
        dil_orani="{}",
    )
    yakalanan: dict[str, Any] = {}

    def sahte_cagri(model, system_prompt, user_prompt, image_urls, **kwargs):
        yakalanan.update(
            model=model,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            kwargs=kwargs,
        )
        return {
            "output": json.dumps(
                {
                    "hesap_tipi": "isletme_marka",
                    "hesap_tipi_guven": 0.91,
                    "cinsiyet": "belirsiz",
                    "cinsiyet_guven": 0.0,
                    "yas_araligi": "belirsiz",
                    "yas_guven": 0.0,
                    "cozulen_celiski": "çözüldü",
                    "gerekce": "logo",
                }
            )
        }

    monkeypatch.setattr(vlm_analyzer, "_fal_cagri_hesapli", sahte_cagri)
    monkeypatch.setattr(
        classifier_v2.location_engine,
        "analiz_et",
        lambda *a, **kw: {"katman": "test"},
    )
    monkeypatch.setattr(
        classifier_v2.interpreter,
        "anlati_uret",
        lambda *a, **kw: {},
    )

    sonuc = profil.baglam_ile(
        profil.PROFIL1_ID,
        classifier_v2.pass3_uzman_analiz,
        None,
        "p3_test",
        model="p3-model",
    )
    beklenen_hash = vlm_analyzer.prompt_hash_hesapla(classifier_v2.PASS3_SYSTEM_PROMPT)

    assert yakalanan["model"] == "p3-model"
    assert config.YASAKLI_CIKARIM_PROMPT in yakalanan["system_prompt"]
    assert config.ZORUNLU_SEMA_EKI in yakalanan["system_prompt"]
    assert sonuc["prompt_hash"] == beklenen_hash
    assert sonuc["model"] == "p3-model"
    assert sonuc["hesap_tipi"] == "isletme_marka"
    assert sonuc["hesap_tipi_guven"] == 0.91

    kayit = profil.baglam_ile(profil.PROFIL1_ID, db.kullanici_al, "p3_test")
    assert kayit is not None
    assert kayit["prompt_hash"] == beklenen_hash
    assert kayit["model"] == "p3-model"
    assert kayit["hesap_tipi"] == "isletme_marka"
    assert kayit["hesap_tipi_guven"] == 0.91


@pytest.mark.parametrize("hesap_tipi", ["isletme_marka", "tema_sayfasi", "bot_supheli"])
def test_isletme_tema_bot_hesap_tipi_guveniyle_pass1de_durur(izole_profiller, monkeypatch, hesap_tipi):
    cagrilar = {"pass2": 0, "pass3": 0}

    monkeypatch.setattr(
        classifier_v2,
        "pass1_analiz",
        lambda client, uname, model=None: {
            "username": uname,
            "pass": 1,
            "cinsiyet": "belirsiz",
            "guven": 0.0,
            "hesap_tipi": hesap_tipi,
            "hesap_tipi_guven": 0.9,
            "celiski_skoru": 0.0,
        },
    )

    def pass2(*args, **kwargs):
        cagrilar["pass2"] += 1
        return {"username": "x", "pass": 2, "guven": 0.0, "celiski_skoru": 0.0}

    def pass3(*args, **kwargs):
        cagrilar["pass3"] += 1
        return {"username": "x", "pass": 3}

    monkeypatch.setattr(classifier_v2, "pass2_analiz", pass2)
    monkeypatch.setattr(classifier_v2, "pass3_uzman_analiz", pass3)

    sonuc = classifier_v2.toplu_siniflandir_v2(["x"], mod="derin")
    assert len(sonuc) == 1
    assert sonuc[0]["pass"] == 1
    assert cagrilar == {"pass2": 0, "pass3": 0}


def test_gercek_kisi_cinsiyet_esikleri_ve_pass3_kosullari(izole_profiller, monkeypatch):
    cagrilar = {"pass2": 0, "pass3": 0}
    r1: dict[str, Any] = {}
    r2: dict[str, Any] = {}

    monkeypatch.setattr(classifier_v2, "pass1_analiz", lambda client, uname, model=None: dict(r1))
    monkeypatch.setattr(
        classifier_v2,
        "pass2_analiz",
        lambda client, uname, model=None: (cagrilar.__setitem__("pass2", cagrilar["pass2"] + 1) or dict(r2)),
    )
    monkeypatch.setattr(
        classifier_v2,
        "pass3_uzman_analiz",
        lambda client, uname, model=None: (
            cagrilar.__setitem__("pass3", cagrilar["pass3"] + 1) or {"username": uname, "pass": 3}
        ),
    )

    # Gerçek kişi ve yüksek cinsiyet güveni, çelişki eşik altında -> Pass 1'de durur.
    r1.clear()
    r1.update(
        {
            "username": "x",
            "pass": 1,
            "hesap_tipi": "gercek_kisi",
            "hesap_tipi_guven": 0.2,
            "guven": 0.85,
            "celiski_skoru": 0.29,
        }
    )
    sonuc = classifier_v2.toplu_siniflandir_v2(["x"], mod="derin")
    assert sonuc[0]["pass"] == 1
    assert cagrilar == {"pass2": 0, "pass3": 0}

    # Çelişki tam eşikte (>= 0.30) -> Pass 1 kısayolu çalışmaz.
    r1.update({"celiski_skoru": 0.30})
    r2.clear()
    r2.update(
        {
            "username": "x",
            "pass": 2,
            "hesap_tipi": "gercek_kisi",
            "hesap_tipi_guven": 0.9,
            "guven": 0.80,
            "celiski_skoru": 0.0,
        }
    )
    sonuc = classifier_v2.toplu_siniflandir_v2(["x"], mod="derin")
    assert sonuc[0]["pass"] == 2
    assert cagrilar == {"pass2": 1, "pass3": 0}

    # Gerçek kişi, düşük cinsiyet güveni, çelişkisiz -> Pass 2 sonrası Pass 3 tetiklenir.
    r1.update({"guven": 0.40, "celiski_skoru": 0.0})
    r2.clear()
    r2.update(
        {
            "username": "x",
            "pass": 2,
            "hesap_tipi": "gercek_kisi",
            "hesap_tipi_guven": 0.9,
            "guven": 0.69,
            "celiski_skoru": 0.0,
        }
    )
    sonuc = classifier_v2.toplu_siniflandir_v2(["x"], mod="derin")
    assert sonuc[0]["pass"] == 3
    assert cagrilar == {"pass2": 2, "pass3": 1}

    # Gerçek kişi, Pass 2 güveni 0.70 ve çelişki yok -> Pass 3 yok.
    r2.update({"guven": 0.70, "celiski_skoru": 0.0})
    sonuc = classifier_v2.toplu_siniflandir_v2(["x"], mod="derin")
    assert sonuc[0]["pass"] == 2
    assert cagrilar == {"pass2": 3, "pass3": 1}

    # Gerçek kişi olmayan tipte düşük cinsiyet güveni Pass 3'ü tetiklemez.
    r1.update({"hesap_tipi": "isletme_marka", "hesap_tipi_guven": 0.5, "guven": 0.0})
    r2.update(
        {
            "hesap_tipi": "isletme_marka",
            "hesap_tipi_guven": 0.5,
            "guven": 0.10,
            "celiski_skoru": 0.0,
        }
    )
    sonuc = classifier_v2.toplu_siniflandir_v2(["x"], mod="derin")
    assert sonuc[0]["pass"] == 2
    assert cagrilar == {"pass2": 4, "pass3": 1}

    # Gerçek kişi olmayan tipte çelişki > 0.30 ise Pass 3 tetiklenir.
    r2.update({"celiski_skoru": 0.31})
    sonuc = classifier_v2.toplu_siniflandir_v2(["x"], mod="derin")
    assert sonuc[0]["pass"] == 3
    assert cagrilar == {"pass2": 5, "pass3": 2}


def test_pass1_sifir_guven_fallbacke_dusmez(izole_profiller, monkeypatch):
    kullanici = {
        "username": "sifir_guven",
        "full_name": "",
        "bio": "",
        "hesap_tipi": "gercek_kisi",
        "hesap_tipi_guven": 0.9,
        "vlm_cinsiyet": "kadin",
        "vlm_cinsiyet_guven": 0.0,
    }
    kaydedilen: dict[str, Any] = {}

    monkeypatch.setattr(vlm_analyzer, "_kullanici_meta_al", lambda client, username: dict(kullanici))
    monkeypatch.setattr(vlm_analyzer, "temel_analiz", lambda *a, **kw: {
        "hesap_tipi": "gercek_kisi",
        "hesap_tipi_guven": 0.9,
        "cinsiyet": "kadin",
        "cinsiyet_guven": 0.90,
        "prompt_hash": "abc",
        "model": "m",
    })
    monkeypatch.setattr(db, "tum_postlar", lambda username, limit=20: [])
    monkeypatch.setattr(db, "kullanici_al", lambda username: dict(kullanici))
    monkeypatch.setattr(
        db,
        "kullanici_upsert",
        lambda veri: kaydedilen.update(veri),
    )
    monkeypatch.setattr(
        classifier_v2.quality,
        "bot_skoru_hesapla",
        lambda *a, **kw: {"bot_skoru": 0.1, "bot_etiket": "gercek_kisi", "nedenler": []},
    )
    monkeypatch.setattr(
        classifier_v2.quality,
        "celiski_matrisi_hesapla",
        lambda sinyaller: {"celiski_skoru": 0.5, "celiski_var": True, "celiski_notu": "x"},
    )
    monkeypatch.setattr(classifier_v2, "_sinyaller_topla", lambda k: {})
    monkeypatch.setattr(classifier_v2.location_engine, "analiz_et", lambda *a, **kw: {})

    sonuc = profil.baglam_ile(
        profil.PROFIL1_ID,
        classifier_v2.pass1_analiz,
        None,
        "sifir_guven",
        model="m",
    )

    assert sonuc["guven"] == 0.0
    assert kaydedilen["vlm_cinsiyet_guven"] == 0.0
    assert sonuc["hesap_tipi"] == "gercek_kisi"
    assert sonuc["hesap_tipi_guven"] == 0.9


def test_butce_kontrolu_calistir_basinda_yapilir(izole_profiller, monkeypatch):
    cagrildi = {"pass1": 0}

    monkeypatch.setattr(db, "bugun_token_toplam_global", lambda *a, **kw: classifier_v2.GUNLUK_TOKEN_LIMIT)
    monkeypatch.setattr(
        classifier_v2,
        "pass1_analiz",
        lambda *a, **kw: cagrildi.__setitem__("pass1", cagrildi["pass1"] + 1) or {"pass": 1},
    )

    sonuc = classifier_v2.toplu_siniflandir_v2(["a", "b", "c"], mod="hizli")
    assert cagrildi["pass1"] == 0
    assert sonuc
    assert all(item.get("atlandi") == "butce" for item in sonuc)


def test_executor_biten_geleceklerin_sonucunu_toplanir(izole_profiller, monkeypatch):
    monkeypatch.setattr(classifier_v2, "FAL_PARALEL_WORKER", 2)
    limit_asildi = {"deger": False}
    basladi = threading.Barrier(2)

    def butce(*args, **kwargs):
        if limit_asildi["deger"]:
            return classifier_v2.GUNLUK_TOKEN_LIMIT
        return 0

    def pass1(client, uname, model=None):
        if uname in {"a", "b"}:
            basladi.wait(timeout=5)
        if uname == "a":
            limit_asildi["deger"] = True
            return {"username": uname, "pass": 1}
        if uname == "b":
            time.sleep(0.05)
            return {"username": uname, "pass": 1}
        return {"username": uname, "pass": 1}

    monkeypatch.setattr(db, "bugun_token_toplam_global", butce)
    monkeypatch.setattr(classifier_v2, "pass1_analiz", pass1)

    sonuc = classifier_v2.toplu_siniflandir_v2(["a", "b", "c", "d"], mod="hizli")
    isimler = {item.get("username") for item in sonuc}
    assert {"a", "b"}.issubset(isimler)


def test_calisma_alani_a_iken_b_icin_calistirma_profil1_checksum_degismez(
    izole_profiller, monkeypatch
):
    b = profil.olustur("B")
    b_id = b["id"]
    a_db = profil.dizin(profil.PROFIL1_ID) / "app.db"
    b_db = profil.dizin(b_id) / "app.db"

    monkeypatch.setattr(classifier_v2, "FAL_PARALEL_WORKER", 2)
    gorulen_alanlar: list[str] = []
    kilit = threading.Lock()

    def sahte_pass1(client, uname, model=None):
        pid = profil.aktif_id()
        with kilit:
            gorulen_alanlar.append(pid)
        db.kullanici_upsert({"username": uname, "hesap_tipi": "gercek_kisi", "pass1_ts": db.utc_simdi()})
        return {"username": uname, "pass": 1, "erken_bot_cikis": False}

    monkeypatch.setattr(classifier_v2, "pass1_analiz", sahte_pass1)

    profil.aktif_yap(profil.PROFIL1_ID)
    once_a = _tablo_checksumlari(a_db)
    once_b = _tablo_checksumlari(b_db)
    assert not profil.baglam_ile(b_id, db.kullanici_al, "b_aday")

    profil.baglam_ile(
        b_id,
        classifier_v2.toplu_siniflandir_v2,
        ["b_aday_1", "b_aday_2"],
        mod="hizli",
        client=None,
    )

    assert set(gorulen_alanlar) == {b_id}
    assert profil.aktif_id() == profil.PROFIL1_ID
    assert _tablo_checksumlari(a_db) == once_a
    assert _tablo_checksumlari(b_db) != once_b

    for uname in ("b_aday_1", "b_aday_2"):
        assert profil.baglam_ile(b_id, db.kullanici_al, uname) is not None
        assert profil.baglam_ile(profil.PROFIL1_ID, db.kullanici_al, uname) is None


def test_network_intel_worker_baglami_b_ye_yazar(izole_profiller, monkeypatch):
    b = profil.olustur("B")
    b_id = b["id"]
    a_db = profil.dizin(profil.PROFIL1_ID) / "app.db"

    gorulen_alanlar: list[str] = []
    kilit = threading.Lock()

    def sahte_zenginlestir(client, username):
        with kilit:
            gorulen_alanlar.append(profil.aktif_id())
        db.kullanici_upsert({"username": username, "hesap_tipi": "gercek_kisi"})
        return {"username": username}

    monkeypatch.setattr(network_intel, "profil_zenginlestir", sahte_zenginlestir)
    monkeypatch.setattr(network_intel, "_sleep", lambda: None)

    zenginlestirici = network_intel.AgZenginlestirici()
    profil.aktif_yap(profil.PROFIL1_ID)
    once_a = _tablo_checksumlari(a_db)

    profil.baglam_ile(
        b_id,
        zenginlestirici._parti_isle,
        [object(), object()],
        ["ag_aday_1", "ag_aday_2"],
        set(),
    )

    assert set(gorulen_alanlar) == {b_id}
    assert _tablo_checksumlari(a_db) == once_a
    for uname in ("ag_aday_1", "ag_aday_2"):
        assert profil.baglam_ile(b_id, db.kullanici_al, uname) is not None
        assert profil.baglam_ile(profil.PROFIL1_ID, db.kullanici_al, uname) is None
