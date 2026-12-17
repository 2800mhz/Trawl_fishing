# Changelog

## v3.0.0 — Session Resilience & Session-ID Login

**Login (`ig_client.py`, `pages/1_Ayarlar.py`)**
- **Two-tab login:** the Instagram login form is split into **Username / Password (2FA)** and **Login with Session ID (Cookie)**. When Instagram rejects the app version ("Your version of Instagram is out of date"), the UI points straight at the cookie tab instead of leaving a dead end.
- Cookie flow (`ig_client.sessionid_ile_giris`) validates the `sessionid` with `get_timeline_feed()` **before** writing `sessions/session.json`, and strips/URL-decodes whatever DevTools pastes (`"…"` quotes, `%3A` escapes).

**Network collection self-healing (`modules/ig_throttle.py`, `modules/network_intel.py`, `ig_client.py`)**
- **`login_required` no longer latches the process-global circuit breaker.** `oturum_hatasi_mi()` / `neden_oturum_mu()` classify session failures separately from rate limits: a session trip lets the next request through, and a **successful request closes the breaker automatically**. Rate-limit trips (429 / `feedback_required` / throttled / `challenge_required`) still latch and still stop the run, and an identical repeated reason no longer floods the log.
- **`ag_cek` retries once on a session error:** the session is reloaded from disk (`ig_client.oturum_yenile`), the direction is retried (`config.IG_OTURUM_YENI_DENE`), and the GQL fallback is attempted before giving up. `_uyeleri_sayfala` no longer lets an `IGDurduruldu` abort the whole run — partial pages are kept and an understandable message is returned.
- **One clear error instead of three:** a persistent failure raises `network_intel.OturumGerekli`, so the page shows a single actionable message ("Ayarlar'dan oturumu yenileyip tekrar deneyin") rather than an opaque `LoginRequired: login_required` stack.

**UI (`pages/10_Ag_Analizi.py`, `modules/ui.py`)**
- Progress lines now accumulate **inside the status box** (collapsed on success, `state="error"` on failure) instead of a separate info stack, so a failed run no longer renders three overlapping messages.
- `login_required` is translated in `_hata_metni()` into a bilingual, actionable message.
- **Version stamp:** `config.SURUM` / `config.SURUM_AD` (`v3.0.0 — Session Resilience`) shown at the bottom of the sidebar.

**Budget & tests**
- `GUNLUK_TOKEN_LIMIT` raised `2,000,000 → 5,000,000` input tokens/day.
- New tests: `tests/test_ig_throttle.py::test_oturum_hatasi_kalici_kilitlemez` and `tests/test_ag_cek_oturum.py` (auto-recovery path + single clear error). **151 tests green.**

## v2.1 — Hardening, Privacy & Quality Controls (P0–P2)
- **P0-1 / P0-2:** Process-global Instagram request throttle (`IG_MIN_ARALIK_SN=3.0` ±40% jitter), circuit breaker (`IGDurduruldu`), and hardened login/session/2FA handling (`get_timeline_feed` verification before saving session, 60s failure cooldown, categorized errors).
- **P0-3 / P0-4 / P0-5:** Account-type confidence routing (`hesap_tipi_guven`), `prompt_hash`/`model` traceability, compact valid-JSON shrinking for Pass 3 inputs (`PASS3_GIRDI_LIMIT`), two-category bot pre-filtering with `bos_profil` distinction, and `scripts/reeval_on_eleme.py`.
- **P1-1 / P1-2 / P1-3:** Split spam regex + NFKC bio normalization, weighted gender conflict matrix (`CELISKI_MIN_GUVEN`, `vlm_cinsiyet_ham`), SQL-side signal counters, and Ground Truth quality metrics (`precision/recall/F1`, confidence buckets, ECE).
- **P2-1 / P2-2 / P2-3:** Mandatory prohibited-inference prompt suffix + output keyword filter (`guvenlik_filtre`), `SEMT_CIKARIMI=False` / `KISISEL_NOT=False` flags, `db.kisi_sil` / `db.kisi_disa_aktar` / `db.eski_kayitlari_sil` (`SAKLAMA_GUN=90`), cross-border transfer consent (KVKK art. 9), batch network gender lookup (`db.kullanicilar_cinsiyet_toplu`), log-based `butce_tahmini` (`db.ortalama_token`), and `PASS3_GORSELLI=False`.

## v2.0 — Maintenance Snapshot & Isolated Workspaces
- **Isolated Workspaces (`8e210bc`):** Per-workspace SQLite DB, prompts, persona settings, logs, and caches (`Profil 1` + `data/profiller/profil_N/` + `_arsiv/`), while sharing the global `2,000,000` input-token/day budget.
- **Profil 1 Maintenance & VLM Backfill Snapshot:**
  - `1,877` bios re-parsed with zero invalid JSON; city coverage `457 → 525` profiles.
  - 7-layer location fusion refreshed for `2,868` profiles.
  - VLM analyses backfilled `1,740 → 2,270` at roughly `753k` input tokens (below the 2M/day cap); `598` pre-filtered rows had no bio or profile picture.
