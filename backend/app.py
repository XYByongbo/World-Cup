from __future__ import annotations

import csv
import json
import math
import os
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
FRONTEND = ROOT / "frontend"
OUTPUTS = ROOT / "outputs"

FIXTURES = DATA / "fixtures_2026_group_stage.csv"
RATINGS = DATA / "team_ratings.csv"
LIVE_JSON = OUTPUTS / "live_snapshot.json"
LIVE_CSV = OUTPUTS / "live_snapshot.csv"

SCOREBOARD_URL = "https://site.api.espn.com/apis/site/v2/sports/soccer/fifa.world/scoreboard"
SYNC_INTERVAL_SECONDS = int(os.environ.get("SYNC_INTERVAL_SECONDS", "60"))

ALIASES = {
    "United States": "USA",
    "United States of America": "USA",
    "Iran": "IR Iran",
    "Ivory Coast": "Cote d'Ivoire",
    "Côte d'Ivoire": "Cote d'Ivoire",
    "Cape Verde": "Cabo Verde",
    "South Korea": "Korea Republic",
    "DR Congo": "Congo DR",
    "Curaçao": "Curacao",
    "Türkiye": "Turkiye",
    "Turkey": "Turkiye",
}

SNAPSHOT_LOCK = threading.Lock()
LATEST_SNAPSHOT: dict[str, object] | None = None
LATEST_SYNC_ERROR = ""


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, rows: list[dict[str, object]], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def normalize_team(name: str) -> str:
    clean = " ".join(name.replace("\u00a0", " ").split())
    return ALIASES.get(clean, clean)


def host_advantage(team: str, venue: str) -> float:
    if team == "Mexico" and any(x in venue for x in ["Mexico City", "Guadalajara", "Monterrey"]):
        return 60.0
    if team == "Canada" and any(x in venue for x in ["Toronto", "Vancouver", "BC Place"]):
        return 60.0
    if team == "USA" and any(
        x in venue
        for x in [
            "Los Angeles",
            "Seattle",
            "New York",
            "New Jersey",
            "Philadelphia",
            "Boston",
            "Houston",
            "Dallas",
            "Miami",
            "Kansas",
            "San Francisco",
        ]
    ):
        return 60.0
    return 0.0


def poisson(mu: float, goals: int) -> float:
    return math.exp(-mu) * (mu**goals) / math.factorial(goals)


def predict_match(fixture: dict[str, str], ratings: dict[str, float]) -> dict[str, object]:
    home = fixture["home"]
    away = fixture["away"]
    venue = fixture["venue"]
    raw_diff = ratings[home] - ratings[away] + host_advantage(home, venue) - host_advantage(away, venue)
    eased = math.copysign(min(abs(raw_diff), 360 + max(0, abs(raw_diff) - 360) * 0.55), raw_diff)
    home_xg = max(0.22, min(3.35, 1.18 * math.exp(eased / 650)))
    away_xg = max(0.22, min(3.35, 1.04 * math.exp(-eased / 650)))

    score_rows = []
    total = 0.0
    for home_goals in range(8):
        for away_goals in range(8):
            probability = poisson(home_xg, home_goals) * poisson(away_xg, away_goals)
            total += probability
            score_rows.append([home_goals, away_goals, probability])

    home_win = 0.0
    draw = 0.0
    away_win = 0.0
    for row in score_rows:
        row[2] /= total
        if row[0] > row[1]:
            home_win += row[2]
        elif row[0] == row[1]:
            draw += row[2]
        else:
            away_win += row[2]

    score_rows.sort(key=lambda row: row[2], reverse=True)
    return {
        "predicted_score": f"{score_rows[0][0]}-{score_rows[0][1]}",
        "home_xg": round(home_xg, 2),
        "away_xg": round(away_xg, 2),
        "home_win_pct": round(home_win * 100, 1),
        "draw_pct": round(draw * 100, 1),
        "away_win_pct": round(away_win * 100, 1),
        "top_scores": [
            {"score": f"{row[0]}-{row[1]}", "probability_pct": round(row[2] * 100, 1)}
            for row in score_rows[:3]
        ],
    }


def fetch_scoreboard(date_et: str) -> dict[str, object]:
    query = urllib.parse.urlencode({"dates": date_et.replace("-", "")})
    request = urllib.request.Request(
        f"{SCOREBOARD_URL}?{query}",
        headers={"User-Agent": "worldcup-prediction-dashboard/1.0"},
    )
    with urllib.request.urlopen(request, timeout=12) as response:
        return json.loads(response.read().decode("utf-8"))


def parse_live_events(fixtures: list[dict[str, str]]) -> tuple[list[dict[str, object]], list[str]]:
    fixture_dates = sorted({fixture["date_et"] for fixture in fixtures})
    today = datetime.now(timezone.utc).date()
    dates = [
        date_text
        for date_text in fixture_dates
        if abs((datetime.strptime(date_text, "%Y-%m-%d").date() - today).days) <= 2
    ] or fixture_dates[:4]

    errors = []
    events = []
    for date_text in dates:
        try:
            payload = fetch_scoreboard(date_text)
        except Exception as exc:
            errors.append(f"{date_text}: {exc}")
            continue
        for event in payload.get("events", []):
            competitions = event.get("competitions") or []
            if not competitions:
                continue
            competitors = competitions[0].get("competitors") or []
            if len(competitors) < 2:
                continue
            status = event.get("status") or {}
            status_type = status.get("type") or {}
            parsed: dict[str, object] = {
                "status": status_type.get("detail") or status_type.get("name") or "",
                "clock": status.get("displayClock") or "",
            }
            for competitor in competitors:
                team = competitor.get("team") or {}
                side = "home" if competitor.get("homeAway") == "home" else "away"
                parsed[side] = normalize_team(str(team.get("displayName") or team.get("name") or ""))
                parsed[f"{side}_score"] = competitor.get("score", "")
            events.append(parsed)
    return events, errors


def build_snapshot() -> dict[str, object]:
    fixtures = read_csv(FIXTURES)
    ratings = {row["team"]: float(row["model_rating"]) for row in read_csv(RATINGS)}
    events, errors = parse_live_events(fixtures)
    by_match = {}
    for event in events:
        home = str(event.get("home", ""))
        away = str(event.get("away", ""))
        if home and away:
            by_match[(home, away)] = event
            by_match[(away, home)] = event

    matches = []
    for fixture in fixtures:
        prediction = predict_match(fixture, ratings)
        event = by_match.get((normalize_team(fixture["home"]), normalize_team(fixture["away"])))
        live = {"matched": False, "status": "", "clock": "", "home_score": "", "away_score": ""}
        if event:
            live = {
                "matched": True,
                "status": event.get("status", ""),
                "clock": event.get("clock", ""),
                "home_score": event.get("home_score", ""),
                "away_score": event.get("away_score", ""),
            }
        matches.append({**fixture, **prediction, "live": live})

    snapshot = {
        "updated_at_utc": now_utc(),
        "sync_interval_seconds": SYNC_INTERVAL_SECONDS,
        "live_event_count": len(events),
        "source_errors": errors,
        "matches": matches,
    }
    write_exports(snapshot)
    return snapshot


def refresh_snapshot() -> dict[str, object]:
    global LATEST_SNAPSHOT, LATEST_SYNC_ERROR
    try:
        snapshot = build_snapshot()
        with SNAPSHOT_LOCK:
            LATEST_SNAPSHOT = snapshot
            LATEST_SYNC_ERROR = ""
        return snapshot
    except Exception as exc:
        with SNAPSHOT_LOCK:
            LATEST_SYNC_ERROR = str(exc)
            if LATEST_SNAPSHOT is not None:
                LATEST_SNAPSHOT["last_sync_error"] = str(exc)
                return LATEST_SNAPSHOT
        raise


def current_snapshot() -> dict[str, object]:
    with SNAPSHOT_LOCK:
        if LATEST_SNAPSHOT is not None:
            snapshot = dict(LATEST_SNAPSHOT)
            if LATEST_SYNC_ERROR:
                snapshot["last_sync_error"] = LATEST_SYNC_ERROR
            return snapshot
    return refresh_snapshot()


def sync_loop() -> None:
    while True:
        refresh_snapshot()
        time.sleep(SYNC_INTERVAL_SECONDS)


def write_exports(snapshot: dict[str, object]) -> None:
    OUTPUTS.mkdir(parents=True, exist_ok=True)
    LIVE_JSON.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")
    fields = [
        "match_no",
        "date_et",
        "time_et",
        "group",
        "home",
        "away",
        "venue",
        "predicted_score",
        "home_xg",
        "away_xg",
        "home_win_pct",
        "draw_pct",
        "away_win_pct",
        "top_scores",
        "live_matched",
        "live_status",
        "live_clock",
        "live_home_score",
        "live_away_score",
    ]
    rows = []
    for match in snapshot["matches"]:
        live = match["live"]
        rows.append(
            {
                **{field: match.get(field, "") for field in fields if not field.startswith("live_")},
                "top_scores": "|".join(
                    f"{item['score']}:{item['probability_pct']}%" for item in match["top_scores"]
                ),
                "live_matched": live["matched"],
                "live_status": live["status"],
                "live_clock": live["clock"],
                "live_home_score": live["home_score"],
                "live_away_score": live["away_score"],
            }
        )
    write_csv(LIVE_CSV, rows, fields)


def send_json(handler: BaseHTTPRequestHandler, payload: object, status: int = 200) -> None:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def send_file(handler: BaseHTTPRequestHandler, path: Path, content_type: str) -> None:
    body = path.read_bytes()
    handler.send_response(200)
    handler.send_header("Content-Type", content_type)
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


class AppHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.path.startswith("/api/refresh"):
            try:
                send_json(self, refresh_snapshot())
            except Exception as exc:
                send_json(self, {"error": str(exc)}, 500)
            return
        if self.path.startswith("/api/snapshot"):
            try:
                send_json(self, current_snapshot())
            except Exception as exc:
                send_json(self, {"error": str(exc)}, 500)
            return
        if self.path in ["/", "/index.html"]:
            send_file(self, FRONTEND / "index.html", "text/html; charset=utf-8")
            return
        if self.path == "/app.js":
            send_file(self, FRONTEND / "app.js", "application/javascript; charset=utf-8")
            return
        if self.path == "/styles.css":
            send_file(self, FRONTEND / "styles.css", "text/css; charset=utf-8")
            return
        send_json(self, {"error": "Not found"}, 404)

    def log_message(self, fmt: str, *args: object) -> None:
        return


def main() -> None:
    port = 8765
    refresh_snapshot()
    thread = threading.Thread(target=sync_loop, daemon=True)
    thread.start()
    server = ThreadingHTTPServer(("127.0.0.1", port), AppHandler)
    print(f"Dashboard running at http://127.0.0.1:{port}")
    print(f"Background sync interval: {SYNC_INTERVAL_SECONDS}s")
    server.serve_forever()


if __name__ == "__main__":
    main()
