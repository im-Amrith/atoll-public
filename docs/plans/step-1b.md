# Step 1b plan: first deployment

Status: draft, written ahead. Prices come from web searches on 30 December 2026 and must be checked on the host's own page before paying.

| Host | Cost a month | Memory | Sleeps | Notes |
| --- | --- | --- | --- | --- |
| Render free | $0 | 512 MB | After 15 minutes, about 1 minute to wake | Good for a trial, bad for judges |
| **Render Starter** | **$7** | 512 MB | No | Builds from GitHub, so no Docker here |
| Render Standard | $25 | 2 GB | No | Still too small for Laya, which used about 2.5 GB |
| Railway Hobby | $5, plus use above that | Pay for what is used | Not checked | One guide says $10 per GB a month. New customers may face limits |
| Hugging Face Space | $0 or a paid plan | 16 GB | Not confirmed | The only cheap one with room for Laya, but Docker Spaces now seem to need a paid plan |

**Database:** Neon free, 1 GB. It pauses after 5 idle minutes and wakes quickly. Render's own free database expires after 30 days.

**Recommendation:** Render Starter with Neon free, about $7 a month, without Laya.

## Needs you

1. A yes to the host and the cost.
2. A yes to push the code to GitHub, and whether the repository is public or private.
3. Sign-in on Render and Neon, which I cannot do.

## Then

1. Dockerfile that builds the page and the server. Untested on this computer.
2. Settings on the host: `DATABASE_URL` and the server secret, typed in by you.
3. The same checks as step 1 on the public address, including live updates through the host's proxy.
4. Measure free memory, and connect Claude on the web with you doing the clicks.

## Not checked yet

Singapore region on both, how long live connections stay open, and Railway's limits for new customers.

Sources: [Render free](https://render.com/docs/free), [Render pricing](https://render.com/pricing.md), [Railway plans](https://docs.railway.com/pricing/plans), [Railway usage guide](https://xcloud.host/railway-pricing-real-cost/), [Hugging Face Spaces](https://huggingface.co/docs/hub/en/spaces-overview), [Neon free plan](https://neon.com/faqs/free-plan-limits-and-quotas), [Neon idle pause](https://neon.com/faqs/postgres-hosting-options-auto-pause-database)
