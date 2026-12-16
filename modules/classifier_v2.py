"""3 geçişli (Pass 1/2/3) çoklu-sinyal sınıflandırma ve cross-modal füzyon motoru (v2)."""

from __future__ import annotations

import copy
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

import config
import db
from config import (
    CELISKI_ESIK,
    FAL_MODEL_KALITE,
    FAL_PARALEL_WORKER,
    GUNLUK_TOKEN_LIMIT,
    PASS3_GIRDI_LIMIT,
    YASAKLI_CIKARIM_PROMPT,
)
from modules import (
    bio_parser,
    guvenlik_filtre,
    ig_throttle,
    interpreter,
    location_engine,
    profil,
    quality,
    vlm_analyzer,
)


def pass2_system_sablonu() -> str:
    """Bayraklara göre Pass 2 promptu (`SEMT_CIKARIMI`/`KISISEL_NOT` kapalıyken ilgili alanlar yok)."""

    semt_satiri = '\n    "semt": "semt veya belirsiz",' if getattr(config, "SEMT_CIKARIMI", False) else ""
    kisisel_satiri = ',\n  "kisisel_not": "..."' if getattr(config, "KISISEL_NOT", False) else ""
    return f"""Sen bir OSINT analistisin. Sana profil fotoğrafı + bio + kullanıcının son paylaşım görselleri ve caption'ları verilecek. ÇOK KATMANLI analiz yap.

Her sinyali AYRI değerlendir, sonra sentezle:
- PP'deki kişi/nesne nedir?
- Postlardaki kişi/stil/mekan PP ile tutarlı mı?
- Postlardaki mekanlar neresi? (landmark, tabela, doğa, şehir ipucu)
- Cinsiyet ve hesap tipi sinyalleri tutarlı mı? Çelişki var mı?

Kurallar:
- {YASAKLI_CIKARIM_PROMPT}

Sadece geçerli JSON döndür:
{{
  "hesap_tipi": "gercek_kisi | isletme_marka | tema_sayfasi | bot_supheli | bos_profil | belirsiz",
  "hesap_tipi_guven": 0.0,
  "cinsiyet": "kadin | erkek | belirsiz",
  "cinsiyet_guven": 0.0,
  "postlar_cinsiyet": "kadin | erkek | belirsiz",
  "postlar_guven": 0.0,
  "yas_araligi": "18-24 | 25-30 | 31-40 | 40+ | belirsiz",
  "yas_guven": 0.0,
  "konum": {{
    "sehir": "sehir_adi veya belirsiz",{semt_satiri}
    "guven": 0.0,
    "kaynaklar": ["post_gorsel", "caption"]
  }},
  "ilgi_alanlari": ["..."],
  "mekan_tipleri": ["..."],
  "marka_ipuclari": ["..."],
  "stok_foto_suphesi": false,
  "celiski_notu": "..."{kisisel_satiri}
}}"""


def pass3_system_sablonu() -> str:
    """Bayraklara göre Pass 3 promptu (`KISISEL_NOT` kapalıyken `kisisel_not` yok)."""

    kisisel_satiri = ',\n  "kisisel_not": "..."' if getattr(config, "KISISEL_NOT", False) else ""
    return f"""Sen deneyimli bir OSINT dedektifisin. Sana çelişkili veya belirsiz bir profil için TÜM sinyaller verilecek:
bio, PP çıkarımları, post görselleri çıkarımları, hashtag analizi, network özeti, aktif saatler, dil ve 7 katmanlı konum çıktısı.

Kurallar:
- Her sinyalin güvenilirliğini ayrı değerlendir.
- Çelişkiyi çöz: hangi sinyal daha ağır basar ve neden?
- Gözlem ile çıkarımı AYIR.
- {YASAKLI_CIKARIM_PROMPT}
- Emin değilsen "belirsiz" de, zorlama.

Sadece geçerli JSON döndür:
{{
  "hesap_tipi": "gercek_kisi | isletme_marka | tema_sayfasi | bot_supheli | bos_profil | belirsiz",
  "hesap_tipi_guven": 0.0,
  "cinsiyet": "kadin | erkek | belirsiz",
  "cinsiyet_guven": 0.0,
  "yas_araligi": "18-24 | 25-30 | 31-40 | 40+ | belirsiz",
  "yas_guven": 0.0,
  "cozulen_celiski": "...",
  "gerekce": "..."{kisisel_satiri}
}}"""


PASS2_SYSTEM_PROMPT = pass2_system_sablonu()
PASS3_SYSTEM_PROMPT = pass3_system_sablonu()


def _guven_float(deger: Any) -> float:
    try:
        return round(max(0.0, min(1.0, float(deger if deger is not None else 0.0))), 3)
    except (TypeError, ValueError):
        return 0.0


def butce_tahmini(kullanici_sayisi: int, mod: str = "dengeli") -> dict[str, Any]:
    """Seçilen kalite moduna göre tahmini token ve günlük bütçe yüzdesini döner.

    Aktif alanın `api_kullanim` logunda son 14 güne ait veri varsa ortalama token
    ve gözlenen Pass 2/3 geçiş oranları kullanılır; veri yoksa sabitler fallback'tir.
    """

    n = max(0, int(kullanici_sayisi))
    ort_p1 = db.ortalama_token("temel", gun=14)
    if ort_p1 is None:
        ort_p1 = db.ortalama_token("pass1", gun=14)
    ort_p2 = db.ortalama_token("pass2", gun=14)
    ort_p3 = db.ortalama_token("pass3", gun=14)

    if ort_p1 is None and ort_p2 is None and ort_p3 is None:
        birim = 1500 if mod == "hizli" else (5000 if mod == "derin" else 3500)
        kaynak = "varsayilan"
    else:
        p1_birim = ort_p1 if ort_p1 is not None else 1500
        p2_birim = ort_p2 if ort_p2 is not None else 3500
        p3_birim = ort_p3 if ort_p3 is not None else 5000
        oranlar = db.pass_oranlari()
        p2_oran = oranlar["pass2_oran"]
        p3_oran = oranlar["pass3_oran"]
        if mod == "hizli":
            birim = p1_birim
        elif mod == "derin":
            birim = int(round(p1_birim + p2_oran * p2_birim + p3_oran * p3_birim))
        else:
            birim = int(round(p1_birim + p2_oran * p2_birim))
        kaynak = "log_ortalamasi"

    toplam = n * birim
    yuzde = round((toplam / max(1, GUNLUK_TOKEN_LIMIT)) * 100, 1)
    return {
        "mod": mod,
        "kullanici": n,
        "birim_token": birim,
        "tahmini_token": toplam,
        "gunluk_yuzde": yuzde,
        "kaynak": kaynak,
    }


def _sinyaller_topla(kullanici: dict[str, Any], post_cinsiyet: str = "belirsiz", post_guven: float = 0.0) -> dict[str, dict[str, Any]]:
    isim_sig = bio_parser.isim_sinyali(kullanici.get("full_name"), kullanici.get("username"))
    pp_cinsiyet = kullanici.get("vlm_cinsiyet") or "belirsiz"
    if pp_cinsiyet == "belirsiz" and kullanici.get("vlm_cinsiyet_ham") in ("kadin", "erkek"):
        pp_cinsiyet = kullanici["vlm_cinsiyet_ham"]
    pp_guven = float(kullanici.get("vlm_cinsiyet_guven") or 0.0)

    # Network cinsiyet oranı (tek toplu IN sorgusuyla)
    net_cins = "belirsiz"
    net_guven = 0.0
    following = db.network_listele(kullanici["username"], "following")
    takip_isimleri = [n.get("follows_username") or "" for n in following[:50] if n.get("follows_username")]
    cinsiyet_haritasi = db.kullanicilar_cinsiyet_toplu(takip_isimleri)
    c_sayac = {"kadin": 0, "erkek": 0}
    for uname in takip_isimleri:
        cins = cinsiyet_haritasi.get(vlm_analyzer._temiz_username(uname))
        if cins in c_sayac:
            c_sayac[cins] += 1
    toplam_net = c_sayac["kadin"] + c_sayac["erkek"]
    if toplam_net >= 5:
        if c_sayac["kadin"] / toplam_net >= 0.70:
            net_cins, net_guven = "kadin", 0.60
        elif c_sayac["erkek"] / toplam_net >= 0.70:
            net_cins, net_guven = "erkek", 0.60

    return {
        "isim": {
            "cinsiyet": isim_sig["isim_cinsiyet"],
            "guven": float(isim_sig.get("isim_guven") or 0.0),
            "bagimsiz": True,
        },
        "pp": {"cinsiyet": pp_cinsiyet, "guven": pp_guven, "bagimsiz": False},
        "bio": {
            "cinsiyet": "belirsiz",
            "guven": 0.50 if (kullanici.get("bio") or "").strip() else 0.0,
            "bagimsiz": True,
        },
        "postlar": {"cinsiyet": post_cinsiyet, "guven": post_guven, "bagimsiz": True},
        "network": {"cinsiyet": net_cins, "guven": net_guven, "bagimsiz": True},
    }


def pass1_analiz(client: Any | None, username: str, model: str | None = None) -> dict[str, Any]:
    """PASS 1: Önce bot/boş profil ön elemesi (VLM harcamadan), değilse hızlı sınıflandırma."""

    temiz_user = vlm_analyzer._temiz_username(username)
    kullanici = vlm_analyzer._kullanici_meta_al(client, temiz_user)
    meta_cekildi = quality.profil_meta_cekildi(kullanici)

    # Ön elemede gönderiler bu hesap için bilinmiyor: postlar=None (unknown ≠ kanıt).
    bot_bilgi = quality.bot_skoru_hesapla(kullanici, postlar=None, meta_cekildi=meta_cekildi)
    if bot_bilgi.get("bot_etiket") == "bos_profil":
        now = db.utc_simdi()
        db.kullanici_upsert(
            {
                "username": temiz_user,
                "hesap_tipi": "bos_profil",
                "hesap_tipi_guven": 0.0,
                "gerceklik_skoru": 0.0,
                "vlm_cinsiyet": "belirsiz",
                "vlm_cinsiyet_guven": 0.0,
                "bot_skoru": bot_bilgi["bot_skoru"],
                "bot_alt_sinyaller": json.dumps(bot_bilgi, ensure_ascii=False),
                "siniflandirma_gerekcesi": "Ön eleme boş profil: "
                + ("; ".join(bot_bilgi["nedenler"]) or "profil bilgisi yok"),
                "pass1_ts": now,
                "vlm_ts": now,
                "on_eleme": 1,
            }
        )
        location_engine.analiz_et(temiz_user, kaydet=True)
        return {
            "username": temiz_user,
            "pass": 1,
            "hesap_tipi": "bos_profil",
            "erken_bos_profil_cikis": True,
            **bot_bilgi,
        }
    if bot_bilgi.get("bot_etiket") == "bot_supheli":
        now = db.utc_simdi()
        db.kullanici_upsert(
            {
                "username": temiz_user,
                "hesap_tipi": "bot_supheli",
                "hesap_tipi_guven": round(float(bot_bilgi["bot_skoru"]), 3),
                "gerceklik_skoru": round(1.0 - bot_bilgi["bot_skoru"], 3),
                "vlm_cinsiyet": "belirsiz",
                "vlm_cinsiyet_guven": 0.0,
                "bot_skoru": bot_bilgi["bot_skoru"],
                "bot_alt_sinyaller": json.dumps(bot_bilgi, ensure_ascii=False),
                "siniflandirma_gerekcesi": "Ön eleme bot tespiti: " + "; ".join(bot_bilgi["nedenler"]),
                "pass1_ts": now,
                "vlm_ts": now,
                "on_eleme": 1,
            }
        )
        location_engine.analiz_et(temiz_user, kaydet=True)
        return {
            "username": temiz_user,
            "pass": 1,
            "hesap_tipi": "bot_supheli",
            "erken_bot_cikis": True,
            **bot_bilgi,
        }

    sonuc = vlm_analyzer.temel_analiz(client, temiz_user, model=model, force=False) or {}
    guncel_k = db.kullanici_al(temiz_user) or kullanici
    bot_bilgi = quality.bot_skoru_hesapla(
        guncel_k,
        postlar=None,
        pp_tipi=guncel_k.get("pp_tipi"),
        meta_cekildi=meta_cekildi or quality.profil_meta_cekildi(guncel_k),
    )
    sinyaller = _sinyaller_topla(guncel_k)
    celiski = quality.celiski_matrisi_hesapla(sinyaller)

    hesap_tipi = sonuc.get("hesap_tipi")
    if hesap_tipi is None:
        hesap_tipi = guncel_k.get("hesap_tipi")
    hesap_tipi = hesap_tipi or "belirsiz"
    hesap_tipi_guven_ham = sonuc.get("hesap_tipi_guven")
    if hesap_tipi_guven_ham is None:
        hesap_tipi_guven_ham = guncel_k.get("hesap_tipi_guven")
    hesap_tipi_guven = _guven_float(hesap_tipi_guven_ham)

    guncelleme: dict[str, Any] = {
        "username": temiz_user,
        "hesap_tipi": hesap_tipi,
        "hesap_tipi_guven": hesap_tipi_guven,
        "pass1_ts": db.utc_simdi(),
        "sinyal_json": json.dumps(sinyaller, ensure_ascii=False),
        "celiski_skoru": celiski["celiski_skoru"],
        "celiski_notu": celiski["celiski_notu"],
        "bot_skoru": bot_bilgi["bot_skoru"],
        "bot_alt_sinyaller": json.dumps(bot_bilgi, ensure_ascii=False),
        "on_eleme": 0,
    }
    if celiski["celiski_var"]:
        ham_cinsiyet = guncel_k.get("vlm_cinsiyet")
        if ham_cinsiyet in (None, "", "belirsiz"):
            ham_cinsiyet = sonuc.get("cinsiyet")
        if ham_cinsiyet in (None, "", "belirsiz"):
            ham_cinsiyet = guncel_k.get("vlm_cinsiyet_ham") or "belirsiz"
        guncelleme["vlm_cinsiyet_ham"] = ham_cinsiyet
        guncelleme["vlm_cinsiyet"] = "belirsiz"
        guncelleme["vlm_cinsiyet_guven"] = round(min(float(guncel_k.get("vlm_cinsiyet_guven") or 0), 0.45), 3)
    db.kullanici_upsert(guncelleme)
    location_engine.analiz_et(temiz_user, kaydet=True)

    if guncelleme.get("vlm_cinsiyet") is not None:
        cinsiyet = guncelleme["vlm_cinsiyet"]
    else:
        cinsiyet = sonuc.get("cinsiyet")
    if guncelleme.get("vlm_cinsiyet_guven") is not None:
        guven = guncelleme["vlm_cinsiyet_guven"]
    else:
        guven = sonuc.get("cinsiyet_guven")
    return {
        "username": temiz_user,
        "pass": 1,
        "cinsiyet": cinsiyet,
        "guven": guven,
        "hesap_tipi": hesap_tipi,
        "hesap_tipi_guven": hesap_tipi_guven,
        "celiski_skoru": celiski["celiski_skoru"],
        "bot_skoru": bot_bilgi["bot_skoru"],
        "prompt_hash": sonuc.get("prompt_hash"),
        "model": sonuc.get("model"),
    }


def pass2_analiz(client: Any | None, username: str, model: str | None = None) -> dict[str, Any]:
    """PASS 2: PP + bio + ilk 3 post görseli ve caption ile derin sınıflandırma + çelişki matrisi."""

    temiz_user = vlm_analyzer._temiz_username(username)
    kullanici = db.kullanici_al(temiz_user) or vlm_analyzer._kullanici_meta_al(client, temiz_user)
    postlar: list[dict[str, Any]] | None = db.son_postlar(temiz_user, 3)

    # Eğer post yoksa ve açık hesapsa hafif fallback; aksi halde post durumu bilinmiyordur.
    if not postlar and client is not None and not kullanici.get("is_private"):
        try:
            uid = ig_throttle.ig_cagri(client.user_id_from_username, temiz_user)
            medias = ig_throttle.ig_cagri(client.user_medias, uid, amount=3)
            postlar = [
                {
                    "image_url": str(getattr(m, "thumbnail_url", "") or getattr(m, "image_url", "") or ""),
                    "caption": getattr(m, "caption_text", "") or getattr(m, "caption", "") or "",
                }
                for m in medias
            ]
        except ig_throttle.IGDurduruldu:
            raise
        except Exception as exc:
            isim = type(exc).__name__
            metin = str(exc).lower()
            if isim in {"UserNotFound", "PrivateAccount", "PrivateError", "ClientNotFoundError"} or any(
                k in metin for k in ("not found", "private", "bulunamadı", "gizli")
            ):
                postlar = []
            else:
                raise
    elif not postlar:
        postlar = None

    etkin_postlar = postlar or []

    image_urls: list[str] = []
    if kullanici.get("pp_url"):
        pp_res = vlm_analyzer._pp_indir(kullanici["pp_url"], kullanici.get("pp_hash"))
        if pp_res:
            try:
                image_urls.append(vlm_analyzer._data_uri(pp_res[0], size=(512, 512)))
            except Exception:
                pass
    for p in etkin_postlar[:3]:
        if p.get("image_url"):
            p_path = vlm_analyzer._post_indir(p["image_url"])
            if p_path:
                try:
                    image_urls.append(vlm_analyzer._data_uri(p_path, size=(512, 512)))
                except Exception:
                    pass

    captions_str = "\n".join(f"{i}. {(p.get('caption') or '')[:350]}" for i, p in enumerate(etkin_postlar[:3], 1)) or "Post/caption yok."
    persona = vlm_analyzer.persona_ayari_al()
    user_prompt = (
        f"Aktif Persona Kriteri: {persona['prompt']}\n"
        f"Kullanıcı: {temiz_user} | İsim: {kullanici.get('full_name') or '-'}\n"
        f"Bio: {kullanici.get('bio') or '-'}\n"
        f"Son 3 Post Caption:\n{captions_str}"
    )

    secili_model = model or vlm_analyzer._model_al()
    pass2_sistem = pass2_system_sablonu()
    etkin_sistem = vlm_analyzer.sistem_promptu_etkin(pass2_sistem)
    tahmini = vlm_analyzer._token_tahmin(f"{etkin_sistem}\n{user_prompt}", len(image_urls))
    vlm_analyzer._butce_kontrol(tahmini)

    res = vlm_analyzer._fal_cagri_hesapli(
        secili_model,
        etkin_sistem,
        user_prompt,
        image_urls,
        max_tokens=900,
        username=temiz_user,
        islem_tipi="pass2",
    )
    ham = vlm_analyzer._output_al(res)
    veri = vlm_analyzer._json_cikar(ham)
    if isinstance(veri, dict):
        veri = guvenlik_filtre.filtrele(veri)

    post_cins = str(veri.get("postlar_cinsiyet") or "belirsiz")
    post_guv = float(veri.get("postlar_guven") or 0.0)
    sinyaller = _sinyaller_topla(kullanici, post_cinsiyet=post_cins, post_guven=post_guv)
    celiski = quality.celiski_matrisi_hesapla(sinyaller)
    bot_bilgi = quality.bot_skoru_hesapla(
        kullanici,
        postlar=postlar,
        pp_tipi=kullanici.get("pp_tipi"),
        stok_foto_ipucu=bool(veri.get("stok_foto_suphesi")),
        meta_cekildi=quality.profil_meta_cekildi(kullanici),
    )

    pass2_cins = str(veri.get("cinsiyet") or "belirsiz")
    if pass2_cins in ("kadin", "erkek"):
        ham_cinsiyet = pass2_cins
    else:
        ham_cinsiyet = str(
            kullanici.get("vlm_cinsiyet_ham")
            or kullanici.get("vlm_cinsiyet")
            or "belirsiz"
        )
    final_cins = pass2_cins
    final_guv = float(veri.get("cinsiyet_guven") or 0.0)
    if celiski["celiski_var"]:
        final_cins = "belirsiz"
        final_guv = min(final_guv, 0.45)
    hesap_tipi = str(veri.get("hesap_tipi") or kullanici.get("hesap_tipi") or "belirsiz")
    hesap_tipi_guven = _guven_float(veri.get("hesap_tipi_guven"))
    prompt_hash = vlm_analyzer.prompt_hash_hesapla(pass2_sistem, persona["prompt"])
    guncelleme = {
        "username": temiz_user,
        "hesap_tipi": hesap_tipi,
        "hesap_tipi_guven": hesap_tipi_guven,
        "vlm_cinsiyet": final_cins,
        "vlm_cinsiyet_guven": round(final_guv, 3),
        "vlm_yas_araligi": veri.get("yas_araligi") or kullanici.get("vlm_yas_araligi") or "belirsiz",
        "vlm_yas_guven": round(float(veri.get("yas_guven") or 0.0), 3),
        "post_gorsel_vlm": json.dumps(veri, ensure_ascii=False),
        "sinyal_json": json.dumps(sinyaller, ensure_ascii=False),
        "celiski_skoru": celiski["celiski_skoru"],
        "celiski_notu": celiski["celiski_notu"] or str(veri.get("celiski_notu") or ""),
        "bot_skoru": bot_bilgi["bot_skoru"],
        "bot_alt_sinyaller": json.dumps(bot_bilgi, ensure_ascii=False),
        "prompt_hash": prompt_hash,
        "model": secili_model,
        "pass2_ts": db.utc_simdi(),
    }
    if celiski["celiski_var"]:
        guncelleme["vlm_cinsiyet_ham"] = ham_cinsiyet
    if getattr(config, "KISISEL_NOT", False):
        guncelleme["vlm_kisisel_not"] = veri.get("kisisel_not") or kullanici.get("vlm_kisisel_not") or ""
    db.kullanici_upsert(guncelleme)
    location_engine.analiz_et(temiz_user, kaydet=True)
    interpreter.anlati_uret(temiz_user, kaydet=True)
    return {
        "username": temiz_user,
        "pass": 2,
        "cinsiyet": final_cins,
        "guven": final_guv,
        "hesap_tipi": hesap_tipi,
        "hesap_tipi_guven": hesap_tipi_guven,
        "prompt_hash": prompt_hash,
        "model": secili_model,
        **celiski,
    }


def _kompakt_json(veri: Any) -> str:
    return json.dumps(veri, ensure_ascii=False, separators=(",", ":"))


def _metin_kirp(metin: str, azami: int) -> str:
    if len(metin) <= azami:
        return metin
    if azami <= 0:
        return ""
    if azami == 1:
        return "…"
    return metin[: azami - 1] + "…"


def _post_gorsel_kucult(veri: Any, metin_limiti: int, liste_limiti: int) -> Any:
    if isinstance(veri, dict):
        return {
            k: _post_gorsel_kucult(v, metin_limiti, liste_limiti) for k, v in veri.items()
        }
    if isinstance(veri, list):
        return [
            _post_gorsel_kucult(v, metin_limiti, liste_limiti)
            for v in veri[: max(0, liste_limiti)]
        ]
    if isinstance(veri, str):
        return _metin_kirp(veri, max(0, metin_limiti))
    return veri


def _genel_kucult(veri: Any, metin_limiti: int, liste_limiti: int) -> Any:
    if isinstance(veri, dict):
        return {
            k: _genel_kucult(v, metin_limiti, liste_limiti) for k, v in veri.items()
        }
    if isinstance(veri, list):
        return [
            _genel_kucult(v, metin_limiti, liste_limiti)
            for v in veri[: max(0, liste_limiti)]
        ]
    if isinstance(veri, str):
        return _metin_kirp(veri, max(0, metin_limiti))
    return veri


def _dil_orani_kucult(veri: dict[str, Any], adet: int) -> dict[str, Any]:
    def _puan(deger: Any) -> float:
        try:
            return float(deger)
        except (TypeError, ValueError):
            return 0.0

    siralanmis = sorted(veri.items(), key=lambda kv: _puan(kv[1]), reverse=True)
    return dict(siralanmis[: max(0, adet)])


def _pass3_girdi_metni(tum_sinyaller: dict[str, Any], limit: int | None = None) -> str:
    """Pass 3 girdisini kompakt JSON yapar; gerekirse düşük öncelikli alanları küçültür.

    `konum_7_katman` hiçbir aşamada kısaltılmaz veya kaldırılmaz. Çıktı her
    durumda geçerli JSON'dur; string dilimleme yapılmaz.
    """

    azami = int(PASS3_GIRDI_LIMIT if limit is None else limit)
    veri = copy.deepcopy(tum_sinyaller)
    kirpilanlar: list[str] = []

    def _ekle(alan: str) -> None:
        if alan not in kirpilanlar:
            kirpilanlar.append(alan)

    def _uzunluk() -> int:
        return len(_kompakt_json(veri))

    if _uzunluk() > azami and "post_gorsel_vlm" in veri:
        for metin_limiti, liste_limiti in ((400, 8), (200, 4), (80, 2), (40, 1), (0, 0)):
            if _uzunluk() <= azami:
                break
            eski = veri.get("post_gorsel_vlm")
            yeni = _post_gorsel_kucult(eski, metin_limiti, liste_limiti)
            if yeni != eski:
                veri["post_gorsel_vlm"] = yeni
                _ekle("post_gorsel_vlm")
        if _uzunluk() > azami and veri.get("post_gorsel_vlm") not in ({}, [], None, ""):
            veri["post_gorsel_vlm"] = {}
            _ekle("post_gorsel_vlm")

    if _uzunluk() > azami and isinstance(veri.get("top_hashtagler"), list):
        for adet in (10, 5, 2, 1, 0):
            if _uzunluk() <= azami:
                break
            liste = veri.get("top_hashtagler")
            if not isinstance(liste, list):
                break
            yeni = liste[:adet]
            if yeni != liste:
                veri["top_hashtagler"] = yeni
                _ekle("top_hashtagler")

    if _uzunluk() > azami and isinstance(veri.get("dil_orani"), dict):
        for adet in (3, 1, 0):
            if _uzunluk() <= azami:
                break
            eski = veri.get("dil_orani")
            if not isinstance(eski, dict):
                break
            yeni = _dil_orani_kucult(eski, adet)
            if yeni != eski:
                veri["dil_orani"] = yeni
                _ekle("dil_orani")

    if _uzunluk() > azami and isinstance(veri.get("bio"), str):
        for azami_uzunluk in (500, 200, 80, 20, 0):
            if _uzunluk() <= azami:
                break
            eski = veri.get("bio") or ""
            yeni = _metin_kirp(eski, azami_uzunluk)
            if yeni != eski:
                veri["bio"] = yeni
                _ekle("bio")

    if _uzunluk() > azami:
        for metin_limiti, liste_limiti in ((200, 5), (80, 2), (20, 1), (0, 0)):
            if _uzunluk() <= azami:
                break
            for alan in list(veri.keys()):
                if alan == "konum_7_katman":
                    continue
                eski = veri.get(alan)
                yeni = _genel_kucult(eski, metin_limiti, liste_limiti)
                if yeni != eski:
                    veri[alan] = yeni
                    _ekle(alan)

    if _uzunluk() > azami:
        for alan in list(veri.keys()):
            if alan == "konum_7_katman" or _uzunluk() <= azami:
                continue
            eski = veri.get(alan)
            if isinstance(eski, str):
                veri[alan] = ""
            elif isinstance(eski, list):
                veri[alan] = []
            elif isinstance(eski, dict):
                veri[alan] = {}
            elif eski is not None:
                veri[alan] = None
            else:
                continue
            if veri[alan] != eski:
                _ekle(alan)

    if kirpilanlar:
        db.log_yaz(
            "UYARI",
            "classifier_v2",
            f"pass3 girdisi kırpıldı: [{', '.join(kirpilanlar)}]",
        )
    return _kompakt_json(veri)


def pass3_uzman_analiz(client: Any | None, username: str, model: str | None = None) -> dict[str, Any]:
    """PASS 3: Çelişkili/kritik profiller için TÜM sinyalleri sentezleyen uzman dedektif pass'i."""

    temiz_user = vlm_analyzer._temiz_username(username)
    kullanici = db.kullanici_al(temiz_user) or vlm_analyzer._kullanici_meta_al(client, temiz_user)
    konum = location_engine.analiz_et(temiz_user, kaydet=True)

    tum_sinyaller = {
        "username": temiz_user,
        "full_name": kullanici.get("full_name"),
        "bio": kullanici.get("bio"),
        "hesap_metrikleri": {
            "takipci": kullanici.get("follower_count"),
            "takip": kullanici.get("following_count"),
            "gizli": bool(kullanici.get("is_private")),
            "isletme": bool(kullanici.get("is_business")),
        },
        "sinyaller": json.loads(kullanici.get("sinyal_json") or "{}"),
        "celiski_notu": kullanici.get("celiski_notu"),
        "bot_skoru": kullanici.get("bot_skoru"),
        "post_gorsel_vlm": json.loads(kullanici.get("post_gorsel_vlm") or "{}"),
        "konum_7_katman": konum,
        "top_hashtagler": json.loads(kullanici.get("top_hashtagler") or "[]"),
        "dil_orani": json.loads(kullanici.get("dil_orani") or "{}"),
    }

    secili_model = model or FAL_MODEL_KALITE
    image_urls: list[str] = []
    if getattr(config, "PASS3_GORSELLI", False):
        if kullanici.get("pp_url"):
            pp_res = vlm_analyzer._pp_indir(kullanici["pp_url"], kullanici.get("pp_hash"))
            if pp_res:
                try:
                    image_urls.append(vlm_analyzer._data_uri(pp_res[0], size=(512, 512)))
                except Exception:
                    pass
        for p in db.son_postlar(temiz_user, 3)[:3]:
            if p.get("image_url"):
                p_path = vlm_analyzer._post_indir(p["image_url"])
                if p_path:
                    try:
                        image_urls.append(vlm_analyzer._data_uri(p_path, size=(512, 512)))
                    except Exception:
                        pass

    user_prompt = f"Çelişkili profilin tüm sinyalleri:\n{_pass3_girdi_metni(tum_sinyaller)}"
    pass3_sistem = pass3_system_sablonu()
    etkin_sistem = vlm_analyzer.sistem_promptu_etkin(pass3_sistem)
    tahmini = vlm_analyzer._token_tahmin(f"{etkin_sistem}\n{user_prompt}", len(image_urls))
    vlm_analyzer._butce_kontrol(tahmini)

    res = vlm_analyzer._fal_cagri_hesapli(
        secili_model,
        etkin_sistem,
        user_prompt,
        image_urls,
        max_tokens=700,
        username=temiz_user,
        islem_tipi="pass3",
    )
    veri = vlm_analyzer._json_cikar(vlm_analyzer._output_al(res))
    if isinstance(veri, dict):
        veri = guvenlik_filtre.filtrele(veri)
    hesap_tipi = str(veri.get("hesap_tipi") or kullanici.get("hesap_tipi") or "belirsiz")
    hesap_tipi_guven = _guven_float(veri.get("hesap_tipi_guven"))
    prompt_hash = vlm_analyzer.prompt_hash_hesapla(pass3_sistem)
    ham_guven = _guven_float(veri.get("cinsiyet_guven"))
    celiski_ham = veri.get("celiski_skoru")
    if celiski_ham is None:
        celiski_ham = kullanici.get("celiski_skoru")
    if celiski_ham is None:
        try:
            sinyaller = json.loads(kullanici.get("sinyal_json") or "{}")
        except (json.JSONDecodeError, TypeError):
            sinyaller = {}
        if isinstance(sinyaller, dict) and sinyaller:
            celiski_ham = quality.celiski_matrisi_hesapla(sinyaller).get("celiski_skoru")
    final_guven = ham_guven
    if round(_guven_float(celiski_ham), 3) >= CELISKI_ESIK:
        final_guven = round(min(ham_guven, 0.45), 3)
    pass3_upsert: dict[str, Any] = {
        "username": temiz_user,
        "hesap_tipi": hesap_tipi,
        "hesap_tipi_guven": hesap_tipi_guven,
        "vlm_cinsiyet": veri.get("cinsiyet") or "belirsiz",
        "vlm_cinsiyet_guven": final_guven,
        "vlm_yas_araligi": veri.get("yas_araligi") or kullanici.get("vlm_yas_araligi") or "belirsiz",
        "vlm_yas_guven": round(float(veri.get("yas_guven") or 0.0), 3),
        "siniflandirma_gerekcesi": veri.get("gerekce") or "",
        "celiski_notu": veri.get("cozulen_celiski") or kullanici.get("celiski_notu") or "",
        "prompt_hash": prompt_hash,
        "model": secili_model,
        "uzman_onay": 1,
        "pass3_ts": db.utc_simdi(),
    }
    if getattr(config, "KISISEL_NOT", False):
        pass3_upsert["vlm_kisisel_not"] = veri.get("kisisel_not") or ""
    else:
        veri.pop("kisisel_not", None)
    db.kullanici_upsert(pass3_upsert)
    interpreter.anlati_uret(temiz_user, kaydet=True)
    return {
        **veri,
        "username": temiz_user,
        "pass": 3,
        "uzman_onay": 1,
        "hesap_tipi": hesap_tipi,
        "hesap_tipi_guven": hesap_tipi_guven,
        "cinsiyet_guven": final_guven,
        "prompt_hash": prompt_hash,
        "model": secili_model,
    }


def toplu_siniflandir_v2(
    username_listesi: list[str],
    mod: str = "dengeli",
    model: str | None = None,
    ilerleme_cb=None,
    client: Any | None = None,
) -> list[dict[str, Any]]:
    """Seçilen kalite moduna göre (`hizli` / `dengeli` / `derin`) 3 geçişli sınıflandırma çalıştırır."""

    kullanicilar = list(dict.fromkeys(vlm_analyzer._temiz_username(u) for u in username_listesi if vlm_analyzer._temiz_username(u)))
    if not kullanicilar:
        return []

    sonuclar: list[dict[str, Any]] = []
    toplam = len(kullanicilar)
    tamamlanan = 0

    def _calistir(uname: str) -> dict[str, Any] | None:
        if db.bugun_token_toplam_global() >= GUNLUK_TOKEN_LIMIT:
            return {"atlandi": "butce"}
        r1 = pass1_analiz(client, uname, model=model)
        if r1.get("erken_bot_cikis") or r1.get("erken_bos_profil_cikis"):
            return r1
        if mod == "hizli":
            return r1

        hesap_tipi = str(r1.get("hesap_tipi") or "belirsiz")
        hesap_tipi_guven = _guven_float(r1.get("hesap_tipi_guven"))
        cinsiyet_guven = _guven_float(r1.get("guven"))
        celiski = _guven_float(r1.get("celiski_skoru"))
        if hesap_tipi == "bos_profil":
            return r1
        if hesap_tipi in ("isletme_marka", "tema_sayfasi", "bot_supheli") and hesap_tipi_guven >= 0.80:
            return r1
        if hesap_tipi == "gercek_kisi" and cinsiyet_guven >= 0.85 and celiski < CELISKI_ESIK:
            return r1

        r2 = pass2_analiz(client, uname, model=model)
        if mod == "dengeli":
            return r2

        r2_celiski = _guven_float(r2.get("celiski_skoru"))
        r2_guven = _guven_float(r2.get("guven"))
        r2_tipi = str(r2.get("hesap_tipi") or hesap_tipi or "belirsiz")
        if r2_celiski >= CELISKI_ESIK or (r2_tipi == "gercek_kisi" and r2_guven < 0.70):
            return pass3_uzman_analiz(client, uname)
        return r2

    durdu_nedeni: str | None = None
    gorev = profil.gorev_sarmala(_calistir)
    executor = ThreadPoolExecutor(max_workers=FAL_PARALEL_WORKER)
    futures: dict[Any, str] = {}
    islenen: set[Any] = set()
    try:
        futures = {executor.submit(gorev, u): u for u in kullanicilar}
        for future in as_completed(futures):
            uname = futures[future]
            islenen.add(future)
            tamamlanan += 1
            hata = None
            try:
                res = future.result()
                if res:
                    sonuclar.append(res)
            except ig_throttle.IGDurduruldu as exc:
                hata = str(exc)
                durdu_nedeni = "ig_rate_limited"
                db.log_yaz("UYARI", "classifier_v2", f"IG devre kesicisi nedeniyle durduruldu: {hata}")
                for bekleyen in futures:
                    bekleyen.cancel()
                if ilerleme_cb:
                    ilerleme_cb(tamamlanan, toplam, uname, hata)
                break
            except Exception as exc:
                hata = vlm_analyzer._hata_metin(exc)
                db.log_yaz("UYARI", "classifier_v2", f"{uname}: {hata}")
            if ilerleme_cb:
                ilerleme_cb(tamamlanan, toplam, uname, hata)
            if db.bugun_token_toplam_global() >= GUNLUK_TOKEN_LIMIT:
                for bekleyen in futures:
                    bekleyen.cancel()
                break
    finally:
        executor.shutdown(cancel_futures=True)
        for future, uname in futures.items():
            if future in islenen or future.cancelled() or not future.done():
                continue
            try:
                res = future.result()
            except ig_throttle.IGDurduruldu as exc:
                if durdu_nedeni is None:
                    durdu_nedeni = "ig_rate_limited"
                db.log_yaz("UYARI", "classifier_v2", f"IG devre kesicisi nedeniyle durduruldu: {exc}")
            except Exception as exc:
                db.log_yaz("UYARI", "classifier_v2", f"{uname}: {vlm_analyzer._hata_metin(exc)}")
            else:
                if res:
                    sonuclar.append(res)

    if durdu_nedeni:
        return {"durdu": durdu_nedeni, "sonuclar": sonuclar}  # type: ignore[return-value]
    return sonuclar
