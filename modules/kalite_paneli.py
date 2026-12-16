"""Streamlit kalite paneli: ground truth metrikleri, karışıklık matrisi ve kalibrasyon."""

from __future__ import annotations

from typing import Any

import pandas as pd
import streamlit as st

from modules import kalite_metrikleri


def _kalibrasyon_tablosu(kalibrasyon: dict[str, Any]) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "Kova": k["etiket"],
                "n": k["n"],
                "Ort. Güven": k["ortalama_guven"],
                "Gözlenen Doğruluk": k["gozlenen_dogruluk"],
                "Uyarı": k["uyari"],
            }
            for k in kalibrasyon["kovalar"]
        ]
    )


def _grup_ciz(kalite: dict[str, Any]) -> None:
    bot = kalite["bot_on_eleme"]
    m1, m2, m3, m4, m5, m6 = st.columns(6)
    m1.metric("GT", kalite["toplam_gt"])
    m2.metric("Bot Precision", f"{bot['precision']:.2f}")
    m3.metric("Bot Recall", f"{bot['recall']:.2f}")
    m4.metric("Bot F1", f"{bot['f1']:.2f}")
    m5.metric("Cinsiyet Doğruluğu", f"{kalite['cinsiyet']['dogruluk']:.2f}")
    m6.metric("Hesap Tipi Doğruluğu", f"{kalite['hesap_tipi']['dogruluk']:.2f}")
    st.caption(
        f"Bot TP={bot['tp']} · FP={bot['fp']} · FN={bot['fn']} · TN={bot['tn']} · "
        f"Cinsiyet n={kalite['cinsiyet']['toplam']} · Hesap tipi n={kalite['hesap_tipi']['toplam']}"
    )

    if bot["karmasiklik"]:
        st.markdown(
            "**Bot ön eleme karışıklık matrisi** (satır: GT hesap tipi, sütun: ön eleme etiketi)"
        )
        st.dataframe(pd.DataFrame(bot["karmasiklik"]).fillna(0).astype(int), width="stretch")
    else:
        st.info("Karışıklık matrisi için hesap tipi etiketi yok.")

    st.markdown("**Güven kalibrasyonu (cinsiyet güveni)**")
    kal = kalite["kalibrasyon"]
    st.caption(f"ECE = {kal['ece']:.3f} · Toplam = {kal['toplam']}")
    st.dataframe(_kalibrasyon_tablosu(kal), width="stretch", hide_index=True)
    yetersizler = [k["etiket"] for k in kal["kovalar"] if k["yetersiz_ornek"]]
    if yetersizler:
        st.warning(f"Yetersiz örnek (n < 30): {', '.join(yetersizler)}")

    with st.expander("Hesap tipi güven kalibrasyonu"):
        kal_tip = kalite["hesap_tipi_kalibrasyon"]
        st.caption(f"ECE = {kal_tip['ece']:.3f} · Toplam = {kal_tip['toplam']}")
        st.dataframe(_kalibrasyon_tablosu(kal_tip), width="stretch", hide_index=True)
        yetersiz_tip = [k["etiket"] for k in kal_tip["kovalar"] if k["yetersiz_ornek"]]
        if yetersiz_tip:
            st.warning(f"Yetersiz örnek (n < 30): {', '.join(yetersiz_tip)}")


def ciz(satirlar: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Kalite sekmesi içeriğini çizer ve hesaplanan metrikleri döner."""

    kalite = kalite_metrikleri.hesapla(satirlar)
    st.caption(
        "Metrikler manuel Ground Truth etiketlerine göre prompt_hash gruplarında ayrı hesaplanır: "
        "bot ön eleme precision/recall/F1, cinsiyet ve hesap tipi doğruluğu, güven kalibrasyonu."
    )
    if not kalite["toplam_gt"]:
        st.info("Kalite metrikleri için henüz Ground Truth etiketi yok.")
        return kalite

    gruplar = kalite["prompt_gruplari"]
    if len(gruplar) == 1:
        tek = next(iter(gruplar.values()))
        if tek.get("prompt_hash"):
            st.caption(f"Prompt grubu: `{tek['prompt_hash'][:12]}`")
        _grup_ciz(kalite)
        return kalite

    st.info(
        "Farklı prompt_hash grupları birleştirilmez; her grup kendi ground truth'u ile ayrı gösterilir."
    )
    for anahtar in sorted(gruplar):
        grup = gruplar[anahtar]
        etiket = grup.get("prompt_hash") or "prompt_hash yok"
        st.markdown(f"### Prompt grubu: `{etiket[:12]}` ({grup['toplam_gt']} GT)")
        _grup_ciz(grup)
    return kalite
