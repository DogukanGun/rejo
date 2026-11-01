# rejo production runbook

**Layout:**
- **investrejo.com:** the static site (`site/out`).
- **app.investrejo.com:** the signed-in app. The API is reachable only through it.
- **investrejo.de, .info, .store:** 301 redirects to `.com`.

Everything runs on one Azure VM (`rejo-prod` / `rejo-vm`, Sweden Central, Standard_D2ps_v6 ARM) with Docker Compose behind Caddy, which issues HTTPS certificates automatically.

## First deploy
1. **Provision the VM:** run `./deploy/azure.sh provision`. This creates the VM, a static IP and a firewall: 22 from your IP only, plus 80 and 443.
2. **DNS at IONOS:**
   - **Web records:** for each of investrejo.com, .de, .info and .store, add `A` records for `@` and `www` → the IP from `./deploy/azure.sh ip`.
   - **App record:** add `A app` on investrejo.com.
   - **Email records:** add the SPF/DKIM/MX records Resend shows for `investrejo.com` (Resend → Domains → Add).
3. **Copy the code:** run `./deploy/deploy.sh code` once. It copies the code; the first run stops and asks for the env file.
4. **Create the env file:** on the VM, `cp /opt/rejo/deploy/.env.prod.example /opt/rejo/deploy/.env.prod` and fill it in:
   - DB_PASSWORD and SECRET_KEY: long random values;
   - XAI_API_KEY;
   - RESEND_API_KEY;
   - OWNER_EMAIL: your email, which works in the owner workspace that holds all existing research;
   - ADMIN_NOTIFY_EMAIL;
   - ACME_EMAIL.
5. **Copy the data:** run `./deploy/deploy.sh data` once. It copies the local database and notes/logos.
6. **Start the stack:** run `./deploy/deploy.sh code` again. It builds and starts everything; migrations run on API start.
7. **Create your admin user** on the VM:
   ```
   docker compose -f docker-compose.prod.yml exec -T db psql -U rejo rejo -c \
     "insert into users (email, name, is_admin) values ('YOU@…', 'Your name', true);"
   ```
   Then go to https://app.investrejo.com/login and request a link.

## Day to day
- **Deploy a change:** `./deploy/deploy.sh code`.
- **Logs:** `ssh rejo@IP 'cd /opt/rejo/deploy && docker compose -f docker-compose.prod.yml logs -f --tail 100 realtime'`.
- **Backups:** written nightly at 03:15 to `/var/backups/rejo` (kept 7 days, log in `/var/log/rejo-backup.log`).
  - **Off-server copy:** each dump is also uploaded to the storage account `rejobackup71c5be`, container `rejo-db` (cool tier, deleted after 90 days).
  - **Upload token:** the VM's token (`deploy/.backup-sas`, valid until 2028-10-23) can only add files; it cannot read, list or delete backups. Renew it before it expires with `az storage container generate-sas --permissions cw`.
  - **Download a copy** (from your machine): `az storage blob download --account-name rejobackup71c5be -c rejo-db -n rejo-YYYY-MM-DD.sql.gz -f backup.sql.gz --auth-mode key`.
  - **To restore:**
  ```
  gunzip -c FILE | docker compose -f docker-compose.prod.yml exec -T db psql -U rejo rejo
  ```
- **Rotate a key:** edit `.env.prod`, then `docker compose -f docker-compose.prod.yml --env-file .env.prod up -d`.
- **Companies:** every login belongs to one company. Approving an access request in `/admin` puts the person in a new company (they become its admin) or an existing one; `/admin` can also copy house theses into a company. Company admins invite colleagues and set roles at `/team` (admin / editor / viewer).
- **Shared documents:** the `collab` container (Hocuspocus) serves real-time editing at `wss://app.investrejo.com/collab`. It needs `COLLAB_SECRET` in `.env.prod` (the API signs document tokens with it; generate with `openssl rand -hex 32`). Documents live in Postgres (`thesis_docs`), so the nightly backup covers them. Logs: `docker compose -f docker-compose.prod.yml logs -f collab`.
- **Live feeds (free):** the `feeds` container polls every source on its own pace with conditional GET (each fetch that brought something new halves its interval, down to 1 minute; quiet sources stretch to 6 h; Google News and Reddit never go below 30 min). It also reads the SEC latest-filings feed every minute, kept to covered companies, and listens to Bluesky.
  - **Status:** `/ops?tab=streams`, or `docker compose -f docker-compose.prod.yml exec feeds python -m rejo.feeds status`.
  - **WebSub:** feeds that name a hub push to `https://app.investrejo.com/hooks/websub/<source>` once `WEBSUB_SECRET` is set in `.env.prod`; such a feed is then polled only every 6 h as a safety net.
  - **Bluesky accounts:** `python -m rejo.stream.bluesky match` writes `data/bluesky-matches.csv` (only matches the profile itself confirms). Mark rows `approve=yes`, then run `python -m rejo.stream.bluesky add data/bluesky-matches.csv`. Add one by hand with `add-handle someone.bsky.social --tier B`.
  - **X:** while `FEED_POLLER=true` the hourly worker sweeps X only. The paid push stream is the `xstream` service: put `TWITTERAPI_KEY` in `.env.prod` and run `docker compose ... --profile xstream up -d xstream`. The worker stops polling X only while that stream reports itself alive.
- **Companies and people:** `/admin` → Companies (open one to manage its people, roles, invites, settings and house-thesis copies) and Users (invite into a new or existing company with a role, move someone, platform-admin flag). Invites are single-use links valid 7 days; resend or revoke them on the company page.
- **Sales:** the reach list lives in `marketing/` on your machine (never deployed). Load or refresh it with
  `uv run python -m rejo.outreach bundle | ssh rejo@IP 'cd /opt/rejo/deploy && docker compose -f docker-compose.prod.yml exec -T api python -m rejo.outreach import -'`
  (idempotent; firms already contacted keep their status and messages). Work it at `/admin?tab=sales`.
  - **Sending:** from `SALES_FROM` (dogukan@investrejo.com) with replies to `SALES_REPLY_TO`; only after your click (Send now, or Schedule for the recipient's working hours, Mon–Fri 08–17); at most `SALES_DAILY_CAP` (25) a day, spaced 2–4 minutes apart. Firms in consent countries (DE, AT, DK, ES, IT, PL, CH) and firms without a published inbox are LinkedIn-only: copy the message there and mark it sent.
  - **Opt-out and bounces:** every email has a one-click unsubscribe (List-Unsubscribe headers too). Opt-outs, bounces and spam complaints go on the suppression list for good. Bounces and complaints arrive through the Resend webhook (`RESEND_WEBHOOK_SECRET`).
  - **Personal pages:** `app.investrejo.com/v/<token>` is public (unguessable token, noindex). It shows the video and the firm's hook and records views and how far the video was watched, without cookies. Add `?preview=1` to look at one without counting a view.
  - **DNS:** keep SPF and DKIM for Resend on investrejo.com, and add a DMARC record (`_dmarc` TXT, e.g. `v=DMARC1; p=none; rua=mailto:dogukangundogan5@gmail.com`) before sending in volume.
- **Evidence harness:** status, spend and dead jobs at the top of `/admin`; label the eval set at `/admin/labels`. How to turn the gate on: `docs/harness.md`.
- **Access:** approve requests at https://app.investrejo.com/admin. Approving emails a one-time link, which is also shown on screen.
- **Search:** add a Google Search Console and a Bing Webmaster property for `https://investrejo.com`. Put the verification file in `site/public/` and redeploy. Submit `https://investrejo.com/sitemap.xml`.

## Costs
- **Azure:** the D2ps_v6 VM (about $55) plus a 64 GB standard SSD (about $5) and backup storage (about $1) a month.
- **Budget alert:** the budget `rejo-monthly` (70 a month, in the subscription's billing currency) emails dogukangundogan5@gmail.com at 50%, 80% and 100% of actual spend and when the forecast passes 100%.
- **LLM:** capped by `LLM_DAILY_BUDGET_USD` (15), `RESEARCH_DAILY_BUDGET_USD` (25) and `VERIFY_DAILY_BUDGET_USD` (8, the evidence harness).
- **Per user:** each user is limited to `USER_DAILY_ACTIONS` costly actions a day (build thesis, research and the like).
