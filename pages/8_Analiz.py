"""Analiz: günlük toplama trendi, dağılımlar, segmentler, API kullanımı, CSV."""

from __future__ import annotations

import itertools
import json
from collections import Counter
from datetime import date, timedelta
from typing import Any

import pandas as pd
import plotly.express as px
import streamlit as st

import db
from config import KVKK_UYARISI
from modules import analyzer, guvenlik_filtre, kalite_paneli, quality, ui

ui.tema_uygula()
st.title(ui.t("Analiz", "Analytics & Signal Health"))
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


def _sayi(deger: Any) -> str:
    try:
        sayi = int(deger or 0)
    except (TypeError, ValueError):
        sayi = 0
    return f"{sayi:,}" if ui.dil_al() == "en" else f"{sayi:,}".replace(",", ".")


_BAR_SAYACI = itertools.count()
_PIE_SAYACI = itertools.count()


def _bar(df: pd.DataFrame, x: str, y: str, title: str, top_n: int | None = None) -> None:
    if df.empty:
        st.info("Veri yok.")
        return
    chart_df = df.copy()
    if top_n:
        chart_df = chart_df.head(top_n)
    st.plotly_chart(
        ui.plotly_tema(px.bar(chart_df, x=x, y=y, title=title)),
        width="stretch",
        key=f"analiz_bar_{next(_BAR_SAYACI)}",
    )


def _pie(df: pd.DataFrame, names: str, values: str, title: str) -> None:
    if df.empty or df[values].sum() == 0:
        st.info("Veri yok.")
        return
    st.plotly_chart(
        ui.plotly_tema(px.pie(df, names=names, values=values, title=title)),
        width="stretch",
        key=f"analiz_pie_{next(_PIE_SAYACI)}",
    )


# ------------------------------ Günlük toplama trendi ------------------------------

st.subheader(ui.t("Günlük Toplama Trendi", "Daily Collection Trend"))
st.caption(
    ui.t(
        "Gün gün kaç liker kaydı toplandı, kaç benzersiz profil görüldü; şehir, cinsiyet, yaş ve kaynak sayfaya göre filtreleyin.",
        "Track daily liker records and unique profiles; filter by city, gender, age and source page.",
    )
)

tarih_ilk, tarih_son = db.liker_tarih_araligi()
if not tarih_ilk or not tarih_son:
    st.info(ui.t("Henüz liker verisi yok.", "No liker data yet."))
else:
    ilk_d = date.fromisoformat(tarih_ilk)
    son_d = date.fromisoformat(tarih_son)
    bugun_d = date.today()

    PRESETLER = {
        "7": ("Son 7 gün", "Last 7 days"),
        "14": ("Son 14 gün", "Last 14 days"),
        "30": ("Son 30 gün", "Last 30 days"),
        "all": ("Tümü", "All"),
        "custom": ("Özel aralık", "Custom range"),
    }

    with st.expander(ui.t("Tarih aralığı ve filtreler", "Date range and filters"), expanded=True):
        ust1, ust2 = st.columns([1, 2])
        preset = ust1.selectbox(
            ui.t("Tarih aralığı", "Date range"),
            options=list(PRESETLER.keys()),
            index=1,
            format_func=lambda secim: ui.t(*PRESETLER[secim]),
        )

        if preset == "custom":
            secilen = ust2.date_input(
                ui.t("Başlangıç / bitiş", "Start / end"),
                value=(son_d - timedelta(days=13) if son_d - timedelta(days=13) >= ilk_d else ilk_d, son_d),
                min_value=ilk_d,
                max_value=son_d,
            )
            if isinstance(secilen, (tuple, list)) and len(secilen) == 2:
                baslangic_d, bitis_d = secilen
            elif isinstance(secilen, (tuple, list)) and len(secilen) == 1:
                baslangic_d = bitis_d = secilen[0]
            else:
                baslangic_d = bitis_d = secilen
        elif preset == "all":
            baslangic_d, bitis_d = ilk_d, son_d
        else:
            baslangic_d = max(ilk_d, son_d - timedelta(days=int(preset) - 1))
            bitis_d = son_d
            ust2.caption(f"{baslangic_d.strftime('%d.%m.%Y')} → {bitis_d.strftime('%d.%m.%Y')}")

        if baslangic_d > bitis_d:
            baslangic_d, bitis_d = bitis_d, baslangic_d

        secenekler = db.liker_trend_filtre_secenekleri()
        f1, f2, f3 = st.columns(3)
        sayfalar = f1.multiselect(
            ui.t("Kaynak sayfa", "Source page"),
            secenekler["sayfalar"],
            placeholder=ui.t("Tümü", "All"),
        )
        sehirler = f2.multiselect(
            ui.t("Şehir", "City"),
            secenekler["sehirler"],
            placeholder=ui.t("Tümü", "All"),
        )
        cinsiyetler = f3.multiselect(
            ui.t("Cinsiyet", "Gender"),
            secenekler["cinsiyetler"],
            placeholder=ui.t("Tümü", "All"),
        )
        g1, g2, g3 = st.columns(3)
        yaslar = g1.multiselect(
            ui.t("Yaş aralığı", "Age range"),
            secenekler["yaslar"],
            placeholder=ui.t("Tümü", "All"),
        )
        durumlar = g2.multiselect(
            ui.t("Takip durumu", "Follow status"),
            secenekler["durumlar"],
            placeholder=ui.t("Tümü", "All"),
        )
        g3.caption(ui.t("Boş seçim = tümü.", "Empty selection = all."))

    filtre = {
        "baslangic": baslangic_d.isoformat(),
        "bitis": bitis_d.isoformat(),
        "sayfalar": sayfalar,
        "sehirler": sehirler,
        "cinsiyetler": cinsiyetler,
        "yaslar": yaslar,
        "durumlar": durumlar,
    }

    ozet = db.liker_filtre_ozeti(filtre)
    trend = db.liker_gunluk_trend(filtre)
    yeni = db.liker_gunluk_yeni_profiller(filtre)
    bugun_ozet = db.liker_filtre_ozeti(
        {**filtre, "baslangic": bugun_d.isoformat(), "bitis": bugun_d.isoformat()}
    )
    aktif_gun = sum(1 for kayit in trend if int(kayit.get("toplam") or 0) > 0)
    ortalama = round(ozet["toplam"] / aktif_gun) if aktif_gun else 0
    yeni_toplam = sum(int(kayit.get("yeni_profil") or 0) for kayit in yeni)

    k1, k2, k3, k4, k5, k6 = st.columns(6)
    k1.metric(ui.t("Toplam kayıt", "Total records"), _sayi(ozet["toplam"]))
    k2.metric(ui.t("Benzersiz profil", "Unique profiles"), _sayi(ozet["benzersiz"]))
    k3.metric(ui.t("Bugün toplanan", "Collected today"), _sayi(bugun_ozet["toplam"]))
    k4.metric(ui.t("Günlük ortalama", "Daily average"), _sayi(ortalama))
    k5.metric(ui.t("Aktif gün", "Active days"), _sayi(aktif_gun))
    k6.metric(ui.t("İlk kez görülen", "First seen"), _sayi(yeni_toplam))

    if ozet["toplam"] == 0:
        st.info(ui.t("Bu filtrede kayıt yok. Filtreleri gevşetin.", "No records for this filter. Loosen the filters."))
    else:
        # Eksik günleri sıfırla doldur; trend çizgisi boşlukları gizlemesin.
        tam = pd.DataFrame({"gun": pd.date_range(baslangic_d, bitis_d, freq="D")})
        trend_df = pd.DataFrame(trend)
        if not trend_df.empty:
            trend_df["gun"] = pd.to_datetime(trend_df["gun"])
            trend_df = tam.merge(trend_df, on="gun", how="left")
        else:
            trend_df = tam.copy()
        for kolon in ("toplam", "benzersiz", "kadin", "erkek", "belirsiz_cinsiyet", "siniflandirilan"):
            if kolon not in trend_df.columns:
                trend_df[kolon] = 0
            trend_df[kolon] = pd.to_numeric(trend_df[kolon], errors="coerce").fillna(0).astype(int)

        yeni_df = pd.DataFrame(yeni)
        if not yeni_df.empty:
            yeni_df["gun"] = pd.to_datetime(yeni_df["gun"])
            yeni_df = tam.merge(yeni_df, on="gun", how="left")
        else:
            yeni_df = tam.copy()
        if "yeni_profil" not in yeni_df.columns:
            yeni_df["yeni_profil"] = 0
        yeni_df["yeni_profil"] = pd.to_numeric(yeni_df["yeni_profil"], errors="coerce").fillna(0).astype(int)

        toplam_etiket = ui.t("Toplam kayıt", "Total records")
        benzersiz_etiket = ui.t("Benzersiz profil", "Unique profiles")
        grafik_df = trend_df.rename(columns={"toplam": toplam_etiket, "benzersiz": benzersiz_etiket})
        fig = px.bar(
            grafik_df,
            x="gun",
            y=[toplam_etiket, benzersiz_etiket],
            barmode="group",
            title=ui.t("Günlük toplanan kayıt ve benzersiz profil", "Daily records and unique profiles"),
        )
        if yeni_df["yeni_profil"].sum() > 0:
            fig.add_scatter(
                x=yeni_df["gun"],
                y=yeni_df["yeni_profil"],
                mode="lines+markers",
                name=ui.t("İlk kez görülen", "First seen"),
            )
        fig.update_layout(xaxis_title=None, yaxis_title=None, legend_title_text=None, hovermode="x unified")
        st.plotly_chart(ui.plotly_tema(fig), width="stretch", key="gunluk_trend_grafik")

        st.markdown(f"**{ui.t('Günlük kırılım', 'Daily breakdown')}**")
        boyutlar = [
            ("cinsiyet", "Cinsiyet", "Gender"),
            ("sehir", "Şehir", "City"),
            ("yas", "Yaş aralığı", "Age range"),
            ("kaynak", "Kaynak sayfa", "Source page"),
        ]
        sekmeler = st.tabs([ui.t(tr, en) for _, tr, en in boyutlar])
        for sekme, (boyut, tr, en) in zip(sekmeler, boyutlar):
            with sekme:
                kirilim = db.liker_gunluk_kirilim(filtre, boyut)
                if not kirilim:
                    st.info(ui.t("Veri yok.", "No data."))
                    continue
                kirilim_df = pd.DataFrame(kirilim)
                kirilim_df["gun"] = pd.to_datetime(kirilim_df["gun"])
                if boyut in {"sehir", "kaynak"}:
                    toplamlar = (
                        kirilim_df.groupby("kategori")["benzersiz"]
                        .sum()
                        .sort_values(ascending=False)
                    )
                    ilk_kategoriler = set(toplamlar.head(7).index)
                    kirilim_df["kategori"] = kirilim_df["kategori"].where(
                        kirilim_df["kategori"].isin(ilk_kategoriler),
                        ui.t("diğer", "other"),
                    )
                sira = (
                    kirilim_df.groupby("kategori")["benzersiz"]
                    .sum()
                    .sort_values(ascending=False)
                    .index.tolist()
                )
                kirilim_df["kategori"] = pd.Categorical(kirilim_df["kategori"], categories=sira, ordered=True)
                fig = px.bar(
                    kirilim_df,
                    x="gun",
                    y="benzersiz",
                    color="kategori",
                    barmode="stack",
                    title=ui.t(f"Günlük benzersiz profil · {tr}", f"Daily unique profiles · {en}"),
                )
                fig.update_layout(xaxis_title=None, yaxis_title=None, legend_title_text=None, hovermode="x unified")
                st.plotly_chart(
                    ui.plotly_tema(fig),
                    width="stretch",
                    key=f"gunluk_kirilim_{boyut}",
                )

                kirilim_ozet = db.liker_kirilim_ozeti(filtre, boyut)
                if kirilim_ozet:
                    ilk_uc = ", ".join(
                        f"{kayit['kategori']} ({_sayi(kayit['benzersiz'])})" for kayit in kirilim_ozet[:3]
                    )
                    st.caption(ui.t("En çok benzersiz profil: ", "Top unique profiles: ") + ilk_uc)
                if boyut == "sehir" and kirilim_ozet:
                    sehir_tablo = pd.DataFrame(kirilim_ozet).rename(
                        columns={
                            "kategori": ui.t("Şehir", "City"),
                            "toplam": ui.t("Kayıt", "Records"),
                            "benzersiz": ui.t("Benzersiz", "Unique"),
                        }
                    )
                    st.dataframe(sehir_tablo, width="stretch", hide_index=True)

        with st.expander(ui.t("Günlük tablo ve CSV", "Daily table & CSV"), expanded=False):
            tablo = trend_df.merge(yeni_df[["gun", "yeni_profil"]], on="gun", how="left")
            tablo["yeni_profil"] = pd.to_numeric(tablo["yeni_profil"], errors="coerce").fillna(0).astype(int)
            tablo_goster = tablo.copy()
            tablo_goster["gun"] = tablo_goster["gun"].dt.strftime("%d.%m.%Y")
            tablo_goster = tablo_goster.rename(
                columns={
                    "gun": ui.t("Tarih", "Date"),
                    "toplam": ui.t("Toplam kayıt", "Total records"),
                    "benzersiz": ui.t("Benzersiz profil", "Unique profiles"),
                    "yeni_profil": ui.t("İlk kez görülen", "First seen"),
                    "kadin": ui.t("Kadın", "Female"),
                    "erkek": ui.t("Erkek", "Male"),
                    "belirsiz_cinsiyet": ui.t("Belirsiz", "Unknown"),
                    "siniflandirilan": ui.t("Sınıflandırılan", "Classified"),
                }
            )
            st.dataframe(tablo_goster, width="stretch", hide_index=True)
            st.download_button(
                ui.t("Günlük tabloyu CSV indir", "Download daily table as CSV"),
                data=tablo_goster.to_csv(index=False).encode("utf-8-sig"),
                file_name="gunluk_toplama.csv",
                mime="text/csv",
            )

st.divider()
st.subheader(ui.t("Dağılımlar", "Distributions"))

kullanicilar = db.kullanici_listele()
siniflandirilanlar = [k for k in kullanicilar if k.get("vlm_ts")]

c0a, c0b = st.columns(2)
with c0a:
    tip_sayaci = Counter((k.get("hesap_tipi") or "belirsiz") for k in siniflandirilanlar)
    tip_df = pd.DataFrame({"hesap_tipi": list(tip_sayaci.keys()), "sayi": list(tip_sayaci.values())})
    _pie(tip_df, "hesap_tipi", "sayi", ui.t("Hesap tipi dağılımı", "Account type distribution"))
with c0b:
    cinsiyet_sayaci = Counter((k.get("vlm_cinsiyet") or "belirsiz") for k in siniflandirilanlar)
    cinsiyet_df = pd.DataFrame({"cinsiyet": list(cinsiyet_sayaci.keys()), "sayi": list(cinsiyet_sayaci.values())})
    _pie(cinsiyet_df, "cinsiyet", "sayi", ui.t("Cinsiyet dağılımı", "Gender distribution"))

c1, c2 = st.columns(2)
with c1:
    yas_sayaci = Counter((k.get("vlm_yas_araligi") or "belirsiz") for k in siniflandirilanlar)
    yas_sira = ["18-24", "25-30", "31-40", "40+", "belirsiz"]
    yas_df = pd.DataFrame({"yas_araligi": yas_sira, "sayi": [yas_sayaci.get(y, 0) for y in yas_sira]})
    _bar(yas_df, "yas_araligi", "sayi", ui.t("Yaş aralığı dağılımı", "Age range distribution"))
with c2:
    gizli_sayaci = Counter("Gizli" if k.get("is_private") else "Açık" for k in kullanicilar)
    gizli_df = pd.DataFrame({"durum": list(gizli_sayaci.keys()), "sayi": list(gizli_sayaci.values())})
    _pie(gizli_df, "durum", "sayi", ui.t("Gizli/açık oranı", "Private/public ratio"))

ilgi_sayaci = Counter(
    str(ilgi).strip().lower()
    for k in siniflandirilanlar
    for ilgi in _json_liste(k.get("vlm_ilgi_alanlari"))
    if str(ilgi).strip()
)
ilgi_df = (
    pd.DataFrame({"ilgi": list(ilgi_sayaci.keys()), "sayi": list(ilgi_sayaci.values())}).sort_values(
        "sayi", ascending=False
    )
    if ilgi_sayaci
    else pd.DataFrame(columns=["ilgi", "sayi"])
)
_bar(ilgi_df, "ilgi", "sayi", ui.t("Top 20 ilgi alanı", "Top 20 interests"), top_n=20)

c3, c4 = st.columns(2)
with c3:
    okul_sayaci = Counter((k.get("okul") or "belirsiz") for k in kullanicilar if k.get("okul"))
    okul_df = (
        pd.DataFrame({"okul": list(okul_sayaci.keys()), "sayi": list(okul_sayaci.values())}).sort_values(
            "sayi", ascending=False
        )
        if okul_sayaci
        else pd.DataFrame(columns=["okul", "sayi"])
    )
    _bar(okul_df, "okul", "sayi", ui.t("Okul kırılımı", "School breakdown"))
with c4:
    sehir_sayaci = Counter((k.get("sehir") or "belirsiz") for k in kullanicilar if k.get("sehir"))
    sehir_df = (
        pd.DataFrame({"sehir": list(sehir_sayaci.keys()), "sayi": list(sehir_sayaci.values())}).sort_values(
            "sayi", ascending=False
        )
        if sehir_sayaci
        else pd.DataFrame(columns=["sehir", "sayi"])
    )
    _bar(sehir_df, "sehir", "sayi", ui.t("Şehir kırılımı", "City breakdown"))

segmentler = db.segmentler_listele()
if not segmentler:
    st.info(ui.t("Segment verisi yok.", "No segment data."))
    if st.button(ui.t("Segmentleri üret", "Generate segments")):
        analyzer.segment_uret()
        st.rerun()
else:
    segment_sayaci = Counter(s.get("segment") or "belirsiz" for s in segmentler)
    segment_df = pd.DataFrame(
        {"segment": list(segment_sayaci.keys()), "sayi": list(segment_sayaci.values())}
    ).sort_values("sayi", ascending=False)
    _bar(segment_df, "segment", "sayi", ui.t("Segment dağılımı", "Segment distribution"))

st.divider()
st.subheader(ui.t("API kullanımı", "API usage"))
son_7_gun = db.son_7_gun_kullanim()
if son_7_gun:
    usage_df = pd.DataFrame(son_7_gun)
    st.plotly_chart(
        ui.plotly_tema(px.bar(usage_df, x="gun", y="input_tokens", title=ui.t("Son 7 gün input token", "Last 7 days input tokens"))),
        width="stretch",
        key="api_input_tokens",
    )
    st.plotly_chart(
        ui.plotly_tema(px.bar(usage_df, x="gun", y="output_tokens", title=ui.t("Son 7 gün output token", "Last 7 days output tokens"))),
        width="stretch",
        key="api_output_tokens",
    )
    st.dataframe(usage_df, width="stretch")
else:
    st.info(ui.t("Son 7 gün API kullanımı yok.", "No API usage in the last 7 days."))

st.divider()
st.subheader(ui.t("CSV indir", "Download CSV"))
st.caption(
    ui.t(
        "Hassas alanlar (semt, kişisel not, ilişki çıkarımı) varsayılan kapalıdır; seçerek ekleyin.",
        "Sensitive fields (district, personal note, relationship inference) are off by default; opt in to include.",
    )
)
csv_semtl = st.checkbox(ui.t("Semt alanını ekle", "Include district"), value=False, key="csv_semt")
csv_kisisel = st.checkbox(ui.t("Kişisel notları ekle", "Include personal notes"), value=False, key="csv_kisisel")
csv_iliski = st.checkbox(ui.t("İlişki çıkarımını ekle", "Include relationship inference"), value=False, key="csv_iliski")
if kullanicilar:
    csv_satirlar: list[dict[str, Any]] = []
    for _k in kullanicilar:
        _s = guvenlik_filtre.csv_satiri_hassas_cikar(
            dict(_k), semt=csv_semtl, kisisel=csv_kisisel, iliski=csv_iliski
        )
        for _alan in ("bio_varliklar", "bio_arastirma", "osint_rapor", "post_gorsel_vlm"):
            if _s.get(_alan):
                try:
                    _obj = json.loads(_s[_alan]) if isinstance(_s[_alan], str) else _s[_alan]
                    _obj = guvenlik_filtre.miras_hassas_temizle(_obj)
                    _s[_alan] = json.dumps(_obj, ensure_ascii=False)
                except (json.JSONDecodeError, TypeError):
                    pass
        csv_satirlar.append(_s)
    csv_veri = pd.DataFrame(csv_satirlar).to_csv(index=False).encode("utf-8-sig")
    st.download_button(
        ui.t("Tümünü CSV indir", "Download all as CSV"),
        data=csv_veri,
        file_name="ig_osint_tumu.csv",
        mime="text/csv",
    )
else:
    st.info(ui.t("İndirilecek kullanıcı yok.", "No users to download."))

st.caption(
    ui.t(
        f"Toplam kullanıcı: {len(kullanicilar)} · Sınıflandırılan: {len(siniflandirilanlar)} · Bugün token: {db.bugun_token_toplam()}",
        f"Total users: {len(kullanicilar)} · Classified: {len(siniflandirilanlar)} · Tokens today: {db.bugun_token_toplam()}",
    )
)

st.divider()
st.subheader(ui.t("v2 Sinyal Sağlığı & Kalite Paneli", "v2 Signal Health & Quality Dashboard"))
saglik = quality.sinyal_saglik_ozeti()
saglik_sekmesi, kalite_sekmesi = st.tabs(
    [ui.t("Sinyal Sağlığı", "Signal Health"), ui.t("Kalite", "Quality")]
)
with saglik_sekmesi:
    s1, s2, s3, s4, s5 = st.columns(5)
    s1.metric("Pass 1", saglik["pass1"])
    s2.metric("Pass 2", saglik["pass2"])
    s3.metric("Pass 3 Uzman", saglik["pass3"])
    s4.metric("Çelişkili", f"{saglik['celiskili_sayisi']} (%{saglik['celiski_orani']*100:.1f})")
    s5.metric("Ground Truth", saglik["ground_truth_sayisi"])
    st.caption(
        f"Bot Şüphesi: {saglik['bot_sayisi']} · Boş Profil: {saglik['bos_profil_sayisi']} · "
        f"Değerlendirilen: {saglik['degerlendirilen']} · "
        f"İnceleme Kuyruğu: {saglik['inceleme_kuyrugu']}"
    )
with kalite_sekmesi:
    kalite_paneli.ciz()

st.warning(KVKK_UYARISI)
