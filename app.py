"""Flask web application and REST API for VoyageMind AI Multi-Agent Travel Planner."""

import os
import threading
from datetime import date, timedelta
from typing import Any, Dict, Optional

from flask import (
    Flask,
    Response,
    abort,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)
from pydantic import ValidationError

from config import Config
from models.database import DatabaseManager
from models.schemas import FinalTravelReport, UserTravelRequest
from orchestrator.travel_coordinator import TravelCoordinator
from services.llm_service import OllamaLLMService
from services.report_generator import generate_pdf_bytes


def create_app(
    db_path: Optional[str] = None,
    llm_service: Optional[OllamaLLMService] = None,
) -> Flask:
    """Application factory supporting both production server and isolated pytest runs."""
    app = Flask(__name__)
    app.config["SECRET_KEY"] = Config.SECRET_KEY

    db = DatabaseManager(db_path=db_path or Config.DATABASE_PATH)
    llm = llm_service or OllamaLLMService()

    def _run_coordinator_async(req_obj: UserTravelRequest, pid: str) -> None:
        coordinator = TravelCoordinator(db=db, llm_service=llm)
        try:
            coordinator.run(req_obj, plan_id=pid)
        except Exception:
            # Error status and agent_log are already recorded inside TravelCoordinator.run
            pass

    def _load_plan_or_404(plan_id: str) -> Dict[str, Any]:
        plan = db.get_plan(plan_id)
        if not plan:
            abort(404, description=f"Travel plan '{plan_id}' was not found.")
        return plan

    @app.context_processor
    def inject_globals() -> Dict[str, Any]:
        return {
            "app_name": Config.APP_NAME,
            "app_tagline": Config.APP_TAGLINE,
            "default_start_date": (date.today() + timedelta(days=14)).isoformat(),
        }

    # ------------------------------------------------------------------
    # Web Page Routes
    # ------------------------------------------------------------------
    @app.route("/")
    def index():
        recent_plans = db.list_plans(limit=6)
        health = llm.check_health()
        return render_template("index.html", recent_plans=recent_plans, ollama_health=health)

    @app.route("/planner")
    def planner():
        health = llm.check_health()
        models = Config.get_model_catalog()
        return render_template("planner.html", ollama_health=health, models=models)

    @app.route("/dashboard")
    def dashboard_latest():
        plans = db.list_plans(limit=1)
        if plans:
            return redirect(url_for("dashboard_plan", plan_id=plans[0]["id"]))
        return render_template("dashboard.html", plan=None, plan_id=None)

    @app.route("/dashboard/<plan_id>")
    def dashboard_plan(plan_id: str):
        plan = _load_plan_or_404(plan_id)
        return render_template("dashboard.html", plan=plan, plan_id=plan_id)

    @app.route("/destinations/<plan_id>")
    def destinations_view(plan_id: str):
        plan = _load_plan_or_404(plan_id)
        return render_template("destinations.html", plan=plan, plan_id=plan_id)

    @app.route("/budget/<plan_id>")
    def budget_view(plan_id: str):
        plan = _load_plan_or_404(plan_id)
        return render_template("budget.html", plan=plan, plan_id=plan_id)

    @app.route("/itinerary/<plan_id>")
    def itinerary_view(plan_id: str):
        plan = _load_plan_or_404(plan_id)
        return render_template("itinerary.html", plan=plan, plan_id=plan_id)

    @app.route("/report/<plan_id>")
    def report_view(plan_id: str):
        plan = _load_plan_or_404(plan_id)
        return render_template("report.html", plan=plan, plan_id=plan_id)

    @app.route("/plans")
    def plans_list_view():
        plans = db.list_plans(limit=50)
        return render_template("plans.html", plans=plans)

    # ------------------------------------------------------------------
    # REST API Endpoints
    # ------------------------------------------------------------------
    @app.route("/api/health", methods=["GET"])
    def api_health():
        health = llm.check_health()
        return jsonify(
            {
                "status": "ok",
                "ollama": health,
                "recommended_models": Config.get_model_catalog(),
                "database": "connected",
            }
        )

    @app.route("/api/plan", methods=["POST"])
    def api_create_plan():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return jsonify({"error": "Request body must be valid JSON."}), 400

        try:
            travel_req = UserTravelRequest.model_validate(payload)
        except ValidationError as exc:
            clean_errors = [
                {
                    "loc": [str(part) for part in err.get("loc", ())],
                    "msg": str(err.get("msg", "Invalid value")),
                    "type": str(err.get("type", "validation_error")),
                }
                for err in exc.errors()
            ]
            return (
                jsonify(
                    {
                        "error": "Validation failed for travel inputs.",
                        "details": clean_errors,
                    }
                ),
                400,
            )

        plan_id = db.create_plan(travel_req)
        sync_mode = request.args.get("sync", "0") == "1"

        if sync_mode:
            coordinator = TravelCoordinator(db=db, llm_service=llm)
            report = coordinator.run(travel_req, plan_id=plan_id)
            return jsonify(
                {
                    "plan_id": plan_id,
                    "status": "completed",
                    "report": report.model_dump(),
                }
            ), 200

        worker = threading.Thread(
            target=_run_coordinator_async,
            args=(travel_req, plan_id),
            daemon=True,
        )
        worker.start()

        return (
            jsonify(
                {
                    "plan_id": plan_id,
                    "status": "queued",
                    "dashboard_url": url_for("dashboard_plan", plan_id=plan_id),
                }
            ),
            202,
        )

    @app.route("/api/plan/<plan_id>/status", methods=["GET"])
    def api_plan_status(plan_id: str):
        plan = db.get_plan(plan_id)
        if not plan:
            return jsonify({"error": "Plan not found."}), 404
        return jsonify(
            {
                "plan_id": plan_id,
                "title": plan["title"],
                "status": plan["status"],
                "current_stage": plan["current_stage"],
                "progress_pct": plan["progress_pct"],
                "selected_destination": plan["selected_destination"],
                "used_fallback": bool(plan["used_fallback"]),
                "warnings": plan["warnings"],
                "error_message": plan.get("error_message"),
                "logs": plan["logs"],
                "destinations": plan["destinations"],
                "latest_budget": plan["latest_budget"],
                "itinerary_days_count": len(plan["itinerary_days"]),
            }
        )

    @app.route("/api/plan/<plan_id>", methods=["GET"])
    def api_get_plan(plan_id: str):
        plan = db.get_plan(plan_id)
        if not plan:
            return jsonify({"error": "Plan not found."}), 404
        return jsonify(plan)

    @app.route("/api/plan/<plan_id>/regenerate", methods=["POST"])
    def api_regenerate_for_destination(plan_id: str):
        plan = db.get_plan(plan_id)
        if not plan:
            return jsonify({"error": "Original plan not found."}), 404

        body = request.get_json(silent=True) or {}
        chosen_dest = str(body.get("selected_destination", "")).strip()
        if len(chosen_dest) < 2:
            return jsonify({"error": "selected_destination is required."}), 400

        base_input = dict(plan["input"])
        base_input["selected_destination_override"] = chosen_dest
        base_input["destination_preference"] = chosen_dest
        travel_req = UserTravelRequest.model_validate(base_input)

        new_plan_id = db.create_plan(travel_req)
        sync_mode = request.args.get("sync", "0") == "1"
        if sync_mode:
            coordinator = TravelCoordinator(db=db, llm_service=llm)
            report = coordinator.run(travel_req, plan_id=new_plan_id)
            return jsonify({"plan_id": new_plan_id, "status": "completed", "report": report.model_dump()}), 200

        worker = threading.Thread(
            target=_run_coordinator_async,
            args=(travel_req, new_plan_id),
            daemon=True,
        )
        worker.start()
        return jsonify(
            {
                "plan_id": new_plan_id,
                "status": "queued",
                "dashboard_url": url_for("dashboard_plan", plan_id=new_plan_id),
            }
        ), 202

    @app.route("/api/plan/<plan_id>/pdf", methods=["GET"])
    def api_download_pdf(plan_id: str):
        plan = db.get_plan(plan_id)
        if not plan or not plan.get("final_report"):
            return jsonify({"error": "Completed travel report not found for this plan."}), 404

        report = FinalTravelReport.model_validate(plan["final_report"])
        pdf_bytes = generate_pdf_bytes(report)
        safe_dest = "".join(c if c.isalnum() else "_" for c in report.selected_destination.destination_name)
        filename = f"VoyageMind_{safe_dest}_{plan_id}.pdf"
        return Response(
            pdf_bytes,
            mimetype="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    @app.route("/api/plans", methods=["GET"])
    def api_list_plans():
        return jsonify({"plans": db.list_plans(limit=50)})

    @app.route("/api/plan/<plan_id>", methods=["DELETE"])
    def api_delete_plan(plan_id: str):
        deleted = db.delete_plan(plan_id)
        if not deleted:
            return jsonify({"error": "Plan not found."}), 404
        return jsonify({"deleted": True, "plan_id": plan_id})

    return app


if __name__ == "__main__":
    os.makedirs(Config.DATABASE_DIR, exist_ok=True)
    application = create_app()
    print(f"\n[*] {Config.APP_NAME} running at http://{Config.HOST}:{Config.PORT}\n")
    application.run(
        host=Config.HOST,
        port=Config.PORT,
        debug=Config.DEBUG,
        use_reloader=False,
    )
