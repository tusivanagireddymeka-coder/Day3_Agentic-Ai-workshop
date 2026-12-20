"""SQLite persistence layer for travel plans, agents, budgets, itineraries, and logs."""

import json
import os
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime
from typing import Any, Dict, Generator, List, Optional

from config import Config
from models.schemas import (
    AgentExecutionLogEntry,
    BudgetAgentOutput,
    DestinationAgentOutput,
    FinalTravelReport,
    ItineraryAgentOutput,
    UserTravelRequest,
)


def _utc_now() -> str:
    return datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")


class DatabaseManager:
    """Manages SQLite schema initialization and thread-safe CRUD operations."""

    def __init__(self, db_path: str = Config.DATABASE_PATH) -> None:
        self.db_path = db_path
        db_dir = os.path.dirname(os.path.abspath(self.db_path))
        if db_dir:
            os.makedirs(db_dir, exist_ok=True)
        self.init_db()

    @contextmanager
    def get_connection(self) -> Generator[sqlite3.Connection, None, None]:
        """Yield a SQLite connection with row access by column name and FK enforcement."""
        conn = sqlite3.connect(self.db_path, timeout=15.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def init_db(self) -> None:
        """Create all required tables if they do not exist."""
        with self.get_connection() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    email TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS travel_plans (
                    id TEXT PRIMARY KEY,
                    user_id TEXT,
                    title TEXT NOT NULL,
                    starting_location TEXT NOT NULL,
                    destination_preference TEXT NOT NULL,
                    selected_destination TEXT,
                    budget_inr REAL NOT NULL,
                    num_travelers INTEGER NOT NULL,
                    duration_days INTEGER NOT NULL,
                    start_date TEXT NOT NULL,
                    travel_style TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'queued',
                    current_stage TEXT NOT NULL DEFAULT 'initializing',
                    progress_pct INTEGER NOT NULL DEFAULT 0,
                    llm_model TEXT NOT NULL,
                    used_fallback INTEGER NOT NULL DEFAULT 0,
                    input_json TEXT NOT NULL,
                    warnings_json TEXT NOT NULL DEFAULT '[]',
                    final_report_json TEXT,
                    error_message TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL
                );

                CREATE TABLE IF NOT EXISTS destinations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    plan_id TEXT NOT NULL,
                    destination_name TEXT NOT NULL,
                    is_selected INTEGER NOT NULL DEFAULT 0,
                    suitability_score INTEGER NOT NULL,
                    distance_km REAL NOT NULL,
                    estimated_days INTEGER NOT NULL,
                    data_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (plan_id) REFERENCES travel_plans(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS budget_breakdowns (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    plan_id TEXT NOT NULL,
                    total_budget_inr REAL NOT NULL,
                    total_estimated_inr REAL NOT NULL,
                    remaining_budget_inr REAL NOT NULL,
                    per_person_inr REAL NOT NULL,
                    within_budget INTEGER NOT NULL,
                    optimization_round INTEGER NOT NULL DEFAULT 1,
                    data_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (plan_id) REFERENCES travel_plans(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS itineraries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    plan_id TEXT NOT NULL,
                    day_number INTEGER NOT NULL,
                    travel_date TEXT NOT NULL,
                    daily_expenditure_inr REAL NOT NULL,
                    data_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (plan_id) REFERENCES travel_plans(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS agent_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    plan_id TEXT NOT NULL,
                    agent_name TEXT NOT NULL,
                    stage TEXT NOT NULL,
                    status TEXT NOT NULL,
                    attempt INTEGER NOT NULL DEFAULT 1,
                    duration_ms INTEGER NOT NULL DEFAULT 0,
                    model_used TEXT NOT NULL DEFAULT '',
                    used_fallback INTEGER NOT NULL DEFAULT 0,
                    input_summary TEXT NOT NULL DEFAULT '',
                    output_summary TEXT NOT NULL DEFAULT '',
                    error_message TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (plan_id) REFERENCES travel_plans(id) ON DELETE CASCADE
                );
                """
            )

    def ensure_user(self, name: str = "Guest Traveler", email: Optional[str] = None) -> str:
        """Return existing user id by name or create a lightweight local profile."""
        clean_name = (name or "Guest Traveler").strip()
        with self.get_connection() as conn:
            row = conn.execute(
                "SELECT id FROM users WHERE name = ? LIMIT 1", (clean_name,)
            ).fetchone()
            if row:
                return str(row["id"])
            user_id = str(uuid.uuid4())
            conn.execute(
                "INSERT INTO users (id, name, email, created_at) VALUES (?, ?, ?, ?)",
                (user_id, clean_name, email, _utc_now()),
            )
            return user_id

    def create_plan(self, req: UserTravelRequest, plan_id: Optional[str] = None) -> str:
        """Insert a new travel plan record in queued state."""
        pid = plan_id or str(uuid.uuid4())[:12]
        user_id = self.ensure_user(req.traveler_name or "Guest Traveler")
        now = _utc_now()
        title = f"{req.starting_location} to {req.selected_destination_override or req.destination_preference} ({req.duration_days}D)"
        with self.get_connection() as conn:
            conn.execute(
                """
                INSERT INTO travel_plans (
                    id, user_id, title, starting_location, destination_preference,
                    selected_destination, budget_inr, num_travelers, duration_days,
                    start_date, travel_style, status, current_stage, progress_pct,
                    llm_model, used_fallback, input_json, warnings_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'queued', 'queued', 0, ?, 0, ?, '[]', ?, ?)
                """,
                (
                    pid,
                    user_id,
                    title,
                    req.starting_location,
                    req.destination_preference,
                    req.selected_destination_override,
                    req.budget_inr,
                    req.num_travelers,
                    req.duration_days,
                    req.start_date,
                    req.travel_style,
                    req.llm_model,
                    req.model_dump_json(),
                    now,
                    now,
                ),
            )
        return pid

    def update_plan_progress(
        self,
        plan_id: str,
        status: str,
        current_stage: str,
        progress_pct: int,
        selected_destination: Optional[str] = None,
        error_message: Optional[str] = None,
    ) -> None:
        """Update execution progress for live dashboard polling."""
        with self.get_connection() as conn:
            conn.execute(
                """
                UPDATE travel_plans
                SET status = ?,
                    current_stage = ?,
                    progress_pct = ?,
                    selected_destination = COALESCE(?, selected_destination),
                    error_message = COALESCE(?, error_message),
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    status,
                    current_stage,
                    progress_pct,
                    selected_destination,
                    error_message,
                    _utc_now(),
                    plan_id,
                ),
            )

    def add_agent_log(self, plan_id: str, entry: AgentExecutionLogEntry) -> None:
        """Append an agent execution log row."""
        with self.get_connection() as conn:
            conn.execute(
                """
                INSERT INTO agent_logs (
                    plan_id, agent_name, stage, status, attempt, duration_ms,
                    model_used, used_fallback, input_summary, output_summary,
                    error_message, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    plan_id,
                    entry.agent_name,
                    entry.stage,
                    entry.status,
                    entry.attempt,
                    entry.duration_ms,
                    entry.model_used,
                    1 if entry.used_fallback else 0,
                    entry.input_summary,
                    entry.output_summary,
                    entry.error_message,
                    entry.timestamp,
                ),
            )

    def save_destinations(self, plan_id: str, dest_output: DestinationAgentOutput) -> None:
        """Replace and persist destination recommendations for a plan."""
        now = _utc_now()
        with self.get_connection() as conn:
            conn.execute("DELETE FROM destinations WHERE plan_id = ?", (plan_id,))
            for rec in dest_output.recommendations:
                is_selected = (
                    1
                    if rec.destination_name.lower()
                    == dest_output.selected_primary_destination.lower()
                    else 0
                )
                conn.execute(
                    """
                    INSERT INTO destinations (
                        plan_id, destination_name, is_selected, suitability_score,
                        distance_km, estimated_days, data_json, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        plan_id,
                        rec.destination_name,
                        is_selected,
                        rec.suitability_score,
                        rec.estimated_travel_distance_km,
                        rec.estimated_days,
                        rec.model_dump_json(),
                        now,
                    ),
                )

    def save_budget(
        self, plan_id: str, budget_output: BudgetAgentOutput, optimization_round: int = 1
    ) -> None:
        """Persist a budget breakdown snapshot (preserving optimization rounds)."""
        b = budget_output.breakdown
        with self.get_connection() as conn:
            conn.execute(
                """
                INSERT INTO budget_breakdowns (
                    plan_id, total_budget_inr, total_estimated_inr,
                    remaining_budget_inr, per_person_inr, within_budget,
                    optimization_round, data_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    plan_id,
                    b.user_budget_inr,
                    b.total_estimated_inr,
                    b.remaining_budget_inr,
                    b.per_person_inr,
                    1 if b.within_budget else 0,
                    optimization_round,
                    budget_output.model_dump_json(),
                    _utc_now(),
                ),
            )

    def save_itinerary(self, plan_id: str, itinerary_output: ItineraryAgentOutput) -> None:
        """Replace and persist day-by-day itinerary rows."""
        now = _utc_now()
        with self.get_connection() as conn:
            conn.execute("DELETE FROM itineraries WHERE plan_id = ?", (plan_id,))
            for day in itinerary_output.days:
                conn.execute(
                    """
                    INSERT INTO itineraries (
                        plan_id, day_number, travel_date, daily_expenditure_inr,
                        data_json, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        plan_id,
                        day.day_number,
                        day.date,
                        day.daily_expenditure_inr,
                        day.model_dump_json(),
                        now,
                    ),
                )

    def save_final_report(self, report: FinalTravelReport) -> None:
        """Persist completed FinalTravelReport and mark plan completed."""
        used_fallback = (
            report.destination_output.used_fallback
            or report.budget_output.used_fallback
            or report.itinerary_output.used_fallback
        )
        with self.get_connection() as conn:
            conn.execute(
                """
                UPDATE travel_plans
                SET title = ?,
                    selected_destination = ?,
                    status = 'completed',
                    current_stage = 'completed',
                    progress_pct = 100,
                    used_fallback = ?,
                    warnings_json = ?,
                    final_report_json = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    report.title,
                    report.selected_destination.destination_name,
                    1 if used_fallback else 0,
                    json.dumps(report.warnings),
                    report.model_dump_json(),
                    _utc_now(),
                    report.plan_id,
                ),
            )

    def get_plan(self, plan_id: str) -> Optional[Dict[str, Any]]:
        """Retrieve a plan record, parsed report, and agent logs."""
        with self.get_connection() as conn:
            row = conn.execute(
                "SELECT * FROM travel_plans WHERE id = ?", (plan_id,)
            ).fetchone()
            if not row:
                return None

            logs = conn.execute(
                "SELECT * FROM agent_logs WHERE plan_id = ? ORDER BY id ASC", (plan_id,)
            ).fetchall()

            dest_rows = conn.execute(
                "SELECT * FROM destinations WHERE plan_id = ? ORDER BY is_selected DESC, suitability_score DESC",
                (plan_id,),
            ).fetchall()

            budget_row = conn.execute(
                "SELECT * FROM budget_breakdowns WHERE plan_id = ? ORDER BY id DESC LIMIT 1",
                (plan_id,),
            ).fetchone()

            itinerary_rows = conn.execute(
                "SELECT * FROM itineraries WHERE plan_id = ? ORDER BY day_number ASC",
                (plan_id,),
            ).fetchall()

        plan_dict = dict(row)
        plan_dict["input"] = json.loads(plan_dict["input_json"])
        plan_dict["warnings"] = json.loads(plan_dict["warnings_json"] or "[]")
        plan_dict["final_report"] = (
            json.loads(plan_dict["final_report_json"])
            if plan_dict.get("final_report_json")
            else None
        )
        plan_dict["logs"] = [dict(l) for l in logs]
        plan_dict["destinations"] = [json.loads(d["data_json"]) for d in dest_rows]
        plan_dict["latest_budget"] = (
            json.loads(budget_row["data_json"]) if budget_row else None
        )
        plan_dict["itinerary_days"] = [json.loads(i["data_json"]) for i in itinerary_rows]
        return plan_dict

    def list_plans(self, limit: int = 30) -> List[Dict[str, Any]]:
        """List saved travel plans sorted newest first."""
        with self.get_connection() as conn:
            rows = conn.execute(
                """
                SELECT id, title, starting_location, destination_preference,
                       selected_destination, budget_inr, num_travelers, duration_days,
                       start_date, travel_style, status, current_stage, progress_pct,
                       llm_model, used_fallback, created_at, updated_at
                FROM travel_plans
                ORDER BY created_at DESC, rowid DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    def delete_plan(self, plan_id: str) -> bool:
        """Delete a saved travel plan and cascade child records."""
        with self.get_connection() as conn:
            cur = conn.execute("DELETE FROM travel_plans WHERE id = ?", (plan_id,))
            return cur.rowcount > 0
