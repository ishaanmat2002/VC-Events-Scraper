"""
VC & Networking Event Scraper — Gurgaon
Uses Gemini Pro (free tier) with Google Search grounding.
Run every 3-4 days manually or via scheduler.
"""

import google.generativeai as genai
import json
import os
import smtplib
import hashlib
from datetime import datetime, timedelta
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from pathlib import Path

# ─────────────────────────────────────────────
# CONFIGURE THESE
# ─────────────────────────────────────────────
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")

# Gmail App Password (Gmail → Settings → Security → 2FA → App Passwords)
SENDER_EMAIL = os.environ.get("SENDER_EMAIL", "")
SENDER_PASSWORD = os.environ.get("SENDER_PASSWORD", "")
RECIPIENT_EMAIL = os.environ.get("RECIPIENT_EMAIL", "")

URGENCY_DAYS = 5
STATE_FILE   = Path(__file__).parent / "seen_events.json"
# ─────────────────────────────────────────────

REPUTED_VCS_AND_ORGS = [
    "Sequoia Capital", "Peak XV", "Accel", "Nexus Venture Partners",
    "Lightspeed India", "Matrix Partners", "Kalaari Capital",
    "Blume Ventures", "Stellaris Venture Partners", "Elevation Capital",
    "3one4 Capital", "India Quotient", "Chiratae Ventures",
    "Bessemer Venture Partners", "General Catalyst", "Tiger Global",
    "SoftBank Vision Fund", "Prosus Ventures",
    "Warburg Pincus", "KKR", "Bain Capital", "ChrysCapital",
    "True North", "Kedaara Capital",
    "TiE Delhi", "Startup India", "NASSCOM", "YourStory",
    "IAN", "Indian Angel Network", "LetsVenture", "AngelList India",
    "91springboard", "Headstart Network", "Founder Thesis",
    "Y Combinator", "500 Startups", "Antler", "Entrepreneur First",
    "AWS Startups", "Google for Startups", "Microsoft for Startups",
]


def load_seen():
    if STATE_FILE.exists():
        with open(STATE_FILE) as f:
            return json.load(f)
    return {}


def save_seen(seen):
    with open(STATE_FILE, "w") as f:
        json.dump(seen, f, indent=2)


def eid(e):
    key = f"{e.get('name','')}{e.get('date','')}{e.get('organizer','')}"
    return hashlib.md5(key.encode()).hexdigest()[:10]


def scrape_events():
    genai.configure(api_key=GEMINI_API_KEY)

    # Gemini 1.5 Pro with Google Search grounding
    model = genai.GenerativeModel(
        model_name="gemini-2.5-flash",
        tools=[{"google_search_retrieval": {}}]
    )

    today = datetime.now().strftime("%B %d, %Y")

    prompt = f"""
Today is {today}. Search Google for ALL upcoming VC, startup, and investor networking events in Gurgaon / Gurugram / Delhi NCR happening in the next 60 days.

Search across: lu.ma, meetup.com, eventbrite.in, insider.in, 10times.com, LinkedIn Events, TiE Delhi, NASSCOM events, YourStory events.

Use search queries like:
- "VC networking event Gurgaon 2025"
- "startup mixer investor Gurgaon upcoming"
- "founder investor meetup Delhi NCR"
- "site:lu.ma VC Gurgaon"
- "TiE Delhi upcoming events"
- "pitch night Gurgaon"

For each event found, return a JSON object with:
- name: event name
- date: date and time
- location: venue / city
- organizer: who is hosting
- registration_deadline: deadline if mentioned, else "unknown"
- url: event registration link
- description: 1-2 sentence summary
- relevance: why useful for VC/startup networking

Return ONLY a valid JSON array. No markdown fences, no explanation, no preamble. Just the raw JSON array starting with [ and ending with ].

Only include events:
1. In Gurgaon, Gurugram, or Delhi NCR
2. Upcoming (after {today})
3. Related to VC, startups, founders, investors, or professional networking
4. Organized by credible entities
"""

    print("🔍 Searching with Gemini + Google Search...")
    response = model.generate_content(prompt)
    text = response.text.strip()

    # Strip markdown fences if Gemini adds them anyway
    if text.startswith("```"):
        text = text.split("```")[1]
        if text.startswith("json"):
            text = text[4:]
    text = text.strip()

    try:
        start = text.find("[")
        end   = text.rfind("]") + 1
        if start != -1 and end > start:
            return json.loads(text[start:end])
    except json.JSONDecodeError as ex:
        print(f"⚠️  JSON parse error: {ex}")
        print("Raw (first 600 chars):", text[:600])

    return []


def filter_by_reputation(events):
    if not events:
        return []

    genai.configure(api_key=GEMINI_API_KEY)
    model = genai.GenerativeModel("gemini-2.0-flash")  # cheaper for filtering

    prompt = f"""
Score these startup/VC events for reputation. Reputed orgs list:
{json.dumps(REPUTED_VCS_AND_ORGS)}

Events:
{json.dumps(events, indent=2)}

Score each 1-10:
- Org is on reputed list → 9-10
- Well-known VC/PE/accelerator not on list → 7-8
- Credible startup community org, coworking, university → 5-6
- Unknown but looks legit → 3-4
- Pay-to-play, promotional, sketchy → 1-2

Return ONLY a valid JSON array with original fields PLUS:
- "reputation_score": integer 1-10
- "reputation_reason": one line

Only include events with reputation_score >= 5.
No markdown, no explanation. Raw JSON array only.
"""

    response = model.generate_content(prompt)
    text = response.text.strip()

    if text.startswith("```"):
        text = text.split("```")[1]
        if text.startswith("json"):
            text = text[4:]
    text = text.strip()

    try:
        start = text.find("[")
        end   = text.rfind("]") + 1
        if start != -1 and end > start:
            result = json.loads(text[start:end])
            return sorted(result, key=lambda x: x.get("reputation_score", 0), reverse=True)
    except Exception as ex:
        print(f"⚠️  Filter parse error: {ex}")
        return events

    return events


def flag_urgent(events):
    today = datetime.now()
    for e in events:
        e["urgent"] = False
        dl = e.get("registration_deadline", "")
        if dl and dl.lower() not in ["unknown", "not mentioned", "", "n/a"]:
            for fmt in ["%B %d, %Y", "%d %B %Y", "%Y-%m-%d", "%d/%m/%Y", "%b %d, %Y"]:
                try:
                    d = datetime.strptime(dl, fmt)
                    if 0 <= (d - today).days <= URGENCY_DAYS:
                        e["urgent"] = True
                    break
                except ValueError:
                    continue
    return events


def build_email(new_events, urgent_events):
    today = datetime.now().strftime("%B %d, %Y")

    urgent_html = ""
    if urgent_events:
        cards = ""
        for e in urgent_events:
            cards += f"""
            <div style="border-left:4px solid #e53e3e;padding:12px 16px;margin-bottom:16px;background:#fff5f5;border-radius:6px;">
                <div style="font-size:11px;color:#e53e3e;font-weight:700;text-transform:uppercase;">⚡ DEADLINE SOON</div>
                <div style="font-size:17px;font-weight:700;margin-top:4px;">{e.get('name','')}</div>
                <div style="color:#555;margin-top:4px;">📅 {e.get('date','')} &nbsp;|&nbsp; 📍 {e.get('location','')}</div>
                <div style="color:#555;">🏢 {e.get('organizer','')} &nbsp;|&nbsp; ⏰ Deadline: <strong>{e.get('registration_deadline','')}</strong></div>
                <div style="margin-top:8px;color:#333;">{e.get('description','')}</div>
                <a href="{e.get('url','#')}" style="display:inline-block;margin-top:10px;background:#e53e3e;color:white;padding:8px 16px;border-radius:6px;text-decoration:none;font-weight:700;font-size:13px;">Register Now →</a>
            </div>"""
        urgent_html = f"<h2 style='color:#e53e3e;margin-top:28px;'>⚡ Register Soon</h2>{cards}"

    all_cards = ""
    for e in new_events:
        score = e.get("reputation_score", 0)
        sc = "#276749" if score >= 8 else "#744210" if score >= 6 else "#555"
        bg = "#f0fff4" if score >= 8 else "#fffbeb" if score >= 6 else "#f7fafc"
        all_cards += f"""
        <div style="border:1px solid #e2e8f0;border-radius:8px;padding:16px;margin-bottom:16px;background:{bg};">
            <div style="display:flex;justify-content:space-between;">
                <div style="font-size:17px;font-weight:700;">{e.get('name','')}</div>
                <div style="font-size:12px;color:{sc};font-weight:700;background:white;padding:3px 8px;border-radius:12px;border:1px solid {sc};">⭐ {score}/10</div>
            </div>
            <div style="color:#555;margin-top:6px;">📅 {e.get('date','')} &nbsp;|&nbsp; 📍 {e.get('location','')}</div>
            <div style="color:#555;">🏢 {e.get('organizer','')}</div>
            <div style="margin-top:8px;color:#333;">{e.get('description','')}</div>
            <div style="margin-top:6px;font-size:12px;color:#666;font-style:italic;">{e.get('reputation_reason','')}</div>
            <a href="{e.get('url','#')}" style="display:inline-block;margin-top:10px;background:#2b6cb0;color:white;padding:8px 16px;border-radius:6px;text-decoration:none;font-weight:700;font-size:13px;">View Event →</a>
        </div>"""

    return f"""
    <html><body style="font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;max-width:640px;margin:auto;color:#1a202c;padding:20px;">
        <div style="background:linear-gradient(135deg,#1a365d,#2b6cb0);padding:24px;border-radius:12px;color:white;margin-bottom:28px;">
            <div style="font-size:22px;font-weight:800;">🎯 VC Event Radar</div>
            <div style="font-size:14px;opacity:0.85;margin-top:4px;">Gurgaon / Delhi NCR &nbsp;•&nbsp; {today}</div>
            <div style="font-size:14px;opacity:0.85;">{len(new_events)} new events found</div>
        </div>
        {urgent_html}
        <h2 style="color:#2d3748;margin-top:28px;">📋 All New Events</h2>
        {all_cards or '<p style="color:#888;">No new events this run.</p>'}
        <div style="margin-top:40px;padding:16px;background:#f7fafc;border-radius:8px;font-size:12px;color:#718096;">
            Powered by Gemini Pro + Google Search. Runs every 3-4 days.
        </div>
    </body></html>"""


def send_email(subject, html):
    if not SENDER_EMAIL or not GEMINI_API_KEY:
        print("\n⚠️  Email not configured — printing digest:\n")
        import re
        plain = re.sub('<[^<]+?>', '', html)
        plain = '\n'.join(l for l in plain.split('\n') if l.strip())
        print(plain)
        return

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"]    = SENDER_EMAIL
    msg["To"]      = RECIPIENT_EMAIL
    msg.attach(MIMEText(html, "html"))

    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as s:
            s.login(SENDER_EMAIL, SENDER_PASSWORD)
            s.sendmail(SENDER_EMAIL, RECIPIENT_EMAIL, msg.as_string())
        print(f"✅ Email sent to {RECIPIENT_EMAIL}")
    except Exception as e:
        print(f"❌ Email failed: {e}")


def run():
    print(f"\n{'='*55}")
    print(f"  VC Event Radar — {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    print(f"{'='*55}\n")

    raw      = scrape_events()
    print(f"  Raw events found: {len(raw)}")

    filtered = filter_by_reputation(raw)
    print(f"  After reputation filter: {len(filtered)}")

    filtered = flag_urgent(filtered)

    seen      = load_seen()
    new       = [e for e in filtered if eid(e) not in seen]
    urgent    = [e for e in new if e.get("urgent")]

    print(f"  New (unseen): {len(new)}  |  Urgent: {len(urgent)}\n")

    if not new:
        print("  Nothing new. No email sent.")
        return

    tag     = " ⚡ URGENT" if urgent else ""
    subject = f"[VC Radar] {len(new)} New Events in Gurgaon{tag} — {datetime.now().strftime('%b %d')}"
    html    = build_email(new, urgent)
    send_email(subject, html)

    for e in new:
        seen[eid(e)] = {"name": e.get("name"), "seen_on": datetime.now().isoformat()}
    save_seen(seen)
    print("✅ Done.")


if __name__ == "__main__":
    run()
