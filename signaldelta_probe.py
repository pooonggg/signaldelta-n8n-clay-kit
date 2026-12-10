#!/usr/bin/env python3
"""
SignalDelta v1.1 — Production-Hardened Zero-Proxy Multi-ATS Stateful Hiring-Signal Delta
License: MIT | Dependencies: Python 3.9+ stdlib only (zero pip installs, zero proxies)

Hardened fixes over v1.0:
1. Career-Page-First Discovery: scans https://{domain}/careers and /jobs for real
   Greenhouse / Ashby / Lever / Workable / SmartRecruiters board URLs before slug fallback
   (solves slug mismatches like datadoghq.com -> datadog and avoids wrong-company collisions
   like ramp.com matching an abandoned Greenhouse board instead of Ramp's Ashby board).
2. Best-Candidate Scoring on Slug Fallback: probes Greenhouse + Ashby + Lever and picks the
   strongest active board instead of blindly returning the first 1-job hit.
3. Cached (ats, slug) State Reuse: Run #2+ hits the known ATS directly (~80% fewer HTTP calls).
4. Transient Error Protection + 429/503 Backoff: temporary API errors return status='transient_error'
   and NEVER overwrite persisted state or emit false CLOSED-role alerts.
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
import time
import urllib.error
import urllib.request
from typing import Any

USER_AGENT = "Mozilla/5.0 (compatible; SignalDelta-OSS/1.1; +https://github.com/pooonggg/signaldelta-n8n-clay-kit)"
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

CAREER_ATS_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("greenhouse", re.compile(r"(?:boards|job-boards)(?:\.eu)?\.greenhouse\.io/(?:embed/job_board\?for=|v1/boards/)?([a-zA-Z0-9_-]{2,60})", re.I)),
    ("ashby", re.compile(r"jobs\.ashbyhq\.com/([a-zA-Z0-9._-]{2,60})", re.I)),
    ("lever", re.compile(r"jobs\.(?:eu\.)?lever\.co/([a-zA-Z0-9_-]{2,60})", re.I)),
    ("workable", re.compile(r"apply\.workable\.com/([a-zA-Z0-9_-]{2,60})", re.I)),
    ("smartrecruiters", re.compile(r"careers\.smartrecruiters\.com/([a-zA-Z0-9_-]{2,60})", re.I)),
]
IGNORED_SLUGS = {"embed", "v1", "api", "jobs", "postings", "boards", "job_board", "careers", "apply", "widget", "accounts"}

EXEC_RE = re.compile(r"\b(chief|cto|cfo|cro|cmo|ciso|vp|vice president|head of|director of)\b", re.I)
SALARY_RE = re.compile(r"(\$\s?\d{2,3},\d{3}(?:\s*[-–—to]+\s*\$\s?\d{2,3},\d{3})?)", re.I)
TAG_RE = re.compile(r"<[^>]+>")


def clean_text(raw: str | None) -> str:
    if not raw:
        return ""
    return re.sub(r"\s+", " ", html.unescape(TAG_RE.sub(" ", raw))).strip()


def http_get_raw(
    url: str,
    accept: str = "application/json",
    timeout: int = 8,
    retries: int = 2,
    max_bytes: int = 25_000_000,
) -> tuple[int, str, str]:
    """Return (status_code, final_url, body_text) with bounded retry on 429/503."""
    delay = 0.75
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": accept})
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as resp:
                data = resp.read(max_bytes).decode("utf-8", "ignore")
                return resp.status, resp.geturl(), data
        except urllib.error.HTTPError as exc:
            if exc.code in (429, 502, 503, 504) and attempt < retries:
                retry_after = exc.headers.get("Retry-After") if exc.headers else None
                wait = min(float(retry_after), 4.0) if (retry_after and retry_after.isdigit()) else delay
                time.sleep(wait)
                delay *= 2
                continue
            return exc.code, getattr(exc, "url", url), ""
        except Exception:
            if attempt < retries:
                time.sleep(delay)
                delay *= 2
                continue
            return -1, url, ""
    return -1, url, ""


def http_get_json(url: str, timeout: int = 12) -> tuple[int, Any]:
    st, _, raw = http_get_raw(url, accept="application/json", timeout=timeout, retries=2, max_bytes=25_000_000)
    if st != 200 or not raw:
        return st, None
    try:
        return st, json.loads(raw)
    except Exception:
        return -2, None


def normalize_domain(domain: str) -> str:
    host = re.sub(r"^https?://", "", domain.strip().lower()).split("/")[0]
    return re.sub(r"^www\.", "", host)


def candidate_slugs(norm_domain: str) -> list[str]:
    base = norm_domain.split(".")[0]
    compact = re.sub(r"[^a-z0-9]", "", base)
    variants = [base, compact]
    for suffix in ("hq", "app", "io", "ai", "inc"):
        if base.endswith(suffix) and len(base) > len(suffix) + 2:
            variants.append(base[: -len(suffix)])
    return list(dict.fromkeys(s for s in variants if s and len(s) >= 2))


def extract_signals(title: str, body: str) -> tuple[list[str], bool, str]:
    haystack = f"{title} {body}"
    signals = [name for name, pat in SIGNAL_PATTERNS.items() if pat.search(haystack)]
    is_exec = bool(EXEC_RE.search(title))
    sal_match = SALARY_RE.search(haystack)
    salary = sal_match.group(1) if sal_match else ""
    return signals, is_exec, salary


def fetch_greenhouse(slug: str) -> tuple[int, list[dict[str, Any]]]:
    st, data = http_get_json(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true")
    if st != 200 or not isinstance(data, dict):
        return st, []
    jobs = data.get("jobs") or []
    out = []
    for j in jobs:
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
    return st, out


def fetch_ashby(slug: str) -> tuple[int, list[dict[str, Any]]]:
    st, data = http_get_json(f"https://api.ashbyhq.com/posting-api/job-board/{slug}?includeCompensation=true")
    if st != 200 or not isinstance(data, dict):
        return st, []
    jobs = data.get("jobs") or []
    out = []
    for j in jobs:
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
    return st, out


def fetch_lever(slug: str) -> tuple[int, list[dict[str, Any]]]:
    st, data = http_get_json(f"https://api.lever.co/v0/postings/{slug}?mode=json")
    if st != 200 or not isinstance(data, list):
        return st, []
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
    return st, out


def fetch_workable(slug: str) -> tuple[int, list[dict[str, Any]]]:
    st, data = http_get_json(f"https://apply.workable.com/api/v1/widget/accounts/{slug}")
    if st != 200 or not isinstance(data, dict):
        return st, []
    out = []
    for j in data.get("jobs") or []:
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
    return st, out


def fetch_smartrecruiters(slug: str) -> tuple[int, list[dict[str, Any]]]:
    st, data = http_get_json(f"https://api.smartrecruiters.com/v1/companies/{slug}/postings?limit=100")
    if st != 200 or not isinstance(data, dict):
        return st, []
    out = []
    for j in data.get("content") or []:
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
    return st, out


ADAPTER_MAP = {
    "greenhouse": fetch_greenhouse,
    "ashby": fetch_ashby,
    "lever": fetch_lever,
    "workable": fetch_workable,
    "smartrecruiters": fetch_smartrecruiters,
}


def scan_career_pages(norm_domain: str) -> list[tuple[str, str]]:
    """Inspect /careers and /jobs HTML/redirects for canonical ATS embed links."""
    found: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for path in ("/careers", "/jobs"):
        st, final_url, body = http_get_raw(
            f"https://{norm_domain}{path}", accept="text/html,*/*;q=0.8", timeout=6, retries=0, max_bytes=500_000
        )
        if st == -1 and path == "/careers":
            # Dead DNS / unreachable domain: skip /jobs to avoid wasting time
            break
        blob = f"{final_url} {body}"
        for ats_name, pat in CAREER_ATS_PATTERNS:
            for match in pat.finditer(blob):
                slug = match.group(1).strip().rstrip("/").lower()
                if slug and slug not in IGNORED_SLUGS and (ats_name, slug) not in seen:
                    seen.add((ats_name, slug))
                    found.append((ats_name, slug))
        if found:
            break
    return found


def discover_and_fetch(domain: str, cached_entry: dict[str, Any] | None = None) -> dict[str, Any]:
    norm = normalize_domain(domain)

    # 1. Fast path: reuse cached (ats, slug) from prior snapshot (~80% fewer HTTP calls)
    if cached_entry and cached_entry.get("ats") in ADAPTER_MAP and cached_entry.get("slug"):
        ats_name = cached_entry["ats"]
        slug = cached_entry["slug"]
        st, jobs = ADAPTER_MAP[ats_name](slug)
        if st == 200:
            for j in jobs:
                j["domain"] = norm
            return {"domain": norm, "status": "detected", "discovery_method": "cached", "ats": ats_name, "slug": slug, "jobs": jobs}
        if st in (429, 500, 502, 503, 504, -1):
            return {"domain": norm, "status": "transient_error", "discovery_method": "cached", "ats": ats_name, "slug": slug, "jobs": [], "http_status": st}

    # 2. High-confidence path: scan https://{domain}/careers and /jobs for real ATS embeds
    for ats_name, slug in scan_career_pages(norm):
        st, jobs = ADAPTER_MAP[ats_name](slug)
        if st == 200 and jobs:
            for j in jobs:
                j["domain"] = norm
            return {"domain": norm, "status": "detected", "discovery_method": "careers_html", "ats": ats_name, "slug": slug, "jobs": jobs}

    # 3. Scored slug fallback across top 3 public JSON ATS platforms (prevents 1-job stale collision!)
    best: tuple[int, str, str, list[dict[str, Any]]] | None = None
    transient_hit = False
    for slug in candidate_slugs(norm):
        for ats_name in ("greenhouse", "ashby", "lever"):
            st, jobs = ADAPTER_MAP[ats_name](slug)
            if st in (429, 502, 503, 504):
                transient_hit = True
            if st == 200 and jobs:
                score = len(jobs)
                # Prefer boards whose job URLs reference the target brand/domain
                url_match = any(slug in (j.get("url") or "").lower() for j in jobs[:3])
                if url_match:
                    score += 5
                if best is None or score > best[0]:
                    best = (score, ats_name, slug, jobs)
        if best and best[0] >= 10:
            break

    if best:
        _, ats_name, slug, jobs = best
        for j in jobs:
            j["domain"] = norm
        return {"domain": norm, "status": "detected", "discovery_method": "slug_probe", "ats": ats_name, "slug": slug, "jobs": jobs}

    return {
        "domain": norm,
        "status": "transient_error" if transient_hit else "not_found",
        "discovery_method": "none",
        "ats": None,
        "slug": None,
        "jobs": [],
    }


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
        status = res["status"]
        jobs = res["jobs"]
        prev_entry = prev_state.get("domains", {}).get(domain)
        is_baseline = prev_entry is None
        prev_map = (prev_entry or {}).get("jobs", {})

        # Critical production guard: NEVER emit false CLOSED jobs or wipe state on transient HTTP error!
        if status != "detected":
            company_summaries.append({
                "domain": domain,
                "status": status,
                "discovery_method": res.get("discovery_method", "none"),
                "ats": res.get("ats"),
                "slug": res.get("slug"),
                "is_baseline_run": is_baseline,
                "total_open_roles": len(prev_map),
                "prev_open_roles": len(prev_map),
                "new_roles_count": 0,
                "closed_roles_count": 0,
                "hiring_velocity_pct": 0.0,
                "new_exec_hires": 0,
                "detected_buying_signals": [],
            })
            continue

        curr_map = {j["job_id"]: j for j in jobs}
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
            "status": status,
            "discovery_method": res.get("discovery_method", "slug_probe"),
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
            "transient_errors": sum(1 for r in results if r["status"] == "transient_error"),
            "total_new_or_baseline_jobs": len(new_jobs_flat),
            "total_closed_jobs": len(closed_jobs_flat),
        },
        "companies": company_summaries,
        "new_jobs": new_jobs_flat,
        "closed_jobs": closed_jobs_flat,
    }
    return payload, new_state


def main() -> int:
    parser = argparse.ArgumentParser(description="SignalDelta v1.1: Zero-Proxy Multi-ATS Stateful Hiring-Signal Delta")
    parser.add_argument("--domains", required=True, help="Path to newline-separated domain list")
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
    cached_domains = prev_state.get("domains", {})

    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        results = list(pool.map(lambda d: discover_and_fetch(d, cached_domains.get(normalize_domain(d))), domains))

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
