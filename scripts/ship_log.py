"""Ships bot requests from a web server's access log to PostHog as `http_request` events.

Reads log lines on stdin, one request per line, in Caddy's JSON format or the combined format of nginx and
Apache. Keeps only requests whose user agent is a bot, crawler, AI assistant or script; people are left out.
No full IP is sent, only its network (the first three parts), enough to tell a provider's ranges from a
scanner borrowing its name.

  tail -n0 -F /var/log/nginx/access.log | POSTHOG_KEY=phc_... SITE_HOST=example.com python3 ship_log.py
  journalctl -u caddy -f -o cat | POSTHOG_KEY=phc_... python3 ship_log.py

Environment: POSTHOG_KEY (the project token, required), POSTHOG_HOST (default https://us.i.posthog.com;
EU projects use https://eu.i.posthog.com), SITE_HOST (the host for combined logs, which do not carry one).
Python 3.9 or newer, standard library only."""
import datetime
import json
import os
import re
import select
import sys
import time
import urllib.request
import uuid

KEY = os.environ.get("POSTHOG_KEY", "")
HOST = os.environ.get("POSTHOG_HOST", "https://us.i.posthog.com").rstrip("/")
SITE = os.environ.get("SITE_HOST", "")
# Case-sensitive on purpose: Android "CUBOT" phones must not read as bots. An empty user agent is a bot too.
BOT = re.compile(
    r"[Bb]ot\b|[Cc]rawl|[Ss]pider|[Ss]lurp|[Pp]review|-User\b|facebookexternalhit|meta-externalagent|WhatsApp|Google-|"
    r"GoogleOther|HeadlessChrome|Lighthouse|[Pp]ython|httpx|aiohttp|curl/|Wget|Go-http-client|okhttp|axios|"
    r"node-fetch|undici|Java/|libwww|Scrapy|^$"
)
ASSET = re.compile(r"\.(js|css|woff2?|png|jpe?g|svg|ico|webp|gif|map|avif)$")
COMBINED = re.compile(r'^(\S+) \S+ \S+ \[([^\]]+)\] "(\S+) (\S+)[^"]*" (\d{3}) \S+ "([^"]*)" "([^"]*)"')
BATCH, EVERY = 50, 10.0


def net(ip):
    return ":".join(ip.split(":")[:3]) if ":" in ip else ".".join(ip.split(".")[:3])


def parse(line):
    """One request as (time, host, method, uri, status, user agent, referer, ip), or None."""
    line = line.strip()
    if line.startswith("{"):
        try:
            r = json.loads(line)
        except ValueError:
            return None
        q = r.get("request")
        if not isinstance(q, dict):
            return None
        hd = q.get("headers") or {}
        first = lambda k: (hd.get(k) or [""])[0]
        ts = datetime.datetime.fromtimestamp(float(r.get("ts", time.time())), datetime.timezone.utc)
        return ts, q.get("host", SITE), q.get("method", "GET"), q.get("uri", ""), int(r.get("status", 0)), \
            first("User-Agent"), first("Referer"), q.get("client_ip") or q.get("remote_ip", "")
    m = COMBINED.match(line)
    if not m:
        return None
    ip, when, method, uri, status, referer, ua = m.groups()
    ts = datetime.datetime.strptime(when, "%d/%b/%Y:%H:%M:%S %z")
    return ts, SITE, method, uri, int(status), ua, "" if referer == "-" else referer, ip


def event(req):
    ts, host, method, uri, status, ua, referer, ip = req
    path = uri.split("?")[0]
    return {
        "event": "http_request",
        "distinct_id": str(uuid.uuid4()),
        "timestamp": ts.isoformat(),
        "properties": {
            "$process_person_profile": False,
            "$geoip_disable": True,
            "$host": host,
            "$current_url": f"https://{host}{uri}",
            "$pathname": path,
            "method": method,
            "status": status,
            "user_agent": ua,
            "ip_net": net(ip),
            "referer": referer,
        },
    }


def send(batch):
    body = json.dumps({"api_key": KEY, "batch": batch}).encode()
    req = urllib.request.Request(f"{HOST}/batch/", body, {"Content-Type": "application/json"})
    for attempt in range(3):
        try:
            urllib.request.urlopen(req, timeout=15).read()
            return
        except Exception as e:  # noqa: BLE001 - a lost batch must not stop the shipper
            print(f"ship_log: send failed ({e}), try {attempt + 1} of 3", file=sys.stderr)
            time.sleep(2 ** attempt)


def main():
    if not KEY:
        sys.exit("ship_log: set POSTHOG_KEY to the project token")
    batch, last = [], time.monotonic()
    while True:
        ready, _, _ = select.select([sys.stdin], [], [], EVERY)
        line = sys.stdin.readline() if ready else None
        if line == "":  # end of input
            break
        if line:
            req = parse(line)
            if req and BOT.search(req[5]) and not ASSET.search(req[3].split("?")[0]):
                batch.append(event(req))
        if batch and (len(batch) >= BATCH or time.monotonic() - last >= EVERY):
            send(batch)
            batch, last = [], time.monotonic()
    if batch:
        send(batch)


if __name__ == "__main__":
    main()
