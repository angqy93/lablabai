---
inclusion: manual
---

# Deployment procedures (reference with #[[file:.kiro/steering/deployment.md]])

For the live deployment spec, see `spec/SPEC_DEPLOYMENT.yaml`.
For URLs, secrets, and ops commands, see `spec/DEPLOYMENT_LIVE.md`.

## At a glance

| Layer | Platform | Tier | Region | Always-on? |
|---|---|---|---|---|
| Backend | Azure Container Apps | 0.5 vCPU / 1 GiB / `min=max=1 replica` | southeastasia | yes |
| Frontend | Vercel | Hobby (free) | edge | yes |
| Image registry | Azure Container Registry (`penanglenscr`, **shared**) | Basic | southeastasia | n/a |
| Database | Neon Postgres | Free tier, pooled | us-east-1 | yes |
| Build | `az acr build` (cloud-side, no Docker Desktop) | n/a | n/a | n/a |
| LLM | Azure AI Foundry, gpt-5.4-mini | OpenAI v1 compatible | — | yes |

## Redeploy backend after a code change

```powershell
az acr build --registry penanglenscr `
  --image constraintalpha-backend:<bumped-tag> `
  --file backend/Dockerfile backend/

az containerapp update --name constraintalpha-backend `
  --resource-group constraintalpha-rg `
  --image penanglenscr.azurecr.io/constraintalpha-backend:<bumped-tag>
```

Or — preferred — push to master with changes in `backend/**` and the
`deploy-backend.yml` workflow does it automatically.

## Redeploy frontend

```powershell
cd frontend
$env:VERCEL_TOKEN = "<token from vercel.com/account/tokens>"
npx vercel deploy --prod --yes --scope juin03s-projects --token $env:VERCEL_TOKEN
```

Or push to master with changes in `frontend/**` (auto-deploys).

## Update an environment variable on the backend

```powershell
az containerapp update --name constraintalpha-backend `
  --resource-group constraintalpha-rg `
  --set-env-vars "KEY=value"
```

## Rotate a secret

```powershell
az containerapp secret set --name constraintalpha-backend `
  --resource-group constraintalpha-rg `
  --secrets "secret-name=NEW_VALUE"

# Roll a new revision so the running app picks it up
az containerapp update --name constraintalpha-backend `
  --resource-group constraintalpha-rg
```

## Tail backend logs

```powershell
az containerapp logs tail --name constraintalpha-backend `
  --resource-group constraintalpha-rg --follow
```

## CI/CD secrets (GitHub repo)

These must be set at https://github.com/angqy93/lablabai/settings/secrets/actions
for the workflows to run:

- `AZURE_CREDENTIALS` — JSON output of `az ad sp create-for-rbac --json-auth`
- `VERCEL_TOKEN`
- `VERCEL_ORG_ID=team_VklstFYXxGxY3k3SzW2Czro1`
- `VERCEL_PROJECT_ID=prj_bAmF72Mab8NMxJHeGJLfVhH10Tf7`

## Critical do-not-touch list

- `min_replicas=1` on the Container App — drops to 0 kill the cron worker
- `RATE_LIMIT_SCANS_PER_MINUTE=0` — disables public scan endpoint (cron-only)
- `BROWSER_POOL_SIZE=0` — forces REST path; never local Chromium
- Reusing `penanglenscr` ACR — do not create a new ACR

## Spec to update on every deploy change

`spec/SPEC_DEPLOYMENT.yaml` — bump `meta.version`, add a `changelog` entry
at the top, populate / update `d<N>_shipped` blocks.
