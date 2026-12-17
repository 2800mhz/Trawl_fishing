![Trawl Fishing Banner](assets/banner.jpg)

# Trawl Fishing

> **Current release: `v3.0.0` — Session Resilience** ([CHANGELOG.md](CHANGELOG.md))
> Cookie-based Instagram login, self-healing `login_required` handling, single-message network errors, and a sidebar version stamp.

**Trawl Fishing** is a promptable **OSINT audience-discovery and profile intelligence workspace** built with Python, Streamlit, SQLite (WAL), and Vision-Language Models (fal.ai / OpenRouter). The UI and database run locally; profile photos, post images, captions and bios are sent to fal.ai/OpenRouter for analysis (cross-border transfer, KVKK art. 9, first-use confirmation required).

Designed for community managers, researchers, agencies, and product builders, it discovers, verifies, and triages public social profiles according to **user-defined persona prompts and calibrated trust scales**—without automated following or spam.

> **Ethics & Privacy Notice:** Trawl Fishing analyzes publicly available profile signals only and performs no automated following, messaging, or spam actions. Personal data processing is subject to KVKK/GDPR; usage responsibility rests solely with the operator. Income, political views, religious sect, ethnicity, health, sexuality, or criminal predictions are strictly prohibited.

---

## Key Capabilities

### 1. Promptable Target Persona & Trust Scale
- Instead of hardcoded scoring, configure **who the system looks for** and **how trust/relevance is scored** directly in the UI (`Prompt & VLM Settings`).
- Built-in presets (**General Ethical Profiling**, **Academics & Researchers**, **Creators & Influencers**, **Tech & Founders**) or a **Custom Free-Text Prompt**.
- Bilingual UI with instant **Turkish (TR) / English (EN)** switching in the sidebar.

### 2. Smart Discovery (`modules/discovery_v2.py`)
- **High-Signal Post Selection:** Ranks posts using `(like_count / follower_count) * freshness_multiplier * media_type_weight` and filters out anomalous shadowbanned/bot-spiked posts.
- **Likers + Commenters:** Collects post likers and optional commenters (`yorumcular`, up to 100/post).
- **Co-occurrence Loyalty Score:** Weights users appearing across multiple posts (`1.0` / `1.3` / `1.6`) and dual liker+commenter signals.
- **Unique-User Rate Limiting:** Enforces daily limits per unique username under strict Instagram sleep intervals.

### 3. Multi-Pass Classification & Quality Control (`modules/classifier_v2.py`, `modules/quality.py`)
- **Pre-VLM Bot Filtering:** Multi-signal behavioral, visual, linguistic, and name-based `bot_skoru` (`>= 0.60` exits early as `bot_supheli` without spending VLM tokens).
- **3-Pass Architecture:**
  - **Pass 1:** Fast pre-classification on profile picture + bio + display name.
  - **Pass 2:** Multi-modal review including up to 3 post images and captions for uncertain/mid-confidence profiles.
  - **Pass 3:** Second-opinion text synthesis of all collected signals for conflicted cases (no new visual input by default; set `config.PASS3_GORSELLI=True` to also attach PP + up to 3 post images). Sets `uzman_onay=1` (also set to `1` when manually labeled in the Review Queue).
- **Gender Conflict Matrix:** Detects confidence-weighted mismatches across **gender labels** (`isim`, `pp`, `postlar`; `celiski_skoru >= 0.30` → automatically flagged `belirsiz` while preserving the raw label in `vlm_cinsiyet_ham`); signals below `CELISKI_MIN_GUVEN` (`0.55`) or non-independent signals (weight halved) are discounted, while bio/network remain informational.
- **Quality Modes & Budget Estimator:** Choose `Fast`, `Balanced`, or `Deep` mode; `butce_tahmini()` estimates token cost from recent 14-day workspace `api_kullanim` averages (`db.ortalama_token`) and observed Pass 2/3 transition rates (falling back to fixed defaults when no logs exist).
- **Thresholded Confidence & Empirical Quality:** Displayed confidence buckets (`Yüksek`/`Orta`/`Düşük`/`Belirsiz`) are threshold-based; empirical accuracy and Expected Calibration Error (ECE) are computed in the Quality tab once Ground Truth labels are recorded.
- **Schema hardening:** Free-form model age ranges are normalized into the configured buckets and common gender synonyms are mapped before validation, so a single formatting drift no longer discards an otherwise valid analysis.

### 4. Deep Bio Entity Extraction & Criteria Triage (`modules/bio_parser.py`, `modules/bio_intel.py`)
- Extracts structured entities: university/department abbreviations, graduation years, city/district/campus clues, `@mention` context (partner, backup, project/business), quotes/lyrics, religious/philosophical references, and external links (`Linktree`, `GitHub`, `LinkedIn`, `YouTube`, `Spotify`, etc.).
- **Broad Turkish city coverage:** all **81 provinces** (Turkish and ASCII spellings), major districts/neighborhoods, and university-to-city mappings (including İzmir universities and Anatolian campuses). City names are also detected as prefixes inside hashtags and mentions (`@izmirgencreklamcilar`, `@antalyaspor`).
- **Evidence-based, deterministic selection:** stylized Unicode is normalized before matching; multi-city bios resolve to the most frequent/earliest mention with stored evidence, while ambiguous province names (`Ordu`, `Van`, `Uşak`) are accepted only in a clear location context (pin, separator, standalone line, hashtag, or "living in" phrasing).
- **Natural-Language Criteria Triage:** Filter profiles with plain-language rules using either **0-token local rules** or **step-by-step LLM reasoning** into `UYGUN` (Match) / `ELENDI` (Rejected) / `BELIRSIZ` (Uncertain) with CSV export.

### 5. 7-Layer Location Fusion & 5-Layer Narrative (`modules/location_engine.py`, `modules/interpreter.py`)
- **7-Layer Location Engine:** Fuses bio, post location tags, caption landmarks, hashtags, visual VLM cues, network locations, and timezone/dialect signals into `country / city / district` + confidence + conflict report.
- **5-Layer Narrative Interpreter:** Summarizes demographics, behavior, interests/brands/venues, and social circle while strictly separating low-confidence inferences into a dedicated **`spekulasyonlar`** array (**Observation ≠ Speculation**).
- **Live Web Research & Report:** Researches unknown abbreviations, quotes, and Linktree sub-links via DuckDuckGo (cached locally) and synthesizes a 7-section intelligence report.

### 6. Review Queue, Signal Health & Daily Charts (`pages/9_Inceleme_Kuyrugu.py`, `pages/8_Analiz.py`)
- Dedicated **Review Queue** for ambiguous/conflicted profiles with manual labeling (**Ground Truth**) and one-click Pass 3 Expert execution.
- **Signal Health Dashboard** tracking Pass 1/2/3 coverage, conflict rate, bot detections, and Ground Truth count.
- **Daily analytics:** date-range, account-type, city, and segment filters with daily **total** and **unique collection** counts, coverage cards, and Plotly charts for collection, classification, location, and VLM token usage.

### 7. Whole-Network Analysis (`modules/network_intel.py`, `pages/10_Ag_Analizi.py`)
- Collects a target account's **followers and/or following** with paginated, rate-limited requests; detects public vs. private access and whether the session follows the target.
- **Bio enrichment** for network members (resumable, daily-limited) and local extraction of **city, school, department, interests, relationship and liker-overlap** signals.
- **Rate-limited enrichment:** Instagram exposes no bulk biography endpoint, so bios are fetched one profile per request using stored `ig_pk` values. All requests pass through a process-global account throttle (`IG_MIN_ARALIK_SN=3.0`s with ±40% jitter) and circuit breaker (`AG_PARALEL_SAYISI=1` by default; even if increased, total request rate remains globally capped on the single session).
- Network-level charts, filters, top-member tables, CSV export, and a **DUR** control for the background enrichment worker.
- **Rate limits:** member pagination sleeps `3–6s` between pages; bio enrichment is capped at `1000` profiles/day (`config.py`: `AG_AG_LIMIT_MAX`, `AG_PAGE_SIZE`, `AG_GUNLUK_PROFIL_LIMIT`, `AG_PROFIL_SLEEP`, `AG_PARALEL_SAYISI`, `AG_PARTI_BOYUTU`, `NETWORK_SLEEP`). On a `429`/`feedback_required` response the worker stops instead of hammering the API.
- **Profile resolution fallback:** if Instagram returns `429`/`400 feedback_required` for `usernameinfo` or GraphQL, the module resolves the account via private user search + `users/{uid}/info/`; member `ig_pk` values are stored so bio enrichment can fetch profiles directly by ID.
- **Session self-healing (v3.0):** `login_required` is classified separately from rate limits (`ig_throttle.oturum_hatasi_mi`), so it never latches the circuit breaker for good — the next request is allowed through and a successful response closes it automatically. Rate-limit trips (429 / `feedback_required` / throttled / `challenge_required`) still latch and still stop the run. When a session error does occur, `ag_cek` reloads the session from disk (`ig_client.oturum_yenile`) and retries that direction once (`config.IG_OTURUM_YENI_DENE`); if it still fails, `network_intel.OturumGerekli` produces **one** actionable message instead of the raw `LoginRequired: login_required`.
- **Quiet status UI:** progress lines accumulate inside the status box — collapsed when the collection succeeds, `state="error"` when it fails — so a failed run no longer renders three overlapping messages.

### 8. Batch Maintenance & VLM Backfill
- **Safe bulk updates:** creates an SQLite backup before writes; field-level upserts preserve existing non-empty values and bulk operations are idempotent.
- **Full data-quality pass:** re-parses every stored bio with the current city/school/interest parser, refreshes the 7-layer location fusion for all profiles, and backfills only the VLM analyses that are actually missing (resumable, budget-checked before each call). See [CHANGELOG.md](CHANGELOG.md) for historical maintenance metrics.

### 9. Isolated Workspaces (Profiles)
- Run multiple independent research tracks—for example `Profil 1` (existing general data), `Profil 2` (food pages), and `Profil 3` (tech pages)—without data bleed.
- Each workspace owns its **SQLite database, target pages, likers, network data, prompts, persona settings, VLM cache, logs, and image/research caches**.
- Select the active workspace from the sidebar; the whole UI, collection pipeline, analysis queues, charts, and network jobs follow that workspace. Background jobs keep writing to the workspace they were started in even if you switch views.
- Existing data is preserved exactly as **Profil 1** (`data/`). New workspaces live under `data/profiller/profil_N/`. Archiving moves a workspace to `data/profiller/_arsiv/` instead of deleting it; `Profil 1` cannot be archived.
- The **5,000,000 input-token/day** fal.ai budget is shared across all workspaces, while per-workspace token usage remains visible in the dashboard and charts.
- New workspaces can optionally copy the active workspace's prompts and persona settings as a starting point; after creation the copies are fully independent.

### 10. Instagram Login & Session Resilience (`ig_client.py`, `pages/1_Ayarlar.py`)
- **Two login methods on the Settings page:** classic **Username / Password (with 2FA)** and **Session ID (cookie)** — the fallback for when Instagram rejects the client with *"Your version of Instagram is out of date."* The failure message links directly to the cookie tab.
- **Cookie flow:** copy `sessionid` from DevTools → Application → Cookies. The pasted value is URL-decoded and quote-stripped, validated with `get_timeline_feed()`, and only then written to `sessions/session.json` (permissions `0600`).
- **Verified session loading:** `session_yukle()` caches the client, re-validates it every `SESSION_DOGRULAMA_ARALIK_DK` (30 min) and applies a `SESSION_BASARISIZ_COOLDOWN_SN` (60 s) cooldown after a failure instead of hammering Instagram.
- **Global throttle + circuit breaker:** every Instagram call passes through `ig_throttle.ig_cagri` (`IG_MIN_ARALIK_SN=3.0` ±40% jitter, serialized across threads). Rate limits open a hard breaker (reset from **Settings**); session errors self-heal — see capability #7.
- **Secrets stay local:** `sessions/session.json`, `.env`, `data/app.db*`, and every workspace directory are git-ignored.

---

## Setup

```bash
git clone https://github.com/2800mhz/Trawl_fishing.git
cd Trawl_fishing

python -m venv .venv
# Windows PowerShell
.\.venv\Scripts\Activate.ps1
# Linux / macOS
source .venv/bin/activate

pip install -r requirements.txt
cp .env.example .env   # PowerShell: Copy-Item .env.example .env
```

Set `FAL_KEY` in `.env` or enter it directly in the **Prompt & VLM Settings** page.

```bash
streamlit run app.py
```

On first start, the existing `data/app.db` and `data/prompts.yaml` are registered as **Profil 1** without modification. Create additional workspaces from the **Workspaces** page or the sidebar; each one gets a fresh database under `data/profiller/`.

### Instagram login

Open **Settings → Instagram Login** and pick one of the two tabs:

| Method | When to use |
|---|---|
| **Username / Password (2FA)** | Normal sign-in; works when Instagram accepts the client version. |
| **Session ID (Cookie)** | When login fails with *"Your version of Instagram is out of date"* or you prefer not to store a password. Copy `sessionid` from DevTools → Application → Cookies. |

Both flows validate the session with `get_timeline_feed()` before `sessions/session.json` is written.

---

## Testing

```bash
pytest tests -q
```

The suite (151 tests) covers the global throttle/circuit breaker — rate-limit trips latch and stop the run, while `login_required` trips self-heal — network-collection recovery after a session error, account-type routing and traceability, quality/conflict metrics, prohibited-inference filters, and workspace cleanup. Tests never touch the real Instagram API.

---

## Project Structure

| Path | Description |
|---|---|
| `app.py` | Home dashboard, workflow overview, and live metrics |
| `ig_client.py` | Instagram login (password/2FA + Session ID cookie), session cache, verification, and `oturum_yenile()` recovery |
| `db.py` | SQLite (WAL) schema, idempotent migrations, and query helpers |
| `modules/ig_throttle.py` | Process-global request throttle, circuit breaker, and session-vs-rate-limit classification |
| `modules/ui.py` | Brutalist slate-blue theme, workspace selector, Plotly styling, and TR/EN i18n switcher |
| `modules/profil.py` | Workspace registry, active-workspace context, isolation paths, and create/rename/archive operations |
| `modules/discovery_v2.py` | Smart post scoring, co-occurrence, commenters, and unique-user limits |
| `modules/classifier_v2.py` | 3-pass multi-modal classifier and budget estimator |
| `modules/location_engine.py` | 7-layer location fusion engine |
| `modules/interpreter.py` | 5-layer profile narrative with observation/speculation separation |
| `modules/quality.py` | Multi-signal bot scoring, conflict matrix, and signal health |
| `modules/bio_parser.py` & `bio_intel.py` | Bio entity extraction, 81-province city matching, DuckDuckGo research, and confidence calibration |
| `modules/network_intel.py` | Followers/following collection with session self-healing, bio enrichment, and network-level aggregation |
| `modules/vlm_analyzer.py` | fal.ai / OpenRouter VLM client, token budgeting, schema repair, persona prompts, and reports |
| `pages/0_Profiller.py` .. `10_Ag_Analizi.py` | Multi-page Streamlit interface (workspaces, prompts, collection, analysis, network) |
| `tests/` | pytest suite (151 tests): throttle/circuit breaker, network recovery, routing, quality, security, cleanup |
| `data/profiller/` | Workspace registry and isolated per-workspace data directories (git-ignored) |
