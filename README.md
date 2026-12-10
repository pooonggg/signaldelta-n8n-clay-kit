# SignalDelta v1.1 — Zero-Proxy Multi-ATS Stateful Hiring-Signal Kit (`n8n` + `Clay` + `Python`)

**Built specifically for B2B Outbound Agencies, RevOps Teams, and Clay/n8n Growth Engineers** who monitor `50–5,000` target accounts weekly for hiring triggers — and want to stop burning `$300–$2,000/mo` re-enriching the exact same unchanged jobs or fighting broken LinkedIn scrapers.

👉 **[Open Live Interactive Signal Explorer & Browser ATS Tester](https://pooonggg.github.io/signaldelta-n8n-clay-kit/)**  
🚀 **[Request Hosted Apify Actor Access (8+ ATS Auto-Discovery + Scheduled KV State)](https://github.com/pooonggg/signaldelta-n8n-clay-kit/issues/new?template=hosted-apify-access.yml)**

---

## What `SignalDelta` Actually Does (Exact Scope)

1. **Auto-Discovers Public ATS Boards From Raw Company Domains:**
   - Scans `https://{domain}/careers` and `/jobs` first for canonical ATS links (`Greenhouse`, `Ashby`, `Lever`, `Workable`, `SmartRecruiters`), then falls back to **scored multi-ATS slug probing** (avoids wrong-company 1-job collisions such as `ramp.com` matching an abandoned Greenhouse board instead of Ramp's Ashby board).
2. **Stateful Weekly/Daily Snapshot Diff (Zero "State Amnesia"):**
   - Persists seen `job_id`s per domain and caches `(ats, slug)` for ~80% fewer HTTP calls on repeat runs.
   - Emits **ONLY `NEW` and `CLOSED` roles** + `hiring_velocity_pct`. Transient HTTP `429`/`5xx` errors never overwrite your snapshot or trigger false `CLOSED` alerts.
3. **Structured B2B Buying-Signal Extraction:**
   - Flags `SOC 2`, `ISO 27001`, `HIPAA`, `Snowflake`, `Databricks`, `dbt`, `Salesforce`, `HubSpot`, `Klaviyo`, `Shopify`, `Kubernetes`, `Terraform`, `NetSuite`, `Workday`, `AI_LLM`, **Executive/VP/Head hires**, and salary bands directly from job descriptions.

---

## Production Hardening Built Into v1.1

- **`n8n` Lever Array Guard:** `Fetch Public ATS JSON` uses `fullResponse: true` so Lever's top-level JSON array never splits into hundreds of items and breaks domain-index alignment.
- **`n8n` Creator Hub Ready:** Includes embedded canvas Sticky Notes explaining the n8n `staticData` activation rule (must click **Activate**; manual test clicks do not persist state).
- **Clay Zero-Credit Waterfall + Formula:** Enables `Ignore errors` across `Ashby -> Greenhouse -> Lever` HTTP GET columns + includes an in-table JS formula for `Buying_Signals_Detected`.
- **Browser Demo XSS-Safe & Full CORS:** Live browser tester supports **Greenhouse, Ashby, and Lever** (`Access-Control-Allow-Origin: *`) with strict HTML escaping and 1-click n8n JSON copy.

---

## What Is Inside This `$0` Open-Source Kit

1. **[`n8n/signaldelta_ats_delta_workflow.json`](n8n/signaldelta_ats_delta_workflow.json)** — Import-ready n8n workflow (Weekly Trigger -> Public ATS JSON -> Stateful Diff + Tech/Exec Extractor -> `NEW`-only filter -> Clay/Slack Webhook).
2. **[`clay/clay_http_enrichment_blueprint.json`](clay/clay_http_enrichment_blueprint.json)** — Zero-credit Clay HTTP API waterfall + `Buying_Signals_Detected` formula.
3. **[`signaldelta_probe.py`](signaldelta_probe.py)** — Standalone Python 3.9+ CLI (**zero `pip install`**, stdlib only) with `/careers` HTML scanner, cached discovery, `429`/`503` backoff, and JSON/CSV export.

---

## 60-Second Quickstart (Python CLI — Zero Dependencies)

```bash
git clone https://github.com/pooonggg/signaldelta-n8n-clay-kit.git
cd signaldelta-n8n-clay-kit

# Run 1: Auto-discover ATS boards & save baseline snapshot
python signaldelta_probe.py --domains sample_domains.txt --out output/delta.json --csv output/delta.csv

# Run 2 (next week): Reuses cached (ats, slug) and emits ONLY NEW / CLOSED roles (0 duplicates!)
python signaldelta_probe.py --domains sample_domains.txt --out output/delta_week2.json
```

### Importing Into n8n
1. Open n8n -> **Workflows** -> **Import from File** -> select [`n8n/signaldelta_ats_delta_workflow.json`](n8n/signaldelta_ats_delta_workflow.json) *(or click **Copy n8n Workflow JSON** on the [live demo page](https://pooonggg.github.io/signaldelta-n8n-clay-kit/) and press `Ctrl+V` on your canvas)*.
2. Edit **Target Account Watchlist** and paste your Clay or Slack Webhook URL into the final node.
3. Toggle **Active** on so `$getWorkflowStaticData('global')` persists snapshots between scheduled runs.

---

## Need Hosted Scale (`100–5,000+` Domains, 8+ ATS & Managed KV State)?

Self-hosted n8n works great up to ~50 target domains. For **100–5,000+ accounts** with managed Key-Value state, Pay-Per-Event pricing (`$0.005`/domain checked + `$0.002`/new signal job), and Claude/Cursor MCP support:

👉 **[Request Early Access to the Hosted SignalDelta Apify Actor (30-sec GitHub Issue)](https://github.com/pooonggg/signaldelta-n8n-clay-kit/issues/new?template=hosted-apify-access.yml)**

---

## License
MIT — use freely in personal or agency RevOps stacks.
