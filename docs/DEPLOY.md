# Put Atoll online for free

Render (free) runs Atoll. Neon (free) keeps the data. **Never choose a paid plan and never add a card.** Render says that its free services need no card, but some people report being asked for one to verify a new account. If that happens, stop and tell Claude: the backup plan is Azure for Students.

The limits below were read on the hosts' own pages on 30 December 2026.

## Your clicks

**Neon, the database**

1. Open <https://neon.com> and sign up with GitHub. Stay on the **Free** plan.
2. Create a project. Name: `atoll`. Region: **AWS Asia Pacific (Singapore)**. Postgres version: the one it suggests.
3. Press **Connect**. Turn **Connection pooling off**. Copy the address that starts with `postgresql://`. It holds a password, so paste it only into Render, in step 7. Never into a chat.

**Render, the server**

4. Open <https://render.com> and sign up with GitHub. Stay on the free **Hobby** workspace. Use this account for Atoll only.
5. Press **New**, then **Blueprint**. Give Render access to the `atoll` repository only, and choose it.
6. Render reads `render.yaml`. Check that it shows one web service with the plan **Free**.
7. It asks for `DATABASE_URL`. Paste the address from step 3. Press **Apply** and wait. The first build takes some minutes.
8. Open the `atoll` service. The site's address is at the top. Under **Environment**, show `ATOLL_SETUP_CODE` and copy it.
9. Open the site, choose **Start a new team** and paste the setup code. Save your key and choose a PIN.

**Uptime checker, so that it does not fall asleep**

10. Open <https://uptimerobot.com> and make a free account. Its free plan is reported to be for non-commercial use only.
11. Press **New monitor**. Type: **HTTP(s)**. Address: `https://YOUR-SITE.onrender.com/api/health`. Interval: **10 minutes** (5, its usual setting, is fine too, but 15 is too long). Press **Create**.

Then tell Claude the site's address, and nothing else. Claude runs the checks below.

## Limits to know

| | Limit | What it means |
| --- | --- | --- |
| Render memory and CPU | 512 MB, 0.1 CPU | Measured in `eval/results.json` under `small_server` |
| Render hours | 750 a month for the whole account | One service awake all month uses 744. A second one would stop both before the month ends |
| Render sleep | After 15 minutes without a visitor | The next visit waits about a minute |
| Render files | Lost on every restart | Atoll refuses to start there without Postgres |
| Neon computing | 100 hours a month at full size, 400 at the smallest | It rests after 5 quiet minutes. The health check and an idle open page never wake it |
| Neon storage and traffic | 1 GB, and 5 GB a month | |

If the hours of either run out, the site stops until the next month. Nothing is charged without a card.

## Settings on the server

| Name | Who sets it | Notes |
| --- | --- | --- |
| `DATABASE_URL` | You, once | The address from Neon |
| `ATOLL_SECRET` | Render, once | Keep it the same for ever. Every PIN depends on it |
| `ATOLL_SETUP_CODE` | Render, once | Needed to start a team. Change it whenever you like |
| `ATOLL_HOSTED` | The Dockerfile | Makes Atoll refuse to start when data could be lost |

## Turn on the hosted model (optional)

It answers questions in other words, reads imported chats and judges unclear disagreements. It costs credits, and text goes to Adaption.

1. In Render, open the `atoll` service, then **Environment**.
2. Add `ADAPTION_API_KEY` with your key, and `ATOLL_HOSTED_MODELS` with the word `adaption`. Press **Save changes**. The site restarts.
3. Sign in as the team's owner. Under **Help from a hosted model**, press **Allow sending text to Adaption**. Until then nothing is sent.

Limits without any other setting: 60 calls for each person and day, 1 dollar a day and 10 dollars in all, for the whole server. To change them, add `ATOLL_HELPER_CALLS`, `ATOLL_HELPER_DAY_DOLLARS` or `ATOLL_HELPER_TOTAL_DOLLARS`. Adaption's free plan allows 25 calls a minute. Above any limit, Atoll's own rules answer.

## If something goes wrong

- **The deploy never turns green:** open **Logs**. "DATABASE_URL cannot be read" means that the address was not copied whole. "The database is not answering" means that Neon cannot be reached, or that the address or password is wrong. A message about an upgrade means that the old version stays online and no data was changed.
- **You lost your own key:** the free plan has no shell. On your computer, open PowerShell in this folder and type these for that window only. Never put them in `.env`, where tests could find them:

  ```powershell
  $env:DATABASE_URL = Read-Host "The address from Render"
  $env:ATOLL_SECRET = Read-Host "ATOLL_SECRET from Render"
  .venv\Scripts\python scripts\new_owner_key.py
  ```

  Then close the window.

## After the deployment

Claude checks on the public address: sign-in, PIN, agreeing, the MCP address with a scripted client, hooks, live updates through Render's proxy, the waking message, memory and speed. Then you connect Claude on the web.

Sources: [Render free](https://render.com/docs/free), [Render blueprints](https://render.com/docs/blueprint-spec), [Render health checks](https://render.com/docs/health-checks), [Neon plans](https://neon.com/docs/introduction/plans), [Neon pooling](https://neon.com/docs/connect/connection-pooling).
