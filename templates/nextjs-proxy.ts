// Next.js 16: save as proxy.ts at the project root (or src/), next to app/.
// Next.js 15 and older: save as middleware.ts and rename the function to `middleware`.
// If you already have one, call logBot(request, event) at the top of yours.
import type { NextFetchEvent, NextRequest } from "next/server";

// Case-sensitive on purpose: Android "CUBOT" phones must not read as bots. An empty user agent is a bot too.
const BOT_UA =
  /[Bb]ot\b|[Cc]rawl|[Ss]pider|[Ss]lurp|[Pp]review|-User\b|facebookexternalhit|meta-externalagent|WhatsApp|Google-|GoogleOther|HeadlessChrome|Lighthouse|[Pp]ython|httpx|aiohttp|curl\/|Wget|Go-http-client|okhttp|axios|node-fetch|undici|Java\/|libwww|Scrapy|^$/;

const ASSET = /\.(js|css|woff2?|png|jpe?g|svg|ico|webp|gif|map|avif)$/;

const SITE_HOST = "example.com"; // your production domain: previews and localhost stay out of the log

export function proxy(request: NextRequest, event: NextFetchEvent) {
  logBot(request, event);
}

export function logBot(request: NextRequest, event: NextFetchEvent) {
  const key = process.env.NEXT_PUBLIC_POSTHOG_KEY ?? process.env.POSTHOG_KEY;
  const host = process.env.POSTHOG_HOST ?? "https://us.i.posthog.com"; // EU projects: https://eu.i.posthog.com
  const h = request.headers;
  const ua = h.get("user-agent") ?? "";
  if (!key || request.nextUrl.hostname !== SITE_HOST || !BOT_UA.test(ua) || ASSET.test(request.nextUrl.pathname)) return;
  const ip = h.get("x-real-ip") ?? h.get("x-forwarded-for")?.split(",")[0]?.trim() ?? "";
  event.waitUntil(
    fetch(`${host}/capture/`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        api_key: key,
        event: "http_request",
        distinct_id: crypto.randomUUID(),
        properties: {
          $process_person_profile: false,
          $geoip_disable: true,
          $host: SITE_HOST,
          $current_url: request.url,
          $pathname: request.nextUrl.pathname,
          method: request.method,
          user_agent: ua,
          ip_net: net(ip),
          referer: h.get("referer") ?? "",
          country: h.get("x-vercel-ip-country") ?? h.get("cf-ipcountry") ?? "",
        },
      }),
    }).catch(() => {}),
  );
}

// The network, not the address: 203.0.113.7 -> 203.0.113, 2001:db8:1:2::5 -> 2001:db8:1.
function net(ip: string) {
  return ip.includes(":") ? ip.split(":").slice(0, 3).join(":") : ip.split(".").slice(0, 3).join(".");
}

export const config = {
  // Skip build assets, the image optimizer and Vercel's own endpoints.
  matcher: ["/((?!_next/static|_next/image|_vercel|favicon.ico).*)"],
};
