# SignalDelta — Zero-Proxy Multi-ATS Stateful Hiring-Signal Kit (`n8n` + `Clay` + `Python`)

**Stop burning `$300–$2,000/mo` in Clay credits and broken LinkedIn scrapers re-fetching the exact same unchanged jobs every week.**

`SignalDelta` queries **official public ATS JSON job boards** (`Greenhouse`, `Ashby`, `Lever`, `Workable`, `SmartRecruiters`) with **$0 residential proxy cost**, persists a per-domain job snapshot to eliminate **state amnesia** (zero duplicate rows on repeat runs), and extracts structured B2B buying signals (`SOC 2`, `ISO 27001`, `HIPAA`, `Snowflake`, `Databricks`, `Salesforce`, `HubSpot`, `Klaviyo`, `Kubernetes`, Executive/VP hires, and salary bands).

👉 **[Open Live Interactive Signal Explorer & ATS Tester](https://pooonggg.github.io/signaldelta-n8n-clay-kit/)**  
🚀 **[Request Hosted Apify Actor Access (8+ ATS Auto-Discovery + Scheduled KV State)](https://github.com/pooonggg/signaldelta-n8n-clay-kit/issues/new?template=hosted-apify-access.yml)**

---

## Live Verified Benchmark (5 Real B2B Domains, `$0` Proxies)

Tested live with zero API keys and zero proxies on `sample_domains.txt` (`stripe.com`, `linear.app`, `figma.com`, `palantir.com`, `openai.com`):

| Domain | Auto-Detected ATS | Open Roles Indexed | Exec/VP/Head Hires | Extracted Buying Signals (Sample) | Run #2 Duplicate Leak |
|---|---|---:|---:|---|---:|
| `stripe.com` | `greenhouse` | `727` | `17` | `AI_LLM`, `Databricks`, `HIPAA`, `HubSpot`, `ISO27001`, `Kubernetes` | **`0`** |
| `openai.com` | `ashby` | `896` | `17` | `AI_LLM`, `Databricks`, `HIPAA`, `ISO27001`, `Kubernetes`, `SOC2` | **`0`** |
| `palantir.com` | `lever` | `309` | `0` | `AI_LLM`, `ISO27001`, `Kubernetes` | **`0`** |
| `figma.com` | `greenhouse` | `148` | `0` | `AI_LLM`, `ISO27001`, `Kubernetes`, `NetSuite`, `SOC2`, `Salesforce` | **`0`** |
| `linear.app` | `ashby` | `31` | `0` | `AI_LLM`, `HubSpot`, `Kubernetes`, `Workday` | **`0`** |
| **Total** | **`5 / 5` detected** | **`2,111` jobs** | **`34` exec roles** | **Zero proxies · Zero browser RAM** | **`0` duplicates** |

*(Full compact verified output: [`sample_output/delta_sample.json`](sample_output/delta_sample.json))*

---

## What Is Inside This `$0` Open-Source Kit

1. **[`n8n/signaldelta_ats_delta_workflow.json`](n8n/signaldelta_ats_delta_workflow.json)** — Import-ready n8n workflow:
   - Weekly schedule trigger -> public Greenhouse/Ashby/Lever JSON fetch -> `$getWorkflowStaticData('global')` stateful diff -> extracts tech-stack & exec signals -> filters **only `NEW_HIRING_SIGNAL` rows** -> pushes to Clay / Slack Webhook.
2. **[`clay/clay_http_enrichment_blueprint.json`](clay/clay_http_enrichment_blueprint.json)** — Zero-credit Clay HTTP API column recipe:
   - Extracts clean ATS slug from `{{Company Domain}}` and runs conditional `Greenhouse -> Ashby -> Lever` HTTP GET waterfalls at `0` third-party enrichment credits.
3. **[`signaldelta_probe.py`](signaldelta_probe.py)** — Standalone Python 3.9+ CLI (**zero `pip install`**, stdlib only):
   - Auto-discovers `Greenhouse`, `Ashby`, `Lever`, `Workable`, and `SmartRecruiters` from a raw domain list, persists `state/snapshots.json`, computes `hiring_velocity_pct`, and exports `NEW` + `CLOSED` roles to JSON & CSV.

---

## 60-Second Quickstart (Python CLI — Zero Dependencies)

```bash
git clone https://github.com/pooonggg/signaldelta-n8n-clay-kit.git
cd signaldelta-n8n-clay-kit

# Run 1: Auto-discover ATS boards & save baseline snapshot
python signaldelta_probe.py --domains sample_domains.txt --out output/delta.json --csv output/delta.csv

# Run 2 (next week): Emits ONLY NEW and CLOSED roles (0 duplicates!)
python signaldelta_probe.py --domains sample_domains.txt --out output/delta_week2.json
```

### Importing Into n8n
1. Open n8n -> **Workflows** -> **Import from File** -> select [`n8n/signaldelta_ats_delta_workflow.json`](n8n/signaldelta_ats_delta_workflow.json).
2. Edit the **Target Account Watchlist** node (or swap it for a Google Sheet / CRM / Clay trigger).
3. Enable the final **Webhook** node and paste your Clay Table Webhook or Slack Incoming Webhook URL.
4. Run once to seed the baseline; every scheduled run afterward emits **only brand-new roles**.

---

## Need Hosted Scale (`100–5,000+` Domains, 8+ ATS & Managed KV State)?

Self-hosted n8n works great up to ~50 known company slugs. If you monitor **100–5,000+ target accounts weekly** and want:
- Full **Domain -> ATS Career-Page Auto-Discovery** across `8+` ATS boards (even when company slug != domain),
- Persistent cloud Key-Value snapshot diffing (survives container restarts),
- Pay-Per-Event pricing (`$0.005`/domain checked + `$0.002`/new signal job — zero monthly lock-in) + **Claude/Cursor MCP manifest**,

👉 **[Request Early Access to the Hosted SignalDelta Apify Actor (30-sec GitHub Issue)](https://github.com/pooonggg/signaldelta-n8n-clay-kit/issues/new?template=hosted-apify-access.yml)**

---

## License
MIT — use freely in personal or agency RevOps stacks.
