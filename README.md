# EV Planner Pro + AI Assistant

Full-stack web app that checks whether an electric car can complete a trip, plans its charging stops, and answers EV questions through a locally hosted LLM.

## Features

- **Vehicle database**: real specs for 12 EV models (battery, consumption, range, DC charging power, 10–80 % charge time)
- **Route planning**: real road route from the **OSRM** routing service, distances computed with the Haversine formula
- **Charging-stop simulation**: places 10 charging stations along the route, then picks the furthest reachable station at each step (90 % usable-range margin) and reports whether the trip is possible, the number of stops, and total charging time
- **Station maintenance mode**: mark stations as out of service and re-run the plan to see if the trip still works
- **AI assistant**: Arabic/English chat about EVs and trips, powered by a local **Llama 3.1 8B** model through an OpenAI-compatible API; it detects the car you mention and uses its specs in the answer
- Interactive map front end (HTML/JS) served by **Flask**

## Run

```bash
pip install -r requirements.txt
# optional, for the assistant: run a local OpenAI-compatible server (e.g. Jan / LM Studio)
export LLM_BASE_URL=http://127.0.0.1:1337/v1
export LLM_API_KEY=not-needed
python app.py
```

Then open http://localhost:5050.

## API

| Endpoint | Method | Purpose |
| --- | --- | --- |
| `/` | GET | Web interface |
| `/api/cars` | GET | Vehicle database as JSON |
| `/api/simulate` | POST | Route + charging-stop simulation |
| `/api/chat_request` | POST | AI assistant |

## Tools

Python, Flask, pandas, requests, OSRM, OpenAI-compatible local LLM (Llama 3.1 8B), HTML/CSS/JavaScript
