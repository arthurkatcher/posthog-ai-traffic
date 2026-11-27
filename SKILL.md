---
name: posthog-ai-traffic
description: Sets up PostHog to log every request from AI assistants (ChatGPT, Claude, Perplexity fetching a page for a person), AI search indexes, AI training crawlers and search engines on a website, and builds a dashboard with two graphs per day. Use when asked to track AI search or AI SEO exposure, see whether ChatGPT or Claude read or cite the site, log crawlers or bots in PostHog, or add an AI traffic dashboard.
license: MIT
compatibility: Any agent that can edit code and run Python 3.9+. Needs a PostHog project (US or EU cloud) and, for the dashboard, a personal API key from the user.
---

# PostHog AI traffic

AI assistants and crawlers run no JavaScript, so PostHog's browser snippet never sees them. This skill logs them from the server instead: every request whose user agent is a bot becomes an `http_request` event in PostHog, and a dashboard shows who reads the site each day.

## 1. Find out

Ask the user, or read it from the code, before changing anything:

- **Where the site runs:** Next.js (Vercel or self-hosted), another framework, or a server with an access log (nginx, Caddy, Apache).
- **The PostHog project token** (`phc_...`, public by design) and the region: `https://us.i.posthog.com` or `https://eu.i.posthog.com`. If PostHog's browser snippet is already in the code, reuse its token and host.
- **The production host names**, such as `example.com` and `docs.example.com`.

## 2. Send the events from the server

Pick one:

- **Next.js:** copy `templates/nextjs-proxy.ts` to the project root (or `src/`) as `proxy.ts` on Next.js 16, or as `middleware.ts` with the function renamed `middleware` on 15 and older. Set `SITE_HOST`. If a proxy or middleware already exists, call `logBot(request, event)` at its top instead and merge the `matcher`. It reads `NEXT_PUBLIC_POSTHOG_KEY` (or `POSTHOG_KEY`) and `POSTHOG_HOST` from the environment: add them to the host's production settings, never to git.
- **A server with an access log:** run `scripts/ship_log.py` on it, reading the log as it grows. It understands Caddy's JSON log and the combined format of nginx and Apache. A systemd unit:

  ```ini
  [Unit]
  Description=Bot requests to PostHog
  After=network-online.target

  [Service]
  Environment=POSTHOG_KEY=phc_...
  Environment=POSTHOG_HOST=https://eu.i.posthog.com
  Environment=SITE_HOST=example.com
  ExecStart=/bin/sh -c 'tail -n0 -F /var/log/nginx/access.log | python3 /opt/posthog-ai-traffic/ship_log.py'
  Restart=always

  [Install]
  WantedBy=multi-user.target
  ```

  For Caddy logging to the journal: `journalctl -u caddy -f -o cat | python3 ship_log.py`.
- **Anything else** (Cloudflare Workers, Express, Django, Rails): port the template. Send the same event, so the dashboard works unchanged:
  - event `http_request`, a fresh random `distinct_id` per request;
  - properties `$host`, `$pathname`, `$current_url`, `method`, `user_agent`, `referer`, `ip_net` (the first three parts of the IP, never the full address), and `$process_person_profile: false` and `$geoip_disable: true`;
  - only for bot user agents: use the `BOT_UA` pattern from the template, case-sensitive.

People are never logged here; they stay with PostHog's normal snippet, so this adds no cookie and needs no consent.

## 3. Check that events arrive

After the deploy, pretend to be an assistant:

```bash
curl -s -o /dev/null -A "Mozilla/5.0 (compatible; ChatGPT-User/1.0; +https://openai.com/bot)" https://example.com/
```

Within a minute an `http_request` event shows in PostHog's Activity with that user agent. Note its `ip_net`: it is the user's own network, and it goes into `--exclude-net` below so tests don't count as lookups.

## 4. Build the dashboard

The user makes a personal API key in PostHog (Settings, Personal API keys) with `dashboard:write` and `insight:write`, and gives it to you for this one run. Never write it to a file or commit it. The project ID is the number in the project's URL.

```bash
POSTHOG_PERSONAL_API_KEY=phx_... POSTHOG_PROJECT_ID=12345 POSTHOG_APP_HOST=https://eu.posthog.com \
  python3 scripts/create_dashboard.py --site example.com --exclude-net 203.0.113 --tables
```

It prints the dashboard's URL. `POSTHOG_APP_HOST` is `https://us.posthog.com` for US projects. `--site` limits it to those hosts (repeat it for each), `--exclude-net` leaves out a network (repeat it too), and `--tables` adds two tables of the latest live lookups and AI search crawls under the two graphs. `--dry-run` prints the insights without sending anything; with PostHog's MCP server, create them from that JSON instead.

## 5. Explain the graphs to the user

| Kind | User agents | What it means |
|---|---|---|
| Live lookup | `ChatGPT-User`, `Claude-User`, `Perplexity-User`, `MistralAI-User` | A person asked an assistant just now and it read the page |
| AI search index | `OAI-SearchBot`, `Claude-SearchBot`, `PerplexityBot`, Exa, Grok | Crawling ahead, so the assistant can cite the site later |
| Training crawl | `GPTBot`, `ClaudeBot` | Text for future models, not search |
| Search engine | `Googlebot`, `bingbot`, `Applebot` | Classic search indexing |

Live lookups are the strongest sign that people ask assistants about the site. Clicks from an answer (referring domains chatgpt.com, perplexity.ai, claude.ai) are real visitors and show in PostHog's normal web analytics, not here.

## Good to know

- **A user agent can be faked.** Scanners borrow AI names to probe for `.env` and `.git`; the graphs drop those paths. To check a provider, compare `ip_net` with the IP ranges it publishes.
- **Bot protection can hide all of this.** If Cloudflare's bot fight mode, Vercel's firewall or a WAF challenges bots, the assistants never reach the page. A plain `curl` with an AI user agent should get 200.
- **Volume:** crawlers can send thousands of requests a day. Assets are skipped; PostHog's free tier covers 1 million events a month.
