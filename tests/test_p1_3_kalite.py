"""P1-3 testleri: SQL sinyal sayaçları, ground truth kalite metrikleri, kalibrasyon ve örnekleme."""

from __future__ import annotations

import json
from typing import Any

import pytest

import db
from modules import kalite_metrikleri, profil, quality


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


def test_sinyal_sayaclari_paydadan_erken_cikis_ve_bos_profili_haric_tutar(
    izole_profiller, monkeypatch
):
    pid = profil.PROFIL1_ID
    ts = "2026-01-02T10:00:00+00:00"
    _ekle(
        pid,
        "bos_erken",
        hesap_tipi="bos_profil",
        on_eleme=1,
        vlm_ts=ts,
        pass1_ts=ts,
        vlm_cinsiyet="kadin",
        vlm_cinsiyet_guven=0.9,
        celiski_skoru=0.9,
    )
    _ekle(
        pid,
        "bot_erken",
        hesap_tipi="bot_supheli",
        on_eleme=1,
        vlm_ts=ts,
        pass1_ts=ts,
        vlm_cinsiyet="kadin",
        vlm_cinsiyet_guven=0.9,
        bot_skoru=0.7,
        celiski_skoru=0.9,
    )
    _ekle(
        pid,
        "legacy_erken",
        hesap_tipi="bot_supheli",
        on_eleme=0,
        siniflandirma_gerekcesi="Ön eleme bot tespiti: eski",
        vlm_ts=ts,
        pass1_ts=ts,
        vlm_cinsiyet="kadin",
        vlm_cinsiyet_guven=0.9,
        bot_skoru=0.65,
        celiski_skoru=0.9,
    )
    _ekle(
        pid,
        "kisi_celiski",
        hesap_tipi="gercek_kisi",
        on_eleme=0,
        vlm_ts=ts,
        pass1_ts=ts,
        pass2_ts=ts,
        vlm_cinsiyet="kadin",
        vlm_cinsiyet_guven=0.8,
        celiski_skoru=0.30,
        bot_skoru=0.1,
    )
    _ekle(
        pid,
        "kisi_temiz",
        hesap_tipi="gercek_kisi",
        on_eleme=0,
        vlm_ts=ts,
        pass1_ts=ts,
        pass3_ts=ts,
        vlm_cinsiyet="erkek",
        vlm_cinsiyet_guven=0.9,
        celiski_skoru=0.0,
        bot_skoru=0.1,
    )
    _ekle(
        pid,
        "gt_kisi",
        hesap_tipi="gercek_kisi",
        on_eleme=0,
        vlm_ts=ts,
        pass1_ts=ts,
        vlm_cinsiyet="kadin",
        vlm_cinsiyet_guven=0.9,
        celiski_skoru=0.0,
        bot_skoru=0.0,
        manuel_ts=ts,
        manuel_etiket="kadin",
        manuel_hesap_tipi="gercek_kisi",
    )
    _ekle(pid, "etiketsiz")

    sayaclar = profil.baglam_ile(pid, db.sinyal_sayaclari)
    assert sayaclar["toplam_kullanici"] == 7
    assert sayaclar["siniflandirilan"] == 6
    assert sayaclar["degerlendirilen"] == 3
    assert sayaclar["celiskili_sayisi"] == 1
    assert sayaclar["bot_sayisi"] == 2
    assert sayaclar["bos_profil_sayisi"] == 1
    assert sayaclar["pass1"] == 6
    assert sayaclar["pass2"] == 1
    assert sayaclar["pass3"] == 1
    assert sayaclar["ground_truth_sayisi"] == 1
    # İnceleme kuyruğu erken çıkışları dışlamaz: 3 erken kayıt + 1 çelişkili gerçek kişi.
    assert sayaclar["inceleme_kuyrugu"] == 4

    def _patla(*args, **kwargs):
        raise AssertionError("sinyal_saglik_ozeti tam tabloyu belleğe çekmemeli")

    monkeypatch.setattr(db, "kullanici_listele", _patla)
    monkeypatch.setattr(db, "ground_truth_listele", _patla)
    ozet = profil.baglam_ile(pid, quality.sinyal_saglik_ozeti)
    assert ozet["celiski_orani"] == pytest.approx(round(1 / 3, 3))
    assert ozet["degerlendirilen"] == 3


def test_ground_truth_kaydet_model_tahminlerini_ezmez(izole_profiller):
    pid = profil.PROFIL1_ID
    _ekle(
        pid,
        "gt_koruma",
        hesap_tipi="gercek_kisi",
        vlm_cinsiyet="kadin",
        vlm_cinsiyet_guven=0.85,
        hesap_tipi_guven=0.80,
        bot_alt_sinyaller=json.dumps({"bot_etiket": "gercek_kisi"}),
        bot_skoru=0.1,
    )

    profil.baglam_ile(pid, db.ground_truth_kaydet, "gt_koruma", "erkek", "bot_supheli", "inceleme")

    kayit = _kullanici(pid, "gt_koruma")
    assert kayit is not None
    assert kayit["hesap_tipi"] == "gercek_kisi"
    assert kayit["vlm_cinsiyet"] == "kadin"
    assert kayit["vlm_cinsiyet_guven"] == pytest.approx(0.85)
    assert kayit["hesap_tipi_guven"] == pytest.approx(0.80)
    assert kayit["manuel_hesap_tipi"] == "bot_supheli"
    assert kayit["manuel_etiket"] == "erkek"
    assert kayit["manuel_not"] == "inceleme"
    assert kayit["manuel_ts"]
    assert kayit["uzman_onay"] == 1


def _gt_satiri(
    username: str,
    *,
    tahmin_tip: str,
    gt_tip: str,
    tahmin_cinsiyet: str,
    gt_cinsiyet: str,
    guven: float = 0.9,
    tip_guven: float = 0.8,
    bot_etiket: str | None = None,
    prompt_hash: str | None = None,
) -> dict[str, Any]:
    bot_veri = {"bot_etiket": bot_etiket if bot_etiket is not None else tahmin_tip}
    return {
        "username": username,
        "hesap_tipi": tahmin_tip,
        "hesap_tipi_guven": tip_guven,
        "vlm_cinsiyet": tahmin_cinsiyet,
        "vlm_cinsiyet_guven": guven,
        "bot_alt_sinyaller": json.dumps(bot_veri),
        "manuel_hesap_tipi": gt_tip,
        "manuel_etiket": gt_cinsiyet,
        "prompt_hash": prompt_hash,
    }


def test_kalite_metrikleri_bot_karisiklik_ve_dogruluk():
    satirlar = [
        _gt_satiri(
            "b1",
            tahmin_tip="bot_supheli",
            gt_tip="bot_supheli",
            tahmin_cinsiyet="belirsiz",
            gt_cinsiyet="belirsiz",
        ),
        _gt_satiri(
            "b2",
            tahmin_tip="bot_supheli",
            gt_tip="bot_supheli",
            tahmin_cinsiyet="belirsiz",
            gt_cinsiyet="belirsiz",
        ),
        _gt_satiri(
            "fp",
            tahmin_tip="bot_supheli",
            gt_tip="gercek_kisi",
            tahmin_cinsiyet="kadin",
            gt_cinsiyet="kadin",
        ),
        _gt_satiri(
            "fn",
            tahmin_tip="gercek_kisi",
            gt_tip="bot_supheli",
            tahmin_cinsiyet="erkek",
            gt_cinsiyet="kadin",
        ),
        _gt_satiri(
            "tn",
            tahmin_tip="gercek_kisi",
            gt_tip="gercek_kisi",
            tahmin_cinsiyet="erkek",
            gt_cinsiyet="erkek",
        ),
        {"username": "etiketsiz", "hesap_tipi": "kadin", "manuel_hesap_tipi": "", "manuel_etiket": ""},
    ]

    sonuc = kalite_metrikleri.hesapla(satirlar)
    assert sonuc["toplam_gt"] == 5

    bot = sonuc["bot_on_eleme"]
    assert (bot["tp"], bot["fp"], bot["fn"], bot["tn"]) == (2, 1, 1, 1)
    assert bot["precision"] == pytest.approx(0.667)
    assert bot["recall"] == pytest.approx(0.667)
    assert bot["f1"] == pytest.approx(0.667)
    assert bot["destek"] == {"bot": 3, "bot_olmayan": 2}
    assert bot["karmasiklik"]["bot_supheli"]["bot_supheli"] == 2
    assert bot["karmasiklik"]["bot_supheli"]["gercek_kisi"] == 1
    assert bot["karmasiklik"]["gercek_kisi"]["bot_supheli"] == 1
    assert bot["karmasiklik"]["gercek_kisi"]["gercek_kisi"] == 1

    assert sonuc["cinsiyet"]["toplam"] == 5
    assert sonuc["cinsiyet"]["dogruluk"] == pytest.approx(0.8)
    assert sonuc["hesap_tipi"]["toplam"] == 5
    assert sonuc["hesap_tipi"]["dogruluk"] == pytest.approx(0.6)


def test_kalite_metrikleri_prompt_hash_gruplarina_ayrilir():
    satirlar = [
        _gt_satiri(
            "a1",
            tahmin_tip="gercek_kisi",
            gt_tip="gercek_kisi",
            tahmin_cinsiyet="kadin",
            gt_cinsiyet="kadin",
            prompt_hash="hash_A",
        ),
        _gt_satiri(
            "a2",
            tahmin_tip="gercek_kisi",
            gt_tip="gercek_kisi",
            tahmin_cinsiyet="kadin",
            gt_cinsiyet="kadin",
            prompt_hash="hash_A",
        ),
        _gt_satiri(
            "b1",
            tahmin_tip="bot_supheli",
            gt_tip="gercek_kisi",
            tahmin_cinsiyet="erkek",
            gt_cinsiyet="kadin",
            prompt_hash="hash_B",
        ),
        _gt_satiri(
            "b2",
            tahmin_tip="gercek_kisi",
            gt_tip="bot_supheli",
            tahmin_cinsiyet="erkek",
            gt_cinsiyet="erkek",
            prompt_hash="hash_B",
        ),
        _gt_satiri(
            "eski",
            tahmin_tip="gercek_kisi",
            gt_tip="gercek_kisi",
            tahmin_cinsiyet="kadin",
            gt_cinsiyet="kadin",
            prompt_hash=None,
        ),
    ]

    sonuc = kalite_metrikleri.hesapla(satirlar)
    assert sonuc["toplam_gt"] == 5
    assert set(sonuc["prompt_gruplari"]) == {
        "hash_A",
        "hash_B",
        kalite_metrikleri.PROMPT_HASH_YOK,
    }
    # Birden fazla prompt grubu varken üst düzeyde birleşik metrik üretilmez.
    assert "bot_on_eleme" not in sonuc
    assert "cinsiyet" not in sonuc

    grup_a = sonuc["prompt_gruplari"]["hash_A"]
    assert grup_a["prompt_hash"] == "hash_A"
    assert grup_a["toplam_gt"] == 2
    assert grup_a["cinsiyet"]["dogruluk"] == 1.0
    assert grup_a["bot_on_eleme"]["tn"] == 2
    assert grup_a["bot_on_eleme"]["tp"] == 0

    grup_b = sonuc["prompt_gruplari"]["hash_B"]
    assert grup_b["toplam_gt"] == 2
    assert grup_b["cinsiyet"]["dogruluk"] == 0.5
    assert grup_b["bot_on_eleme"]["precision"] == 0.0
    assert grup_b["bot_on_eleme"]["recall"] == 0.0
    assert (grup_b["bot_on_eleme"]["fp"], grup_b["bot_on_eleme"]["fn"]) == (1, 1)

    eski = sonuc["prompt_gruplari"][kalite_metrikleri.PROMPT_HASH_YOK]
    assert eski["prompt_hash"] == ""
    assert eski["toplam_gt"] == 1


def test_kalite_metrikleri_tek_prompt_grubunda_ust_duzey_alanlari_korur():
    satirlar = [
        _gt_satiri(
            "tek",
            tahmin_tip="gercek_kisi",
            gt_tip="gercek_kisi",
            tahmin_cinsiyet="kadin",
            gt_cinsiyet="kadin",
            prompt_hash="hash_TEK",
        )
    ]
    sonuc = kalite_metrikleri.hesapla(satirlar)
    assert list(sonuc["prompt_gruplari"]) == ["hash_TEK"]
    assert sonuc["bot_on_eleme"]["tn"] == 1
    assert sonuc["cinsiyet"]["dogruluk"] == 1.0


def test_kalite_metrikleri_veritabaninda_prompt_hash_gruplarini_ayirir(izole_profiller):
    pid = profil.PROFIL1_ID
    for uname, phash, tahmin, gt in [
        ("gt_a", "hash_A", "kadin", "kadin"),
        ("gt_b1", "hash_B", "erkek", "kadin"),
        ("gt_b2", "hash_B", "kadin", "kadin"),
    ]:
        _ekle(
            pid,
            uname,
            hesap_tipi="gercek_kisi",
            hesap_tipi_guven=0.9,
            vlm_cinsiyet=tahmin,
            vlm_cinsiyet_guven=0.9,
            bot_alt_sinyaller=json.dumps({"bot_etiket": "gercek_kisi"}),
            prompt_hash=phash,
        )
        profil.baglam_ile(pid, db.ground_truth_kaydet, uname, gt, "gercek_kisi", "")

    sonuc = profil.baglam_ile(pid, kalite_metrikleri.hesapla)
    assert sonuc["toplam_gt"] == 3
    assert sonuc["prompt_gruplari"]["hash_A"]["cinsiyet"]["dogruluk"] == 1.0
    assert sonuc["prompt_gruplari"]["hash_B"]["cinsiyet"]["dogruluk"] == 0.5
    assert "cinsiyet" not in sonuc


def test_bot_etiketi_alt_sinyal_yoksa_hesap_tipinden_turetilir():
    assert kalite_metrikleri._bot_etiketi({"hesap_tipi": "bot_supheli"}) == "bot_supheli"
    assert (
        kalite_metrikleri._bot_etiketi({"hesap_tipi": "bos_profil", "bot_alt_sinyaller": "bozuk"})
        == "bos_profil"
    )
    assert (
        kalite_metrikleri._bot_etiketi(
            {"hesap_tipi": "gercek_kisi", "bot_alt_sinyaller": {"bot_etiket": "bot_supheli"}}
        )
        == "bot_supheli"
    )


def test_kalibrasyon_kovalari_ece_ve_yetersiz_ornek_uyarisi():
    satirlar: list[dict[str, Any]] = []

    def _ekle_kova(adet: int, guven: float, dogru_adet: int) -> None:
        for i in range(adet):
            dogru = i < dogru_adet
            satirlar.append(
                {
                    "vlm_cinsiyet_guven": guven,
                    "vlm_cinsiyet": "kadin" if dogru else "erkek",
                    "manuel_etiket": "kadin",
                }
            )

    _ekle_kova(10, 0.2, 2)  # 0.20 doğruluk -> |0.20-0.20| = 0
    _ekle_kova(40, 0.6, 24)  # 0.60 doğruluk -> 0
    _ekle_kova(30, 0.8, 27)  # 0.90 doğruluk -> |0.90-0.80| = 0.10
    _ekle_kova(20, 0.9, 18)  # 0.90 doğruluk -> 0

    kal = kalite_metrikleri.kalibrasyon_hesapla(satirlar)
    assert kal["toplam"] == 100
    assert kal["ece"] == pytest.approx(0.03)

    kovalar = kal["kovalar"]
    assert [k["etiket"] for k in kovalar] == ["0.00-0.50", "0.50-0.70", "0.70-0.85", "0.85-1.00"]
    assert [k["n"] for k in kovalar] == [10, 40, 30, 20]
    assert kovalar[0]["ortalama_guven"] == pytest.approx(0.2)
    assert kovalar[0]["gozlenen_dogruluk"] == pytest.approx(0.2)
    assert kovalar[2]["ortalama_guven"] == pytest.approx(0.8)
    assert kovalar[2]["gozlenen_dogruluk"] == pytest.approx(0.9)
    assert kovalar[0]["yetersiz_ornek"] is True
    assert "Yetersiz örnek" in kovalar[0]["uyari"]
    assert kovalar[1]["yetersiz_ornek"] is False
    assert kovalar[1]["uyari"] == ""
    assert kovalar[2]["yetersiz_ornek"] is False


def test_kalibrasyon_kova_sinirlari_ve_bos_veri():
    sinir_satirlari = [
        {"vlm_cinsiyet_guven": 0.0, "vlm_cinsiyet": "kadin", "manuel_etiket": "kadin"},
        {"vlm_cinsiyet_guven": 0.5, "vlm_cinsiyet": "kadin", "manuel_etiket": "kadin"},
        {"vlm_cinsiyet_guven": 0.7, "vlm_cinsiyet": "kadin", "manuel_etiket": "erkek"},
        {"vlm_cinsiyet_guven": 1.0, "vlm_cinsiyet": "erkek", "manuel_etiket": "erkek"},
    ]
    kal = kalite_metrikleri.kalibrasyon_hesapla(sinir_satirlari)
    assert [k["n"] for k in kal["kovalar"]] == [1, 1, 1, 1]
    assert [k["gozlenen_dogruluk"] for k in kal["kovalar"]] == [1.0, 1.0, 0.0, 1.0]
    assert kal["toplam"] == 4

    bos = kalite_metrikleri.kalibrasyon_hesapla([])
    assert bos["toplam"] == 0
    assert bos["ece"] == 0.0
    assert all(k["n"] == 0 and k["yetersiz_ornek"] is False for k in bos["kovalar"])


def test_kalite_metrikleri_aktif_calisma_alanindaki_ground_truth_u_okur(izole_profiller):
    pid = profil.PROFIL1_ID
    _ekle(
        pid,
        "gt_dogru",
        hesap_tipi="gercek_kisi",
        hesap_tipi_guven=0.9,
        vlm_cinsiyet="kadin",
        vlm_cinsiyet_guven=0.9,
        bot_alt_sinyaller=json.dumps({"bot_etiket": "gercek_kisi"}),
    )
    profil.baglam_ile(pid, db.ground_truth_kaydet, "gt_dogru", "kadin", "gercek_kisi", "")
    _ekle(
        pid,
        "gt_yanlis",
        hesap_tipi="bot_supheli",
        hesap_tipi_guven=0.6,
        vlm_cinsiyet="erkek",
        vlm_cinsiyet_guven=0.4,
        bot_alt_sinyaller=json.dumps({"bot_etiket": "bot_supheli"}),
    )
    profil.baglam_ile(pid, db.ground_truth_kaydet, "gt_yanlis", "kadin", "gercek_kisi", "")
    _ekle(pid, "etiketlenmemis", hesap_tipi="gercek_kisi", vlm_cinsiyet="kadin")

    sonuc = profil.baglam_ile(pid, kalite_metrikleri.hesapla)
    assert sonuc["toplam_gt"] == 2
    bot = sonuc["bot_on_eleme"]
    assert (bot["tp"], bot["fp"], bot["fn"], bot["tn"]) == (0, 1, 0, 1)
    assert bot["precision"] == 0.0
    assert bot["recall"] == 0.0
    assert bot["f1"] == 0.0
    assert sonuc["cinsiyet"]["dogruluk"] == pytest.approx(0.5)
    assert sonuc["hesap_tipi"]["dogruluk"] == pytest.approx(0.5)
    assert sonuc["kalibrasyon"]["toplam"] == 2
    assert sonuc["hesap_tipi_kalibrasyon"]["toplam"] == 2


def test_bot_oneleme_ornekleri_uygun_ve_rastgele_kayitlar_doner(izole_profiller):
    pid = profil.PROFIL1_ID
    ts = "2026-01-02T10:00:00+00:00"
    beklenen: set[str] = set()
    for i in range(30):
        ad = f"bot_erken_{i}"
        beklenen.add(ad)
        _ekle(pid, ad, hesap_tipi="bot_supheli", on_eleme=1, bot_skoru=0.7)
    for i in range(10):
        ad = f"bot_legacy_{i}"
        beklenen.add(ad)
        _ekle(
            pid,
            ad,
            hesap_tipi="bot_supheli",
            on_eleme=0,
            siniflandirma_gerekcesi="Ön eleme bot tespiti: eski",
            bot_skoru=0.65,
        )
    for i in range(5):
        _ekle(pid, f"kisi_{i}", hesap_tipi="gercek_kisi", on_eleme=0, bot_skoru=0.1)
    for i in range(3):
        _ekle(
            pid,
            f"bot_etiketli_{i}",
            hesap_tipi="bot_supheli",
            on_eleme=1,
            bot_skoru=0.8,
            manuel_ts=ts,
            manuel_hesap_tipi="bot_supheli",
            manuel_etiket="belirsiz",
        )
    for i in range(2):
        _ekle(pid, f"bos_{i}", hesap_tipi="bos_profil", on_eleme=1, bot_skoru=0.0)

    hepsi = profil.baglam_ile(pid, db.bot_oneleme_ornekleri, 100)
    assert {k["username"] for k in hepsi} == beklenen
    assert all(k["hesap_tipi"] == "bot_supheli" for k in hepsi)
    assert all(not k.get("manuel_ts") for k in hepsi)

    ornek = profil.baglam_ile(pid, db.bot_oneleme_ornekleri, 25)
    assert len(ornek) == 25
    assert {k["username"] for k in ornek}.issubset(beklenen)


def test_guven_etiketi_docstringi_esiklenmis_der():
    assert "Eşiklenmiş" in (quality.guven_etiketi.__doc__ or "")
