# VoyageMind AI — Multi-Agent AI Travel Planner

A full-stack, local-first Multi-Agent AI Travel Planner built with **Python**, **Flask**, **Ollama**, **Pydantic**, **SQLite**, **Chart.js**, and **ReportLab**.

Three genuinely independent AI agents collaborate under a central **Travel Coordinator** (`TravelStateGraph`) to turn your travel preferences and INR budget into a personalized, budget-checked, day-by-day itinerary with downloadable PDF reports.

---

## Architecture Overview

```
User Input (Web UI / REST API)
        │
        ▼
┌────────────────────────────────────────┐
│      Travel Coordinator (StateGraph)   │
│  • Input & schema validation           │
│  • Cross-agent output checks           │
│  • Budget overrun detection & loops    │
│  • Infinite-loop step guardrails       │
│  • SQLite execution logging            │
└───────┬────────────────┬───────────────┘
        │                │
        ▼                ▼
┌───────────────┐  ┌───────────────┐  ┌──────────────────┐
│ Agent 1:      │─▶│ Agent 2:      │─▶│ Agent 3:         │
│ Destination   │  │ Budget        │  │ Itinerary        │
│ Specialist    │  │ Financial     │  │ Planner          │
└───────────────┘  └───────────────┘  └──────────────────┘
        │                │                      │
        └────────────────┴──────────┬───────────┘
                                    ▼
                        Final Travel Report + PDF
```

### Independent Agents
1. **Destination Agent (`agents/destination_agent.py`)**: Recommends ranked destinations with attractions, hidden gems, distance estimates, seasonal notes, and suitability scores.
2. **Budget Agent (`agents/budget_agent.py`)**: Calculates 7-category INR costs (transport, stay, food, activities, local transit, miscellaneous, emergency reserve) for group and per-person totals, provides economical swaps, and reconciles math deterministically via `BudgetCalculator`.
3. **Itinerary Agent (`agents/itinerary_agent.py`)**: Schedules realistic morning, afternoon, and evening blocks with exact sequential dates, breakfast/lunch/dinner suggestions, transit notes, rest buffers, and daily expenditure caps.

---

## Hardware Optimization (Intel Core i5 + 8 GB RAM)

- **Default Model**: `qwen2.5:3b` (`Q4_K_M` quantization)
  - Download size: **~1.9 GB**
  - Runtime RAM usage: **~3.2 GB** (leaves ~4.8 GB for Windows, VS Code, browser, and Flask)
- **Alternative Lightweight Models**:
  - `llama3.2:3b` (~2.0 GB disk, ~3.4 GB RAM)
  - `qwen2.5:1.5b` (~1.0 GB disk, ~1.8 GB RAM — fastest on busy laptops)
  - `llama3.2:1b` (~1.3 GB disk, ~1.8 GB RAM)
- **Graceful Fallback**: If Ollama is not running or a model is not pulled, each agent automatically falls back to its transparent rule-and-geography engine and clearly labels outputs as fallback estimates.

---

## Windows + Visual Studio Code Setup & Run Guide

### 1. Open Project in VS Code
Open the `Day-3` folder in Visual Studio Code and open the integrated PowerShell terminal (`Ctrl + ~`).

### 2. Create & Activate Python Virtual Environment
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```
*(If PowerShell blocks script activation, run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` first.)*

### 3. Install Python Dependencies
```powershell
pip install -r requirements.txt
```

### 4. Install Ollama & Pull the Local LLM
1. Download and install Ollama for Windows from: https://ollama.com/download/windows
2. Verify Ollama is installed and pull the recommended 8 GB RAM model:
```powershell
ollama --version
ollama pull qwen2.5:3b
```
3. Ensure Ollama is serving locally on `http://localhost:11434` (the Windows Ollama tray app runs it automatically, or run `ollama serve`).

### 5. Configure Optional Environment Variables (Optional)
Defaults work out of the box without any `.env` file. To customize, set environment variables:
- `OLLAMA_BASE_URL` (default `http://localhost:11434`)
- `OLLAMA_MODEL` (default `qwen2.5:3b`)
- `FLASK_PORT` (default `5000`)
- `ENABLE_LIVE_EXTERNAL_APIS` (`true` or `false`, default `false`)

### 6. Initialize SQLite Database
SQLite (`database/travel_planner.db`) initializes automatically on app startup via `DatabaseManager`. You can also verify manually:
```powershell
python -c "from models.database import DatabaseManager; DatabaseManager(); print('SQLite initialized!')"
```

### 7. Run the Application
```powershell
python app.py
```
Open your browser to:
**http://127.0.0.1:5000**

---

## Running Automated Tests
```powershell
pytest -v
```
Tests verify:
- All 3 specialized agents independently (`tests/test_agents.py`)
- Budget math reconciliation & overrun detection (`tests/test_budget.py`)
- End-to-end Coordinator workflows across Scenarios 1, 2, and 3 (`tests/test_orchestrator.py`)
- LLM retry logic, Coordinator overrun re-optimization loop, Flask API validation, all UI pages, regeneration, and PDF export (`tests/test_api.py`)
