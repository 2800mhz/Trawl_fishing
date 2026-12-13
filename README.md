![Trawl Fishing Banner](assets/banner.jpg)

# Trawl Fishing

**Trawl Fishing** is a local, promptable **OSINT audience-discovery and profile intelligence workspace** built with Python, Streamlit, SQLite (WAL), and Vision-Language Models (fal.ai / OpenRouter).

Designed for community managers, researchers, agencies, and product builders, it discovers, verifies, and triages public social profiles according to **user-defined persona prompts and calibrated trust scales**—without automated following or spam.

> **Ethics & Privacy Notice:** Trawl Fishing analyzes publicly available profile signals only and performs no automated following, messaging, or spam actions. Personal data processing is subject to KVKK/GDPR; usage responsibility rests solely with the operator. Income, political views, religious sect, ethnicity, health, sexuality, or criminal predictions are strictly prohibited.

---

## Key Capabilities

### 1. Promptable Target Persona & Trust Scale
- Instead of hardcoded scoring, configure **who the system looks for** and **how trust/relevance is scored** directly in the UI (`VLM Settings`).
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
  - **Pass 3:** Expert Detective pass synthesizing all signals for conflicted cases (`uzman_onay=1`).
- **Cross-Modal Conflict Matrix:** Detects mismatches across name, PP, posts, bio, and network (`celiski_skoru > 0.30` → automatically flagged `belirsiz`).
- **Quality Modes & Budget Estimator:** Choose `Fast`, `Balanced`, or `Deep` mode with upfront daily token-budget estimation.

### 4. Deep Bio Entity Extraction & Criteria Triage (`modules/bio_parser.py`, `modules/bio_intel.py`)
- Extracts structured entities: university/department abbreviations, graduation years, city/district/campus clues, `@mention` context (partner, backup, project/business), quotes/lyrics, religious/philosophical references, and external links (`Linktree`, `GitHub`, `LinkedIn`, `YouTube`, `Spotify`, etc.).
- **Natural-Language Criteria Triage:** Filter profiles with plain-language rules using either **0-token local rules** or **step-by-step LLM reasoning** into `UYGUN` (Match) / `ELENDI` (Rejected) / `BELIRSIZ` (Uncertain) with CSV export.

### 5. 7-Layer Location Fusion & 5-Layer Narrative (`modules/location_engine.py`, `modules/interpreter.py`)
- **7-Layer Location Engine:** Fuses bio, post location tags, caption landmarks, hashtags, visual VLM cues, network locations, and timezone/dialect signals into `country / city / district` + confidence + conflict report.
- **5-Layer Narrative Interpreter:** Summarizes demographics, behavior, interests/brands/venues, and social circle while strictly separating low-confidence inferences into a dedicated **`spekulasyonlar`** array (**Observation ≠ Speculation**).
- **Live Web Research & Report:** Researches unknown abbreviations, quotes, and Linktree sub-links via DuckDuckGo (cached locally) and synthesizes a 7-section intelligence report.

### 6. Review Queue & Signal Health (`pages/9_Inceleme_Kuyrugu.py`, `pages/8_Analiz.py`)
- Dedicated **Review Queue** for ambiguous/conflicted profiles with manual labeling (**Ground Truth**) and one-click Pass 3 Expert execution.
- **Signal Health Dashboard** tracking Pass 1/2/3 coverage, conflict rate, bot detections, and Ground Truth count.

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

Set `FAL_KEY` in `.env` or enter it directly in the **VLM Settings** page.

```bash
streamlit run app.py
```

---

## Project Structure

| Path | Description |
|---|---|
| `app.py` | Home dashboard, workflow overview, and live metrics |
| `db.py` | SQLite (WAL) schema, idempotent migrations, and query helpers |
| `modules/ui.py` | Brutalist slate-blue theme, Plotly styling, and TR/EN i18n switcher |
| `modules/discovery_v2.py` | Smart post scoring, co-occurrence, commenters, and unique-user limits |
| `modules/classifier_v2.py` | 3-pass multi-modal classifier and budget estimator |
| `modules/location_engine.py` | 7-layer location fusion engine |
| `modules/interpreter.py` | 5-layer profile narrative with observation/speculation separation |
| `modules/quality.py` | Multi-signal bot scoring, conflict matrix, and signal health |
| `modules/bio_parser.py` & `bio_intel.py` | Bio entity extraction, DuckDuckGo research, and confidence calibration |
| `modules/vlm_analyzer.py` | fal.ai / OpenRouter VLM client, token budgeting, persona prompts, and reports |
| `pages/1_Ayarlar.py` .. `9_Inceleme_Kuyrugu.py` | Multi-page Streamlit interface |
