"""Deterministic analytics for player props.

All numbers shown to the LLM are computed here, never by the LLM.
Games are dicts: date (YYYY-MM-DD), min, pts, reb, ast, fg3m, fga, fta.
Every projection is an ANALYST ESTIMATE (heuristic, not a backtested model).
"""
from __future__ import annotations

from statistics import mean, median, pstdev
from typing import Any

MARKETS = ("PTS", "REB", "AST", "3PM", "PRA")
MIN_SAMPLE = 10          # below this, hit rates are flagged as small sample
MIN_MINUTES_FOR_ROLE = 12  # games below this are treated as injury/garbage-time outliers


def market_value(game: dict[str, Any], market: str) -> float:
    if market == "PTS":
        return float(game["pts"])
    if market == "REB":
        return float(game["reb"])
    if market == "AST":
        return float(game["ast"])
    if market == "3PM":
        return float(game["fg3m"])
    if market == "PRA":
        return float(game["pts"]) + float(game["reb"]) + float(game["ast"])
    raise ValueError(f"Unsupported market: {market}")


def _sorted_desc(games: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted((g for g in games if g.get("min") is not None), key=lambda g: g["date"], reverse=True)


def role_games(games: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Games where the player played a real role (excludes DNP / very short outings)."""
    g = _sorted_desc(games)
    return [x for x in g if float(x["min"]) >= MIN_MINUTES_FOR_ROLE]


def _mean(values: list[float]) -> float | None:
    return round(mean(values), 2) if values else None


def window_means(games: list[dict[str, Any]], market: str) -> dict[str, float | None]:
    g = role_games(games)
    vals = [market_value(x, market) for x in g]
    return {
        "season": _mean(vals),
        "L20": _mean(vals[:20]),
        "L10": _mean(vals[:10]),
        "L5": _mean(vals[:5]),
    }


def minutes_profile(games: list[dict[str, Any]]) -> dict[str, Any]:
    g = role_games(games)
    mins = [float(x["min"]) for x in g]
    if len(mins) < 5:
        return {"status": "BRAK DANYCH", "n": len(mins)}
    l10 = mins[:10]
    projected = round(0.5 * mean(l10) + 0.3 * mean(mins[:20]) + 0.2 * mean(mins), 1)
    spread = pstdev(l10) if len(l10) > 1 else 0.0
    cv = spread / mean(l10) if mean(l10) else 1.0
    stability = "HIGH" if cv < 0.12 else "MODERATE" if cv < 0.2 else "LOW"
    return {
        "season": _mean(mins), "L20": _mean(mins[:20]), "L10": _mean(l10), "L5": _mean(mins[:5]),
        "projected": projected,
        "range": (round(max(projected - 1.5 * spread, 0), 1), round(projected + 1.5 * spread, 1)),
        "stability": stability, "n": len(mins),
        "dnp_or_short_games_excluded": len(_sorted_desc(games)) - len(mins),
    }


def baseline_projection(games: list[dict[str, Any]], market: str) -> dict[str, Any]:
    """Per-minute baseline blended across windows (season-heavy, regressed to long-run), times projected minutes."""
    g = role_games(games)
    if len(g) < 5:
        return {"status": "BRAK DANYCH", "n": len(g)}
    mp = minutes_profile(games)

    def per_min(sub: list[dict[str, Any]]) -> float:
        total_min = sum(float(x["min"]) for x in sub)
        return sum(market_value(x, market) for x in sub) / total_min if total_min else 0.0

    pm = 0.5 * per_min(g) + 0.3 * per_min(g[:20]) + 0.2 * per_min(g[:10])
    projection = round(pm * mp["projected"], 2)
    return {
        "projection": projection,
        "per_minute": round(pm, 3),
        "projected_minutes": mp["projected"],
        "label": "ANALYST ESTIMATE (heurystyka, niewalidowana backtestem)",
    }


def hit_rates(games: list[dict[str, Any]], market: str, line: float) -> dict[str, Any]:
    """Exact-line OVER hit rates. Never compare different lines as if identical."""
    g = role_games(games)
    vals = [market_value(x, market) for x in g]

    def rate(sub: list[float]) -> dict[str, Any]:
        n = len(sub)
        over = sum(1 for v in sub if v > line)
        return {"over": over, "n": n, "pct": round(100 * over / n, 1) if n else None}

    return {
        "line": line,
        "L5": rate(vals[:5]), "L10": rate(vals[:10]), "L20": rate(vals[:20]), "season": rate(vals),
        "small_sample": len(vals) < MIN_SAMPLE,
    }


def stability(games: list[dict[str, Any]], market: str) -> dict[str, Any]:
    vals = [market_value(x, market) for x in role_games(games)][:20]
    if len(vals) < 8:
        return {"level": "BRAK DANYCH", "n": len(vals)}
    m, sd = mean(vals), pstdev(vals)
    cv = sd / m if m else 9.9
    # thresholds are heuristic and differ by market (3PM/AST are inherently noisier)
    hi, mo = (0.30, 0.50) if market in ("PTS", "PRA", "REB") else (0.45, 0.70)
    level = "HIGH" if cv < hi else "MODERATE" if cv < mo else "LOW"
    return {"level": level, "std": round(sd, 2), "cv": round(cv, 2), "median": round(median(vals), 2), "n": len(vals)}


def line_ceiling(games: list[dict[str, Any]], market: str, projection: float | None,
                 min_rate: float = 55.0) -> float | None:
    """Highest x.5 line where projection exceeds the line AND the exact-line over rate
    is >= min_rate both over the season and L20. None if no line qualifies."""
    if projection is None:
        return None
    g = role_games(games)
    vals = [market_value(x, market) for x in g]
    if len(vals) < MIN_SAMPLE:
        return None
    best = None
    line = 0.5
    top = max(vals) + 1
    while line <= top:
        if line < projection:
            s = 100 * sum(v > line for v in vals) / len(vals)
            l20 = vals[:20]
            r20 = 100 * sum(v > line for v in l20) / len(l20)
            if s >= min_rate and r20 >= min_rate:
                best = line
        line += 1.0
    return best


def candidate_report(games: list[dict[str, Any]], market: str, line: float | None = None) -> dict[str, Any]:
    base = baseline_projection(games, market)
    if base.get("status") == "BRAK DANYCH":
        return {"market": market, "status": "BRAK DANYCH", "n": base["n"]}
    proj = base["projection"]
    report: dict[str, Any] = {
        "market": market,
        "means": window_means(games, market),
        "baseline": base,
        "stability": stability(games, market),
        "ceiling_line": line_ceiling(games, market, proj),
    }
    if line is not None:
        hr = hit_rates(games, market, line)
        report["market_line"] = {"value": line, "status": "VERIFIED MARKET LINE (podana przez użytkownika)"}
        report["hit_rates"] = hr
        report["edge_vs_line"] = round(proj - line, 2)
    else:
        report["market_line"] = {"value": None, "status": "MARKET LINE UNAVAILABLE"}
    return report
