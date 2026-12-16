"""Prompt ve VLM ayarları: aktif çalışma alanının promptları, model ve bütçe."""

from __future__ import annotations

import json
from typing import Any

import streamlit as st

import db
from config import (
    CONFIG_OVERRIDES_PATH,
    FAL_KEY_ENV,
    GUNLUK_TOKEN_LIMIT,
    KVKK_UYARISI,
    TAKIP_LISTE_GUVEN_ESIK,
    YASAKLI_CIKARIM_PROMPT,
    ZORUNLU_SEMA_EKI,
)
from modules import profil, ui, vlm_analyzer

ui.tema_uygula()
db.kur()

aktif = profil.aktif_profil()
prompt_veri = vlm_analyzer.prompt_yukle()
persona = vlm_analyzer.persona_ayari_al()

st.title(ui.t("Prompt & VLM Ayarları", "Prompt & VLM Settings"))
st.warning(
    ui.t(
        KVKK_UYARISI,
        "This tool collects personal data (OSINT). Usage responsibility belongs to the user.",
    )
)
st.info(
    ui.t(
        f"Aktif çalışma alanı: **{aktif.get('ad')}**. Bu sayfadaki promptlar, "
        "persona ayarı ve VLM önbelleği yalnızca bu çalışma alanını etkiler.",
        f"Active workspace: **{aktif.get('ad')}**. Prompts, persona settings and "
        "the VLM cache on this page affect this workspace only.",
    )
)

mesaj = st.session_state.pop("_vlm_kayit_mesaji", None)
if mesaj:
    st.success(mesaj)


def _overrides_al() -> dict[str, Any]:
    if not CONFIG_OVERRIDES_PATH.exists():
        return {}
    try:
        return json.loads(CONFIG_OVERRIDES_PATH.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


def _overrides_yaz(veri: dict[str, Any]) -> None:
    CONFIG_OVERRIDES_PATH.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_OVERRIDES_PATH.write_text(
        json.dumps(veri, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def _kaydet_ve_yenile(mesaj_metni: str) -> None:
    st.session_state["_vlm_kayit_mesaji"] = mesaj_metni
    st.rerun()


overrides = _overrides_al()
panel_key_kayitli = bool((overrides.get("fal_key") or "").strip())
env_key_yuklu = bool((FAL_KEY_ENV or "").strip())
key_oncelik = "Panel" if panel_key_kayitli else ".env" if env_key_yuklu else "Yok"

# ------------------------------ Prompt editörü ------------------------------
prompt_tab, model_tab, test_tab = st.tabs(
    [
        ui.t("Promptlar", "Prompts"),
        ui.t("Model & Bütçe", "Model & Budget"),
        ui.t("Test", "Test"),
    ]
)

with prompt_tab:
    ust1, ust2, ust3 = st.columns(3)
    ust1.metric(ui.t("Prompt versiyonu", "Prompt version"), prompt_veri.get("prompt_versiyon", ""))
    ust2.metric(ui.t("Persona şablonu", "Persona preset"), persona["preset"])
    ust3.metric(ui.t("Çalışma alanı", "Workspace"), str(aktif.get("ad")))
    st.caption(
        ui.t(
            "Prompt kaydetmek bu çalışma alanının VLM önbelleğini sıfırlar; "
            "diğer çalışma alanlarının verisi ve önbelleği etkilenmez.",
            "Saving prompts clears this workspace's VLM cache; other workspaces' "
            "data and caches are unaffected.",
        )
    )
    with st.expander(
        ui.t(
            "Kod tarafından zorunlu sistem eki (salt okunur)",
            "Mandatory system suffix enforced by code (read-only)",
        ),
        expanded=False,
    ):
        st.caption(
            ui.t(
                "Bu metin kayıtlı prompt dosyasına yazılmaz; her VLM çağrısında "
                "sistem promptuna otomatik eklenir ve arayüzden değiştirilemez.",
                "This text is not written into saved prompt files; it is appended "
                "automatically to every VLM call and cannot be edited from the UI.",
            )
        )
        st.code(f"{YASAKLI_CIKARIM_PROMPT}\n\n{ZORUNLU_SEMA_EKI}", language="text")

    # 1. Hedef persona ve güven skalası
    st.subheader(ui.t("1. Hedef kitle ve güven ölçütü", "1. Target audience and trust criteria"))
    st.caption(
        ui.t(
            "Sistemin hangi hedef kitleyi (akademisyen, içerik üreticisi, "
            "teknoloji/kurucu vb.) arayacağını ve güven/gerçeklik skorunu neye "
            "göre puanlayacağını burada tanımlayın. Bu metin her temel analiz "
            "çağrısına otomatik eklenir.",
            "Define which target audience (academic, creator, tech/founder, etc.) "
            "the system should look for and how trust/reality scores are graded. "
            "This text is appended automatically to every base analysis call.",
        )
    )

    sablon_anahtarlari = list(vlm_analyzer.PERSONA_SABLONLARI.keys()) + ["ozel"]
    if "vlm_persona_preset" not in st.session_state:
        st.session_state["vlm_persona_preset"] = (
            persona["preset"] if persona["preset"] in sablon_anahtarlari else "genel_arastirma"
        )
    if "vlm_persona_prompt" not in st.session_state:
        st.session_state["vlm_persona_prompt"] = persona["prompt"]

    def _persona_sablon_degisti() -> None:
        secili = st.session_state.get("vlm_persona_preset")
        if secili in vlm_analyzer.PERSONA_SABLONLARI:
            st.session_state["vlm_persona_prompt"] = vlm_analyzer.PERSONA_SABLONLARI[secili]["prompt"]

    secili_preset = st.selectbox(
        ui.t("Hedef persona şablonu", "Target persona preset"),
        sablon_anahtarlari,
        key="vlm_persona_preset",
        on_change=_persona_sablon_degisti,
        format_func=lambda k: (
            ui.t("Özel Prompt (Serbest)", "Custom Prompt (Free text)")
            if k == "ozel"
            else vlm_analyzer.PERSONA_SABLONLARI[k]["etiket"]
        ),
    )
    guven_skalasi_prompt = st.text_area(
        ui.t("Güven skalası ve değerlendirme promptu", "Trust scale and evaluation prompt"),
        key="vlm_persona_prompt",
        height=170,
        help=ui.t(
            "Şablon seçtiğinizde metin otomatik dolar; üzerinde serbestçe değişiklik yapabilirsiniz.",
            "Selecting a preset fills the text automatically; you can edit it freely.",
        ),
    )
    p1, p2 = st.columns([1, 1])
    if p1.button(
        ui.t("Persona promptunu kaydet", "Save persona prompt"),
        type="primary",
        key="vlm_persona_kaydet",
    ):
        try:
            vlm_analyzer.persona_ayari_kaydet(secili_preset, guven_skalasi_prompt)
        except Exception as exc:
            st.error(ui.t(f"Kaydedilemedi: {exc}", f"Could not save: {exc}"))
        else:
            _kaydet_ve_yenile(
                ui.t(
                    "Persona ve güven promptu bu çalışma alanına kaydedildi.",
                    "Persona and trust prompt saved to this workspace.",
                )
            )
    if p2.button(
        ui.t("Şablon metnini geri yükle", "Restore template text"),
        key="vlm_persona_sablon_yukle",
        disabled=secili_preset not in vlm_analyzer.PERSONA_SABLONLARI,
    ):
        st.session_state["vlm_persona_prompt"] = vlm_analyzer.PERSONA_SABLONLARI[secili_preset]["prompt"]
        st.rerun()

    st.divider()

    # 2. Temel / derin analiz promptları
    st.subheader(ui.t("2. Analiz promptları", "2. Analysis prompts"))
    st.caption(
        ui.t(
            "Temel analiz profil fotoğrafı, bio ve hesap metriklerini; derin "
            "analiz ek olarak son paylaşımların caption ve görsellerini değerlendirir. "
            "Süslü parantezli alanlar sistem tarafından otomatik doldurulur.",
            "Base analysis evaluates profile picture, bio and account metrics; deep "
            "analysis additionally evaluates recent post captions and images. "
            "Curly-brace fields are filled automatically by the system.",
        )
    )

    for anahtar, deger in (
        ("vlm_prompt_temel_system", prompt_veri["temel_system"]),
        ("vlm_prompt_temel_user", prompt_veri["temel_user"]),
        ("vlm_prompt_derin_system", prompt_veri["derin_system"]),
        ("vlm_prompt_derin_user", prompt_veri["derin_user"]),
    ):
        if anahtar not in st.session_state:
            st.session_state[anahtar] = deger

    temel_tab, derin_tab = st.tabs([ui.t("Temel analiz", "Base analysis"), ui.t("Derin analiz", "Deep analysis")])
    with temel_tab:
        st.caption(
            ui.t(
                "Kullanılabilir alanlar: `{username}`, `{full_name}`, `{bio}`, "
                "`{hesap_meta}`, `{bio_varliklar}`.",
                "Available fields: `{username}`, `{full_name}`, `{bio}`, "
                "`{hesap_meta}`, `{bio_varliklar}`.",
            )
        )
        temel_system = st.text_area(
            ui.t("Temel system prompt", "Base system prompt"),
            key="vlm_prompt_temel_system",
            height=280,
        )
        temel_user = st.text_area(
            ui.t("Temel user prompt", "Base user prompt"),
            key="vlm_prompt_temel_user",
            height=190,
        )
    with derin_tab:
        st.caption(
            ui.t(
                "Kullanılabilir alanlar: `{username}`, `{full_name}`, `{bio}`, `{captions}`.",
                "Available fields: `{username}`, `{full_name}`, `{bio}`, `{captions}`.",
            )
        )
        derin_system = st.text_area(
            ui.t("Derin system prompt", "Deep system prompt"),
            key="vlm_prompt_derin_system",
            height=280,
        )
        derin_user = st.text_area(
            ui.t("Derin user prompt", "Deep user prompt"),
            key="vlm_prompt_derin_user",
            height=200,
        )

    k1, k2, k3 = st.columns(3)
    if k1.button(
        ui.t("Analiz promptlarını kaydet", "Save analysis prompts"),
        type="primary",
        key="vlm_prompt_kaydet",
    ):
        try:
            yeni_prompt = vlm_analyzer.prompt_kaydet(
                temel_system, temel_user, derin_system, derin_user
            )
        except Exception as exc:
            st.error(ui.t(f"Kaydedilemedi: {exc}", f"Could not save: {exc}"))
        else:
            _kaydet_ve_yenile(
                ui.t(
                    f"Promptlar kaydedildi. Yeni versiyon: {yeni_prompt['prompt_versiyon']}",
                    f"Prompts saved. New version: {yeni_prompt['prompt_versiyon']}",
                )
            )
    if k2.button(
        ui.t("Varsayılan promptlara dön", "Restore default prompts"),
        key="vlm_prompt_sifirla",
    ):
        vlm_analyzer.prompt_sifirla()
        for anahtar in (
            "vlm_prompt_temel_system",
            "vlm_prompt_temel_user",
            "vlm_prompt_derin_system",
            "vlm_prompt_derin_user",
        ):
            st.session_state.pop(anahtar, None)
        _kaydet_ve_yenile(
            ui.t(
                "Varsayılan promptlara dönüldü; VLM önbelleği sıfırlandı.",
                "Restored default prompts; VLM cache cleared.",
            )
        )
    k3.caption(
        ui.t(
            f"Temel: {len(temel_system)} + {len(temel_user)} karakter · "
            f"Derin: {len(derin_system)} + {len(derin_user)} karakter",
            f"Base: {len(temel_system)} + {len(temel_user)} chars · "
            f"Deep: {len(derin_system)} + {len(derin_user)} chars",
        )
    )

# ------------------------------ Model ve bütçe ------------------------------
with model_tab:
    st.subheader(ui.t("fal.ai API anahtarı ve model", "fal.ai API key and model"))
    key_durum = (
        ui.t("Panel API anahtarı kayıtlı", "Panel API key saved")
        if panel_key_kayitli
        else ui.t(".env anahtarı yüklü", ".env key loaded")
        if env_key_yuklu
        else ui.t("API anahtarı girilmemiş", "No API key configured")
    )
    st.info(
        ui.t(
            f"API anahtarı durumu: **{key_durum}**. Öncelik: **{key_oncelik}**. "
            "Kayıtlı anahtar değeri gösterilmez.",
            f"API key status: **{key_durum}**. Priority: **{key_oncelik}**. "
            "Saved key value is never displayed.",
        )
    )
    st.caption(
        ui.t(
            "API anahtarı ve model seçimi tüm çalışma alanlarında ortaktır; "
            "promptlar ve veri her alanda ayrıdır.",
            "API key and model selection are shared across workspaces; prompts "
            "and data remain separate per workspace.",
        )
    )

    panel_api_key = st.text_input(
        ui.t("fal.ai API anahtarı (panelde girilirse .env geçersiz olur)", "fal.ai API key (panel overrides .env)"),
        type="password",
        value="",
        placeholder="FAL_KEY",
        help=ui.t(
            "Boş bırakırsanız mevcut panel anahtarı korunur; anahtar silinirse .env kullanılır.",
            "Leave blank to keep the current panel key; if removed, .env is used.",
        ),
    )

    modeller = vlm_analyzer.modelleri_listele()
    mevcut_model = overrides.get("model") or vlm_analyzer._model_al()
    if mevcut_model not in modeller:
        modeller.insert(0, mevcut_model)
    secili_model = st.selectbox(
        ui.t("Model", "Model"),
        modeller,
        index=modeller.index(mevcut_model),
        format_func=vlm_analyzer.model_etiketi,
        help=ui.t(
            "Varsayılan Qwen2.5-VL; opsiyonel kalite; Fal.ai OpenRouter [Vision] "
            "üzerinden Gemma, Qwen, Pixtral, GPT, Gemini ve Claude modelleri.",
            "Default Qwen2.5-VL with optional quality models; Gemma, Qwen, Pixtral, "
            "GPT, Gemini and Claude via Fal.ai OpenRouter [Vision].",
        ),
    )

    custom_openrouter_model = st.text_input(
        ui.t("Özel OpenRouter model adı (opsiyonel)", "Custom OpenRouter model name (optional)"),
        placeholder="google/gemma-3-27b-it",
        help=ui.t(
            "Listede olmayan bir OpenRouter görüntü modelini `provider/model` biçiminde yazın.",
            "Enter an OpenRouter vision model not in the list as `provider/model`.",
        ),
    )
    if custom_openrouter_model.strip():
        secili_model = vlm_analyzer.openrouter_model_degeri(custom_openrouter_model)

    custom_fal_endpoint = st.text_input(
        ui.t("Özel Fal.ai endpoint (opsiyonel)", "Custom Fal.ai endpoint (optional)"),
        placeholder="fal-ai/... veya openrouter/router/vision::provider/model",
        help=ui.t(
            "Listede olmayan Fal.ai endpoint veya `openrouter/router/vision::model` seçimi.",
            "Fal.ai endpoint not in the list, or `openrouter/router/vision::model`.",
        ),
    )
    if custom_fal_endpoint.strip():
        secili_model = custom_fal_endpoint.strip()

    if st.button(ui.t("Fal endpoint test et", "Test Fal endpoint"), key="vlm_endpoint_test"):
        with st.spinner(ui.t("Fal.ai endpoint test ediliyor...", "Testing Fal.ai endpoint...")):
            test_sonucu = vlm_analyzer.fal_endpoint_test(secili_model)
        if test_sonucu.get("basarili"):
            st.success(ui.t("Fal.ai endpoint erişilebilir.", "Fal.ai endpoint reachable."))
            if not test_sonucu.get("json_ok"):
                st.warning(ui.t("Endpoint cevap verdi ancak JSON doğrulaması başarısız.", "Endpoint responded but JSON validation failed."))
        else:
            st.error(test_sonucu.get("hata", ui.t("Fal.ai testi başarısız.", "Fal.ai test failed.")))
        st.json(test_sonucu)

    kaydet_col, sil_col = st.columns(2)
    if kaydet_col.button(ui.t("Ayarları kaydet", "Save settings"), type="primary", key="vlm_model_kaydet"):
        yeni = dict(overrides)
        if panel_api_key.strip():
            yeni["fal_key"] = panel_api_key.strip()
        yeni["model"] = secili_model
        _overrides_yaz(yeni)
        _kaydet_ve_yenile(
            ui.t(
                "API anahtarı/model ayarları `data/config_overrides.json` içine kaydedildi.",
                "API key/model settings saved to `data/config_overrides.json`.",
            )
        )
    if sil_col.button(ui.t("Panel API anahtarını sil", "Remove panel API key"), key="vlm_model_key_sil"):
        yeni = dict(overrides)
        yeni.pop("fal_key", None)
        yeni["model"] = secili_model
        _overrides_yaz(yeni)
        _kaydet_ve_yenile(
            ui.t(
                "Panel API anahtarı kaldırıldı; `.env` kullanılacak.",
                "Panel API key removed; `.env` will be used.",
            )
        )

    st.divider()
    st.subheader(ui.t("Günlük bütçe", "Daily budget"))
    bugun_global = db.bugun_token_toplam_global()
    bugun_profil = db.bugun_token_toplam()
    limit = GUNLUK_TOKEN_LIMIT
    oran = min(1.0, bugun_global / limit) if limit else 0
    kalan = max(0, limit - bugun_global)
    tahmini = max(1, vlm_analyzer._token_tahmin("", 1))
    kalan_tahmini = kalan // tahmini

    b1, b2, b3 = st.columns(3)
    b1.metric(ui.t("Tüm çalışma alanları", "All workspaces"), f"{bugun_global:,}".replace(",", "."))
    b2.metric(ui.t("Bu çalışma alanı", "This workspace"), f"{bugun_profil:,}".replace(",", "."))
    b3.metric(ui.t("Günlük limit", "Daily limit"), f"{limit:,}".replace(",", "."))
    st.progress(oran)
    st.write(
        ui.t(
            f"Kalan: **{kalan:,} token** · Kalan tahmini sınıflandırma: **{kalan_tahmini}**",
            f"Remaining: **{kalan:,} tokens** · Estimated remaining classifications: **{kalan_tahmini}**",
        ).replace(",", ".")
    )
    st.caption(
        ui.t(
            f"Varsayılan güven/gerçeklik eşiği: {TAKIP_LISTE_GUVEN_ESIK:.2f}. "
            "Bütçe tüm çalışma alanlarında ortaktır; `config.py` içindeki "
            "`GUNLUK_TOKEN_LIMIT` ile değişir.",
            f"Default trust/reality threshold: {TAKIP_LISTE_GUVEN_ESIK:.2f}. "
            "The budget is shared across workspaces and changes via "
            "`GUNLUK_TOKEN_LIMIT` in `config.py`.",
        )
    )
    if bugun_global >= limit:
        st.warning(ui.t("Bütçe doldu. Pipeline durur; panel bu uyarıyı gösterir.", "Budget exhausted. The pipeline stops; the panel shows this warning."))
    elif oran >= 0.8:
        st.warning(ui.t("Bütçenin %80'i kullanıldı.", "80% of the budget is used."))

# ------------------------------ Test ------------------------------
with test_tab:
    st.subheader(ui.t("Promptu tek profilde test et", "Test the prompt on a single profile"))
    st.caption(
        ui.t(
            "Test, aktif çalışma alanının promptlarını ve önbelleğini kullanır. "
            "Gerçek bir fal.ai çağrısı yapılır ve token bütçesinden düşer.",
            "The test uses the active workspace's prompts and cache. It performs a "
            "real fal.ai call and consumes the token budget.",
        )
    )
    test_username = st.text_input(
        ui.t("Test kullanıcı adı", "Test username"),
        key="vlm_test_username",
        placeholder="kullanici_adi",
    )
    if st.button(ui.t("Test et", "Run test"), type="primary", key="vlm_test_calistir"):
        if not test_username.strip():
            st.error(ui.t("Test kullanıcı adı zorunludur.", "Test username is required."))
        else:
            try:
                import ig_client

                try:
                    client = ig_client.session_yukle()
                except Exception:
                    client = None
                sonuc = vlm_analyzer.temel_analiz(
                    client,
                    test_username.strip().lstrip("@").lower(),
                    model=secili_model,
                    force=True,
                )
                st.json(sonuc)
            except vlm_analyzer.BudgetExceededError as exc:
                st.warning(ui.t(f"Bütçe doldu: {exc}", f"Budget exhausted: {exc}"))
            except Exception as exc:
                st.error(ui.t(f"Test başarısız: {exc}", f"Test failed: {exc}"))

st.divider()
st.caption(
    ui.t(
        f"Çalışma alanı: `{aktif.get('id')}` · Prompt versiyonu: "
        f"`{prompt_veri.get('prompt_versiyon', '')}`",
        f"Workspace: `{aktif.get('id')}` · Prompt version: "
        f"`{prompt_veri.get('prompt_versiyon', '')}`",
    )
)
st.warning(KVKK_UYARISI)
