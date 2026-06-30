#!/usr/bin/env python3
"""
LinkedIn auto-poster for OpenShorts.

Generates a fresh, human-sounding LinkedIn post (English + Arabic, tuned for an
Egyptian audience) using Claude (the Anthropic API), then publishes it to
LinkedIn through the Upload-Post API — the same vendor the main app already uses
for social distribution.

Designed to run unattended on a schedule (see .github/workflows/linkedin-autopost.yml).
It rotates through automation/topics.json so it never repeats the same angle two
posts in a row, and records what it posted in automation/state.json.

Environment variables
---------------------
  ANTHROPIC_API_KEY     (required)  Anthropic (Claude) API key.
  UPLOAD_POST_API_KEY   (required for publishing)  Upload-Post API key.
  UPLOAD_POST_USER      (required for publishing)  Upload-Post profile/user that
                                                   has LinkedIn connected.
  LANG_MODE             (optional)  bilingual | en | ar | alternate.  Default: bilingual.
  ANTHROPIC_MODEL       (optional)  Default: claude-opus-4-8.
  INTERVAL_DAYS         (optional)  Minimum days between posts. Default: 3.
  UPLOAD_POST_TEXT_URL  (optional)  Override the text-post endpoint.

CLI flags
---------
  --dry-run   Generate the post and print it, but do NOT publish.
  --force     Ignore the INTERVAL_DAYS gate and post even if it's "too soon".
"""

import os
import sys
import json
import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
TOPICS_PATH = os.path.join(HERE, "topics.json")
STATE_PATH = os.path.join(HERE, "state.json")

# Upload-Post text endpoint. The main app uses /api/upload for video; text posts
# go to /api/upload_text. Override via UPLOAD_POST_TEXT_URL if your account/plan
# exposes a different path.
DEFAULT_TEXT_URL = "https://api.upload-post.com/api/upload_text"


# --------------------------------------------------------------------------- #
# Small helpers
# --------------------------------------------------------------------------- #
def log(msg):
    print(msg, flush=True)


def load_json(path, fallback):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return fallback


def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def today():
    return datetime.date.today()


def days_since(date_str):
    if not date_str:
        return 10**6  # never posted -> effectively infinite
    try:
        last = datetime.date.fromisoformat(date_str)
    except ValueError:
        return 10**6
    return (today() - last).days


# --------------------------------------------------------------------------- #
# Post generation (Claude / Anthropic)
# --------------------------------------------------------------------------- #
def build_prompt(topic, lang_mode, recent_history):
    field = topic.get("field", "")
    angle = topic.get("angle", "")

    if lang_mode == "en":
        lang_rule = "Write the post in ENGLISH only."
    elif lang_mode == "ar":
        lang_rule = (
            "Write the post in ARABIC only — natural professional Arabic (MSA) "
            "with a light, authentic Egyptian warmth. NOT translated-sounding Arabic."
        )
    elif lang_mode == "alternate":
        # caller decides which language by passing 'en' or 'ar'; treat as en here
        lang_rule = "Write the post in ENGLISH only."
    else:  # bilingual
        lang_rule = (
            "Write the post in TWO parts: first an ENGLISH version, then the SAME "
            "idea in ARABIC. Separate them with a line containing only '— — —'. "
            "The Arabic must be written natively (professional MSA with light, "
            "authentic Egyptian warmth) — NOT a literal translation of the English."
        )

    avoid = ""
    if recent_history:
        avoid = (
            "\nDo NOT repeat the opening lines or core wording of these recent posts:\n- "
            + "\n- ".join(recent_history[-6:])
        )

    # Stable persona + style rules live in the system prompt; only the per-post
    # topic/language/history go in the user turn.
    system = """You are ghost-writing LinkedIn posts for a technical founder based in Egypt.
His audience is mostly Egyptian (founders, engineers, finance/fintech people).

Make every post read like a real person wrote it on his phone — NOT like AI. To do that:
- Open with a specific, concrete hook (a number, a moment, a small confession). No generic "In today's fast-paced world" openers.
- Have ONE clear opinion or insight. Don't hedge everything.
- Vary sentence length. Mix short punchy lines with one or two longer ones.
- Use a real-sounding detail, even a small invented-but-plausible one (a time spent, a tool name, a tiny story). Keep it believable for this founder.
- End with a short, genuine question or a line that invites replies — not a salesy CTA.
- Keep it tight: roughly 110-200 words per language.
- Add 2-4 relevant hashtags at the very end (mix English and Arabic where it fits).

Avoid these AI tells: em-dash overuse, "Let's dive in", "game-changer", "the truth is", "here's the thing", three-item lists in every paragraph, emoji spam (one or two max, or none).

Return ONLY the final post text, ready to paste. No preamble, no quotes around it, no explanation."""

    user = f"""TOPIC FIELD: {field}
ANGLE FOR THIS POST: {angle}

{lang_rule}{avoid}"""

    return system, user


def generate_post(topic, lang_mode, recent_history, api_key, model_name):
    import anthropic  # imported lazily so --help works without the SDK

    client = anthropic.Anthropic(api_key=api_key)
    system, user = build_prompt(topic, lang_mode, recent_history)

    log(f"🤖 Generating post with {model_name}  [field={topic.get('field')!r}  lang={lang_mode}]")
    response = client.messages.create(
        model=model_name,
        max_tokens=2000,
        system=system,
        messages=[{"role": "user", "content": user}],
    )

    # Adaptive thinking / multiple blocks are possible — keep only text blocks.
    text = "\n".join(b.text for b in response.content if b.type == "text").strip()

    # Strip accidental markdown fences / wrapping quotes.
    if text.startswith("```"):
        text = text.strip("`")
        if "\n" in text:
            text = text.split("\n", 1)[1]
    text = text.strip().strip('"').strip()

    if not text:
        raise RuntimeError("Claude returned an empty post.")
    return text


# --------------------------------------------------------------------------- #
# Publishing (Upload-Post)
# --------------------------------------------------------------------------- #
def publish_to_linkedin(text, api_key, user, text_url):
    import httpx

    headers = {"Authorization": f"Apikey {api_key}"}
    # Upload-Post text endpoint. We send the post body in several common field
    # names so it works regardless of which the endpoint expects.
    data = {
        "user": user,
        "platform[]": ["linkedin"],
        "title": text,
        "content": text,
        "text": text,
    }

    log(f"📡 Publishing to LinkedIn via {text_url}")
    with httpx.Client(timeout=60.0) as client:
        resp = client.post(text_url, headers=headers, data=data)

    if resp.status_code not in (200, 201, 202):
        raise RuntimeError(
            f"Upload-Post error {resp.status_code}: {resp.text[:500]}"
        )
    log(f"✅ Published. Vendor response: {resp.text[:300]}")
    try:
        return resp.json()
    except Exception:
        return {"raw": resp.text}


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def main():
    dry_run = "--dry-run" in sys.argv
    force = "--force" in sys.argv

    lang_mode = os.environ.get("LANG_MODE", "bilingual").strip().lower()
    model_name = os.environ.get("ANTHROPIC_MODEL", "claude-opus-4-8").strip()
    interval_days = int(os.environ.get("INTERVAL_DAYS", "3"))
    text_url = os.environ.get("UPLOAD_POST_TEXT_URL", DEFAULT_TEXT_URL).strip()

    anthropic_key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if not anthropic_key:
        log("❌ ANTHROPIC_API_KEY is not set.")
        sys.exit(1)

    topics_doc = load_json(TOPICS_PATH, {"topics": []})
    topics = topics_doc.get("topics", [])
    if not topics:
        log("❌ No topics found in topics.json.")
        sys.exit(1)

    state = load_json(STATE_PATH, {"post_count": 0, "last_post_date": None, "history": []})

    # Cadence gate — only relevant for real (non-dry, non-forced) runs.
    if not dry_run and not force:
        gap = days_since(state.get("last_post_date"))
        if gap < interval_days:
            log(f"⏳ Last post was {gap} day(s) ago; interval is {interval_days}. "
                f"Nothing to do today.")
            return

    # Pick the next topic by rotation, alternate language if requested.
    post_count = int(state.get("post_count", 0))
    topic = topics[post_count % len(topics)]

    effective_lang = lang_mode
    if lang_mode == "alternate":
        effective_lang = "en" if post_count % 2 == 0 else "ar"

    post_text = generate_post(
        topic, effective_lang, state.get("history", []), anthropic_key, model_name
    )

    log("\n" + "=" * 70 + "\n" + post_text + "\n" + "=" * 70 + "\n")

    if dry_run:
        log("📝 --dry-run: not publishing. State unchanged.")
        return

    upload_key = os.environ.get("UPLOAD_POST_API_KEY", "").strip()
    upload_user = os.environ.get("UPLOAD_POST_USER", "").strip()
    if not upload_key or not upload_user:
        log("❌ UPLOAD_POST_API_KEY and/or UPLOAD_POST_USER not set — cannot publish.")
        sys.exit(1)

    publish_to_linkedin(post_text, upload_key, upload_user, text_url)

    # Record what we did so the next run rotates topics and avoids repeats.
    fingerprint = post_text.split("\n", 1)[0][:90]
    history = state.get("history", [])
    history.append(fingerprint)
    state["history"] = history[-12:]
    state["post_count"] = post_count + 1
    state["last_post_date"] = today().isoformat()
    save_json(STATE_PATH, state)
    log("💾 Updated state.json.")


if __name__ == "__main__":
    main()
