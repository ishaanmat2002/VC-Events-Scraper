# VC Events Scraper

Finds upcoming VC and startup networking events in Gurugram/Delhi NCR and emails a short, urgency-ranked list.

## What it does
- `vc_event_scraper_gemini.py` — uses Gemini with Google Search grounding to find events from reputed VCs and startup organisations, dedupes against `seen_events.json`, and emails only new ones.
- Runs on a GitHub Actions schedule in `.github/workflows/`.

## Setup
Set `GEMINI_API_KEY`, sender and recipient email settings via environment variables / GitHub Actions secrets before running. No keys are stored in this repo.

Related: [sourcing-scrapers](https://github.com/ishaanmat2002/sourcing-scrapers), [Email-news-scraper](https://github.com/ishaanmat2002/Email-news-scraper)
