import datetime as dt
from nba_edge_ai import analytics as a


def make_games(n=40, pts=24, minutes=34, reb=5, ast=6, fg3m=2, start=dt.date(2026, 12, 1)):
    games = []
    for i in range(n):
        d = start - dt.timedelta(days=i * 2)
        wiggle = (i % 5) - 2  # deterministic -2..2
        games.append({"date": d.isoformat(), "min": minutes + (i % 3) - 1,
                      "pts": pts + wiggle, "reb": reb, "ast": ast + (i % 2), "fg3m": fg3m + (i % 3 == 0)})
    return games


def test_pra_is_sum():
    g = {"pts": 10, "reb": 5, "ast": 3, "fg3m": 1}
    assert a.market_value(g, "PRA") == 18


def test_dnp_excluded_from_role_games():
    games = make_games(20)
    games.append({"date": "2026-12-02", "min": 3, "pts": 0, "reb": 0, "ast": 0, "fg3m": 0})
    assert len(a.role_games(games)) == 20


def test_minutes_profile_and_range():
    p = a.minutes_profile(make_games())
    assert 32 <= p["projected"] <= 36
    assert p["range"][0] < p["projected"] < p["range"][1]
    assert p["stability"] in ("HIGH", "MODERATE", "LOW")


def test_projection_near_mean():
    r = a.baseline_projection(make_games(), "PTS")
    assert 22 <= r["projection"] <= 26
    assert "ANALYST ESTIMATE" in r["label"]


def test_hit_rate_exact_line_and_small_sample():
    games = make_games(40)
    hr = a.hit_rates(games, "PTS", 24.5)
    assert hr["season"]["n"] == 40 and 0 <= hr["season"]["over"] <= 40
    assert a.hit_rates(make_games(6), "PTS", 24.5)["small_sample"] is True


def test_line_ceiling_below_projection():
    games = make_games(40)
    proj = a.baseline_projection(games, "PTS")["projection"]
    c = a.line_ceiling(games, "PTS", proj)
    assert c is not None and c < proj


def test_no_data_is_reported_not_invented():
    r = a.candidate_report(make_games(3), "PTS")
    assert r["status"] == "BRAK DANYCH"
    assert a.line_ceiling(make_games(5), "PTS", 20.0) is None


def test_line_status_without_line():
    r = a.candidate_report(make_games(), "AST")
    assert r["market_line"]["status"] == "MARKET LINE UNAVAILABLE"
    assert "edge_vs_line" not in r


def test_line_given_adds_edge_and_hit_rates():
    r = a.candidate_report(make_games(), "PTS", 20.5)
    assert r["edge_vs_line"] > 0 and r["hit_rates"]["line"] == 20.5
