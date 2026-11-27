# posthog-ai-traffic

An agent skill that makes PostHog show you which AI assistants and AI search engines read your website, every day: ChatGPT, Claude and Perplexity fetching your pages for someone who asked them, their search indexes crawling ahead to cite you later, training crawlers, and Google and Bing.

They run no JavaScript, so PostHog's normal snippet never sees them. This logs them from your server instead (a Next.js proxy, or a small shipper for nginx, Caddy or Apache logs) and builds a dashboard with two graphs:

- **AI assistants and AI search reading your site, per day**, each kind in its own colour.
- **Search engines crawling your site, per day.**

Optionally two tables underneath: the latest live lookups (which page, which assistant) and the latest AI search crawls.

## Use it

Tell your coding agent:

> Set up https://github.com/arthurkatcher/posthog-ai-traffic on my site.

It reads `SKILL.md`, adds the server-side logging, checks that events arrive, and builds the dashboard once you give it a PostHog personal API key.

To install it as a skill, for Claude Code, Codex, Cursor and most other agents:

```bash
npx skills add arthurkatcher/posthog-ai-traffic
```

Or by hand:

```bash
git clone https://github.com/arthurkatcher/posthog-ai-traffic ~/.claude/skills/posthog-ai-traffic   # Claude Code
git clone https://github.com/arthurkatcher/posthog-ai-traffic ~/.agents/skills/posthog-ai-traffic   # Codex and other agents
```

## What's in it

- `SKILL.md`: the steps for the agent.
- `templates/nextjs-proxy.ts`: the Next.js proxy (middleware) that sends one `http_request` event per bot request.
- `scripts/ship_log.py`: the same from an access log, for any other server. Standard-library Python.
- `scripts/create_dashboard.py`: creates the dashboard through PostHog's API. Standard-library Python.

## Privacy

Only bots are logged: people are left out, no cookie is set, and no full IP is kept, only its network (the first three parts), enough to tell OpenAI's or Anthropic's ranges from a scanner borrowing their name.

MIT license.
