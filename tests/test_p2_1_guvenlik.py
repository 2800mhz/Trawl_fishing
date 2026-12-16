"""P2-1 testleri: yasakli cikarim promptu, guvenlik filtresi, semt/kisisel_not bayraklari."""

from __future__ import annotations

import json
from typing import Any

import config
import db
from modules import (
    bio_intel,
    bio_parser,
    classifier_v2,
    guvenlik_filtre,
    profil,
    vlm_analyzer,
)


def _izole_kur(monkeypatch, tmp_path):
    base = tmp_path / "p21"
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
    return token


def _kullanici_ekle(pid: str, username: str, **alanlar: Any) -> None:
    profil.baglam_ile(pid, db.kullanici_upsert, {"username": username, **alanlar})


def test_yasakli_prompt_tum_sistem_promptlarinda() -> None:
    assert config.YASAKLI_CIKARIM_PROMPT in vlm_analyzer.temel_system_sablonu()
    assert config.YASAKLI_CIKARIM_PROMPT in vlm_analyzer.derin_system_sablonu()
    assert config.YASAKLI_CIKARIM_PROMPT in classifier_v2.pass2_system_sablonu()
    assert config.YASAKLI_CIKARIM_PROMPT in classifier_v2.PASS2_SYSTEM_PROMPT
    assert config.YASAKLI_CIKARIM_PROMPT in classifier_v2.pass3_system_sablonu()
    assert config.YASAKLI_CIKARIM_PROMPT in classifier_v2.PASS3_SYSTEM_PROMPT
    # Rapor/kriter/derin cagrilari sistem_promptu_etkin ile zorunlu eki alir.
    for ham in (
        vlm_analyzer.RAPOR_SYSTEM_PROMPT,
        vlm_analyzer.KRITER_SYSTEM_PROMPT,
        vlm_analyzer.VARSAYILAN_PROMPTLAR["derin_system"],
    ):
        etkin = vlm_analyzer.sistem_promptu_etkin(ham)
        assert config.YASAKLI_CIKARIM_PROMPT in etkin
        assert config.ZORUNLU_SEMA_EKI in etkin
        assert etkin.count(config.ZORUNLU_SEMA_EKI) == 1
        assert etkin.count(config.YASAKLI_CIKARIM_PROMPT) == 1


def test_semt_kisisel_not_varsayilan_sablonda_yok_bayrakla_doner(monkeypatch) -> None:
    monkeypatch.setattr(config, "SEMT_CIKARIMI", False)
    monkeypatch.setattr(config, "KISISEL_NOT", False)
    assert '"semt"' not in classifier_v2.pass2_system_sablonu()
    assert '"kisisel_not"' not in classifier_v2.pass2_system_sablonu()
    assert '"kisisel_not"' not in classifier_v2.pass3_system_sablonu()
    assert '"kisisel_not"' not in vlm_analyzer.temel_system_sablonu()
    assert '"kisisel_not"' not in vlm_analyzer.derin_system_sablonu()

    monkeypatch.setattr(config, "SEMT_CIKARIMI", True)
    monkeypatch.setattr(config, "KISISEL_NOT", True)
    assert '"semt"' in classifier_v2.pass2_system_sablonu()
    assert '"kisisel_not"' in classifier_v2.pass2_system_sablonu()
    assert '"kisisel_not"' in classifier_v2.pass3_system_sablonu()
    assert '"kisisel_not"' in vlm_analyzer.temel_system_sablonu()
    assert '"kisisel_not"' in vlm_analyzer.derin_system_sablonu()


def test_filtre_yasakli_icerigi_temizler_sayac_ve_iceriksiz_log(monkeypatch) -> None:
    monkeypatch.setattr(config, "SEMT_CIKARIMI", True)
    monkeypatch.setattr(config, "KISISEL_NOT", True)
    guvenlik_filtre.sifirla()
    kayitlar: list[tuple[str, str, str]] = []
    monkeypatch.setattr(
        guvenlik_filtre.db,
        "log_yaz",
        lambda seviye, modul, mesaj: kayitlar.append((seviye, modul, mesaj)),
    )
    veri = {
        "ilgi_alanlari": ["kahve", "chp mitingi", "oyun gecesi"],
        "marka_ipuclari": ["nike", "maas bordrosu"],
        "mekan_tipleri": ["kafe", "kilise ziyareti"],
        "kisisel_not": "namaz duzeni guzel",
        "gerekce": "kanser teshisi var",
        "celiski_notu": "hirsizlik suphesi",
        "bio_analiz": "gay kulturunden bahsediyor",
        "konum": {"sehir": "istanbul", "semt": "kadikoy"},
    }
    temiz = guvenlik_filtre.filtrele(veri)
    assert "chp mitingi" not in temiz["ilgi_alanlari"]
    assert "oyun gecesi" in temiz["ilgi_alanlari"]
    assert "maas bordrosu" not in temiz["marka_ipuclari"]
    assert "kilise ziyareti" not in temiz["mekan_tipleri"]
    assert temiz["kisisel_not"] == ""
    assert temiz["gerekce"] == ""
    assert temiz["celiski_notu"] == ""
    assert temiz["bio_analiz"] == ""
    assert guvenlik_filtre.sayac() >= 7
    assert kayitlar
    for seviye, modul, mesaj in kayitlar:
        assert seviye == "UYARI"
        assert modul == "guvenlik_filtre"
        for hassas in (
            "chp mitingi",
            "maas bordrosu",
            "kilise ziyareti",
            "namaz duzeni guzel",
            "kanser teshisi var",
            "hirsizlik suphesi",
        ):
            assert hassas not in mesaj


def test_filtre_kelime_siniri_yanlis_eslesmez(monkeypatch) -> None:
    monkeypatch.setattr(config, "SEMT_CIKARIMI", True)
    monkeypatch.setattr(config, "KISISEL_NOT", True)
    guvenlik_filtre.sifirla()
    monkeypatch.setattr(guvenlik_filtre.db, "log_yaz", lambda *a, **kw: None)
    veri = {
        "ilgi_alanlari": ["oyun", "dinlenme", "paragraf yazimi", "kahve"],
        "kisisel_not": "oyun ve dinlenme gunlugu",
    }
    temiz = guvenlik_filtre.filtrele(veri)
    assert temiz["ilgi_alanlari"] == ["oyun", "dinlenme", "paragraf yazimi", "kahve"]
    assert temiz["kisisel_not"] == "oyun ve dinlenme gunlugu"
    assert guvenlik_filtre.sayac() == 0


def test_filtre_bayrak_kapaliysemt_kisisel_not_duser(monkeypatch) -> None:
    monkeypatch.setattr(config, "SEMT_CIKARIMI", False)
    monkeypatch.setattr(config, "KISISEL_NOT", False)
    monkeypatch.setattr(guvenlik_filtre.db, "log_yaz", lambda *a, **kw: None)
    veri = {
        "kisisel_not": "temiz not",
        "konum": {"sehir": "istanbul", "semt": "kadikoy", "guven": 0.5},
        "ilgi_alanlari": ["kahve"],
    }
    temiz = guvenlik_filtre.filtrele(veri)
    assert "kisisel_not" not in temiz
    assert "semt" not in temiz["konum"]
    assert temiz["konum"]["sehir"] == "istanbul"


def test_bio_dini_cikarim_kaldirildi() -> None:
    detay = bio_parser.parse_detayli("Bakara 2:255 elhamdülillah mezmur 23:1", external_url="")
    assert "dini_referanslar" not in detay
    assert not hasattr(bio_parser, "DINI_AYET_DESENI")
    assert not hasattr(bio_parser, "DINI_IFADE_DESENI")


def test_bio_intel_dini_bulgu_uretmez(monkeypatch) -> None:
    monkeypatch.setattr(bio_intel, "duckduckgo_ara", lambda *a, **kw: [{"baslik": "x"}])
    sonuc = bio_intel.varlik_arastir("Bakara 2:255 elhamdülillah", web_arastirma=True)
    assert "dini_referanslar" not in sonuc["varliklar"]
    assert "dini_bulgular" not in sonuc["arastirma"]


def test_rapor_sema_dini_alan_icermez() -> None:
    assert "kulturel_ve_inanc_sinyalleri" not in vlm_analyzer.RAPOR_SYSTEM_PROMPT
    assert "dini_referanslar" not in vlm_analyzer.RAPOR_SYSTEM_PROMPT
    assert "Kur'an" not in vlm_analyzer.RAPOR_SYSTEM_PROMPT
    assert "kulturel_sinyaller" in vlm_analyzer.RAPOR_SYSTEM_PROMPT


def test_miras_temizleme_eski_alanlari_atiyor() -> None:
    kirli = {
        "ozet_profil": "x",
        "kulturel_ve_inanc_sinyalleri": "eski",
        "bio_varliklar": {"dini_referanslar": ["a"], "okullar": []},
        "bio_arastirma": {"dini_bulgular": [{"referans": "a"}], "alinti_bulgular": []},
    }
    temiz = guvenlik_filtre.miras_hassas_temizle(kirli)
    assert "kulturel_ve_inanc_sinyalleri" not in temiz
    assert "dini_referanslar" not in temiz["bio_varliklar"]
    assert "dini_bulgular" not in temiz["bio_arastirma"]


def test_pass2_persistans_varsayilan_semt_kisisel_not_yok(monkeypatch, tmp_path) -> None:
    token = _izole_kur(monkeypatch, tmp_path)
    try:
        monkeypatch.setattr(config, "SEMT_CIKARIMI", False)
        monkeypatch.setattr(config, "KISISEL_NOT", False)
        _kullanici_ekle(profil.PROFIL1_ID, "p21_p2", full_name="Test", bio="")
        profil.baglam_ile(profil.PROFIL1_ID, vlm_analyzer.prompt_yukle)
        prompt_yolu = profil.prompts_yolu()
        onceki = prompt_yolu.read_bytes()

        def sahte_cagri(model, system_prompt, user_prompt, image_urls, **kwargs):
            assert config.YASAKLI_CIKARIM_PROMPT in system_prompt
            assert config.ZORUNLU_SEMA_EKI in system_prompt
            return {
                "output": json.dumps(
                    {
                        "hesap_tipi": "gercek_kisi",
                        "hesap_tipi_guven": 0.8,
                        "cinsiyet": "belirsiz",
                        "cinsiyet_guven": 0.1,
                        "yas_araligi": "belirsiz",
                        "yas_guven": 0.0,
                        "postlar_cinsiyet": "belirsiz",
                        "postlar_guven": 0.0,
                        "konum": {"sehir": "istanbul", "semt": "kadikoy", "guven": 0.5},
                        "ilgi_alanlari": ["kahve", "chp mitingi"],
                        "mekan_tipleri": [],
                        "marka_ipuclari": [],
                        "celiski_notu": "temiz",
                        "kisisel_not": "temiz not",
                    }
                )
            }

        monkeypatch.setattr(vlm_analyzer, "_fal_cagri_hesapli", sahte_cagri)
        monkeypatch.setattr(classifier_v2, "_sinyaller_topla", lambda *a, **kw: {})
        monkeypatch.setattr(
            classifier_v2.quality,
            "celiski_matrisi_hesapla",
            lambda s: {"celiski_skoru": 0.0, "celiski_var": False, "celiski_notu": ""},
        )
        monkeypatch.setattr(
            classifier_v2.quality,
            "bot_skoru_hesapla",
            lambda *a, **kw: {"bot_skoru": 0.0},
        )
        monkeypatch.setattr(classifier_v2.location_engine, "analiz_et", lambda *a, **kw: {})
        monkeypatch.setattr(classifier_v2.interpreter, "anlati_uret", lambda *a, **kw: {})
        sonuc = profil.baglam_ile(profil.PROFIL1_ID, classifier_v2.pass2_analiz, None, "p21_p2", model="m")
        kayit = profil.baglam_ile(profil.PROFIL1_ID, db.kullanici_al, "p21_p2")
        assert kayit is not None
        sakli = json.loads(kayit["post_gorsel_vlm"])
        assert "kisisel_not" not in sakli
        assert "semt" not in (sakli.get("konum") or {})
        assert "chp mitingi" not in (sakli.get("ilgi_alanlari") or [])
        assert (kayit.get("vlm_kisisel_not") or "") == ""
        assert "kisisel_not" not in sonuc or sonuc.get("kisisel_not") in (None, "")
        assert prompt_yolu.read_bytes() == onceki
    finally:
        profil._AKTIF.reset(token)


def test_pass2_bayrak_acikken_semt_kisisel_not_saklanir(monkeypatch, tmp_path) -> None:
    token = _izole_kur(monkeypatch, tmp_path)
    try:
        monkeypatch.setattr(config, "SEMT_CIKARIMI", True)
        monkeypatch.setattr(config, "KISISEL_NOT", True)

        def sahte_cagri(model, system_prompt, user_prompt, image_urls, **kwargs):
            assert '"semt"' in system_prompt
            assert '"kisisel_not"' in system_prompt
            return {
                "output": json.dumps(
                    {
                        "hesap_tipi": "gercek_kisi",
                        "hesap_tipi_guven": 0.8,
                        "cinsiyet": "belirsiz",
                        "cinsiyet_guven": 0.1,
                        "yas_araligi": "belirsiz",
                        "yas_guven": 0.0,
                        "postlar_cinsiyet": "belirsiz",
                        "postlar_guven": 0.0,
                        "konum": {"sehir": "istanbul", "semt": "kadikoy", "guven": 0.5},
                        "ilgi_alanlari": ["kahve"],
                        "mekan_tipleri": [],
                        "marka_ipuclari": [],
                        "celiski_notu": "temiz",
                        "kisisel_not": "temiz not",
                    }
                )
            }

        _kullanici_ekle(profil.PROFIL1_ID, "p21_p2acik", full_name="Test", bio="")
        monkeypatch.setattr(vlm_analyzer, "_fal_cagri_hesapli", sahte_cagri)
        monkeypatch.setattr(classifier_v2, "_sinyaller_topla", lambda *a, **kw: {})
        monkeypatch.setattr(
            classifier_v2.quality,
            "celiski_matrisi_hesapla",
            lambda s: {"celiski_skoru": 0.0, "celiski_var": False, "celiski_notu": ""},
        )
        monkeypatch.setattr(
            classifier_v2.quality,
            "bot_skoru_hesapla",
            lambda *a, **kw: {"bot_skoru": 0.0},
        )
        monkeypatch.setattr(classifier_v2.location_engine, "analiz_et", lambda *a, **kw: {})
        monkeypatch.setattr(classifier_v2.interpreter, "anlati_uret", lambda *a, **kw: {})
        profil.baglam_ile(profil.PROFIL1_ID, classifier_v2.pass2_analiz, None, "p21_p2acik", model="m")
        kayit = profil.baglam_ile(profil.PROFIL1_ID, db.kullanici_al, "p21_p2acik")
        assert kayit is not None
        sakli = json.loads(kayit["post_gorsel_vlm"])
        assert (sakli.get("konum") or {}).get("semt") == "kadikoy"
        assert kayit.get("vlm_kisisel_not") == "temiz not"
    finally:
        profil._AKTIF.reset(token)


def test_pass3_persistans_varsayilan_kisisel_not_yok(monkeypatch, tmp_path) -> None:
    token = _izole_kur(monkeypatch, tmp_path)
    try:
        monkeypatch.setattr(config, "KISISEL_NOT", False)
        _kullanici_ekle(
            profil.PROFIL1_ID,
            "p21_p3",
            full_name="Test",
            bio="",
            sinyal_json="{}",
            post_gorsel_vlm="{}",
            top_hashtagler="[]",
            dil_orani="{}",
        )

        def sahte_cagri(model, system_prompt, user_prompt, image_urls, **kwargs):
            assert config.YASAKLI_CIKARIM_PROMPT in system_prompt
            assert '"kisisel_not"' not in system_prompt
            return {
                "output": json.dumps(
                    {
                        "hesap_tipi": "gercek_kisi",
                        "hesap_tipi_guven": 0.7,
                        "cinsiyet": "belirsiz",
                        "cinsiyet_guven": 0.0,
                        "yas_araligi": "belirsiz",
                        "yas_guven": 0.0,
                        "cozulen_celiski": "temiz",
                        "gerekce": "maas bilgisi var",
                        "kisisel_not": "temiz not",
                    }
                )
            }

        monkeypatch.setattr(vlm_analyzer, "_fal_cagri_hesapli", sahte_cagri)
        monkeypatch.setattr(classifier_v2.location_engine, "analiz_et", lambda *a, **kw: {})
        monkeypatch.setattr(classifier_v2.interpreter, "anlati_uret", lambda *a, **kw: {})
        sonuc = profil.baglam_ile(profil.PROFIL1_ID, classifier_v2.pass3_uzman_analiz, None, "p21_p3", model="m")
        kayit = profil.baglam_ile(profil.PROFIL1_ID, db.kullanici_al, "p21_p3")
        assert kayit is not None
        assert (kayit.get("vlm_kisisel_not") or "") == ""
        assert "kisisel_not" not in sonuc
        assert kayit.get("siniflandirma_gerekcesi") == ""
    finally:
        profil._AKTIF.reset(token)


def test_temel_derin_prompt_dosya_degismez_ve_filtrelenir(monkeypatch, tmp_path) -> None:
    token = _izole_kur(monkeypatch, tmp_path)
    try:
        monkeypatch.setattr(config, "KISISEL_NOT", False)
        profil.baglam_ile(profil.PROFIL1_ID, vlm_analyzer.prompt_yukle)
        prompt_yolu = profil.prompts_yolu()
        onceki = prompt_yolu.read_bytes()

        yakalanan: dict[str, Any] = {}

        def sahte_cagri(model, system_prompt, user_prompt, image_urls, **kwargs):
            yakalanan["system_prompt"] = system_prompt
            return {
                "output": json.dumps(
                    {
                        "hesap_tipi": "gercek_kisi",
                        "hesap_tipi_guven": 0.8,
                        "pp_tipi": "tek_kisi_yuz",
                        "gerceklik_skoru": 0.8,
                        "cinsiyet": "belirsiz",
                        "cinsiyet_guven": 0.0,
                        "yas_araligi": "belirsiz",
                        "yas_guven": 0.0,
                        "siniflandirma_gerekcesi": "temiz",
                        "ilgi_alanlari": ["chp mitingi", "kahve"],
                        "hayat_tarzi": [],
                        "meslek_ipuclari": [],
                        "bio_analiz": "temiz",
                        "kisisel_not": "temiz not",
                    }
                ),
                "usage": {"input_tokens": 1, "output_tokens": 1},
            }

        monkeypatch.setattr(vlm_analyzer, "_fal_cagri_hesapli", sahte_cagri)
        monkeypatch.setattr(vlm_analyzer, "CONFIG_OVERRIDES_PATH", profil.dizin(profil.PROFIL1_ID) / "yok.json")
        sonuc = profil.baglam_ile(profil.PROFIL1_ID, vlm_analyzer.temel_analiz, None, "p21_temel", model="m", force=True)
        assert config.YASAKLI_CIKARIM_PROMPT in yakalanan["system_prompt"]
        assert config.ZORUNLU_SEMA_EKI in yakalanan["system_prompt"]
        assert "chp mitingi" not in sonuc.get("ilgi_alanlari", [])
        assert "kisisel_not" not in sonuc
        kayit = profil.baglam_ile(profil.PROFIL1_ID, db.kullanici_al, "p21_temel")
        assert kayit is not None
        assert (kayit.get("vlm_kisisel_not") is None) or (kayit.get("vlm_kisisel_not") == "")
        assert prompt_yolu.read_bytes() == onceki
    finally:
        profil._AKTIF.reset(token)
