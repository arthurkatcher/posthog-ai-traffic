"""Creates the "AI traffic" dashboard in PostHog: two graphs per day (AI assistants and AI search, search
engines) and, with --tables, the two latest-requests tables. Reads the `http_request` events that
templates/nextjs-proxy.ts or scripts/ship_log.py send.

  POSTHOG_PERSONAL_API_KEY=phx_... POSTHOG_PROJECT_ID=12345 python3 create_dashboard.py --site example.com

Environment: POSTHOG_PERSONAL_API_KEY (a personal API key with dashboard:write and insight:write),
POSTHOG_PROJECT_ID (the number in the project's URL), POSTHOG_APP_HOST (default https://us.posthog.com;
EU projects use https://eu.posthog.com). --dry-run prints what it would create and sends nothing.
Python 3.9 or newer, standard library only."""
import argparse
import json
import os
import sys
import urllib.request

# Who is asking, by user agent. Order matters: the first match names the request.
KINDS = [
    ("ChatGPT-User", "ChatGPT live lookup"),
    ("Claude-User", "Claude live lookup"),
    ("Perplexity-User", "Perplexity live lookup"),
    ("MistralAI-User", "Mistral live lookup"),
    ("OAI-SearchBot", "ChatGPT search index"),
    ("Claude-SearchBot", "Claude search index"),
    ("PerplexityBot", "Perplexity search index"),
    ("GPTBot", "OpenAI training crawl"),
    ("ClaudeBot", "Anthropic training crawl"),
    ("Googlebot", "Googlebot"),
    ("GoogleOther|Google-Extended|Google-InspectionTool", "Google other"),
    ("bingbot|BingPreview", "Bing"),
    ("ExaBot|ExaSearchBot|\\\\bExa\\\\b", "Exa"),
    ("Applebot", "Apple"),
    ("meta-externalagent|facebookexternalhit", "Meta"),
    ("GrokBot|xAI", "Grok"),
    ("DuckAssist|DuckDuckBot", "DuckDuckGo"),
    ("YandexBot", "Yandex"),
    ("Baiduspider", "Baidu"),
    ("AhrefsBot|SemrushBot|DotBot|MJ12bot|DataForSeoBot", "SEO tools"),
    ("Twitterbot|TelegramBot|Slackbot|WhatsApp|Discordbot|LinkedInBot", "Link previews"),
    ("curl|[Pp]ython|httpx|aiohttp|node|axios|Go-http|undici|okhttp", "Scripts and agents"),
]
LIVE = "ChatGPT-User|Claude-User|Perplexity-User|MistralAI-User"
AI_SEARCH = "OAI-SearchBot|Claude-SearchBot|PerplexityBot|ExaBot|ExaSearchBot|\\\\bExa\\\\b|GrokBot|xAI|DuckAssist"
AI_ALL = f"{LIVE}|{AI_SEARCH}|GPTBot|ClaudeBot"
SEARCH_ENGINES = "Googlebot|GoogleOther|Google-Extended|Google-InspectionTool|bingbot|BingPreview|Applebot|DuckDuckBot|YandexBot|Baiduspider"
# Scanners borrow AI names to look for secrets; their probe paths are not reading.
PROBES = "[.]env|[.]git|[.]aws|php|wp-|config|secret|[.][.]|%2e"


def kind_expr():
    arms = ", ".join(f"match(properties.user_agent,'{rx}'),'{label}'" for rx, label in KINDS)
    return f"multiIf({arms}, 'Other bots')"


def where(ua_rx, args, skip_robots=True):
    probes = PROBES + ("|robots[.]txt|sitemap" if skip_robots else "")
    parts = [f"match(properties.user_agent,'{ua_rx}')", f"not match(properties.$pathname, '{probes}')"]
    if args.site:
        hosts = ", ".join(f"'{h}'" for h in args.site)
        parts.append(f"properties.$host in ({hosts})")
    if args.exclude_net:
        nets = ", ".join(f"'{n}'" for n in args.exclude_net)
        parts.append(f"coalesce(properties.ip_net,'') not in ({nets})")
    return " and ".join(parts)


def per_day(name, description, ua_rx, args):
    return {
        "name": name,
        "description": description,
        "query": {
            "kind": "InsightVizNode",
            "source": {
                "kind": "TrendsQuery",
                "series": [{"kind": "EventsNode", "event": "http_request", "name": "http_request", "math": "total"}],
                "interval": "day",
                "dateRange": {"date_from": "-30d"},
                "properties": [{"type": "hogql", "key": where(ua_rx, args)}],
                "breakdownFilter": {"breakdown_type": "hogql", "breakdown": kind_expr()},
                "trendsFilter": {"display": "ActionsBar"},
                "filterTestAccounts": False,
            },
        },
    }


def latest(name, description, ua_rx, args, skip_robots=True):
    sql = (
        f"select timestamp, properties.$host as host, {kind_expr()} as who, properties.$pathname as page, "
        f"properties.ip_net as network from events where event = 'http_request' "
        f"and timestamp > now() - interval 30 day and {where(ua_rx, args, skip_robots)} "
        f"order by timestamp desc limit 200"
    )
    return {"name": name, "description": description,
            "query": {"kind": "DataTableNode", "source": {"kind": "HogQLQuery", "query": sql}}}


def call(method, path, body=None):
    host = os.environ.get("POSTHOG_APP_HOST", "https://us.posthog.com").rstrip("/")
    req = urllib.request.Request(
        f"{host}{path}", json.dumps(body).encode() if body is not None else None,
        {"Authorization": f"Bearer {os.environ['POSTHOG_PERSONAL_API_KEY']}", "Content-Type": "application/json"},
        method=method,
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        sys.exit(f"create_dashboard: {method} {path} answered {e.code}: {e.read().decode()[:500]}")


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--site", action="append", help="limit to this host (repeat for several); default: every host")
    p.add_argument("--exclude-net", action="append", help="leave out an ip_net, such as your own office (repeat)")
    p.add_argument("--tables", action="store_true", help="add the latest live lookups and AI search crawls tables")
    p.add_argument("--name", default="AI traffic", help="the dashboard's name")
    p.add_argument("--dry-run", action="store_true", help="print the insights and send nothing")
    args = p.parse_args()

    label = " and ".join(args.site) if args.site else "your site"
    insights = [
        per_day(f"AI assistants and AI search reading {label}, per day",
                "Live lookups (an assistant fetching a page for a person right now), AI search indexes "
                "crawling ahead so they can cite you, and AI training crawls. From http_request.", AI_ALL, args),
        per_day(f"Search engines crawling {label}, per day",
                "Googlebot, Bing, Apple and other search engines. From http_request.", SEARCH_ENGINES, args),
    ]
    if args.tables:
        insights += [
            latest("AI assistant lookups, latest (30 days)",
                   "Each time ChatGPT, Claude, Perplexity or Mistral fetched a page for a person.", LIVE, args),
            latest("AI search indexes crawling, latest (30 days)",
                   "Each page an AI search engine crawled ahead so its assistant can cite it later.",
                   AI_SEARCH, args, skip_robots=False),
        ]
    if args.dry_run:
        print(json.dumps(insights, indent=1))
        return
    for var in ("POSTHOG_PERSONAL_API_KEY", "POSTHOG_PROJECT_ID"):
        if not os.environ.get(var):
            sys.exit(f"create_dashboard: set {var}")
    project = os.environ["POSTHOG_PROJECT_ID"]
    dash = call("POST", f"/api/projects/{project}/dashboards/",
                {"name": args.name, "description": "AI assistants, AI search and search engines reading the site."})
    for i in insights:
        call("POST", f"/api/projects/{project}/insights/", {**i, "dashboards": [dash["id"]]})
    host = os.environ.get("POSTHOG_APP_HOST", "https://us.posthog.com").rstrip("/")
    print(f"{host}/project/{project}/dashboard/{dash['id']}")


if __name__ == "__main__":
    main()
