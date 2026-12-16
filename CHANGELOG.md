# Changelog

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
