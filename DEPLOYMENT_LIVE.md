# ConstraintAlpha — LIVE DEPLOYMENT (v0.1.0)

> **Status:** SHIPPED — backend + frontend live on production
> **Date:** 2026-05-29
> **Owner:** TingJuin.Lim@studentambassadors.com

## URLs

| Layer | URL |
|---|---|
| **Frontend (stable alias)** | https://frontend-weld-mu-39.vercel.app |
| **Frontend (latest deployment)** | https://frontend-b4wxuzlad-juin03s-projects.vercel.app |
| **Backend API** | https://constraintalpha-backend.wonderfulmushroom-83dcc5bd.southeastasia.azurecontainerapps.io |
| **Backend /health** | https://constraintalpha-backend.wonderfulmushroom-83dcc5bd.southeastasia.azurecontainerapps.io/health |
| **Vercel project dashboard** | https://vercel.com/juin03s-projects/frontend |
| **Azure portal — Container App** | search "constraintalpha-backend" in https://portal.azure.com |

## Secrets

The `ADMIN_TOKEN` is stored in the Container App as a secret (`admin-token`)
and injected into the running app as the `ADMIN_TOKEN` env var. The server
side needs no action from you.

If you need the plaintext value (e.g. to call `/api/admin/*` from curl):

```powershell
az containerapp secret show `
  --name constraintalpha-backend `
  --resource-group constraintalpha-rg `
  --secret-name admin-token `
  --query value -o tsv
```

Save the output to your password manager. **Do NOT paste it into this
file or any other committed doc.**

To rotate the token:

```powershell
# 1. Generate a new random 32-char token (PowerShell):
$bytes = New-Object byte[] 24
[System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
$new = ([Convert]::ToBase64String($bytes) -replace '[+/=]','').Substring(0,32)
Write-Output $new

# 2. Update the Container App secret:
az containerapp secret set `
  --name constraintalpha-backend `
  --resource-group constraintalpha-rg `
  --secrets "admin-token=$new"

# 3. Roll a new revision so the running app picks it up:
az containerapp update `
  --name constraintalpha-backend `
  --resource-group constraintalpha-rg
```

## What's running

| Resource | Where | Notes |
|---|---|---|
| Azure Resource Group | `constraintalpha-rg` (southeastasia) | All our resources here |
| Container Apps env | `constraintalpha-env` | Free; created tonight |
| Container App | `constraintalpha-backend` | 0.5 vCPU, 1 GiB, min/max replicas = 1 |
| Container Registry | `penanglenscr` (REUSED, rg-penanglens) | Image at `penanglenscr.azurecr.io/constraintalpha-backend:0.1.1` |
| Log Analytics workspace | `workspace-constraintalphargCfim` | Auto-created |
| Frontend project | Vercel `juin03s-projects/frontend` | Hobby tier, free |

## Verified working

```
✓ /health returns 200 {"status":"ok","checks":{"database":"ok"}}
✓ /api/companies returns 200 with CORS header for Vercel origin
✓ Frontend root returns 200
✓ Cron worker booted (logs show "cron worker started (interval=60s)")
✓ Alembic migrations applied (head: e2f4a8c1d9b7)
✓ M1 request-id middleware emits [req-XXXXXXXX] log lines
```

## Cron / watchlist — what you need to do in the morning

Backend is up but no schedules exist yet. To start scans:

1. Open https://frontend-weld-mu-39.vercel.app/ecosystem
2. Pick a company, add 4 competitors via the picker
3. Set a daily cron time (stagger across 6 companies, e.g. 09:00, 09:30, 10:00, 10:30, 11:00, 11:30 UTC)
4. Repeat for the other 5 companies
5. Cron will fire daily at your chosen times. First runs will happen tomorrow.

The public `POST /api/scan` is DISABLED in production
(`RATE_LIMIT_SCANS_PER_MINUTE=0`) — only cron triggers scans.

## Operational commands

### Redeploy backend after a code change

```powershell
az acr build --registry penanglenscr `
  --image constraintalpha-backend:0.1.2 `
  --file backend/Dockerfile backend/

az containerapp update --name constraintalpha-backend `
  --resource-group constraintalpha-rg `
  --image penanglenscr.azurecr.io/constraintalpha-backend:0.1.2
```

### Redeploy frontend

```powershell
cd frontend
$env:VERCEL_TOKEN = "<your-token>"
npx vercel deploy --prod --yes --scope juin03s-projects --token $env:VERCEL_TOKEN
```

### Tail backend logs

```powershell
az containerapp logs tail --name constraintalpha-backend `
  --resource-group constraintalpha-rg --follow
```

### Update an env var on the backend

```powershell
az containerapp update --name constraintalpha-backend `
  --resource-group constraintalpha-rg `
  --set-env-vars "KEY=value"
```

### Rotate a secret (e.g. Azure key)

```powershell
az containerapp secret set --name constraintalpha-backend `
  --resource-group constraintalpha-rg `
  --secrets "azure-api-key=NEW_KEY_HERE"
# Then trigger a new revision so it picks up:
az containerapp update --name constraintalpha-backend `
  --resource-group constraintalpha-rg
```

### Scale to zero during idle days (saves ~$0.50/day)

```powershell
# Stop billing compute (cron worker dies)
az containerapp update --name constraintalpha-backend `
  --resource-group constraintalpha-rg --min-replicas 0 --max-replicas 1

# Bring it back
az containerapp update --name constraintalpha-backend `
  --resource-group constraintalpha-rg --min-replicas 1 --max-replicas 1
```

## Known issues / follow-ups

1. **Bumped Next.js 15.1.6 → 15.5.18** during deploy because Vercel
   blocked the old version (CVE-2025-66478). No code changes required.
2. **Dockerfile fix**: builder venv now lives at `/app/.venv` so
   shebangs survive the COPY to runtime stage. The first build (0.1.0)
   crashed with "uvicorn: not found"; 0.1.1 onwards is the good image.
3. **CI/CD is now active** (wired up 2026-05-29). Repo secrets
   configured: `AZURE_CREDENTIALS`, `VERCEL_TOKEN`, `VERCEL_ORG_ID`,
   `VERCEL_PROJECT_ID`. Push to master auto-redeploys the affected
   layer. See SPEC_DEPLOYMENT.yaml d11_shipped for SP identity + role
   assignments + rotation date.
4. **CORS_ORIGINS** allows three URLs — the stable alias plus the two
   deployment-specific URLs from tonight's two deploys. Add new URLs
   if you take a custom domain.
5. **CI/CD lesson learned (I4)**: `az acr build` against the shared
   `penanglenscr` registry needs BOTH `AcrPush` AND `Contributor` role
   assignments on the registry resource. The AcrPush role alone (data
   plane) lets you push image bytes but doesn't let the SP find the
   registry by name. If you ever recreate the SP, grant both roles.

## Cost reality check

Set a Cost Management budget alert at $100/mo in the Azure portal to
catch unexpected drift well before the cliff:

  https://portal.azure.com/#view/Microsoft_Azure_CostManagement/Menu/~/budgets

Forecast for the 2-week demo:
  Container Apps compute  ~$9
  ACR (reused)            $0
  LLM tokens (~84 scans)  ~$2-4
  -----------------------------
  Total Azure spend       ~$11-13
  Out of pocket           $0 (covered by $150/mo VS Enterprise credit)
