# CloseLine
Lead scoring and follow-up drafting (FastAPI, SQLite, React).

## Run
    pip install -r requirements.txt
    cp .env.example .env
    uvicorn app.main:app --reload --env-file .env
Open http://localhost:8000 (the page needs internet to load React and Tailwind).

## Notes
- Scoring is rule-based: fit 40, intent 60. Hot 75+, Warm 45-74, Cold below 45.
- Hot leads added after startup are drafted automatically in the background.
- Sending is simulated. Lead data is synthetic.
- No authentication: local demo only.
