# Ninefold

Ninefold is Noventia's control center for Juno: one front door onto Claude, ChatGPT, and Cursor. This repository is that service. It is not Kompete and it is not Florida Dispensary Deals.

Juno calls one HTTPS service. The same four operations are available as plain HTTP and as remote MCP tools:

| Operation | What it does |
| --- | --- |
| `send_to_claude` | Anthropic Messages API. Returns the reply text. |
| `send_to_chatgpt` | OpenAI Responses API. Returns the reply text. |
| `send_to_cursor` | Launches a Cursor cloud agent on a repository and returns its id. This is a long job, not a one-shot chat reply. |
| `read_reply` | That agent's status, plus the text of runs that have already finished. |

The process listens on `127.0.0.1:8787` only. Cloudflare Tunnel (`cloudflared`) is what makes `https://ninefoldconnect.io` answer. The public name is not live until the DNS steps below are done.

## HTTP

Every request needs `Authorization: Bearer <NINEFOLD_BEARER_TOKEN>`.

```http
POST /send_to_claude
{"message": "Hello"}

POST /send_to_chatgpt
{"message": "Hello"}

POST /send_to_cursor
{"message": "Add a note to the README", "repo": "sfandetti/some-repo"}

POST /read_reply
{"id": "bc-..."}
```

Claude and ChatGPT respond with `{"text": "..."}`. Cursor launch responds with `{"id", "runId", "status", "url"}`. `read_reply` responds with `status`, `url`, `latestRun`, and `transcript`.

`repo` may be `owner/name` or an `https://` URL on `github.com`, `gitlab.com`, or `bitbucket.org`.

A run that is still going has an empty `text`. Cursor only puts the assistant reply on the run after it finishes (`FINISHED`, `ERROR`, `CANCELLED`, or `EXPIRED`). This connector does not hold the live stream open.

## Remote MCP

`POST /mcp` with `Content-Type: application/json` and the same bearer token. Protocol `2025-06-18`.

Tools: `send_to_claude`, `send_to_chatgpt`, `send_to_cursor`, `read_reply`.

Juno adds the remote MCP server as:

- URL: `https://ninefoldconnect.io/mcp`
- Auth: bearer token, the value of `NINEFOLD_BEARER_TOKEN`

That URL will not resolve until Seth finishes the DNS steps.

## Keys

The service reads keys from the environment only. It never returns them. If a vendor error message contains a key, the reply says `[redacted]` instead.

| Variable | Who creates it | Required for |
| --- | --- | --- |
| `NINEFOLD_BEARER_TOKEN` | Seth generates a long random string and gives that string to Juno | Every call |
| `ANTHROPIC_API_KEY` | Seth, in the Anthropic console | `send_to_claude` |
| `OPENAI_API_KEY` | Seth, in the OpenAI console | `send_to_chatgpt` |
| `CURSOR_API_KEY` | Seth, Cursor Dashboard → API Keys | `send_to_cursor` and `read_reply` |

Optional: `ANTHROPIC_MODEL` (default `claude-sonnet-5-5`), `OPENAI_MODEL` (default `gpt-6-astra`).

Seth has not created these keys yet. The service still starts. A call that needs a missing key returns `503` and the name of the variable. Tests use a fake transport and do not call the vendors.

Copy `.env.example` to `/etc/ninefold.env` and fill it on the box. Mode `600`. Do not commit that file. Do not paste the vendor keys into chat. The only value Juno needs is `NINEFOLD_BEARER_TOKEN`.

## Install on Juno's Linux box

These commands assume Ubuntu or Debian and a checkout at `/opt/ninefold`.

```sh
sudo apt-get update
sudo apt-get install -y python3 git
sudo useradd --system --create-home --home-dir /opt/ninefold --shell /usr/sbin/nologin ninefold || true
sudo git clone https://github.com/sfandetti/Ninefold.git /opt/ninefold
sudo chown -R ninefold:ninefold /opt/ninefold
sudo -u ninefold python3 -m venv /opt/ninefold/.venv
sudo install -m 600 -o ninefold -g ninefold /opt/ninefold/.env.example /etc/ninefold.env
sudo editor /etc/ninefold.env
sudo cp /opt/ninefold/deploy/ninefold.service /etc/systemd/system/ninefold.service
sudo systemctl daemon-reload
sudo systemctl enable --now ninefold
curl -sS -H "Authorization: Bearer $(sudo awk -F= '/^NINEFOLD_BEARER_TOKEN=/{print $2}' /etc/ninefold.env)" http://127.0.0.1:8787/send_to_claude -H 'Content-Type: application/json' -d '{"message":"ping"}'
```

Until the Anthropic key is filled in, that curl returns `503` and `ANTHROPIC_API_KEY is not set`. That is the expected check. A `401` means the bearer token was wrong.

`deploy/run.sh` is what systemd runs. It stays in the foreground and listens on `127.0.0.1:8787`.

## Cloudflare Tunnel

Install cloudflared from Cloudflare's Linux package so it lands at `/usr/bin/cloudflared`. Then:

```sh
sudo mkdir -p /etc/cloudflared
sudo cp /opt/ninefold/deploy/config.yml /etc/cloudflared/config.yml
sudo cp /opt/ninefold/deploy/cloudflared.service /etc/systemd/system/cloudflared.service
```

Do not start the tunnel unit yet. The config still says `TUNNEL_UUID`, and the hostname does not work until DNS is moved. The steps in the next section are Seth's.

## Known blocker: ninefoldconnect.io DNS is at Porkbun

`ninefoldconnect.io` is the public name. `ninefoldconnect.com` is registered and is not the tunnel hostname.

`ninefoldconnect.io` cannot go live on this tunnel while its DNS stays only at Porkbun.

Cloudflare Tunnel answers for a hostname only when that hostname is on a zone Cloudflare controls. A CNAME or ALIAS at Porkbun, by itself, does not do that. Cloudflare must be in the DNS path so it can present the certificate for `ninefoldconnect.io` and route the apex to the tunnel.

Nothing in this repo can move the zone. These are Seth's steps.

### Option A, the one that matches this hostname

Move the `ninefoldconnect.io` zone from Porkbun to Cloudflare.

1. In the Cloudflare dashboard, add the site `ninefoldconnect.io`.
2. Copy every DNS record that exists at Porkbun into Cloudflare before changing nameservers. Mail and any other name will break if a record is left behind.
3. At Porkbun, change the nameservers for `ninefoldconnect.io` to the two Cloudflare nameservers Cloudflare shows. This is the registrar step. Juno cannot do it from the Linux box.
4. Wait until Cloudflare says the zone is active.

### Option B, if the zone must stay at Porkbun

Keep the domain at Porkbun and do not use `ninefoldconnect.io` for the tunnel until one of these is true:

- Cloudflare for SaaS (a paid plan) is set up for this hostname, and Seth adds the verification records Cloudflare asks for at Porkbun, or
- Seth picks a different hostname on a domain that is already hosted at Cloudflare, and replaces `ninefoldconnect.io` in `deploy/config.yml` and in Juno's MCP URL.

A normal CNAME or ALIAS at Porkbun pointing at `something.cfargotunnel.com` is not enough for this hostname.

### After the zone is on Cloudflare (Seth)

1. On the box, as a user who can open a browser: `cloudflared tunnel login`. Approve the Cloudflare page. That writes a cert file. Seth has to do this login. Juno cannot approve the Cloudflare account.
2. `cloudflared tunnel create ninefold`. Note the UUID it prints.
3. Put that UUID in `/etc/cloudflared/config.yml` in both places that say `TUNNEL_UUID`.
4. Move the credentials JSON that the create command wrote to `/etc/cloudflared/<UUID>.json`. `sudo chown ninefold:ninefold` that file and `/etc/cloudflared/config.yml`. Mode `600` on the JSON.
5. In Cloudflare DNS for `ninefoldconnect.io` (or `cloudflared tunnel route dns ninefold ninefoldconnect.io`), route the apex to `<UUID>.cfargotunnel.com`. Proxy it (orange cloud).
6. `sudo systemctl enable --now cloudflared`
7. Give Juno only the bearer token and the URL `https://ninefoldconnect.io/mcp`.

## What Seth does himself

1. Create `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, and `CURSOR_API_KEY`. Put them in `/etc/ninefold.env` on the box. Do not send them to Juno or put them in this repo.
2. Generate `NINEFOLD_BEARER_TOKEN` (for example `openssl rand -hex 32`). Put it in the same env file. This is the only secret Juno gets.
3. Move `ninefoldconnect.io` to Cloudflare, or choose option B above. Copy existing DNS records first. Change nameservers at Porkbun.
4. Log in with `cloudflared tunnel login`, create the tunnel, and route `ninefoldconnect.io`.

Juno can clone, create the venv, install the systemd unit, and start `ninefold` before any of that. The public URL stays down until Seth finishes steps 3 and 4.

## Tests

From a checkout, with no API keys:

```sh
python3 -m unittest discover -s tests -v
```
