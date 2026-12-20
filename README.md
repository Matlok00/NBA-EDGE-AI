# NBA EDGE AI

Independent NBA Player Props analysis chat with persistent memory and a controlled learning pipeline.

## Scope
- Conversational NBA Player Props analyst.
- Persistent history of analyses, recommendations, rejected candidates, user picks, results and learning observations.
- Analysis order: matchup → roster/injuries → minutes → opportunities → statistics → value.
- Markets: PTS, REB, AST, 3PM and PRA.
- Explicit source-quality labels and `BRAK DANYCH` when data is unavailable.

## Current implementation
- Master Prompt 7.0 (`nba_edge_ai/prompts/master_prompt_7.txt`) is the system prompt; the sidebar button "Pełna analiza kolejki" sends its start command.
- Connector data is injected into the prompt via `chat(messages, connector_data=...)`; with no connector the model must answer `BRAK DANYCH`.
- Streamlit chat interface.
- SQLite schema for conversations, messages, full analysis events, analyses, candidates, picks, results, source snapshots, learning observations and model runs.
- Ollama-compatible local LLM adapter.
- Basic retrieval from structured historical analyses.

## Not implemented yet
Automated NBA data connectors, validated numeric projection models, automatic result settlement, automated learning/retraining and production deployment. The app must not claim to have current NBA data until a verified connector supplies it.

## Run locally
Python 3.11+ recommended.

```bash
python -m venv .venv
# activate the environment
pip install -r requirements.txt
streamlit run app.py
```

## Local language model
The current adapter connects to Ollama. Install Ollama on a computer, pull a model (for example `ollama pull qwen2.5:7b`) and start the service.

Environment variables:
- `NBA_EDGE_OLLAMA_URL` — default `http://localhost:11434`
- `NBA_EDGE_OLLAMA_MODEL` — default `qwen2.5:7b`
- `NBA_EDGE_DB_PATH` — default `data/nba_edge_ai.sqlite3`

A hosted Streamlit deployment cannot reach Ollama running only on a private computer at localhost. A reachable hosted backend/model endpoint is required before public deployment.

## Data integrity and learning policy
- Store source provenance and timestamps.
- Never invent injuries, lineups, minutes, statistics, betting lines, odds or results.
- Keep pre-game forecasts immutable; corrections are appended as new versions.
- Treat learning observations as hypotheses until validated.
- Validate model changes on chronological out-of-sample data against a baseline.
- The LLM explains and retrieves; numeric projections must come from validated statistical models.

## Roadmap
1. Improve memory retrieval across complete conversation and event history.
2. Add verified schedule, box-score and player-stat connectors.
3. Build structured analysis and candidate/pick capture.
4. Add post-game grading for PTS/REB/AST/3PM/PRA.
5. Add backtesting, calibration and controlled model registry.
6. Deploy a phone-friendly web interface with a reachable backend.
