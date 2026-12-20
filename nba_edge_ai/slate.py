"""Builds the DANE Z KONEKTORÓW block for the LLM: schedule, injuries, team context, and a
deterministic shortlist of player/market candidates computed from real game logs."""
from __future__ import annotations

import datetime as dt
import re
import unicodedata
from collections import defaultdict
from typing import Any

from . import analytics as an
from . import connectors as cx

LEVEL_SCORE = {"HIGH": 2.0, "MODERATE": 1.0, "LOW": 0.0, "BRAK DANYCH": 0.0}
LINE_RE = re.compile(r"^\s*(?P<player>.+?)\s+(?P<market>PTS|REB|AST|3PM|PRA)\s+(?P<line>\d+(?:[.,]\d+)?)\s*$", re.I)


def norm_name(name: str) -> str:
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z ]", "", s).replace(" jr", "").replace(" sr", "").strip()


def parse_manual_lines(text: str) -> dict[tuple[str, str], float]:
    """Lines typed by the user, one per row: 'Nikola Jokic PTS 25.5'. Only these count as verified lines."""
    lines: dict[tuple[str, str], float] = {}
    for row in (text or "").splitlines():
        m = LINE_RE.match(row)
        if m:
            lines[(norm_name(m["player"]), m["market"].upper())] = float(m["line"].replace(",", "."))
    return lines


def group_logs(rows: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    by_player: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        by_player[r["player_id"]].append(r)
    return by_player


def rest_info(rows: list[dict[str, Any]], team: str, target: dt.date) -> dict[str, Any]:
    dates = sorted({r["date"] for r in rows if r["team"] == team and r["date"] < target.isoformat()}, reverse=True)
    if not dates:
        return {"rest_days": None, "back_to_back": None}
    days = (target - dt.date.fromisoformat(dates[0])).days - 1
    return {"rest_days": days, "back_to_back": days == 0}


def shortlist_candidates(team_rows: list[dict[str, Any]], excluded: set[str], manual: dict[tuple[str, str], float],
                         per_team: int = 4) -> list[dict[str, Any]]:
    """Top rotation players of a team (by L10 minutes), scored deterministically (heuristic)."""
    players = group_logs(team_rows)
    ranked = []
    for games in players.values():
        mp = an.minutes_profile(games)
        if mp.get("status") == "BRAK DANYCH" or mp["L10"] < 20:
            continue
        ranked.append((mp["L10"], games, mp))
    ranked.sort(key=lambda x: x[0], reverse=True)
    out = []
    for _, games, mp in ranked[:8]:
        name = games[0]["player"]
        if norm_name(name) in excluded:
            continue
        for market in an.MARKETS:
            rep = an.candidate_report(games, market, manual.get((norm_name(name), market)))
            if rep.get("status") == "BRAK DANYCH":
                continue
            proj, ceil = rep["baseline"]["projection"], rep["ceiling_line"]
            if ceil is None or proj <= 0:
                continue
            score = (ceil / proj) + LEVEL_SCORE[rep["stability"]["level"]] * 0.25 + LEVEL_SCORE[mp["stability"]] * 0.2
            out.append({"player": name, "team": games[0]["team"], "minutes": mp, "report": rep, "score": round(score, 3)})
    out.sort(key=lambda c: c["score"], reverse=True)
    # at most 2 markets per player so the shortlist is not one player repeated
    seen: dict[str, int] = defaultdict(int)
    final = []
    for c in out:
        if seen[c["player"]] < 2:
            seen[c["player"]] += 1
            final.append(c)
    return final[: per_team * 2]


def _fmt_candidate(c: dict[str, Any]) -> str:
    r, mp = c["report"], c["minutes"]
    m = r["means"]
    s = (f"- {c['player']} ({c['team']}) {r['market']} | proj {r['baseline']['projection']} [ANALYST ESTIMATE] "
         f"| sezon {m['season']} L20 {m['L20']} L10 {m['L10']} L5 {m['L5']} "
         f"| min {mp['projected']} (zakres {mp['range'][0]}-{mp['range'][1]}, stab. {mp['stability']}) "
         f"| stabilność {r['stability']['level']} (CV {r['stability'].get('cv')}) "
         f"| sufit linii {r['ceiling_line']} | score {c['score']}")
    if r["market_line"]["value"] is not None:
        h = r["hit_rates"]
        s += (f" | LINIA {r['market_line']['value']} [VERIFIED MARKET LINE – wpisana przez użytkownika] "
              f"edge {r['edge_vs_line']:+} | over L5 {h['L5']['over']}/{h['L5']['n']} L10 {h['L10']['over']}/{h['L10']['n']} "
              f"L20 {h['L20']['over']}/{h['L20']['n']} sezon {h['season']['over']}/{h['season']['n']}")
        if h["small_sample"]:
            s += " [MAŁA PRÓBA]"
    else:
        s += " | MARKET LINE UNAVAILABLE"
    return s


def build_connector_data(date: dt.date, manual_lines_text: str = "", force: bool = False,
                         per_team: int = 4) -> str:
    """Returns text for the prompt. Anything that failed is stated explicitly as BRAK DANYCH."""
    season = cx.season_for(date)
    manual = parse_manual_lines(manual_lines_text)
    sched = cx.get_schedule(date, force)
    inj = cx.get_injuries(force)
    logs = cx.get_player_logs(season, force)
    ratings = cx.get_team_ratings(season, force)

    out = [f"DATA ANALIZY: {date.isoformat()} | SEZON: {season}", "STATUS ŹRÓDEŁ:"]
    for name, res, src in (("Terminarz", sched, "ESPN"), ("Kontuzje", inj, "ESPN"),
                           ("Logi zawodników", logs, "nba_api/NBA.com"), ("Pace/ORtg/DRtg", ratings, "nba_api/NBA.com")):
        extra = f" – {res['error']}" if res.get("error") else ""
        out.append(f"- {name} [{src}]: {res['status']} (pobrano: {res.get('fetched_at') or 'nigdy'}){extra}")
    out.append("- Linie bukmacherskie: " + (f"{len(manual)} wpisanych ręcznie przez użytkownika"
                                           if manual else "BRAK DANYCH (nie podano; darmowe źródło niepodłączone)"))
    out.append("- Dane trackingowe (potential assists, rebound chances, indywidualni obrońcy, minuty z rotacji): BRAK DANYCH")

    if sched["status"] not in ("OK", "PRZESTARZAŁE") or not sched["data"]:
        out.append("\nBRAK TERMINARZA – nie wolno zakładać, jakie mecze są dziś rozgrywane.")
        return "\n".join(out)

    games = sched["data"]
    injuries = inj["data"] or []
    excluded = {norm_name(i["player"]) for i in injuries if i["excluded"]}
    rows = logs["data"] or []
    rt = ratings["data"] or {}

    out.append(f"\nMECZE ({len(games)}):")
    candidates: list[dict[str, Any]] = []
    for g in games:
        h, a = g["home"]["abbr"], g["away"]["abbr"]
        out.append(f"\n### {a} @ {h} (start UTC: {g['start_utc']})")
        for t in (a, h):
            r = rt.get(t)
            ri = rest_info(rows, t, date) if rows else {"rest_days": None, "back_to_back": None}
            rating = (f"Pace {r['pace']}, ORtg {r['off_rating']}, DRtg {r['def_rating']}" if r
                      else "Pace/ORtg/DRtg: BRAK DANYCH")
            rest = ("odpoczynek: BRAK DANYCH" if ri["rest_days"] is None
                    else f"dni odpoczynku: {ri['rest_days']}{' (BACK-TO-BACK)' if ri['back_to_back'] else ''}")
            out.append(f"{t}: {rating}; {rest}")
            team_name = g["home" if t == h else "away"]["name"]
            team_inj = [i for i in injuries if i["team"] == team_name or i["team_abbr"] == t]
            for i in team_inj:
                out.append(f"  KONTUZJA {i['player']}: {i['status']}{' → WYKLUCZONY z rekomendacji' if i['excluded'] else ''}"
                           f"{' – ' + i['comment'] if i['comment'] else ''}")
            if rows:
                candidates.extend(shortlist_candidates([x for x in rows if x["team"] == t], excluded, manual, per_team))

    out.append(f"\nSHORTLISTA KANDYDATÓW WYLICZONA KODEM ({len(candidates)} pozycji; ranking heurystyczny, "
               "NIE jest walidowanym modelem; zawodnicy OUT/QUESTIONABLE/DOUBTFUL/DAY-TO-DAY pominięci):")
    if not candidates:
        out.append("BRAK DANYCH – brak logów zawodników, nie można policzyć baseline.")
    for c in sorted(candidates, key=lambda c: c["score"], reverse=True):
        out.append(_fmt_candidate(c))
    out.append("\nUWAGA: matchup indywidualny, kontekst rotacji i injury boost model ma ocenić WYŁĄCZNIE na podstawie "
               "powyższych danych; czego tu nie ma, oznacz BRAK DANYCH.")
    return "\n".join(out)
