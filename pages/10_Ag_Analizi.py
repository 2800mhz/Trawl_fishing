"""Ağ Analizi: tek hesabın takipçi/takip ağını ve biolarını analiz eder."""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import streamlit as st

import db
import ig_client
from config import (
    AG_AG_LIMIT_MAX,
    AG_GUNLUK_PROFIL_LIMIT,
    AG_PARTI_BOYUTU,
    AG_PARALEL_SAYISI,
    KVKK_UYARISI,
)
from modules import network_intel, pipeline, profil, ui

ui.tema_uygula()
st.title(ui.t("Ağ Analizi", "Network Analysis"))
st.warning(ui.t(KVKK_UYARISI, "This tool collects personal data (OSINT). Usage responsibility belongs to the user."))
db.kur()

aktif = profil.aktif_profil()
st.caption(
    ui.t(
        f"Çalışma alanı: **{aktif.get('ad')}** · Ağ hedefleri ve toplanan üyeler bu alana özeldir.",
        f"Workspace: **{aktif.get('ad')}** · Network targets and collected members belong to this workspace.",
    )
)


def _sayi(deger) -> str:
    try:
        sayi = int(deger or 0)
    except (TypeError, ValueError):
        sayi = 0
    return f"{sayi:,}" if ui.dil_al() == "en" else f"{sayi:,}".replace(",", ".")


def _iliski_etiket(deger: str) -> str:
    return {
        "takipçi": ui.t("takipçi", "follower"),
        "takip": ui.t("takip", "following"),
        "karşılıklı": ui.t("karşılıklı", "mutual"),
        "bilinmiyor": ui.t("bilinmiyor", "unknown"),
    }.get(deger, deger)


EVET = ui.t("evet", "yes")


def _hata_metni(exc: Exception) -> str:
    metin = str(exc)
    kucuk = metin.lower()
    if "login_required" in kucuk:
        return ui.t(
            "Instagram oturumu bu istek için geçersiz görünüyor (login_required) ve otomatik "
            "yeniden deneme de başarısız oldu. Ayarlar sayfasından oturumu yenileyip tekrar deneyin.",
            "The Instagram session looks invalid for this request (login_required) and the automatic "
            "retry failed too. Refresh the session on the Settings page and try again.",
        )
    if (
        "429" in metin
        or "too many requests" in kucuk
        or "throttled" in kucuk
        or "feedback_required" in kucuk
        or ("400 client error" in kucuk and "graphql/query" in kucuk)
    ):
        return ui.t(
            "Instagram bu isteği geçici olarak sınırlandırdı (429/400). Bir süre bekleyip tekrar deneyin.",
            "Instagram temporarily rate-limited this request (429/400). Wait a while and retry.",
        )
    if "usernotfound" in kucuk or "user not found" in kucuk or "hesabı bulunamadı" in kucuk:
        return ui.t(
            "Hesap bulunamadı veya kullanıcı adı yanlış.",
            "Account not found or username is incorrect.",
        )
    return metin

st.caption(
    ui.t(
        "Bir hesabın takipçilerini ve takip ettiklerini çeker; biolarındaki şehir, okul, bölüm ve "
        "ilgi alanlarını çıkarır. Takip atmaz, sadece herkese açık / erişilebilen veriyi işler.",
        "Collects a target's followers and following, then extracts city, school, department and "
        "interest signals from their bios. It never follows anyone automatically.",
    )
)

# ------------------------------ Kayıtlı ağlar ------------------------------

kayitli_aglar = db.ag_hedefleri()
if kayitli_aglar:
    with st.expander(ui.t("Kayıtlı ağlar", "Saved networks"), expanded=False):
        secenekler = [k["username"] for k in kayitli_aglar]
        secili_ag = st.selectbox(ui.t("Daha önce çekilen ağ", "Previously collected network"), secenekler)
        if st.button(ui.t("Bu ağı aç", "Open this network")):
            st.session_state["ag_hedef"] = secili_ag
            st.session_state.pop("ag_erisim", None)
            st.rerun()

aktif_hedef = str(st.session_state.get("ag_hedef") or "")

# ------------------------------ Ağ çekme ------------------------------

st.subheader(ui.t("Hesap ağı çek", "Collect account network"))
with st.form("ag_cek_formu"):
    f1, f2, f3 = st.columns([1.6, 1.2, 1])
    hedef_girdi = f1.text_input(
        ui.t("Hedef hesap", "Target account"),
        value=aktif_hedef,
        placeholder="@username",
    )
    iliski_sec = f2.selectbox(
        ui.t("Ağ yönü", "Network direction"),
        options=["both", "follower", "following"],
        format_func=lambda x: {
            "both": ui.t("Takipçi + takip", "Followers + following"),
            "follower": ui.t("Sadece takipçiler", "Followers only"),
            "following": ui.t("Sadece takip edilenler", "Following only"),
        }[x],
    )
    limit_sec = f3.selectbox(
        ui.t("Üye limiti", "Member limit"),
        options=[100, 250, 500, 1000, AG_AG_LIMIT_MAX],
        index=1,
        format_func=lambda x: (
            ui.t(f"Tümü (max {AG_AG_LIMIT_MAX})", f"All (max {AG_AG_LIMIT_MAX})")
            if x == AG_AG_LIMIT_MAX
            else f"{x:,}".replace(",", ".")
        ),
    )
    b1, b2 = st.columns(2)
    kontrol = b1.form_submit_button(ui.t("Erişimi kontrol et", "Check access"))
    cek = b2.form_submit_button(ui.t("Ağı çek", "Collect network"), type="primary")

if kontrol:
    hedef = hedef_girdi.strip().lstrip("@").lower()
    if not hedef:
        st.error(ui.t("Kullanıcı adı zorunludur.", "Username is required."))
    else:
        st.session_state["ag_hedef"] = hedef
        aktif_hedef = hedef
        try:
            client = ig_client.client_al()
            durum = network_intel.erisim_durumu(client, hedef)
            st.session_state["ag_erisim"] = durum
        except Exception as exc:
            st.error(ui.t(f"Erişim kontrolü başarısız: {_hata_metni(exc)}", f"Access check failed: {_hata_metni(exc)}"))
            db.log_yaz("HATA", "ag_erisim", str(exc))

if cek:
    hedef = hedef_girdi.strip().lstrip("@").lower()
    if hedef:
        st.session_state["ag_hedef"] = hedef
        aktif_hedef = hedef
    if not hedef:
        st.error(ui.t("Kullanıcı adı zorunludur.", "Username is required."))
        aktif_hedef = ""
    elif pipeline.OTOMATIK_PIPELINE.durum_al().get("calisiyor"):
        st.error(
            ui.t(
                "Otomatik pipeline çalışıyor. Aynı Instagram oturumunda eşzamanlı ağ çekimi yapılamaz.",
                "The automatic pipeline is running. Network collection cannot run concurrently on the same session.",
            )
        )
    elif network_intel.ZENGINLESTIRICI.durum_al().get("calisiyor"):
        st.error(
            ui.t(
                "Bio zenginleştirme çalışıyor. Önce DUR ile durdurun.",
                "Bio enrichment is running. Stop it with DUR first.",
            )
        )
    else:
        durum_kutusu = None
        try:
            client = ig_client.client_al()
            st.session_state["ag_erisim"] = network_intel.erisim_durumu(client, hedef)
            if not st.session_state["ag_erisim"]["erisilebilir"]:
                st.error(st.session_state["ag_erisim"]["neden"])
            else:
                durum_kutusu = st.status(
                    ui.t(f"{hedef} ağı çekiliyor...", f"Collecting {hedef} network..."),
                    expanded=True,
                )

                # İlerleme satırları durum kutusunda birikir; bitince kutu kapanır,
                # böylece sayfada dağınık bilgi kutusu yığını kalmaz.
                def ilerleme(mesaj: str) -> None:
                    durum_kutusu.write(mesaj)

                sonuc = network_intel.ag_cek(
                    client,
                    hedef,
                    iliski=iliski_sec,
                    limit=int(limit_sec),
                    ilerleme_cb=ilerleme,
                    durum=st.session_state["ag_erisim"],
                )
                st.session_state["ag_hedef"] = hedef
                aktif_hedef = hedef
                durum_kutusu.update(
                    label=ui.t("Ağ çekildi.", "Network collected."),
                    state="complete",
                    expanded=False,
                )
                st.success(
                    ui.t(
                        f"Takipçi: {sonuc['follower']} · Takip edilen: {sonuc['following']}",
                        f"Followers: {sonuc['follower']} · Following: {sonuc['following']}",
                    )
                )
                limit_asildi = (
                    (
                        iliski_sec in {"both", "follower"}
                        and int(sonuc.get("follower_count") or 0) > int(sonuc.get("istenen_limit") or 0)
                    )
                    or (
                        iliski_sec in {"both", "following"}
                        and int(sonuc.get("following_count") or 0) > int(sonuc.get("istenen_limit") or 0)
                    )
                )
                if limit_asildi:
                    st.warning(
                        ui.t(
                            f"Hesabın ağı seçilen {sonuc['istenen_limit']} üye limitinden büyük. "
                            "Daha fazlası için üye limitini artırın veya config.py içindeki AG_AG_LIMIT_MAX değerini yükseltin.",
                            f"The account network is larger than the selected {sonuc['istenen_limit']} member limit. "
                            "Increase the member limit or AG_AG_LIMIT_MAX in config.py to collect more.",
                        )
                    )
                for hata in sonuc.get("hatalar") or []:
                    st.warning(_hata_metni(Exception(hata)))
        except network_intel.OturumGerekli as exc:
            if durum_kutusu is not None:
                durum_kutusu.update(
                    label=ui.t("Ağ çekilemedi.", "Network collection failed."),
                    state="error",
                    expanded=True,
                )
            st.error(_hata_metni(exc))
            db.log_yaz("HATA", "ag_cek", str(exc))
        except PermissionError as exc:
            if durum_kutusu is not None:
                durum_kutusu.update(
                    label=ui.t("Ağ çekilemedi.", "Network collection failed."),
                    state="error",
                    expanded=True,
                )
            st.error(str(exc))
        except Exception as exc:
            if durum_kutusu is not None:
                durum_kutusu.update(
                    label=ui.t("Ağ çekilemedi.", "Network collection failed."),
                    state="error",
                    expanded=True,
                )
            st.error(ui.t(f"Ağ çekilemedi: {_hata_metni(exc)}", f"Network collection failed: {_hata_metni(exc)}"))
            db.log_yaz("HATA", "ag_cek", str(exc))

# Erişim kartı
erisim = st.session_state.get("ag_erisim")
if erisim and erisim.get("username") == aktif_hedef:
    if erisim.get("erisilebilir"):
        st.info(erisim.get("neden") or "")
    else:
        st.error(erisim.get("neden") or "")
    e1, e2, e3, e4 = st.columns(4)
    e1.metric(ui.t("Takipçi", "Followers"), _sayi(erisim.get('follower_count')))
    e2.metric(ui.t("Takip", "Following"), _sayi(erisim.get('following_count')))
    e3.metric(ui.t("Post", "Posts"), _sayi(erisim.get('media_count')))
    e4.metric(ui.t("Hesap", "Account"), ui.t("Gizli", "Private") if erisim.get("is_private") else ui.t("Herkese açık", "Public"))
    if erisim.get("bio"):
        st.caption(f"**{ui.t('Hedef biyografi', 'Target bio')}:** {erisim['bio']}")

if not aktif_hedef:
    st.info(
        ui.t(
            "Başlamak için bir hesap adı girip 'Ağı çek' butonuna basın.",
            "Enter an account name and press 'Collect network' to start.",
        )
    )
    st.stop()

# ------------------------------ Analiz ------------------------------

analiz = network_intel.ag_analiz(aktif_hedef)
uyeler = analiz["uyeler"]
if not uyeler:
    st.warning(
        ui.t(
            "Bu hesap için kayıtlı ağ üyesi yok. Önce ağı çekin.",
            "No network members saved for this account. Collect the network first.",
        )
    )
    st.stop()

bekleyen = len(db.ag_bekleyen_profiller(aktif_hedef))
bugun_zengin = db.ag_bugun_zenginlestirilen()

st.divider()
st.subheader(ui.t(f"@{aktif_hedef} ağ özeti", f"@{aktif_hedef} network summary"))
k1, k2, k3, k4 = st.columns(4)
k1.metric(ui.t("Toplam üye", "Total members"), _sayi(analiz["toplam"]))
k2.metric(ui.t("Takipçi", "Followers"), _sayi(analiz["takipci"]))
k3.metric(ui.t("Takip edilen", "Following"), _sayi(analiz["takip_edilen"]))
k4.metric(ui.t("Karşılıklı", "Mutual"), _sayi(analiz["karsilikli"]))

k5, k6, k7, k8 = st.columns(4)
k5.metric(ui.t("Bio hazır", "Bio ready"), f"{_sayi(analiz['bio_var'])} / {_sayi(analiz['toplam'])}")
k6.metric(ui.t("Konum bulundu", "Location found"), _sayi(analiz["konum_var"]))
k7.metric(ui.t("Okul bulundu", "School found"), _sayi(analiz["okul_var"]))
k8.metric(ui.t("Liker kesişimi", "Liker overlap"), _sayi(analiz["liker_kesisim"]))

tr_sinyal: list[str] = []
en_sinyal: list[str] = []
if analiz["sehirler"]:
    ilk = analiz["sehirler"][0]
    tr_sinyal.append(f"en güçlü şehir {ilk['kategori']} ({_sayi(ilk['sayi'])} üye)")
    en_sinyal.append(f"top city {ilk['kategori']} ({_sayi(ilk['sayi'])} members)")
if analiz["okullar"]:
    ilk = analiz["okullar"][0]
    tr_sinyal.append(f"en yaygın okul {ilk['kategori']} ({_sayi(ilk['sayi'])} üye)")
    en_sinyal.append(f"top school {ilk['kategori']} ({_sayi(ilk['sayi'])} members)")
if analiz["ilgi_alanlari"]:
    ilk = analiz["ilgi_alanlari"][0]
    tr_sinyal.append(f"en sık ilgi alanı {ilk['kategori']} ({_sayi(ilk['sayi'])} üye)")
    en_sinyal.append(f"top interest {ilk['kategori']} ({_sayi(ilk['sayi'])} members)")
if tr_sinyal:
    st.info(ui.t("Ağ sinyali — " + " · ".join(tr_sinyal), "Network signal — " + " · ".join(en_sinyal)))

# ------------------------------ Bio zenginleştirme ------------------------------

z_durum = network_intel.ZENGINLESTIRICI.durum_al()
if (
    z_durum.get("calisiyor")
    and z_durum.get("profil_id")
    and z_durum.get("profil_id") != str(aktif.get("id"))
):
    st.warning(
        ui.t(
            f"Bio zenginleştirme başka bir çalışma alanında çalışıyor "
            f"(`{z_durum.get('profil_id')}`). Bu alanda yeni iş başlatmadan önce DUR ile durdurun.",
            f"Bio enrichment is running in another workspace "
            f"(`{z_durum.get('profil_id')}`). Stop it with STOP before starting work here.",
        )
    )

with st.expander(ui.t("Bio zenginleştirme", "Bio enrichment"), expanded=bekleyen > 0):
    z1, z2, z3, z4, z5 = st.columns(5)
    z1.metric(ui.t("Bekleyen profil", "Pending profiles"), _sayi(bekleyen))
    z2.metric(ui.t("Bugün çekilen", "Fetched today"), _sayi(bugun_zengin))
    z3.metric(ui.t("Günlük limit", "Daily limit"), _sayi(AG_GUNLUK_PROFIL_LIMIT))
    z4.metric(ui.t("Kalan limit", "Remaining"), _sayi(max(0, AG_GUNLUK_PROFIL_LIMIT - bugun_zengin)))
    z5.metric(
        ui.t("Paralel / parti", "Parallel / batch"),
        f"{AG_PARALEL_SAYISI} / {AG_PARTI_BOYUTU}",
    )
    st.caption(
        ui.t(
            f"Instagram'da toplu bio endpointi yok; profiller {AG_PARALEL_SAYISI} paralel istekle ve "
            f"{AG_PARTI_BOYUTU}'arlı partiler halinde çekilir. Her işçi istekler arasında "
            f"{network_intel.AG_PROFIL_SLEEP[0]}-{network_intel.AG_PROFIL_SLEEP[1]} sn bekler. "
            f"Günde en fazla {AG_GUNLUK_PROFIL_LIMIT} profil; kaldığı yerden devam eder.",
            f"Instagram has no bulk bio endpoint; profiles are fetched with {AG_PARALEL_SAYISI} parallel "
            f"requests in batches of {AG_PARTI_BOYUTU}. Each worker waits "
            f"{network_intel.AG_PROFIL_SLEEP[0]}-{network_intel.AG_PROFIL_SLEEP[1]}s between requests. "
            f"Max {AG_GUNLUK_PROFIL_LIMIT}/day; resumes where it left off.",
        )
    )

    bstart, bstop, brefresh, blocal = st.columns(4)
    limit_dolu = bugun_zengin >= AG_GUNLUK_PROFIL_LIMIT
    if bstart.button(
        ui.t("Zenginleştirmeyi başlat", "Start enrichment"),
        type="primary",
        disabled=bekleyen == 0 or limit_dolu,
    ):
        if pipeline.OTOMATIK_PIPELINE.durum_al().get("calisiyor"):
            st.error(ui.t("Otomatik pipeline çalışıyor; önce onu durdurun.", "Stop the automatic pipeline first."))
        else:
            try:
                client = ig_client.client_al()
                network_intel.ZENGINLESTIRICI.baslat(client, aktif_hedef)
                st.rerun()
            except Exception as exc:
                st.error(ui.t(f"Başlatılamadı: {_hata_metni(exc)}", f"Could not start: {_hata_metni(exc)}"))
                db.log_yaz("HATA", "ag_zenginlestirme", str(exc))

    if bstop.button(ui.t("DUR", "STOP"), disabled=not network_intel.ZENGINLESTIRICI.durum_al().get("calisiyor")):
        network_intel.ZENGINLESTIRICI.durdur()
        st.warning(ui.t("Dur isteği gönderildi.", "Stop requested."))

    if brefresh.button(ui.t("Durumu yenile", "Refresh status")):
        st.rerun()

    if blocal.button(ui.t("Yerel yeniden ayrıştır", "Reparse locally")):
        sayi = network_intel.yerel_parse(aktif_hedef)
        st.success(ui.t(f"{sayi} bio yeniden ayrıştırıldı.", f"{sayi} bios reparsed."))
        st.rerun()

    durum = network_intel.ZENGINLESTIRICI.durum_al()
    if durum.get("calisiyor") or durum.get("islenen"):
        if durum.get("toplam"):
            st.progress(min(1.0, durum["islenen"] / max(1, durum["toplam"])))
        st.caption(
            ui.t(
                f"Durum: {'çalışıyor' if durum['calisiyor'] else 'durdu'} · "
                f"işlenen {durum['islenen']} / {durum['toplam']} · "
                f"hız {durum.get('hiz', 0)} profil/dk · paralel {durum.get('paralel', AG_PARALEL_SAYISI)} · "
                f"bugün {durum['bugun']} / {durum['gunluk_limit']}",
                f"Status: {'running' if durum['calisiyor'] else 'stopped'} · "
                f"processed {durum['islenen']} / {durum['toplam']} · "
                f"speed {durum.get('hiz', 0)} profiles/min · parallel {durum.get('paralel', AG_PARALEL_SAYISI)} · "
                f"today {durum['bugun']} / {durum['gunluk_limit']}",
            )
        )
        if durum.get("son_hata"):
            st.warning(durum["son_hata"])
        with st.expander(ui.t("Zenginleştirme logu", "Enrichment log"), expanded=False):
            if durum.get("mesajlar"):
                log_df = pd.DataFrame(durum["mesajlar"])
                log_df["ts"] = log_df["ts"].apply(db.lokal_zaman)
                st.dataframe(log_df, width="stretch", hide_index=True)
            else:
                st.info(ui.t("Henüz log yok.", "No log yet."))

# ------------------------------ Filtreler ------------------------------

with st.expander(ui.t("Filtreler", "Filters"), expanded=True):
    h1, h2, h3 = st.columns(3)
    iliski_f = h1.multiselect(
        ui.t("İlişki", "Relation"),
        options=["takipçi", "takip", "karşılıklı"],
        placeholder=ui.t("Tümü", "All"),
        format_func=_iliski_etiket,
    )
    sehir_f = h2.multiselect(
        ui.t("Şehir", "City"),
        options=[x["kategori"] for x in analiz["sehirler"]],
        placeholder=ui.t("Tümü", "All"),
    )
    okul_f = h3.multiselect(
        ui.t("Okul", "School"),
        options=[x["kategori"] for x in analiz["okullar"]],
        placeholder=ui.t("Tümü", "All"),
    )
    h4, h5, h6 = st.columns(3)
    ilgi_f = h4.multiselect(
        ui.t("İlgi alanı", "Interest"),
        options=[x["kategori"] for x in analiz["ilgi_alanlari"]],
        placeholder=ui.t("Tümü", "All"),
    )
    arama = h5.text_input(ui.t("Ara", "Search"), placeholder=ui.t("username, isim veya bio", "username, name or bio"))
    min_takipci = h6.number_input(ui.t("Min. takipçi", "Min. followers"), min_value=0, value=0, step=100)
    h7, h8 = st.columns(2)
    sadece_bio = h7.checkbox(ui.t("Sadece biyografisi olanlar", "Only with bio"))
    sadece_liker = h8.checkbox(ui.t("Sadece liker kesişimi", "Only liker overlap"))

df = pd.DataFrame(uyeler)
mask = pd.Series(True, index=df.index)
if iliski_f:
    mask &= df["iliski"].isin(iliski_f)
if sehir_f:
    mask &= df["sehir_cikarim"].isin(sehir_f)
if okul_f:
    mask &= df["okullar"].apply(lambda xs: any(x in okul_f for x in xs))
if ilgi_f:
    mask &= df["ilgi_alanlari"].apply(lambda xs: any(x in ilgi_f for x in xs))
if arama.strip():
    metin = arama.strip().lower()
    mask &= (
        df["username"].fillna("").str.lower().str.contains(metin, regex=False)
        | df["full_name"].fillna("").str.lower().str.contains(metin, regex=False)
        | df["bio"].fillna("").str.lower().str.contains(metin, regex=False)
    )
if min_takipci:
    mask &= pd.to_numeric(df["follower_count"], errors="coerce").fillna(0) >= int(min_takipci)
if sadece_bio:
    mask &= df["bio_var"]
if sadece_liker:
    mask &= df["liker_kesisim"]

filtreli = df[mask].copy()
st.caption(
    ui.t(
        f"Filtre: {len(filtreli)} / {len(df)} üye.",
        f"Filter: {len(filtreli)} / {len(df)} members.",
    )
)

if filtreli.empty:
    st.info(ui.t("Filtreye uyan üye yok.", "No members match the filters."))
else:
    # ------------------------------ Grafikler ------------------------------
    def _counter(seri: pd.Series) -> pd.DataFrame:
        sayac = seri.value_counts()
        return pd.DataFrame({"kategori": sayac.index, "sayi": sayac.values})

    sehir_df = _counter(
        filtreli["sehir_cikarim"].replace("", pd.NA).dropna()
    ).head(15)
    okul_df = _counter(
        filtreli["okullar"].explode().dropna()
    ).head(15)
    bolum_df = _counter(
        filtreli["bolumler"].explode().dropna()
    ).head(15)
    ilgi_df = _counter(
        filtreli["ilgi_alanlari"].explode().dropna()
    ).head(20)

    def _yatay_bar(veri: pd.DataFrame, baslik: str, anahtar: str) -> None:
        if veri.empty:
            st.info(ui.t("Veri yok.", "No data."))
            return
        grafik = veri.iloc[::-1]
        fig = px.bar(grafik, x="sayi", y="kategori", orientation="h", title=baslik)
        fig.update_layout(xaxis_title=None, yaxis_title=None)
        st.plotly_chart(ui.plotly_tema(fig), width="stretch", key=anahtar)

    c1, c2 = st.columns(2)
    with c1:
        _yatay_bar(sehir_df, ui.t("Şehir dağılımı", "City distribution"), "ag_sehir")
    with c2:
        _yatay_bar(okul_df, ui.t("Okul dağılımı", "School distribution"), "ag_okul")

    c3, c4 = st.columns(2)
    with c3:
        _yatay_bar(ilgi_df, ui.t("İlgi alanları", "Interests"), "ag_ilgi")
    with c4:
        _yatay_bar(bolum_df, ui.t("Bölüm dağılımı", "Department distribution"), "ag_bolum")

    # ------------------------------ Tablo ------------------------------
    st.subheader(ui.t("Ağ üyeleri", "Network members"))
    goster = pd.DataFrame(
        {
            ui.t("Kullanıcı", "Username"): filtreli["username"],
            ui.t("İlişki", "Relation"): filtreli["iliski"].map(_iliski_etiket),
            ui.t("İsim", "Name"): filtreli["full_name"].fillna(""),
            ui.t("Şehir", "City"): filtreli["sehir_cikarim"].fillna(""),
            ui.t("Okul", "School"): filtreli["okullar"].apply(lambda x: ", ".join(x)),
            ui.t("Bölüm", "Department"): filtreli["bolumler"].apply(lambda x: ", ".join(x)),
            ui.t("İlgi", "Interests"): filtreli["ilgi_alanlari"].apply(lambda x: ", ".join(x)),
            ui.t("Takipçi", "Followers"): pd.to_numeric(filtreli["follower_count"], errors="coerce").fillna(0).astype(int),
            ui.t("Takip", "Following"): pd.to_numeric(filtreli["following_count"], errors="coerce").fillna(0).astype(int),
            ui.t("Liker", "Liker"): filtreli["liker_kesisim"].map({True: EVET, False: ""}),
            ui.t("Gizli", "Private"): filtreli["is_private"].map({1: EVET, 0: ""}),
            ui.t("Doğrulanmış", "Verified"): filtreli["is_verified"].map({1: EVET, 0: ""}),
            "Bio": filtreli["bio"].fillna(""),
        }
    )
    st.dataframe(goster, width="stretch", hide_index=True)
    st.download_button(
        ui.t("Ağ üyelerini CSV indir", "Download members as CSV"),
        data=goster.to_csv(index=False).encode("utf-8-sig"),
        file_name=f"ag_{aktif_hedef}.csv",
        mime="text/csv",
    )

    # ------------------------------ Özet tablolar ------------------------------
    t1, t2 = st.columns(2)
    with t1:
        st.markdown(f"**{ui.t('En çok takipçisi olanlar', 'Top by followers')}**")
        filtreli["_takipci_sayi"] = pd.to_numeric(filtreli["follower_count"], errors="coerce").fillna(0).astype(int)
        top_df = filtreli.nlargest(15, "_takipci_sayi")[
            ["username", "iliski", "_takipci_sayi", "sehir_cikarim", "okullar"]
        ].copy()
        top_df.columns = [
            ui.t("Kullanıcı", "Username"),
            ui.t("İlişki", "Relation"),
            ui.t("Takipçi", "Followers"),
            ui.t("Şehir", "City"),
            ui.t("Okul", "School"),
        ]
        top_df[ui.t("Okul", "School")] = top_df[ui.t("Okul", "School")].apply(lambda x: ", ".join(x))
        top_df[ui.t("İlişki", "Relation")] = top_df[ui.t("İlişki", "Relation")].map(_iliski_etiket)
        st.dataframe(top_df, width="stretch", hide_index=True)
    with t2:
        st.markdown(f"**{ui.t('Liker kesişimi', 'Liker overlap')}**")
        kesisim_df = filtreli[filtreli["liker_kesisim"]].nlargest(15, "liker_sayfa")[
            ["username", "iliski", "liker_sayfa", "liker_kayit"]
        ].copy()
        kesisim_df.columns = [
            ui.t("Kullanıcı", "Username"),
            ui.t("İlişki", "Relation"),
            ui.t("Sayfa", "Pages"),
            ui.t("Kayıt", "Records"),
        ]
        if kesisim_df.empty:
            st.info(ui.t("Kesişim yok.", "No overlap."))
        else:
            st.dataframe(kesisim_df, width="stretch", hide_index=True)

st.warning(ui.t(KVKK_UYARISI, "This tool collects personal data (OSINT). Usage responsibility belongs to the user."))
