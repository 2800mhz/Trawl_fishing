"""Sınıflandırma: VLM temel analiz kuyruğu, filtreler ve CSV."""

from __future__ import annotations

import json
import time
from typing import Any

import pandas as pd
import streamlit as st

import config
import db
from config import (
    CELISKI_ESIK,
    GUNLUK_TOKEN_LIMIT,
    KADIN_ESIK,
    KVKK_UYARISI,
    TAKIP_LISTE_GUVEN_ESIK,
)
from modules import classifier_v2, quality, ui, vlm_analyzer

ui.tema_uygula()
st.title(ui.t("Sınıflandırma", "Classification & Triage"))
st.warning(ui.t(KVKK_UYARISI, "This tool collects personal data (OSINT). Usage responsibility belongs to the user."))
db.kur()


def _json_liste(deger: Any) -> list[Any]:
    if not deger:
        return []
    if isinstance(deger, list):
        return deger
    try:
        okunan = json.loads(deger)
        return okunan if isinstance(okunan, list) else []
    except (json.JSONDecodeError, TypeError):
        return []


def _tablo_satirlari(kullanicilar: list[dict[str, Any]]) -> list[dict[str, Any]]:
    satirlar = []
    for k in kullanicilar:
        satirlar.append(
            {
                "kullanici": k.get("username"),
                "hesap_tipi": k.get("hesap_tipi") or "belirsiz",
                "gerceklik": round(float(k.get("gerceklik_skoru") or 0), 2),
                "pp_tipi": k.get("pp_tipi") or "-",
                "cinsiyet": k.get("vlm_cinsiyet"),
                "güven": round(float(k.get("vlm_cinsiyet_guven") or 0), 2),
                "yaş": k.get("vlm_yas_araligi"),
                "şehir": k.get("sehir") or "-",
                "ilişki": k.get("iliski_durumu") or "belirsiz",
                "bot": round(float(k.get("bot_skoru") or 0), 2),
                "çelişki": round(float(k.get("celiski_skoru") or 0), 2),
                "pass": (
                    "P3" if k.get("pass3_ts") else ("P2" if k.get("pass2_ts") else ("P1" if k.get("pass1_ts") else "-"))
                ),
                "gerekçe": (
                    (k.get("siniflandirma_gerekcesi") or (k.get("vlm_kisisel_not") if getattr(config, "KISISEL_NOT", False) else "") or "")[:90]
                ),
                "gizli": bool(k.get("is_private")),
                "durum": k.get("follow_status") or "yok",
                "vlm_ts": db.lokal_zaman(k.get("vlm_ts")),
            }
        )
    return satirlar


kuyruk = db.siniflandirilmamis_likerler()
bugun = db.bugun_token_toplam_global()
profil_token = db.bugun_token_toplam()
kalan_token = max(0, GUNLUK_TOKEN_LIMIT - bugun)
model = vlm_analyzer._model_al()

c1, c2, c3, c4 = st.columns(4)
c1.metric(ui.t("Kuyrukta", "In Queue"), len(kuyruk))
c2.metric(ui.t("Bugün token (tüm alanlar)", "Tokens Today (all)"), bugun)
c3.metric(ui.t("Kalan token", "Remaining Tokens"), kalan_token)
c4.metric(ui.t("Bugünkü bütçe doluluk", "Daily Budget Usage"), f"%{min(100, int(bugun / GUNLUK_TOKEN_LIMIT * 100)) if GUNLUK_TOKEN_LIMIT else 0}")

st.caption(
    f"Model: `{model}`. Günlük limit: {GUNLUK_TOKEN_LIMIT:,} input token "
    f"(tüm çalışma alanları ortak). Bu alan: {profil_token:,}.".replace(",", ".")
)
if bugun >= GUNLUK_TOKEN_LIMIT:
    st.warning("Bütçe doldu. Sınıflandırma pipeline'ı durur.")

v2_mod = st.radio(
    "v2 Kalite Modu",
    ["dengeli", "hizli", "derin"],
    horizontal=True,
    format_func=lambda m: {
        "hizli": "Hızlı (Pass 1)",
        "dengeli": "Dengeli (Pass 1 + belirsizlere Pass 2)",
        "derin": "Derin (Pass 1 + 2 + çelişkililere Pass 3 Uzman)",
    }[m],
)
if kuyruk:
    tahmin = classifier_v2.butce_tahmini(len(kuyruk), mod=v2_mod)
    st.info(
        f"Bütçe tahmini ({tahmin['mod']}): ~**{tahmin['tahmini_token']:,} token** "
        f"(günlük bütçenin ~**%{tahmin['gunluk_yuzde']}**'i).".replace(",", ".")
    )

btn_c1, btn_c2 = st.columns(2)
if btn_c1.button("v2 Çok Geçişli Sınıflandırmayı Başlat", type="primary", disabled=not kuyruk or bugun >= GUNLUK_TOKEN_LIMIT):
    toplam = len(kuyruk)
    baslangic = time.time()
    durum = st.status("v2 Çok Geçişli Sınıflandırma çalışıyor...", expanded=True)
    ilerleme_kutusu = st.empty()
    try:
        import ig_client
        client = ig_client.session_yukle()
    except Exception:
        client = None

    def _v2_cb(tamamlanan: int, tum: int, uname: str, err: str | None = None) -> None:
        gecen = time.time() - baslangic
        tahmini_sure = (gecen / tamamlanan) * (tum - tamamlanan) if tamamlanan else 0
        ilerleme_kutusu.markdown(
            f"**{tamamlanan}/{tum}** · Son: `{uname}` · Tahmini kalan: **{tahmini_sure:.0f}sn**"
            + (f"\n\nSon hata: `{err}`" if err else "")
        )
        durum.update(label=f"v2 Sınıflandırma {tamamlanan}/{tum}")

    classifier_v2.toplu_siniflandir_v2(kuyruk, mod=v2_mod, model=model, ilerleme_cb=_v2_cb, client=client)
    durum.update(label="v2 Sınıflandırma tamamlandı.", state="complete")
    st.rerun()

if btn_c2.button("Tek Geçiş (v1) Başlat", disabled=not kuyruk or bugun >= GUNLUK_TOKEN_LIMIT):
    toplam = len(kuyruk)
    baslangic = time.time()
    durum = st.status("Sınıflandırma çalışıyor...", expanded=True)
    ilerleme_kutusu = st.empty()
    hata_kutusu = st.empty()
    hatalar: list[str] = []

    try:
        import ig_client

        client = ig_client.session_yukle()
    except Exception:
        client = None

    def ilerleme(tamamlanan: int, tum: int, username: str, hata: str | None = None) -> None:
        gecen = time.time() - baslangic
        tahmini_sure = (gecen / tamamlanan) * (tum - tamamlanan) if tamamlanan else 0
        anlik_bugun = db.bugun_token_toplam_global()
        anlik_kalan = max(0, GUNLUK_TOKEN_LIMIT - anlik_bugun)
        if hata:
            hatalar.append(f"{username}: {hata}")
        mesaj = (
            f"**{tamamlanan}/{tum}** tamamlandı. Son: `{username}`. "
            f"Hata: {len(hatalar)}. Kalan token: **{anlik_kalan}**. "
            f"Tahmini kalan süre: **{tahmini_sure:.0f}sn**."
        )
        if hata:
            mesaj += f"\n\nSon hata: `{hata}`"
        ilerleme_kutusu.markdown(mesaj)
        durum.update(label=f"Sınıflandırma {tamamlanan}/{tum}")

    try:
        vlm_analyzer.toplu_siniflandir(kuyruk, ilerleme_cb=ilerleme, model=model, client=client)
    except vlm_analyzer.BudgetExceededError as exc:
        st.warning(f"Bütçe doldu: {exc}")
    except Exception as exc:
        st.error(f"Sınıflandırma hatası: {exc}")
        db.log_yaz("HATA", "vlm", str(exc))

    if db.bugun_token_toplam_global() >= GUNLUK_TOKEN_LIMIT:
        st.warning("Bütçe doldu. Pipeline durdu.")
    if hatalar:
        hata_kutusu.warning("Bazı profiller atlandı:\n\n" + "\n".join(f"- {h}" for h in hatalar[:50]))
    durum.update(label="Sınıflandırma tamamlandı.", state="complete")
    st.rerun()

st.divider()
st.subheader("Sonuç tablosu")
tum_kullanicilar = db.kullanici_listele()
siniflandirilanlar = [k for k in tum_kullanicilar if k.get("vlm_ts")]

filtre_col1, filtre_col2, filtre_col3, filtre_col4, filtre_col5 = st.columns(5)
hesap_secim = filtre_col1.multiselect(
    "Hesap tipi",
    ["gercek_kisi", "isletme_marka", "tema_sayfasi", "bot_supheli", "bos_profil", "belirsiz"],
    default=[],
)
cinsiyet_secim = filtre_col2.multiselect("Cinsiyet", ["kadin", "erkek", "belirsiz"], default=[])
guven_esik = filtre_col3.slider("Min. Güven", 0.0, 1.0, 0.0, 0.05)
gizli_toggle = filtre_col4.toggle("Gizli hesapları göster", value=True)
sadece_celiskili = filtre_col5.toggle("Sadece çelişkili (>=0.30)", value=False)

filtreli = []
for k in siniflandirilanlar:
    if hesap_secim and (k.get("hesap_tipi") or "belirsiz") not in hesap_secim:
        continue
    if cinsiyet_secim and k.get("vlm_cinsiyet") not in cinsiyet_secim:
        continue
    if float(k.get("vlm_cinsiyet_guven") or 0) < guven_esik:
        continue
    if not gizli_toggle and k.get("is_private"):
        continue
    if sadece_celiskili and round(float(k.get("celiski_skoru") or 0), 3) < CELISKI_ESIK:
        continue
    filtreli.append(k)

satirlar = _tablo_satirlari(filtreli)
if satirlar:
    st.dataframe(pd.DataFrame(satirlar), width="stretch")
else:
    st.info("Filtreye uyan sınıflandırılmış kullanıcı yok.")

st.divider()
st.subheader("Hedef Kitle CSV İndir")
persona_aktif = vlm_analyzer.persona_ayari_al()
st.caption(
    f"Aktif Persona: **{persona_aktif['preset']}** · "
    f"Koşullar: gerçek kişi + gerçeklik/güven≥{TAKIP_LISTE_GUVEN_ESIK} (veya kriterle UYGUN) + durum=yok."
)
hedef_liste = [
    k
    for k in tum_kullanicilar
    if (
        k.get("kriter_karar") == "UYGUN"
        or (
            (k.get("hesap_tipi") in (None, "", "gercek_kisi", "belirsiz"))
            and max(float(k.get("gerceklik_skoru") or 0), float(k.get("vlm_cinsiyet_guven") or 0)) >= TAKIP_LISTE_GUVEN_ESIK
        )
    )
    and (k.get("follow_status") or "yok") == "yok"
]

if hedef_liste:
    csv_hassas_semtl = st.checkbox("Hedef CSV'ye semt ekle", value=False, key="hedef_csv_semt")
    csv_hassas_kisisel = st.checkbox("Hedef CSV'ye kişisel not ekle", value=False, key="hedef_csv_kisisel")
    csv_hassas_iliski = st.checkbox("Hedef CSV'ye ilişki çıkarımı ekle", value=False, key="hedef_csv_iliski")
    csv_satirlari = []
    for k in hedef_liste:
        satir = {
            "username": k.get("username"),
            "full_name": k.get("full_name"),
            "hesap_tipi": k.get("hesap_tipi") or "belirsiz",
            "gerceklik_skoru": k.get("gerceklik_skoru"),
            "kriter_karar": k.get("kriter_karar"),
            "kriter_skor": k.get("kriter_skor"),
            "sehir": k.get("sehir"),
            "okul": k.get("okul"),
            "vlm_ilgi_alanlari": k.get("vlm_ilgi_alanlari"),
            "is_private": k.get("is_private"),
            "follow_status": k.get("follow_status") or "yok",
            "bio": k.get("bio"),
            "external_url": k.get("external_url"),
        }
        if csv_hassas_semtl:
            satir["semt"] = k.get("semt")
        if csv_hassas_kisisel:
            satir["vlm_kisisel_not"] = k.get("vlm_kisisel_not")
            satir["derin_vlm_kisisel_not"] = k.get("derin_vlm_kisisel_not")
        if csv_hassas_iliski:
            satir["iliski_durumu"] = k.get("iliski_durumu")
            satir["iliski_kaniti"] = k.get("iliski_kaniti")
        csv_satirlari.append(satir)
    csv_veri = pd.DataFrame(csv_satirlari).to_csv(index=False).encode("utf-8-sig")
    st.download_button(
        f"Hedef Kitle CSV İndir ({len(hedef_liste)})",
        data=csv_veri,
        file_name="hedef_kitle_listesi.csv",
        mime="text/csv",
    )
else:
    st.info("Hedef kitle CSV için koşulları sağlayan kayıt yok.")

st.divider()
st.subheader("Kriterle Ayır & Ayıkla")
st.caption(
    "Doğal dilde araştırma/keşif kriteri yazın (örn. 'Akademisyen veya araştırmacı olan gerçek profilleri ayıkla'). "
    "Sistem bio, okul/unvan, link, şehir ve profil sinyallerini adım adım inceleyip UYGUN / ELENDI / BELIRSIZ olarak ayırır."
)

hazir_kriter = st.selectbox(
    "Hazır araştırma şablonları (isteğe bağlı)",
    [
        "",
        "Akademisyen, araştırmacı, doktor veya yüksek lisans/doktora öğrencisi olan gerçek kişi profilleri",
        "Belirli bir nişte içerik üreten, işbirliği/PR sinyali bulunan organik influencer/creator profilleri",
        "Yazılım geliştirici, yapay zeka/veri uzmanı veya girişimci/kurucu profilleri",
        "İstanbul veya İzmir merkezli üniversite/sektör topluluğu profilleri",
    ],
)
kriter_metin = st.text_area(
    "Ayıklama kriteri",
    value=hazir_kriter or "Akademisyen, araştırmacı veya sektörde uzman gerçek kişi profillerini ayıkla",
    height=75,
)

kapsam_secim = st.radio(
    "Değerlendirilecek kapsam",
    ["Sadece sınıflandırılmış profiller", "Sadece gerçek kişi (gercek_kisi) profiller", "Tüm kayıtlı profiller"],
    horizontal=True,
)
if kapsam_secim == "Sadece gerçek kişi (gercek_kisi) profiller":
    hedef_havuz = [k for k in tum_kullanicilar if k.get("hesap_tipi") == "gercek_kisi"]
elif kapsam_secim == "Sadece sınıflandırılmış profiller":
    hedef_havuz = siniflandirilanlar
else:
    hedef_havuz = tum_kullanicilar

b_col1, b_col2 = st.columns(2)
if b_col1.button("Hızlı Yerel Ayıkla (0 Token)", disabled=not hedef_havuz or not kriter_metin.strip()):
    vlm_analyzer.yerel_kriter_ayikla(kriter_metin.strip(), hedef_havuz)
    st.success(f"{len(hedef_havuz)} profil yerel kurallarla ayıklandı.")
    st.rerun()

if b_col2.button("Akıllı LLM Ayıkla (Derin Düşünme)", type="primary", disabled=not hedef_havuz or not kriter_metin.strip() or bugun >= GUNLUK_TOKEN_LIMIT):
    ayiklama_durum = st.status("Profiller kriterlere göre adım adım değerlendiriliyor...", expanded=True)
    ayiklama_log = st.empty()

    def _ayikla_cb(done: int, total: int, uname: str, err: str | None = None) -> None:
        ayiklama_log.markdown(f"**{done}/{total}** · Son: `{uname}`" + (f" · Hata: `{err}`" if err else ""))
        ayiklama_durum.update(label=f"Ayıklama {done}/{total}")

    vlm_analyzer.llm_kriter_ayikla(kriter_metin.strip(), hedef_havuz, model=model, ilerleme_cb=_ayikla_cb)
    ayiklama_durum.update(label="Akıllı ayıklama tamamlandı.", state="complete")
    st.rerun()

ayiklananlar = [k for k in db.kullanici_listele() if k.get("kriter_karar")]
if ayiklananlar:
    karar_filtre = st.multiselect("Karar filtresi", ["UYGUN", "BELIRSIZ", "ELENDI"], default=["UYGUN", "BELIRSIZ"])
    ayik_satirlar = []
    for k in ayiklananlar:
        karar = k.get("kriter_karar")
        if karar_filtre and karar not in karar_filtre:
            continue
        ayik_satirlar.append(
            {
                "kullanici": k.get("username"),
                "karar": karar,
                "skor": float(k.get("kriter_skor") or 0),
                "şehir": k.get("sehir") or "-",
                "ilişki": k.get("iliski_durumu") or "belirsiz",
                "cinsiyet": k.get("vlm_cinsiyet") or "belirsiz",
                "neden": k.get("kriter_neden") or "",
                "bio": (k.get("bio") or "")[:90],
            }
        )
    if ayik_satirlar:
        ayik_df = pd.DataFrame(ayik_satirlar).sort_values(by=["karar", "skor"], ascending=[False, False])
        st.dataframe(ayik_df, width="stretch")
        uygun_olanlar = [s for s in ayik_satirlar if s["karar"] == "UYGUN"]
        if uygun_olanlar:
            st.download_button(
                f"UYGUN Profilleri CSV İndir ({len(uygun_olanlar)})",
                data=pd.DataFrame(uygun_olanlar).to_csv(index=False).encode("utf-8-sig"),
                file_name="ayiklanan_uygun_profiller.csv",
                mime="text/csv",
            )
    else:
        st.info("Seçilen karar filtresine uyan profil yok.")

st.warning(KVKK_UYARISI)
