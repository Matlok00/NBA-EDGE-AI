import datetime as dt
from nba_edge_ai import connectors as cx, slate


def _rows(team, names, n=30):
    rows = []
    for pid, name in names:
        for i in range(n):
            d = dt.date(2026, 12, 19) - dt.timedelta(days=i * 2)
            rows.append({"player_id": pid, "player": name, "team": team, "date": d.isoformat(), "matchup": "",
                         "min": 33 + (i % 3), "pts": 22 + (i % 5), "reb": 7, "ast": 4 + (i % 2),
                         "fg3m": 2, "fga": 17, "fta": 5})
    return rows


SCHED = {"events": [{"id": "1", "date": "2026-12-21T01:00Z", "status": {"type": {"state": "pre"}},
                     "competitions": [{"competitors": [
                         {"homeAway": "home", "team": {"abbreviation": "GS", "displayName": "Golden State Warriors"}},
                         {"homeAway": "away", "team": {"abbreviation": "LAL", "displayName": "Los Angeles Lakers"}}]}]}]}
INJ = {"injuries": [{"displayName": "Los Angeles Lakers", "injuries": [
    {"status": "Questionable", "athlete": {"displayName": "Star Two", "team": {"abbreviation": "LAL"}}, "shortComment": "ankle"}]}]}


def _fake(monkeypatch, with_logs=True):
    ok = lambda data: {"status": "OK", "fetched_at": "t", "data": data, "error": None}
    rows = _rows("GSW", [(1, "Star One")]) + _rows("LAL", [(2, "Star Two"), (3, "Star Three")]) if with_logs else []
    monkeypatch.setattr(cx, "get_schedule", lambda d, f=False: ok(cx.parse_schedule(SCHED)))
    monkeypatch.setattr(cx, "get_injuries", lambda f=False: ok(cx.parse_injuries(INJ)))
    monkeypatch.setattr(cx, "get_player_logs", lambda s, f=False: ok(rows))
    monkeypatch.setattr(cx, "get_team_ratings", lambda s, f=False: ok({"GSW": {"pace": 100.1, "off_rating": 115.0, "def_rating": 114.0}}))


def test_parse_schedule_maps_abbreviations():
    g = cx.parse_schedule(SCHED)[0]
    assert g["home"]["abbr"] == "GSW" and g["away"]["abbr"] == "LAL"


def test_season_for():
    assert cx.season_for(dt.date(2026, 12, 20)) == "2026-27"
    assert cx.season_for(dt.date(2027, 3, 1)) == "2026-27"


def test_questionable_player_excluded_and_unavailable_data_labelled(monkeypatch):
    _fake(monkeypatch)
    text = slate.build_connector_data(dt.date(2026, 12, 20))
    assert "Star Two" in text and "WYKLUCZONY" in text
    assert "- Star Two (LAL)" not in text            # excluded from shortlist
    assert "- Star One (GSW)" in text and "Star Three (LAL)" in text
    assert "MARKET LINE UNAVAILABLE" in text and "BRAK DANYCH" in text
    assert "back-to-back" not in text.lower() or "BACK-TO-BACK" in text


def test_manual_line_marks_verified_with_hit_rates(monkeypatch):
    _fake(monkeypatch)
    text = slate.build_connector_data(dt.date(2026, 12, 20), "Star One PTS 20,5")
    assert "VERIFIED MARKET LINE" in text and "edge" in text


def test_no_logs_means_brak_danych(monkeypatch):
    _fake(monkeypatch, with_logs=False)
    text = slate.build_connector_data(dt.date(2026, 12, 20))
    assert "brak logów zawodników" in text


def test_schedule_failure_blocks_assumptions(monkeypatch):
    bad = {"status": "BŁĄD", "fetched_at": None, "data": None, "error": "403"}
    monkeypatch.setattr(cx, "get_schedule", lambda d, f=False: bad)
    for n in ("get_injuries", "get_player_logs", "get_team_ratings"):
        monkeypatch.setattr(cx, n, lambda *a, **k: bad)
    text = slate.build_connector_data(dt.date(2026, 12, 20))
    assert "BRAK TERMINARZA" in text


def test_parse_manual_lines():
    d = slate.parse_manual_lines("Nikola Jokić PTS 25.5\nbad row\nLuka Doncic 3PM 3,5")
    assert d[("nikola jokic", "PTS")] == 25.5 and d[("luka doncic", "3PM")] == 3.5
