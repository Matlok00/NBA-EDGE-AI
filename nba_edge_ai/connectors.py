"""Free data connectors: ESPN (schedule, injuries) and nba_api (player logs, team ratings).

Every fetch returns {"status": "OK"|"BŁĄD", "fetched_at": iso, "data": ..., "error": str|None}
and is cached on disk and recorded in the source_snapshots table (provenance).
Parsing is split from fetching so it can be tested offline.
These endpoints are unofficial and can change or block; failures are reported, never papered over.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import time
from pathlib import Path
from typing import Any, Callable

import requests

from .db import connect

ESPN_BASE = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba"
CACHE_DIR = Path(os.getenv("NBA_EDGE_CACHE_DIR", Path(__file__).resolve().parents[1] / "data" / "cache"))

# ESPN abbreviation -> NBA abbreviation
ESPN_TO_NBA = {"GS": "GSW", "NY": "NYK", "SA": "SAS", "NO": "NOP", "UTAH": "UTA", "WSH": "WAS"}
# statuses that keep a player out of final recommendations until confirmed
EXCLUDE_STATUSES = ("OUT", "DOUBTFUL", "QUESTIONABLE", "DAY-TO-DAY", "GTD")


def season_for(date: dt.date) -> str:
    start = date.year if date.month >= 10 else date.year - 1
    return f"{start}-{str(start + 1)[-2:]}"


def norm_team(abbr: str) -> str:
    return ESPN_TO_NBA.get(abbr.upper(), abbr.upper())


# ---------- cache + provenance ----------

def _cache_path(key: str) -> Path:
    return CACHE_DIR / (key.replace("/", "_").replace(":", "_") + ".json")


def _save_snapshot(source: str, entity: str, key: str, status: str, payload: Any, error: str | None) -> None:
    try:
        with connect() as conn:
            conn.execute(
                "INSERT INTO source_snapshots (source_name, entity_type, entity_key, status, payload, error) "
                "VALUES (?,?,?,?,?,?)",
                (source, entity, key, status, json.dumps(payload, ensure_ascii=False)[:200000] if payload is not None else None, error),
            )
    except Exception:  # provenance must never break a fetch
        pass


def cached_fetch(key: str, source: str, entity: str, ttl_s: int, fn: Callable[[], Any], force: bool = False) -> dict[str, Any]:
    path = _cache_path(key)
    if not force and path.exists() and time.time() - path.stat().st_mtime < ttl_s:
        return json.loads(path.read_text(encoding="utf-8"))
    try:
        data = fn()
        result = {"status": "OK", "fetched_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                  "data": data, "error": None}
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
        _save_snapshot(source, entity, key, "OK", data if entity != "player_logs" else {"rows": len(data)}, None)
        return result
    except Exception as exc:  # network blocked, schema change, rate limit...
        _save_snapshot(source, entity, key, "ERROR", None, str(exc))
        if path.exists():  # stale data is better than none, but must be labelled
            stale = json.loads(path.read_text(encoding="utf-8"))
            stale["status"] = "PRZESTARZAŁE"
            stale["error"] = f"Nie udało się odświeżyć: {exc}"
            return stale
        return {"status": "BŁĄD", "fetched_at": None, "data": None, "error": str(exc)}


# ---------- parsers (pure) ----------

def parse_schedule(payload: dict[str, Any]) -> list[dict[str, Any]]:
    games = []
    for ev in payload.get("events", []):
        comp = (ev.get("competitions") or [{}])[0]
        home = away = None
        for c in comp.get("competitors", []):
            team = c.get("team", {})
            entry = {"abbr": norm_team(team.get("abbreviation", "")), "name": team.get("displayName", "")}
            if c.get("homeAway") == "home":
                home = entry
            else:
                away = entry
        if home and away:
            games.append({"id": ev.get("id"), "start_utc": ev.get("date"), "home": home, "away": away,
                          "state": (ev.get("status", {}).get("type", {}) or {}).get("state")})
    return games


def parse_injuries(payload: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for team in payload.get("injuries", []):
        team_name = team.get("displayName", "")
        for inj in team.get("injuries", []):
            athlete = inj.get("athlete", {}) or {}
            status = (inj.get("status") or "").strip()
            rows.append({
                "team": team_name,
                "team_abbr": norm_team((athlete.get("team", {}) or {}).get("abbreviation", "")) or None,
                "player": athlete.get("displayName", ""),
                "status": status,
                "excluded": status.upper() in EXCLUDE_STATUSES,
                "comment": (inj.get("shortComment") or "")[:240],
            })
    return rows


def parse_player_logs(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for r in rows:
        if r.get("MIN") is None:
            continue
        out.append({
            "player_id": r["PLAYER_ID"], "player": r["PLAYER_NAME"], "team": r["TEAM_ABBREVIATION"],
            "date": str(r["GAME_DATE"])[:10], "matchup": r.get("MATCHUP", ""),
            "min": float(r["MIN"]), "pts": r["PTS"], "reb": r["REB"], "ast": r["AST"],
            "fg3m": r["FG3M"], "fga": r.get("FGA", 0), "fta": r.get("FTA", 0),
        })
    return out


# ---------- fetchers (network) ----------

def get_schedule(date: dt.date, force: bool = False) -> dict[str, Any]:
    def fn() -> list[dict[str, Any]]:
        r = requests.get(f"{ESPN_BASE}/scoreboard", params={"dates": date.strftime("%Y%m%d")}, timeout=20)
        r.raise_for_status()
        return parse_schedule(r.json())
    return cached_fetch(f"schedule_{date}", "espn", "schedule", 30 * 60, fn, force)


def get_injuries(force: bool = False) -> dict[str, Any]:
    def fn() -> list[dict[str, Any]]:
        r = requests.get(f"{ESPN_BASE}/injuries", timeout=20)
        r.raise_for_status()
        return parse_injuries(r.json())
    return cached_fetch("injuries", "espn", "injuries", 15 * 60, fn, force)


def get_player_logs(season: str, force: bool = False) -> dict[str, Any]:
    def fn() -> list[dict[str, Any]]:
        from nba_api.stats.endpoints import leaguegamelog
        df = leaguegamelog.LeagueGameLog(season=season, player_or_team_abbreviation="P", timeout=60).get_data_frames()[0]
        return parse_player_logs(df.to_dict("records"))
    return cached_fetch(f"player_logs_{season}", "nba_api", "player_logs", 6 * 3600, fn, force)


def get_team_ratings(season: str, force: bool = False) -> dict[str, Any]:
    def fn() -> dict[str, Any]:
        from nba_api.stats.endpoints import leaguedashteamstats
        from nba_api.stats.static import teams
        abbr = {t["full_name"]: t["abbreviation"] for t in teams.get_teams()}
        df = leaguedashteamstats.LeagueDashTeamStats(
            season=season, measure_type_detailed_defense="Advanced", timeout=60).get_data_frames()[0]
        return {abbr.get(r["TEAM_NAME"], r["TEAM_NAME"]): {
            "pace": r["PACE"], "off_rating": r["OFF_RATING"], "def_rating": r["DEF_RATING"]}
            for r in df.to_dict("records")}
    return cached_fetch(f"team_ratings_{season}", "nba_api", "team_ratings", 6 * 3600, fn, force)
