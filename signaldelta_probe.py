#!/usr/bin/env python3
"""
SignalDelta — Zero-Proxy Domain-to-ATS Auto-Discovery & Stateful Hiring-Signal Delta
License: MIT | Dependencies: Python 3.9+ stdlib only (zero pip installs, zero proxies)

Given a list of B2B company domains (e.g., stripe.com, linear.app, figma.com),
automatically discovers their public ATS job board (Greenhouse, Ashby, Lever,
SmartRecruiters, Workable), compares against the last persisted snapshot, and
emits ONLY NEW / CLOSED roles plus extracted tech-stack, compliance, and
executive-hiring buying signals.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import csv
import datetime as dt
import html
import json
import pathlib
import re
import ssl
import sys
import urllib.error
import urllib.request
from typing import Any

USER_AGENT = "SignalDelta-OSS/1.0 (+https://github.com/pooonggg/signaldelta-n8n-clay-kit)"
SSL_CTX = ssl.create_default_context()

SIGNAL_PATTERNS: dict[str, re.Pattern[str]] = {
    "SOC2": re.compile(r"\bsoc\s*2\b", re.I),
    "ISO27001": re.compile(r"\biso\s*27001\b", re.I),
    "HIPAA": re.compile(r"\bhipaa\b", re.I),
    "Snowflake": re.compile(r"\bsnowflake\b", re.I),
    "Databricks": re.compile(r"\bdatabricks\b", re.I),
    "dbt": re.compile(r"\bdbt\b", re.I),
    "Salesforce": re.compile(r"\bsalesforce\b", re.I),
    "HubSpot": re.compile(r"\bhubspot\b", re.I),
    "Klaviyo": re.compile(r"\bklaviyo\b", re.I),
    "Shopify": re.compile(r"\bshopify\b", re.I),
    "Kubernetes": re.compile(r"\bkubernetes\b|\bk8s\b", re.I),
    "Terraform": re.compile(r"\bterraform\b", re.I),
    "NetSuite": re.compile(r"\bnetsuite\b", re.I),
    "Workday": re.compile(r"\bworkday\b", re.I),
    "Clay": re.compile(r"\bclay\.com\b|\bclay\s+enrichment\b", re.I),
    "n8n": re.compile(r"\bn8n\b", re.I),
    "AI_LLM": re.compile(r"\bllm\b|\bgenerative ai\b|\bagentic\b|\brag\b|\bopenai\b|\banthropic\b", re.I),
}

EXEC_RE = re.compile(r"\b(chief|cto|cfo|cro|cmo|ciso|vp|vice president|head of|director of)\b", re.I)
SALARY_RE = re.compile(r"(\$\s?\d{2,3},\d{3}(?:\s*[-–—to]+\s*\$\s?\d{2,3},\d{3})?)", re.I)
TAG_RE = re.compile(r"<[^>]+>")


def clean_text(raw: str | None) -> str:
    if not raw:
        return ""
    return re.sub(r"\s+", " ", html.unescape(TAG_RE.sub(" ", raw))).strip()


def http_get_json(url: str, timeout: int = 12) -> tuple[int, Any]:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8", "ignore"))
    except urllib.error.HTTPError as exc:
        return exc.code, None
    except Exception:
        return -1, None


def candidate_slugs(domain: str) -> list[str]:
    host = re.sub(r"^https?://", "", domain.strip().lower()).split("/")[0]
    host = re.sub(r"^www\.", "", host)
    base = host.split(".")[0]
    compact = re.sub(r"[^a-z0-9]", "", base)
    slugs = [base]
    if compact and compact != base:
        slugs.append(compact)
    return list(dict.fromkeys(s for s in slugs if s))


def extract_signals(title: str, body: str) -> tuple[list[str], bool, str]:
    haystack = f"{title} {body}"
    signals = [name for name, pat in SIGNAL_PATTERNS.items() if pat.search(haystack)]
    is_exec = bool(EXEC_RE.search(title))
    sal_match = SALARY_RE.search(haystack)
    salary = sal_match.group(1) if sal_match else ""
    return signals, is_exec, salary


def fetch_greenhouse(slug: str) -> list[dict[str, Any]] | None:
    st, data = http_get_json(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true")
    if st != 200 or not isinstance(data, dict) or not data.get("jobs"):
        return None
    out = []
    for j in data["jobs"]:
        title = j.get("title", "")
        body = clean_text(j.get("content", ""))
        signals, is_exec, salary = extract_signals(title, body)
        out.append({
            "job_id": f"gh:{slug}:{j.get('id')}",
            "ats": "greenhouse",
            "slug": slug,
            "title": title,
            "location": (j.get("location") or {}).get("name", ""),
            "department": ((j.get("departments") or [{}])[0]).get("name", ""),
            "url": j.get("absolute_url", ""),
            "updated_at": j.get("updated_at", ""),
            "is_exec_hire": is_exec,
            "salary_band": salary,
            "buying_signals": signals,
        })
    return out


def fetch_ashby(slug: str) -> list[dict[str, Any]] | None:
    st, data = http_get_json(f"https://api.ashbyhq.com/posting-api/job-board/{slug}?includeCompensation=true")
    if st != 200 or not isinstance(data, dict) or not data.get("jobs"):
        return None
    out = []
    for j in data["jobs"]:
        title = j.get("title", "")
        body = clean_text(j.get("descriptionPlain") or j.get("descriptionHtml") or "")
        signals, is_exec, salary = extract_signals(title, body)
        comp = j.get("compensation") or {}
        if not salary and isinstance(comp, dict):
            salary = comp.get("compensationTierSummary", "") or ""
        out.append({
            "job_id": f"ashby:{slug}:{j.get('id')}",
            "ats": "ashby",
            "slug": slug,
            "title": title,
            "location": j.get("location", ""),
            "department": j.get("department", ""),
            "url": j.get("jobUrl", ""),
            "updated_at": j.get("publishedAt", ""),
            "is_exec_hire": is_exec,
            "salary_band": salary,
            "buying_signals": signals,
        })
    return out


def fetch_lever(slug: str) -> list[dict[str, Any]] | None:
    st, data = http_get_json(f"https://api.lever.co/v0/postings/{slug}?mode=json")
    if st != 200 or not isinstance(data, list) or not data:
        return None
    out = []
    for j in data:
        title = j.get("text", "")
        body = clean_text(j.get("descriptionPlain") or j.get("description") or "")
        signals, is_exec, salary = extract_signals(title, body)
        cats = j.get("categories") or {}
        out.append({
            "job_id": f"lever:{slug}:{j.get('id')}",
            "ats": "lever",
            "slug": slug,
            "title": title,
            "location": cats.get("location", ""),
            "department": cats.get("department") or cats.get("team", ""),
            "url": j.get("hostedUrl", ""),
            "updated_at": str(j.get("createdAt", "")),
            "is_exec_hire": is_exec,
            "salary_band": salary,
            "buying_signals": signals,
        })
    return out


def fetch_workable(slug: str) -> list[dict[str, Any]] | None:
    st, data = http_get_json(f"https://apply.workable.com/api/v1/widget/accounts/{slug}")
    if st != 200 or not isinstance(data, dict) or not data.get("jobs"):
        return None
    out = []
    for j in data["jobs"]:
        title = j.get("title", "")
        signals, is_exec, salary = extract_signals(title, "")
        out.append({
            "job_id": f"workable:{slug}:{j.get('shortcode')}",
            "ats": "workable",
            "slug": slug,
            "title": title,
            "location": j.get("city") or j.get("country") or "",
            "department": j.get("department", ""),
            "url": j.get("url", ""),
            "updated_at": j.get("published_on", ""),
            "is_exec_hire": is_exec,
            "salary_band": salary,
            "buying_signals": signals,
        })
    return out


def fetch_smartrecruiters(slug: str) -> list[dict[str, Any]] | None:
    st, data = http_get_json(f"https://api.smartrecruiters.com/v1/companies/{slug}/postings?limit=100")
    if st != 200 or not isinstance(data, dict) or not data.get("content"):
        return None
    out = []
    for j in data["content"]:
        title = j.get("name", "")
        signals, is_exec, salary = extract_signals(title, "")
        loc = j.get("location") or {}
        out.append({
            "job_id": f"sr:{slug}:{j.get('id')}",
            "ats": "smartrecruiters",
            "slug": slug,
            "title": title,
            "location": f"{loc.get('city', '')}, {loc.get('country', '')}".strip(", "),
            "department": (j.get("department") or {}).get("label", ""),
            "url": j.get("ref", ""),
            "updated_at": j.get("releasedDate", ""),
            "is_exec_hire": is_exec,
            "salary_band": salary,
            "buying_signals": signals,
        })
    return out


ADAPTERS = [
    ("greenhouse", fetch_greenhouse),
    ("ashby", fetch_ashby),
    ("lever", fetch_lever),
    ("workable", fetch_workable),
    ("smartrecruiters", fetch_smartrecruiters),
]


def discover_and_fetch(domain: str) -> dict[str, Any]:
    norm = re.sub(r"^https?://", "", domain.strip().lower()).split("/")[0]
    norm = re.sub(r"^www\.", "", norm)
    for slug in candidate_slugs(norm):
        for ats_name, fn in ADAPTERS:
            jobs = fn(slug)
            if jobs:
                for job in jobs:
                    job["domain"] = norm
                return {"domain": norm, "status": "detected", "ats": ats_name, "slug": slug, "jobs": jobs}
    return {"domain": norm, "status": "not_found", "ats": None, "slug": None, "jobs": []}


def compute_delta(
    results: list[dict[str, Any]],
    prev_state: dict[str, Any],
    run_ts: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    new_state = {"updated_at": run_ts, "domains": dict(prev_state.get("domains", {}))}
    company_summaries: list[dict[str, Any]] = []
    new_jobs_flat: list[dict[str, Any]] = []
    closed_jobs_flat: list[dict[str, Any]] = []

    for res in results:
        domain = res["domain"]
        jobs = res["jobs"]
        curr_map = {j["job_id"]: j for j in jobs}
        prev_entry = prev_state.get("domains", {}).get(domain)
        is_baseline = prev_entry is None
        prev_map = (prev_entry or {}).get("jobs", {})

        added_ids = [jid for jid in curr_map if jid not in prev_map]
        closed_ids = [jid for jid in prev_map if jid not in curr_map]

        prev_count = len(prev_map)
        curr_count = len(curr_map)
        velocity_pct = round(((curr_count - prev_count) / prev_count) * 100.0, 1) if prev_count > 0 else 0.0

        all_signals = sorted({s for j in jobs for s in j["buying_signals"]})
        exec_new = sum(1 for jid in added_ids if curr_map[jid]["is_exec_hire"])

        for jid in added_ids:
            row = dict(curr_map[jid])
            row["event"] = "BASELINE" if is_baseline else "NEW"
            new_jobs_flat.append(row)

        for jid in closed_ids:
            old = dict(prev_map[jid])
            old["event"] = "CLOSED"
            old["domain"] = domain
            closed_jobs_flat.append(old)

        company_summaries.append({
            "domain": domain,
            "status": res["status"],
            "ats": res["ats"],
            "slug": res["slug"],
            "is_baseline_run": is_baseline,
            "total_open_roles": curr_count,
            "prev_open_roles": prev_count,
            "new_roles_count": len(added_ids),
            "closed_roles_count": len(closed_ids),
            "hiring_velocity_pct": velocity_pct,
            "new_exec_hires": exec_new,
            "detected_buying_signals": all_signals,
        })

        if res["status"] == "detected":
            new_state["domains"][domain] = {
                "ats": res["ats"],
                "slug": res["slug"],
                "last_checked": run_ts,
                "jobs": {
                    jid: {
                        "job_id": jid,
                        "title": j["title"],
                        "department": j["department"],
                        "url": j["url"],
                    }
                    for jid, j in curr_map.items()
                },
            }

    payload = {
        "generated_at": run_ts,
        "summary": {
            "domains_checked": len(results),
            "ats_detected": sum(1 for r in results if r["status"] == "detected"),
            "total_new_or_baseline_jobs": len(new_jobs_flat),
            "total_closed_jobs": len(closed_jobs_flat),
        },
        "companies": company_summaries,
        "new_jobs": new_jobs_flat,
        "closed_jobs": closed_jobs_flat,
    }
    return payload, new_state


def main() -> int:
    parser = argparse.ArgumentParser(description="SignalDelta: Zero-Proxy Multi-ATS Stateful Hiring-Signal Delta")
    parser.add_argument("--domains", required=True, help="Path to newline-separated domain list (e.g. sample_domains.txt)")
    parser.add_argument("--state", default="state/snapshots.json", help="Persistent snapshot JSON path")
    parser.add_argument("--out", default="output/delta.json", help="Output delta JSON path")
    parser.add_argument("--csv", default="", help="Optional CSV output path for new/baseline jobs")
    parser.add_argument("--workers", type=int, default=6, help="Concurrent HTTP workers")
    args = parser.parse_args()

    domains = [
        line.strip()
        for line in pathlib.Path(args.domains).read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    state_path = pathlib.Path(args.state)
    prev_state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {"domains": {}}

    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        results = list(pool.map(discover_and_fetch, domains))

    run_ts = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    payload, new_state = compute_delta(results, prev_state, run_ts)

    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps(new_state, indent=2, ensure_ascii=False), encoding="utf-8")

    out_path = pathlib.Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    if args.csv:
        csv_path = pathlib.Path(args.csv)
        csv_path.parent.mkdir(parents=True, exist_ok=True)
        fields = ["event", "domain", "ats", "title", "department", "location", "is_exec_hire", "salary_band", "buying_signals", "url"]
        with csv_path.open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=fields)
            w.writeheader()
            for row in payload["new_jobs"]:
                w.writerow({k: (", ".join(row[k]) if k == "buying_signals" else row.get(k, "")) for k in fields})

    print(json.dumps(payload["summary"], indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
