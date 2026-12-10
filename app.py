"""Trawl Fishing — Etik, Lokal ve Promptlanabilir Sosyal Medya Keşif & Profil İstihbarat Paneli."""

from __future__ import annotations

import streamlit as st

import db
from config import KVKK_UYARISI
from modules import ui, vlm_analyzer

st.set_page_config(page_title="Trawl Fishing · Etik OSINT", layout="wide")
ui.tema_uygula()
db.kur()

st.title("Trawl Fishing")
st.caption(
    "Akademisyen, araştırmacı, içerik üreticisi (influencer) veya teknoloji toplulukları gibi "
    "hedef kitleleri etik sınırlar içinde keşfetmek ve analiz etmek için lokal, promptlanabilir OSINT paneli."
)

kullanicilar = db.kullanici_listele()
siniflandirilan = [k for k in kullanicilar if k.get("vlm_ts")]
raporlanan = [k for k in kullanicilar if k.get("osint_rapor_ts")]
persona = vlm_analyzer.persona_ayari_al()

c1, c2, c3, c4 = st.columns(4)
c1.metric("Toplam Profil", len(kullanicilar))
c2.metric("Sınıflandırılan", len(siniflandirilan))
c3.metric("Kapsamlı Rapor", len(raporlanan))
c4.metric("Bugün Token", db.bugun_token_toplam())

st.info(f"**Aktif Hedef Persona:** `{persona['preset']}` — {persona['prompt']}")

st.divider()
st.subheader("Sistem Nasıl Çalışır?")
st.markdown(
    """
1. **Ayarlar & VLM Ayarları** → Instagram oturumunu bağlayın, fal.ai API anahtarınızı girin ve **Hedef Persona & Güven Skalası Promptu**nu (Akademisyen, Influencer, Teknoloji veya Özel) belirleyin.
2. **Tarama (Discovery)** → Hedef topluluk/sayfaların son paylaşımlarından etkileşimde bulunan profilleri oran sınırlarına (rate limit) uyarak toplar.
3. **Bio Varlık Çıkarımı & Kalibreli Sınıflandırma** → Her profilin bio'sundan üniversite/bölüm kısaltmaları, şehir/semt, `@mention` ilişkileri, alıntılar ve harici linkler çıkarılır. VLM görseli + metin + hesap metrikleri birleştirilerek **hesap tipi** (`gercek_kisi`, `isletme_marka`, `tema_sayfasi`, `bot_supheli`) ve **kalibre edilmiş güven/gerçeklik skoru** üretilir.
4. **Kriterle Ayır & Ayıkla** → Doğal dilde yazdığınız kurallara göre (örn. *"Akademisyen veya araştırmacı olan gerçek profilleri ayıkla"*) profiller adım adım değerlendirilip `UYGUN` / `ELENDI` / `BELIRSIZ` olarak ayıklanır.
5. **Profil Detay & Kapsamlı Rapor** → Bilinmeyen kısaltmalar, alıntılar ve harici linkler web üzerinden araştırılır; tüm sinyaller 7 bölümlü kanıta dayalı bir istihbarat raporunda sentezlenir.
"""
)

st.divider()
st.warning(
    f"{KVKK_UYARISI} Bu yazılım yalnızca açık kaynaklı (OSINT) araştırma, topluluk analizi ve "
    "meşru hedef kitle keşfi amacıyla tasarlanmıştır; otomatik takip/spam işlemi yapmaz."
)
