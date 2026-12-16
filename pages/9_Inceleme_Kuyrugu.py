"""İnceleme Kuyruğu: belirsiz/çelişkili profiller için manuel etiketleme ve ground truth geri beslemesi (v2)."""

from __future__ import annotations

import json

import pandas as pd
import streamlit as st

import config
import db
import ig_client
from config import KVKK_UYARISI
from modules import classifier_v2, kalite_paneli, quality, ui

ui.tema_uygula()
st.title(ui.t("İnceleme Kuyruğu", "Review Queue (Ground Truth)"))
st.warning(ui.t(KVKK_UYARISI, "This tool collects personal data (OSINT). Usage responsibility belongs to the user."))
db.kur()

kuyruk = db.inceleme_kuyrugu_listele()
ground_truth = db.ground_truth_listele()
ozet = quality.sinyal_saglik_ozeti()

c1, c2, c3, c4 = st.columns(4)
c1.metric(ui.t("İnceleme Kuyruğu", "Review Queue"), len(kuyruk))
c2.metric(ui.t("Çelişkili Profil", "Conflicted Profiles"), ozet["celiskili_sayisi"])
c3.metric(ui.t("Ground Truth (Etiketli)", "Ground Truth (Labeled)"), len(ground_truth))
c4.metric(ui.t("Pass 3 Uzman Onay", "Pass 3 Expert Approved"), ozet["pass3"])

st.caption(
    "Güveni düşük (<0.60), belirsiz veya sinyaller arası çelişkisi (>=0.30) bulunan profiller burada listelenir. "
    "Elle verilen etiketler Ground Truth olarak veritabanına kaydedilir."
)

kuyruk_sekmesi, kalite_sekmesi = st.tabs(
    [ui.t("İnceleme Kuyruğu", "Review Queue"), ui.t("Kalite", "Quality")]
)


def _kayit_karti(k: dict, bot_ornek: bool = False) -> None:
    uname = k["username"]
    celiski = float(k.get("celiski_skoru") or 0.0)
    bot = float(k.get("bot_skoru") or 0.0)
    guven = float(k.get("vlm_cinsiyet_guven") or 0.0)
    baslik = (
        f"@{uname} · tip={k.get('hesap_tipi') or 'belirsiz'} · "
        f"çelişki={celiski:.2f} · bot={bot:.2f} · güven={guven:.2f} ({quality.guven_etiketi(guven)})"
    )
    with st.expander(baslik, expanded=False):
        col1, col2 = st.columns([2, 3])
        with col1:
            if k.get("pp_url"):
                try:
                    st.image(k["pp_url"], width=140)
                except Exception:
                    pass
            st.write(f"**İsim:** {k.get('full_name') or '-'}")
            st.write(f"**Bio:** {k.get('bio') or '-'}")
            if k.get("celiski_notu"):
                st.warning(f"**Çelişki:** {k['celiski_notu']}")
            if getattr(config, "KISISEL_NOT", False) and k.get("vlm_kisisel_not"):
                st.caption(f"VLM Notu: {k['vlm_kisisel_not']}")
            if bot_ornek:
                try:
                    bot_veri = json.loads(k.get("bot_alt_sinyaller") or "{}")
                except (json.JSONDecodeError, TypeError):
                    bot_veri = {}
                if isinstance(bot_veri, dict):
                    etiket = bot_veri.get("bot_etiket") or "-"
                    st.write(f"**Bot Etiketi:** {etiket} (skor {bot:.2f})")
                    nedenler = bot_veri.get("nedenler") or []
                    if nedenler:
                        st.caption("Ön eleme nedenleri: " + "; ".join(str(n) for n in nedenler))
        with col2:
            try:
                sinyaller = json.loads(k.get("sinyal_json") or "{}")
            except (json.JSONDecodeError, TypeError):
                sinyaller = {}
            if sinyaller:
                st.json(sinyaller)

            with st.form(key=f"gt_form_{uname}"):
                f1, f2 = st.columns(2)
                sec_tip = f1.selectbox(
                    "Doğru Hesap Tipi",
                    ["gercek_kisi", "isletme_marka", "tema_sayfasi", "bot_supheli", "bos_profil", "belirsiz"],
                    index=0,
                )
                sec_etiket = f2.selectbox(
                    "Doğru Etiket / Cinsiyet",
                    ["belirsiz", "kadin", "erkek"],
                    index=0,
                )
                gt_not = st.text_input("İnceleme Notu", value="")
                b1, b2 = st.columns(2)
                kaydet = b1.form_submit_button("Ground Truth Kaydet", type="primary")
                pass3_btn = b2.form_submit_button("Pass 3 Uzman Çalıştır")

            if kaydet:
                db.ground_truth_kaydet(uname, sec_etiket, sec_tip, gt_not)
                st.success(f"@{uname} Ground Truth olarak kaydedildi.")
                st.rerun()
            if pass3_btn:
                try:
                    try:
                        client = ig_client.session_yukle()
                    except Exception:
                        client = None
                    classifier_v2.pass3_uzman_analiz(client, uname)
                    st.success(f"@{uname} için Pass 3 Uzman analizi tamamlandı.")
                    st.rerun()
                except Exception as exc:
                    st.error(f"Pass 3 hatası: {exc}")


with kuyruk_sekmesi:
    mod = st.radio(
        ui.t("Liste modu", "List mode"),
        options=["kuyruk", "bot_ornek"],
        format_func=lambda secim: (
            "İnceleme kuyruğu (belirsiz/çelişkili)"
            if secim == "kuyruk"
            else "Bot ön eleme kararlarından rastgele 50 örnek"
        ),
        horizontal=True,
    )
    bot_ornek_modu = mod == "bot_ornek"
    if bot_ornek_modu:
        sutun1, sutun2 = st.columns([1, 3])
        if sutun1.button("Yeni örnek çek", key="bot_ornek_yenile") or (
            "bot_ornek_liste" not in st.session_state
        ):
            st.session_state["bot_ornek_liste"] = db.bot_oneleme_ornekleri(50)
        liste = st.session_state.get("bot_ornek_liste", [])
        sutun2.caption(
            "Yanlış pozitif oranını ölçmek için etiketlenmemiş bot ön eleme kararlarından "
            "rastgele 50 örnek gösterilir. Doğru tipi seçip Ground Truth Kaydet ile etiketleyin."
        )
    else:
        liste = kuyruk

    if not liste:
        if bot_ornek_modu:
            st.success("Etiketlenmemiş bot ön eleme kararı yok.")
        else:
            st.success("İnceleme kuyruğunda bekleyen çelişkili/belirsiz profil yok.")
    else:
        for k in liste[:50]:
            _kayit_karti(k, bot_ornek=bot_ornek_modu)

    st.divider()
    st.subheader("Ground Truth Kayıtları")
    if ground_truth:
        gt_df = pd.DataFrame(
            [
                {
                    "username": g["username"],
                    "manuel_hesap_tipi": g.get("manuel_hesap_tipi"),
                    "manuel_etiket": g.get("manuel_etiket"),
                    "manuel_not": g.get("manuel_not"),
                    "tarih": db.lokal_zaman(g.get("manuel_ts")),
                }
                for g in ground_truth
            ]
        )
        st.dataframe(gt_df, width="stretch")
    else:
        st.info("Henüz elle etiketlenmiş Ground Truth kaydı yok.")

with kalite_sekmesi:
    kalite_paneli.ciz()

st.warning(KVKK_UYARISI)
