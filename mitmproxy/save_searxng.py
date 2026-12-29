"""
save_searxng.py
Mitmproxy addon that intercepts and saves all SearXNG traffic
(requests, responses, metadata) to generated/searxng/.

Mirrors the structure of save_json.py but tailored for SearXNG's
search API endpoints and HTML interface.
"""

import json
import shutil
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from mitmproxy import http

OUTPUT_DIR = Path(__file__).parent / "generated" / "searxng"

# Wipe previous session on each start for clean logging
shutil.rmtree(OUTPUT_DIR, ignore_errors=True)
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


def safe_json_loads(text: str | None):
    """Safely load JSON string, returning None if invalid."""
    if not text:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return None


def save_file(file_path: Path, content: str, mode="w"):
    """Generic file saver with parent directory creation."""
    if not content:
        return
    file_path.parent.mkdir(parents=True, exist_ok=True)
    with open(file_path, mode, encoding="utf-8") as f:
        f.write(content)


def save_json_file(file_path: Path, data: dict | list | None):
    """Save data to a formatted JSON file."""
    if data is None:
        return
    save_file(file_path, json.dumps(data, indent=2, ensure_ascii=False))


def parse_search_query(url_str: str) -> dict:
    """Extract query parameters from a SearXNG search URL."""
    parsed = urlparse(url_str)
    params = parse_qs(parsed.query)
    return {
        "query": params.get("q", [""])[0],
        "format": params.get("format", ["html"])[0],
        "engines": params.get("engines", []),
        "language": params.get("language", ["all"])[0],
        "pageno": params.get("pageno", ["1"])[0],
        "safesearch": params.get("safesearch", ["0"])[0],
        "categories": params.get("categories", []),
        "time_range": params.get("time_range", [""])[0],
    }


def parse_json_results(resp_data: dict) -> dict:
    """
    Parse SearXNG JSON API response into a structured summary.
    Returns: {query, number_of_results, results_summary, engine_stats}
    """
    summary = {
        "query": resp_data.get("query", ""),
        "number_of_results": resp_data.get("number_of_results", 0),
        "results_count": len(resp_data.get("results", [])),
        "infoboxes_count": len(resp_data.get("infoboxes", [])),
        "answers_count": len(resp_data.get("answers", [])),
        "corrections_count": len(resp_data.get("corrections", [])),
        "suggestions_count": len(resp_data.get("suggestions", [])),
    }

    # Per-result summary (title + url only, no full content)
    results_summary = []
    for r in resp_data.get("results", [])[:20]:  # Cap at 20 for readability
        results_summary.append(
            {
                "title": r.get("title", ""),
                "url": r.get("url", ""),
                "engine": r.get("engine", ""),
                "score": r.get("score"),
                "category": r.get("category", ""),
            }
        )
    summary["results"] = results_summary

    # Engine-level stats
    engine_stats = {}
    for r in resp_data.get("results", []):
        eng = r.get("engine", "unknown")
        if eng not in engine_stats:
            engine_stats[eng] = {"count": 0, "scores": []}
        engine_stats[eng]["count"] += 1
        if r.get("score") is not None:
            engine_stats[eng]["scores"].append(r["score"])

    # Average score per engine
    for eng in engine_stats:
        scores = engine_stats[eng]["scores"]
        engine_stats[eng]["avg_score"] = (
            round(sum(scores) / len(scores), 4) if scores else None
        )
        del engine_stats[eng]["scores"]

    summary["engine_stats"] = engine_stats
    return summary


def process_search_api(flow: http.HTTPFlow, req_dir: Path):
    """
    Handle /search?format=json requests specifically.
    Saves parsed query, raw response, structured summary, and engine stats.
    """
    # --- Request side ---
    req_body_str = flow.request.get_text() if flow.request.content else None
    req_data = safe_json_loads(req_body_str)

    if req_data:
        save_json_file(req_dir / "request_body" / "raw.json", req_data)
    elif req_body_str:
        save_file(req_dir / "request_body" / "raw.txt", req_body_str)

    # Parse URL query params
    query_info = parse_search_query(str(flow.request.url))
    save_json_file(req_dir / "request_body" / "query_params.json", query_info)

    # --- Response side ---
    resp_body_str = flow.response.get_text() if flow.response.content else None
    resp_dir = req_dir / "response_body"
    resp_dir.mkdir(parents=True, exist_ok=True)

    if not resp_body_str:
        return

    resp_data = safe_json_loads(resp_body_str)

    # Always save raw response
    if resp_data is not None:
        save_json_file(resp_dir / "raw.json", resp_data)
    else:
        save_file(resp_dir / "raw.html", resp_body_str)

    # If JSON, also save structured analysis
    if resp_data is not None:
        summary = parse_json_results(resp_data)
        save_json_file(resp_dir / "summary.json", summary)

        # Save individual sections
        if resp_data.get("results"):
            save_json_file(resp_dir / "results.json", resp_data["results"])
        if resp_data.get("infoboxes"):
            save_json_file(resp_dir / "infoboxes.json", resp_data["infoboxes"])
        if resp_data.get("answers"):
            save_json_file(resp_dir / "answers.json", resp_data["answers"])
        if resp_data.get("corrections"):
            save_json_file(resp_dir / "corrections.json", resp_data["corrections"])
        if resp_data.get("suggestions"):
            save_json_file(resp_dir / "suggestions.json", resp_data["suggestions"])
        if resp_data.get("unresponsive_engines"):
            save_json_file(
                resp_dir / "unresponsive_engines.json",
                resp_data["unresponsive_engines"],
            )


def response(flow: http.HTTPFlow) -> None:
    """
    Main entry point — called for every completed HTTP flow.
    Filters to only SearXNG-relevant paths and dispatches accordingly.
    """
    if flow.response is None:
        return

    path = flow.request.path
    # Only intercept SearXNG search endpoints
    if "/search" not in path and "/info" not in path:
        return

    ts = datetime.fromtimestamp(flow.timestamp_start)
    dir_name = ts.strftime("%Y%m%d_%H%M%S_%f")
    req_dir = OUTPUT_DIR / "lines" / dir_name
    req_dir.mkdir(parents=True, exist_ok=True)

    # Compute duration
    duration_ms = None
    if hasattr(flow.response, "timestamp_end") and flow.response.timestamp_end:
        duration_ms = round(
            (flow.response.timestamp_end - flow.timestamp_start) * 1000, 2
        )

    # Metadata
    meta_data = {
        "timestamp": flow.timestamp_start,
        "iso_timestamp": ts.isoformat(),
        "method": flow.request.method,
        "path": flow.request.path,
        "url": str(flow.request.url),
        "response_status": flow.response.status_code,
        "duration_ms": duration_ms,
        "content_type": flow.response.headers.get("Content-Type", "unknown"),
        "content_length": flow.response.headers.get("Content-Length"),
        "client_host": flow.client_conn.address[0]
        if flow.client_conn.address
        else None,
        "server_host": flow.server_conn.address[0]
        if flow.server_conn and flow.server_conn.address
        else None,
    }
    save_json_file(req_dir / "metadata.json", meta_data)
    save_json_file(req_dir / "request_headers.json", dict(flow.request.headers))
    save_json_file(req_dir / "response_headers.json", dict(flow.response.headers))

    # Dispatch based on format
    is_json = "format=json" in flow.request.url or flow.response.headers.get(
        "Content-Type", ""
    ).startswith("application/json")

    if is_json and "/search" in path:
        process_search_api(flow, req_dir)
        print(f"✅ [SearXNG JSON] Saved: {req_dir.relative_to(OUTPUT_DIR)}")
    else:
        # HTML page or other endpoint — save raw
        resp_body_str = flow.response.get_text() if flow.response.content else None
        resp_dir = req_dir / "response_body"
        resp_dir.mkdir(parents=True, exist_ok=True)
        if resp_body_str:
            ext = "json" if is_json else "html"
            save_file(resp_dir / f"raw.{ext}", resp_body_str)
        print(
            f"✅ [SearXNG {('JSON' if is_json else 'HTML')}] Saved: {req_dir.relative_to(OUTPUT_DIR)}"
        )
