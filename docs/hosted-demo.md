# Hosted demo

The scout demo page (`app/scout/server.py`, [API](scout-demo-api.md)) runs on an AWS server in Frankfurt,
so the course demo ([#396](https://github.com/han33-dotcom/TechScout/issues/396)) works without anyone's
laptop. This is the first stage of the cloud deploy ([#331](https://github.com/han33-dotcom/TechScout/issues/331)).
The API, run worker and React UI follow once the scout screens
([#315](https://github.com/han33-dotcom/TechScout/issues/315)) and the design choice
([#308](https://github.com/han33-dotcom/TechScout/issues/308)) are merged.

Address: **https://18-199-4-148.sslip.io** (passcode protected).

## Host choice

Paid from Mohammad's AWS Free-plan credit (USD 92.48 on 30 November 2026, valid until 23 February 2027).
AWS can't charge past the credit on the Free plan; when it runs out or expires, the account stops
unless it is upgraded.

| Part | What | Cost from the credit |
| --- | --- | --- |
| Server | EC2 `t3.small` (2 vCPU burstable, 2 GB), Amazon Linux 2023, `eu-central-1` | about USD 17.50 a month |
| Address | Elastic IP `18.199.4.148` | about USD 3.60 a month |
| Disk | 20 GB gp3, encrypted, kept if the server is deleted | about USD 1.60 a month |
| HTTPS | Caddy with an automatic Let's Encrypt certificate for `18-199-4-148.sslip.io` | free |
| Secrets | Systems Manager Parameter Store, `SecureString`, under `/techscout-demo/` | free (standard tier) |
| Image | ECR repository `techscout-demo` | a few cents |

About USD 23 a month, about USD 63 until the credit expires. Other options considered: Fly.io (about
USD 6 a month, no free allowance, card needed), Render (Starter USD 7, the free plan sleeps), Lightsail
containers and App Runner (not available on this AWS account).

Model calls are paid separately by the demo's spend-capped OpenRouter key, and every call is reserved in
the shared ledger, which refuses calls past its budget. Measured on the #289 runs: design A about
USD 0.09 a search, design C about USD 0.05.

## How it is put together

```
browser --HTTPS--> Caddy (ports 80, 443) --> demo container (python -m app.scout.server, port 8080)
                                                  |-- /srv/techscout/var  <- server disk /srv/techscout-data
                                                  |-- secrets from /opt/techscout/demo.env (root only)
```

- The server's IAM role `techscout-demo-ec2` can only read `/techscout-demo/*` parameters, pull the
  `techscout-demo` image and accept Systems Manager commands. There is no SSH key and port 22 is closed.
  Deploys run through Systems Manager.
- The security group `techscout-demo-web` opens 443 (HTTPS) and 80 (certificate and redirect only).
- The page needs a passcode of at least 12 characters (HTTP Basic, any user name). Off loopback the
  server refuses to start without it and without its public origin.
- With `TECHSCOUT_CATALOG_URL` set, the latest catalogue snapshot is fetched at start-up and checked
  before each search. It is cached on the disk, so a restart doesn't fetch it again.
- Run records stay on the disk (`/srv/techscout-data/scout-runs/`), so "Replay a saved run" works and the
  grader's searches are kept. The disk is in one data centre: copy records that matter into the repo or
  take an EBS snapshot.
- The page keeps runs in memory and allows one search at a time, so there is exactly one server.

## Deploying

From the repository root, with the AWS CLI signed in (`aws login --profile monaqasa`) and Docker running.
Use the virtual-environment Python.

1. **Secrets** (first time, and whenever one changes). Write a file **outside the repository**, for example
   `C:\Users\<you>\techscout-demo.secrets`, with one `NAME=value` per line:
   `OPENROUTER_API_KEY`, `TECHSCOUT_DEMO_PASSCODE`, `TECHSCOUT_ACCOUNTING_URL`,
   `TECHSCOUT_ACCOUNTING_PROJECT`, `TECHSCOUT_CATALOG_URL` and `TECHSCOUT_INFERENCE_JSON`. A value written as
   `@inference.json` is read from that file next to it. The demo's `inference.json` uses the graded
   route from `acceptance/scout/eval-289/run-lock.json` (`openai/gpt-6.2-sol`, effort `medium`); because
   effort is set, `route.supported_parameters` must include `reasoning`, or every model call returns
   `unsupported_parameters` without being sent. Then
   `python ops/aws-demo/deploy.py --profile monaqasa secrets C:\Users\<you>\techscout-demo.secrets`.
   Values are never printed.
2. **Image**: `python ops/aws-demo/deploy.py --profile monaqasa push` builds the Dockerfile and pushes it
   tagged with the commit and `latest`.
3. **Release**: `python ops/aws-demo/deploy.py --profile monaqasa release` sends
   `ops/aws-demo/server-deploy.sh` to the server, which reads the secrets, pulls the image and restarts
   Caddy and the demo container.
4. **Check**: `python ops/aws-demo/deploy.py --profile monaqasa status` shows the containers, recent log
   lines, memory and disk.

## Live check, 1 December 2026

Run from outside against https://18-199-4-148.sslip.io on commit `f03f758`:

| Check | Result |
| --- | --- |
| HTTPS | Let's Encrypt certificate, valid until 28 Feb 2027; `http://` redirects to `https://` |
| Passcode | none or wrong: 401; right: 200 |
| Cross-site POST | 403 |
| Without the ledger login | "The search could not run (BudgetDenied)"; nothing sent |
| Design A, "Sony WH-CH520 headphones under $50" | 3 exact, in-stock offers (USD 31, 39, 42), 17 s, 2 model calls, 15 shop requests, USD 0.0375 |
| Design C, "A 27 inch monitor for office work, up to $200" | 12 offers, 29 s, 22 shop requests, USD 0.0519 |
| Catalogue | fetched from the store at start-up (latest run, not pinned) |
| Shops from the AWS address | 37 requests to 12 shops, none blocked, failed or slow |

## Checks before the demo

- [ ] The page loads over HTTPS and asks for the passcode; a wrong passcode is refused.
- [ ] One development request finishes with offer cards, on desktop and on an iPhone.
- [ ] The run record shows the catalogue was fetched (not "Searched live" for every shop).
- [ ] About 20 product pages read from the server without blocks.
- [ ] The OpenRouter key's credit limit is set (USD 10 suggested).

## Routine operations

| Task | How |
| --- | --- |
| Deploy a new version | `push`, then `release` |
| Roll back | `release --image <account>.dkr.ecr.eu-central-1.amazonaws.com/techscout-demo:<earlier commit>` |
| Rotate a secret | edit the secrets file, run `secrets`, then `release` |
| Stop spending on the server | `aws ec2 stop-instances --instance-ids <id>` (the IP and disk still cost about USD 5 a month) |
| Remove everything | terminate the instance, release the Elastic IP, delete the disk, ECR repository, parameters, role and security group |

## Next stage

When #315 and #308 are merged, the same server can run the API, the run worker and the React UI from
the same image, with Postgres on the same disk. That stage is tracked on #331.
