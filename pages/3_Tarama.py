"""Tarama: hedef yönetimi, tek discovery ve otomatik pipeline."""

from __future__ import annotations

import pandas as pd
import streamlit as st

import db
import ig_client
from config import DISCOVERY_POST_SAYISI, GUNLUK_LIKER_LIMIT, KVKK_UYARISI
from modules import discovery, discovery_v2, pipeline, profil, ui, vlm_analyzer

ui.tema_uygula()
st.title(ui.t("Tarama", "Discovery & Scanning"))
st.warning(ui.t(KVKK_UYARISI, "This tool collects personal data (OSINT). Usage responsibility belongs to the user."))
db.kur()

hedefler = db.hedef_listele(aktif=True)
otomatik = pipeline.OTOMATIK_PIPELINE
durum = otomatik.durum_al()
aktif = profil.aktif_profil()
st.caption(
    f"Çalışma alanı: **{aktif.get('ad')}** · Bu alanın bugünkü tokenı: "
    f"{db.bugun_token_toplam():,} · Tüm alanlar: {db.bugun_token_toplam_global():,}".replace(",", ".")
)

# KPI
c1, c2, c3, c4 = st.columns(4)
c1.metric(ui.t("Toplam liker", "Total Likers"), db.liker_sayisi())
c2.metric(ui.t("Aktif hedef", "Active Targets"), len(hedefler))
c3.metric(ui.t("Bugün benzersiz", "Unique Today"), db.liker_gunluk_benzersiz_sayisi())
c4.metric(ui.t("Kuyruk", "Queue"), durum["kuyruk"])

hedef_tab, tek_tab, oto_tab = st.tabs([
    ui.t("Hedef sayfalar", "Target Pages"),
    ui.t("Tek tarama", "Single Scan"),
    ui.t("Otomatik pipeline", "Auto Pipeline"),
])

# ------------------------------ Hedefler ------------------------------
with hedef_tab:
    st.subheader("Hedef sayfa ekle")
    with st.form("hedef_ekle_formu"):
        username = st.text_input("Hedef meme sayfası username", placeholder="meme_sayfasi")
        post_sayisi = st.number_input("Post sayısı", min_value=1, max_value=50, value=DISCOVERY_POST_SAYISI, step=1)
        gunluk_liker_limit = st.number_input(
            "Bu sayfa için günlük liker limiti (0 = varsayılan)",
            min_value=0,
            max_value=100_000,
            value=GUNLUK_LIKER_LIMIT,
            step=10,
            help="Sadece bu hedef sayfadan günlük toplanacak liker sayısını sınırlar.",
        )
        ekle = st.form_submit_button("Hedef sayfa ekle")

    if ekle:
        if not username.strip():
            st.error("Kullanıcı adı zorunludur.")
        else:
            db.hedef_ekle(
                username.strip().lstrip("@").lower(),
                int(post_sayisi),
                int(gunluk_liker_limit),
            )
            st.success("Hedef sayfa eklendi.")
            st.rerun()

    st.divider()
    st.subheader("Aktif hedef sayfalar")
    if hedefler:
        gunluk_sayilar = db.liker_gunluk_sayilari()
        hedef_df = pd.DataFrame(
            [
                {
                    "username": h["username"],
                    "post_sayisi": int(h.get("post_sayisi") or DISCOVERY_POST_SAYISI),
                    "gunluk_liker_limit": int(h.get("gunluk_liker_limit") or 0),
                    "bugun_liker": int(gunluk_sayilar.get(h["username"], 0)),
                    "eklenme_ts": db.lokal_zaman(h.get("eklenme_ts")),
                    "son_tarama_ts": db.lokal_zaman(h.get("son_tarama_ts")),
                }
                for h in hedefler
            ]
        )
        st.dataframe(hedef_df, width="stretch", hide_index=True)

        hedef_secimi = st.selectbox("İşlem yapılacak hedef sayfa", [h["username"] for h in hedefler])
        secili_hedef = next((h for h in hedefler if h["username"] == hedef_secimi), hedefler[0])
        secili_limit = discovery.etkin_gunluk_limit(secili_hedef.get("gunluk_liker_limit"))
        st.caption(
            f"**{hedef_secimi}** · post_sayisi={secili_hedef.get('post_sayisi', DISCOVERY_POST_SAYISI)} · "
            f"günlük liker limiti={secili_limit} · bugün={gunluk_sayilar.get(hedef_secimi, 0)} · "
            f"son tarama={db.lokal_zaman(secili_hedef.get('son_tarama_ts')) or 'henüz yok'}"
        )
        sil_col, tani_col = st.columns(2)
        if sil_col.button("Hedef sayfayı sil"):
            db.hedef_sil(hedef_secimi)
            st.success("Hedef sayfa silindi.")
            st.rerun()
        if tani_col.button("Sayfa teşhisi"):
            try:
                client = ig_client.client_al()
                sayfa_teşhisi = discovery.sayfa_diagnostik(client, hedef_secimi, post_sayisi=1)
                st.json(sayfa_teşhisi)
            except Exception as exc:
                st.error(f"Sayfa teşhisi başarısız: {exc}")

        st.divider()
        st.subheader("Günlük liker limitleri")
        st.caption(
            "Her hedef sayfanın günlük liker limitini ayrı ayrı değiştirebilirsiniz. "
            f"**0 = varsayılan ({GUNLUK_LIKER_LIMIT})**. Global varsayılan `config.py` içindeki "
            "`GUNLUK_LIKER_LIMIT` ile değişir. Sayaçlar UTC gününe göre sıfırlanır."
        )
        limit_df = hedef_df[["username", "gunluk_liker_limit", "bugun_liker"]].copy()
        limit_df["kalan"] = limit_df.apply(
            lambda satir: max(
                0,
                discovery.etkin_gunluk_limit(satir["gunluk_liker_limit"])
                - int(satir["bugun_liker"]),
            ),
            axis=1,
        )
        duzenlenen_limitler = st.data_editor(
            limit_df,
            hide_index=True,
            width="stretch",
            disabled=["username", "bugun_liker", "kalan"],
            column_config={
                "username": st.column_config.TextColumn("Hedef sayfa"),
                "gunluk_liker_limit": st.column_config.NumberColumn(
                    "Günlük limit (0 = varsayılan)",
                    min_value=0,
                    max_value=100_000,
                    step=10,
                    help="Sadece bu hedef sayfadan günlük toplanacak liker sayısı.",
                ),
                "bugun_liker": st.column_config.NumberColumn("Bugün toplanan"),
                "kalan": st.column_config.NumberColumn("Kalan"),
            },
            key="hedef_gunluk_limit_editor",
        )
        if st.button("Limitleri kaydet", type="primary"):
            for _, satir in duzenlenen_limitler.iterrows():
                db.hedef_gunluk_limit_ayarla(
                    str(satir["username"]),
                    int(satir["gunluk_liker_limit"] or 0),
                )
            st.success("Günlük liker limitleri kaydedildi.")
            st.rerun()
    else:
        st.info("Aktif hedef sayfa yok.")

# ------------------------------ Tek tarama ------------------------------
with tek_tab:
    st.subheader("Seçili aktif hedefleri tara")
    if not hedefler:
        st.info("Önce Hedef sayfalar sekmesinden hedef ekleyin.")

    v2_c1, v2_c2, v2_c3 = st.columns(3)
    akilli_kesif_v2 = v2_c1.toggle("Akıllı Keşif (v2 post skoru + co-occurrence)", value=True)
    yorumcu_topla = v2_c2.checkbox("Yorumcuları da topla (max 100/post)", value=False, disabled=not akilli_kesif_v2)
    son_48_saat = v2_c3.checkbox("Sadece son 48 saat postları", value=False, disabled=not akilli_kesif_v2)

    if st.button("Taramayı başlat", type="primary", disabled=not hedefler):
        log_mesajlari: list[str] = []
        status = st.status("Tarama çalışıyor...", expanded=True)
        canli_log = st.empty()
        hata_kutusu = st.empty()

        try:
            client = ig_client.client_al()
        except Exception as exc:
            st.error(f"Instagram session yok: {exc}")
            st.stop()

        toplam_cekilen = 0
        tarama_hatalari: list[str] = []

        for idx, hedef in enumerate(hedefler, start=1):
            sayfa = hedef["username"]
            status.update(label=f"Sayfa {idx}/{len(hedefler)}: {sayfa}")
            log_mesajlari.append(f"**{sayfa}** taraması başladı.")
            canli_log.markdown("\n\n".join(log_mesajlari[-30:]))

            def ilerleme(i: int, total: int, mesaj: str, sayfa: str = sayfa) -> None:
                log_mesajlari.append(f"{sayfa}: {mesaj}")
                canli_log.markdown("\n\n".join(log_mesajlari[-30:]))

            try:
                if akilli_kesif_v2:
                    sonuc = discovery_v2.sayfa_tara_v2(
                        client,
                        sayfa,
                        int(hedef.get("post_sayisi") or DISCOVERY_POST_SAYISI),
                        yorumcu_topla=yorumcu_topla,
                        son_48_saat=son_48_saat,
                        ilerleme_callback=ilerleme,
                    )
                else:
                    sonuc = discovery.sayfa_tara(
                        client,
                        sayfa,
                        int(hedef.get("post_sayisi") or DISCOVERY_POST_SAYISI),
                        ilerleme,
                        gunluk_limit=hedef.get("gunluk_liker_limit"),
                    )
                toplam_cekilen += int(sonuc.get("cekilen_liker") or 0)
                for hata in sonuc.get("hatalar") or []:
                    tarama_hatalari.append(f"{sayfa}: {hata}")
                log_mesajlari.append(
                    f"**{sayfa}** bitti. Liker={sonuc.get('cekilen_liker', 0)}, "
                    f"post={sonuc.get('post_sayisi', 0)}, hata={len(sonuc.get('hatalar') or [])}"
                )
            except Exception as exc:
                hata = f"{sayfa}: {exc}"
                tarama_hatalari.append(hata)
                log_mesajlari.append(f"**{sayfa}** hata: `{exc}`")
                db.log_yaz("HATA", "discovery", hata)
            canli_log.markdown("\n\n".join(log_mesajlari[-30:]))

        status.update(label="Tarama tamamlandı.", state="complete", expanded=False)
        st.success(f"Toplam çekilen liker kaydı: {toplam_cekilen}")
        if tarama_hatalari:
            hata_kutusu.warning("Bazı işlemlerde hata oluştu:\n\n" + "\n".join(f"- {h}" for h in tarama_hatalari[:50]))

# ------------------------------ Otomatik pipeline ------------------------------
with oto_tab:
    st.subheader("Otomatik pipeline")
    st.caption(
        "Aktif hedefleri tarar → sınıflandırır → `kabul` verenleri derin toplar → "
        "derin VLM + segment çalıştırır. **Takip atmaz.** `DUR` verene kadar sürekli tekrarlar."
    )

    aktif_hedefler_ozet = db.hedef_listele(aktif=True)
    if aktif_hedefler_ozet:
        st.dataframe(
            pd.DataFrame(aktif_hedefler_ozet)[["username", "post_sayisi", "gunluk_liker_limit", "son_tarama_ts"]],
            width="stretch",
        )
    else:
        st.info("Otomatik pipeline için aktif hedef ekleyin.")

    calisan_durum = otomatik.durum_al()
    if (
        calisan_durum.get("calisiyor")
        and calisan_durum.get("profil_id")
        and calisan_durum.get("profil_id") != str(aktif.get("id"))
    ):
        st.warning(
            f"Otomatik pipeline başka bir çalışma alanında çalışıyor "
            f"(`{calisan_durum.get('profil_id')}`). Bu alanda yeni iş başlatmadan önce DUR ile durdurun."
        )

    surekli = st.checkbox("Sürekli tekrarla", value=True)
    otomatik_model = vlm_analyzer._model_al()
    st.caption(f"Model: `{otomatik_model}`")

    auto_col1, auto_col2, auto_col3 = st.columns(3)
    if auto_col1.button("Otomatik başlat", type="primary"):
        try:
            client = ig_client.client_al()
            otomatik.baslat(client, model=otomatik_model, surekli=surekli)
            st.success("Otomatik pipeline başlatıldı.")
        except Exception as exc:
            st.error(f"Otomatik pipeline başlatılamadı: {exc}")
            db.log_yaz("HATA", "pipeline", str(exc))

    if auto_col2.button("Tek döngü çalıştır", disabled=otomatik.durum_al().get("calisiyor", False)):
        try:
            client = ig_client.client_al()
            otomatik.stop_event.clear()
            otomatik.tek_dongu(client, model=otomatik_model)
            st.success("Tek döngü tamamlandı.")
        except Exception as exc:
            st.error(f"Tek döngü hatası: {exc}")
            db.log_yaz("HATA", "pipeline", str(exc))

    if auto_col3.button("DUR", type="secondary"):
        otomatik.durdur()
        st.warning("Dur isteği gönderildi. Mevcut çağrı güvenli şekilde kapanıyor.")

    durum = otomatik.durum_al()
    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric("Çalışıyor", "Evet" if durum["calisiyor"] else "Hayır")
    m2.metric("Döngü", durum["dongu"])
    m3.metric("Kuyruk", durum["kuyruk"])
    m4.metric("Kabul", durum["kabul_sayisi"])
    m5.metric("Token", f"{durum['bugun_token']} / {durum['token_limit']}")
    st.caption(
        f"Token değeri tüm çalışma alanlarının ortak bütçesidir. "
        f"Bu alan: {durum.get('profil_token', 0):,}".replace(",", ".")
    )

    with st.expander("Otomatik pipeline logu", expanded=True):
        if st.button("Logu yenile"):
            durum = otomatik.durum_al()
        loglar = durum["mesajlar"]
        if loglar:
            log_df = pd.DataFrame(loglar)
            log_df["ts"] = log_df["ts"].apply(db.lokal_zaman)
            st.dataframe(log_df, width="stretch")
        else:
            st.info("Henüz otomatik pipeline logu yok.")
        if durum.get("son_hata"):
            st.error(durum["son_hata"])

# Son tarama özeti
st.divider()
son_taramalar = [h.get("son_tarama_ts") for h in db.hedef_listele(aktif=True) if h.get("son_tarama_ts")]
if son_taramalar:
    st.caption("Son tarama (lokal): " + db.lokal_zaman(max(son_taramalar)))
else:
    st.caption("Henüz tarama yapılmadı.")

st.warning(KVKK_UYARISI)
