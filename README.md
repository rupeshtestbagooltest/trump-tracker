# Signal Desk

Signal Desk is a responsive, installable web-app prototype for tracking public-official trade disclosures, company mentions in public statements/news, and a configurable people watchlist.

## Run locally

Install the push dependency:

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Set `VAPID_PRIVATE_KEY` to the PEM-formatted private key value in your local environment. Never regenerate a key after devices have subscribed. The server derives the public key from the private key and exposes only the public key to the browser.

```sh
export VAPID_SUBJECT="mailto:you@example.com"
export SIGNAL_INGEST_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
# Optional: add a NewsAPI.org key to enable third-party news coverage.
# export NEWS_API_KEY="your-private-api-key"
python3 push_server.py
```

Open `http://localhost:8000` on the same computer for development. Keep the server running; press **Control+C** to stop it. Python 3.10+ and the package in `requirements.txt` are needed. Keep the same VAPID private key in the backend environment so existing device subscriptions continue to work.

## Deploy the site to Netlify and push backend separately

Netlify can host the static website, but it does not run this long-lived Python push server. Deploy the website and push backend separately:

1. Deploy the project’s static files to Netlify. The publish directory should be the project root (where `index.html` is). Netlify provides the site’s HTTPS URL, such as `https://your-site.netlify.app`.
2. Deploy `push_server.py` from the same project to a Python host that supports a persistent disk, such as Render. Use `pip install -r requirements.txt` as the build command and `python push_server.py` as the start command.
3. Give the backend a persistent disk and set `PUSH_DATABASE` to a file path on that disk, for example `/var/data/signal-desk-push.sqlite3`.
4. Configure backend environment variables in Render: `VAPID_PRIVATE_KEY` (the PEM-formatted private key value; mark it secret), `VAPID_SUBJECT` (`mailto:you@example.com`), `SIGNAL_INGEST_TOKEN` (a long random secret), and `PUSH_ALLOWED_ORIGINS` set to the exact Netlify origin, for example `https://your-site.netlify.app`. Optionally set `NEWS_API_KEY` to enable third-party news coverage. If you use a custom domain, include its exact HTTPS origin too, comma-separated. Render supplies `PORT` automatically. Do not set `VAPID_PUBLIC_KEY`; the backend derives it from the private key.
5. Keep the private key only in the backend host’s environment. Never upload it to Netlify or commit it to Git. GitHub Actions secrets are not automatically available to a Render service.

The previous PEM files are present in Git history. Treat the old private key as exposed: run `vapid --gen` from a private directory outside the repository, then set the new private key’s PEM contents in Render. The public key is derived by the backend. Devices using the old key may need to re-enable push notifications.

6. Copy the backend HTTPS origin, for example `https://your-push-service.onrender.com`. In `index.html`, change `<meta name="push-api-base" content="">` to `<meta name="push-api-base" content="https://your-push-service.onrender.com">`. Replace the example with your actual backend URL. This URL is public configuration, not a secret.
7. Redeploy the static site to Netlify. Keep the VAPID key, ingest token, and database only on the backend host. Ensure the host’s disk is persistent and the service is not configured to scale to multiple instances sharing one SQLite database.
8. Open the Netlify HTTPS URL on your phone and install Signal Desk. Android users can use the install prompt or Chrome menu. On iPhone/iPad, use Safari’s **Share → Add to Home Screen → Add**.
9. Launch the installed app and tap the bell. Allow notifications; the app registers the device with the backend and sends a test push.

On iOS/iPadOS, web push requires version 16.4 or newer and the app must be added to the Home Screen. For local same-origin testing, leave `push-api-base` empty and run `python push_server.py` on localhost. A phone requires the deployed HTTPS Netlify site and reachable HTTPS push backend.

The backend’s CORS allowlist must exactly match the browser origin (scheme and hostname, no path). CORS is not a substitute for keeping the ingest token private. Subscription delivery requires a persistent database and the same VAPID private key across restarts.

### Sending a signal push

The backend sends push notifications for signals posted to the authenticated endpoint. It sends only signal types selected in alert rules with **Mobile push notification** delivery. If no alert rules have been created, it defaults to all signal types; if rules exist but none use push delivery, it sends no signal pushes until a push rule is selected. Example:

```sh
curl -X POST https://YOUR-PUSH-SERVICE/api/signals \
  -H "Authorization: Bearer $SIGNAL_INGEST_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"type":"mentions","title":"Company mention","body":"A tracked company appeared in a news report.","url":"/"}'
```

Run the command from a private terminal, replacing the placeholders with your backend URL and token. Keep the ingest token private; call this endpoint only from a trusted source monitor.

### Live source monitoring

The backend polls the Federal Register JSON API for Trump-signed presidential documents and parses the White House News listings. It stores deduplicated records with publication timestamps and source links. These official sources are checked every five minutes by default; the browser refreshes the signal API every minute. Source health is displayed below the feed heading.

Set `NEWS_API_KEY` on the backend to also enable NewsAPI.org coverage, which is labeled as third-party news and kept separate from official actions. NewsAPI.org terms and latency depend on the account plan; review those before enabling it, especially for public or commercial deployments. The optional provider is checked every 15 minutes by default. Keep the key private and never put it in `index.html` or frontend JavaScript.

The monitor’s initial fetch populates the feed without sending a burst of old push notifications. Later newly published items can trigger push alerts according to each device’s selected alert types. These are periodic source checks, not instant updates, and source publication may itself be delayed.

## Companies in focus

The table contains only companies attached to news or analysis signals. It groups signals by ticker, counts repeat mentions, and displays the latest signal time. Select a company to filter the activity feed to that ticker. The table scrolls vertically when its rows exceed the available space.

## Other prototype features

- Responsive desktop and phone layouts with a mobile bottom navigation.
- Activity filters, company-to-feed filtering, signal detail views, and watchlist shortcuts.
- Create alert rules saved locally in the current browser.
- Web Push subscriptions, a service-worker notification handler, test pushes, and authenticated signal delivery.
- Installable PWA with Android install prompts and iOS Add to Home Screen instructions.
- Offline app-shell caching after the first successful load.

## Demo-mode limitations

Trade and news signals shown in the original sample feed are illustrative placeholders, not actual disclosures or news. New items discovered by the official-source monitor are labeled as live updates. The app does not connect to every official House or Senate disclosure system or brokerage data, and it does not establish that any named person made a particular trade or statement. Saved alert rules are stored in the browser and their signal-type preferences are synced when push is enabled.

Before presenting this as a live tracker, connect licensed/reliable news and official disclosure sources (for example House Clerk and Senate eFD), implement source links and publication timestamps, and review legal and privacy implications. Trade disclosures may be delayed, use value ranges, and report a filing date different from the underlying transaction date. Mention detection must retain context and must not imply a trade, endorsement, or causal relationship. Users need to opt in to notifications on every device/browser.
