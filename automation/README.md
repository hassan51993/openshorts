# LinkedIn Auto-Poster

Publishes a fresh LinkedIn post **every 3 days, fully unattended** — written to
sound human (not AI), in English + Arabic, tuned for an Egyptian audience, and
rotating across your fields: AI video / OpenShorts, AI & software engineering,
entrepreneurship, and non-banking financial products (التمويل غير المصرفي).

It reuses **Upload-Post** — the same vendor the main app already uses for social
distribution — so there's no new platform to learn.

## How it works

```
GitHub Actions (cron, daily)
        │
        ▼
automation/linkedin_autopost.py
        │  1. picks the next topic from topics.json (rotates, no repeats)
        │  2. asks Claude (Anthropic API) to write a human-sounding post
        │  3. publishes it to LinkedIn via Upload-Post
        ▼
automation/state.json  ← records what was posted & when (committed back)
```

The workflow runs **daily**, but the script only actually posts when at least
`INTERVAL_DAYS` (default **3**) have passed since the last post. This keeps the
"every 3 days" cadence exact even if a scheduled run is delayed or skipped.

## One-time setup (≈ 10 minutes)

You only do this once. After that it's hands-off.

### 1. Get an Upload-Post account and connect LinkedIn
1. Sign up at <https://www.upload-post.com> and grab your **API key**.
2. In their dashboard, **connect your LinkedIn account** (this is the one-time
   authorization — no tool can post to LinkedIn without it).
3. Note your **user/profile name** in Upload-Post (the value their API calls `user`).

> Make sure your Upload-Post plan supports **text posts to LinkedIn**. If their
> text endpoint differs from the default, set `UPLOAD_POST_TEXT_URL` (see below).

### 2. Add three repo secrets
In GitHub: **Settings → Secrets and variables → Actions → New repository secret**

| Secret | Value |
|--------|-------|
| `ANTHROPIC_API_KEY` | Your Anthropic (Claude) API key |
| `UPLOAD_POST_API_KEY` | Your Upload-Post API key |
| `UPLOAD_POST_USER` | Your Upload-Post user/profile name |

### 3. Test it before trusting it
Go to **Actions → "LinkedIn Auto Post" → Run workflow** and tick **dry_run**.
This generates a post and prints it in the logs **without publishing**. Read it,
make sure you're happy with the voice. When ready, run again with **force** ticked
to publish your first post immediately.

That's it. From then on it posts on its own every 3 days.

## Tuning

| What | Where |
|------|-------|
| Cadence (e.g. weekly) | `INTERVAL_DAYS` env in the workflow |
| Language | `LANG_MODE` env: `bilingual` (default), `en`, `ar`, or `alternate` |
| Topics / angles | edit `automation/topics.json` |
| Tone & anti-AI rules | the prompt in `automation/linkedin_autopost.py` (`build_prompt`) |
| Posting time | the `cron:` line in the workflow |
| Claude model | `ANTHROPIC_MODEL` env (default `claude-opus-4-8`) |

## Run locally (optional)

```bash
export ANTHROPIC_API_KEY=...        # required
export UPLOAD_POST_API_KEY=...      # required to actually publish
export UPLOAD_POST_USER=...
python automation/linkedin_autopost.py --dry-run   # generate only, no posting
python automation/linkedin_autopost.py --force     # generate AND publish now
```

## Notes & limits
- **The LinkedIn connection is the one unavoidable manual step.** Posting to your
  account always requires you to authorize access once (LinkedIn's security, not ours).
- GitHub disables scheduled workflows after ~60 days of **no repo activity**. Since
  this one commits `state.json` on every post, normal use keeps it alive.
- Want a human approval step before each post? Easiest version: set `LANG_MODE`/run
  in `--dry-run` on a schedule and have it open a draft/issue instead of publishing.
  Ask and it can be wired up.
