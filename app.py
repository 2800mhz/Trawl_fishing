"""Trawl Fishing — Etik, Lokal ve Promptlanabilir Sosyal Medya Keşif & Profil İstihbarat Paneli."""

from __future__ import annotations

import streamlit as st

import db
from config import GUNLUK_TOKEN_LIMIT, KVKK_UYARISI
from modules import profil, ui, vlm_analyzer

st.set_page_config(page_title="Trawl Fishing · OSINT", layout="wide")
ui.tema_uygula()
db.kur()

st.title("Trawl Fishing")
st.caption(
    ui.t(
        "Hedef kitleleri (içerik üreticileri, sektör profesyonelleri, akademisyenler, topluluklar) etik sınırlar içinde keşfetmek ve analiz etmek için lokal, promptlanabilir OSINT paneli.",
        "Local, promptable OSINT workspace for ethical target-audience discovery, multi-pass profiling, and intelligence reporting.",
    )
)

kullanicilar = db.kullanici_listele()
siniflandirilan = [k for k in kullanicilar if k.get("vlm_ts")]
raporlanan = [k for k in kullanicilar if k.get("osint_rapor_ts")]
persona = vlm_analyzer.persona_ayari_al()
prompt_veri = vlm_analyzer.prompt_yukle()
aktif = profil.aktif_profil()

c1, c2, c3, c4 = st.columns(4)
c1.metric(ui.t("Toplam Profil", "Total Profiles"), len(kullanicilar))
c2.metric(ui.t("Sınıflandırılan", "Classified"), len(siniflandirilan))
c3.metric(ui.t("Kapsamlı Rapor", "Full Reports"), len(raporlanan))
c4.metric(ui.t("Bugün Token", "Tokens Today"), db.bugun_token_toplam())

st.caption(
    ui.t(
        f"Günlük toplam: {db.bugun_token_toplam_global():,} / {GUNLUK_TOKEN_LIMIT:,} input token "
        "(tüm çalışma alanları ortak bütçe).",
        f"Daily total: {db.bugun_token_toplam_global():,} / {GUNLUK_TOKEN_LIMIT:,} input tokens "
        "(shared budget across workspaces).",
    ).replace(",", ".")
)

st.info(
    ui.t(
        f"**Aktif çalışma alanı:** {aktif.get('ad')} · **Prompt versiyonu:** `{prompt_veri.get('prompt_versiyon', '')}` · "
        f"**Hedef persona:** `{persona['preset']}`",
        f"**Active workspace:** {aktif.get('ad')} · **Prompt version:** `{prompt_veri.get('prompt_versiyon', '')}` · "
        f"**Target persona:** `{persona['preset']}`",
    )
)
st.markdown(
    ui.t(
        f"**{persona['prompt']}**",
        f"**{persona['prompt']}**",
    )
)

link1, link2 = st.columns(2)
link1.page_link(
    "pages/2_VLM_Ayarlari.py",
    label=ui.t("Promptları düzenle", "Edit prompts"),
)
link2.page_link(
    "pages/0_Profiller.py",
    label=ui.t("Çalışma alanlarını yönet", "Manage workspaces"),
)

st.divider()
st.subheader(ui.t("Sistem Nasıl Çalışır?", "How It Works"))
st.markdown(
    ui.t(
        """
1. **Ayarlar & VLM Ayarları** → Instagram oturumunu bağlayın, fal.ai API anahtarınızı girin ve **Hedef Persona & Güven Skalası Promptu**nu belirleyin.
2. **Akıllı Keşif (v2)** → Etkileşim değeri yüksek postlardan liker + yorumcuları (`co_occurrence` sadakat skoruyla) rate-limit uyumlu toplar.
3. **3 Geçişli Sınıflandırma & Kalibrasyon** → Bot ön elemesi (`≥0.60`), Pass 1/2/3 çoklu-sinyal analizi ve çelişki matrisi ile profilleri ayırır.
4. **Kriterle Ayır & Ayıkla** → Doğal dilde yazdığınız kurallara göre profilleri `UYGUN` / `ELENDI` / `BELIRSIZ` olarak ayıklar ve CSV üretir.
5. **7 Katmanlı Konum, 5 Katmanlı Anlatı & İnceleme Kuyruğu** → Gözlem ve spekülasyonu ayırır; belirsiz profilleri Ground Truth için kuyruğa alır.
6. **Ağ Analizi** → Bir hesabın takipçi/takip ağını çeker, üyelerin biolarındaki şehir, okul, bölüm ve ilgi alanlarını çıkarır; topluluk yapısını ve liker kesişimini raporlar.
""",
        """
1. **Settings & VLM Settings** → Connect your Instagram session, configure your fal.ai API key, and customize the **Target Persona & Trust-Scale Prompt**.
2. **Smart Discovery (v2)** → Scores high-signal posts and collects likers + commenters (with `co_occurrence` loyalty weighting) under strict rate limits.
3. **3-Pass Classification & Calibration** → Applies pre-VLM bot filtering (`≥0.60`), Pass 1/2/3 multi-modal analysis, and a cross-modal conflict matrix.
4. **Natural-Language Criteria Triage** → Filters profiles against custom criteria into `UYGUN` (Match) / `ELENDI` (Rejected) / `BELIRSIZ` (Uncertain) with CSV export.
5. **7-Layer Location, 5-Layer Narrative & Review Queue** → Separates observed facts from speculation and routes ambiguous profiles to a Ground Truth review queue.
6. **Network Analysis** → Collects a target's followers/following, extracts city, school, department and interest signals from bios, and reports community structure plus liker overlap.
""",
    )
)

st.divider()
st.warning(
    ui.t(
        f"{KVKK_UYARISI} Bu yazılım yalnızca açık kaynaklı (OSINT) araştırma ve meşru hedef kitle keşfi içindir; otomatik takip/spam yapmaz.",
        "This tool processes public profile data (OSINT) under KVKK/GDPR responsibility. It performs no automated following or spam actions.",
    )
)
