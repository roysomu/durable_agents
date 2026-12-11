import json
import os
import time
from pathlib import Path
from typing import Any

import dapr.ext.workflow as wf

wfr = wf.WorkflowRuntime()

STATE_DIR = Path(__file__).parent / ".review_state"
FINANCE_LOG_FILE = STATE_DIR / "finance_notifications.json"

PRODUCT_GUIDELINES: dict[str, dict[str, Any]] = {
    "whatsapp": {
        "specialist": "whatsapp-review-agent",
        "required_keywords": ["webhook", "template", "api"],
        "max_funding_usd": 50000,
        "criteria": [
            "Uses official WhatsApp Business API endpoints",
            "Includes webhook verification and delivery status handling",
            "Provides a <=2 minute video demonstration URL",
        ],
    },
    "messenger": {
        "specialist": "messenger-review-agent",
        "required_keywords": ["messenger", "webhook", "api"],
        "max_funding_usd": 50000,
        "criteria": [
            "Uses Messenger Platform Send/Receive APIs",
            "Handles user opt-in and webhook events",
            "Provides a <=2 minute video demonstration URL",
        ],
    },
    "click_to_message": {
        "specialist": "ctm-review-agent",
        "required_keywords": ["ads", "conversion", "api"],
        "max_funding_usd": 75000,
        "criteria": [
            "Integrates Click-to-WhatsApp ads buying flow",
            "Implements server-side Conversions API reporting",
            "Provides a <=2 minute video demonstration URL",
        ],
    },
}


def _log(msg: str) -> None:
    print(f"[PID={os.getpid()}] {msg}", flush=True)


@wfr.workflow(name="partner_review_workflow")
def partner_review_workflow(ctx: wf.DaprWorkflowContext, submission: dict[str, Any]):
    """Durable Partner Project Review orchestrator.

    Deterministic: no direct I/O, no wall-clock calls, no sleeps.
    Every step is recorded as an activity in Diagrid's workflow store.
    """
    if not ctx.is_replaying:
        _log(
            f"[WORKFLOW {ctx.instance_id}] Starting review for partner="
            f"{submission.get('partner_name', 'unknown')}"
        )

    # Step 1: Input validation (guards against blank/incomplete submissions)
    validation = yield ctx.call_activity(validate_submission, input=submission)
    if not validation["valid"]:
        return {
            "instance_id": ctx.instance_id,
            "partner_name": submission.get("partner_name"),
            "decision": "more_info",
            "stage": "validation_failed",
            "issues": validation["issues"],
            "completed_at": ctx.current_utc_datetime.isoformat(),
        }

    # Step 2: Route to product area and fetch specialist guidelines
    routing = yield ctx.call_activity(route_and_fetch_guidelines, input=submission)

    # Step 3: Evaluate proposal against product-specific rubric
    evaluation = yield ctx.call_activity(
        evaluate_submission,
        input={
            "submission": submission,
            "routing": routing,
        },
    )

    # Step 4: Idempotently notify Finance and update reporting pipeline
    notification = yield ctx.call_activity(
        notify_finance_and_report,
        input={
            "submission": submission,
            "routing": routing,
            "evaluation": evaluation,
            "reviewed_at": ctx.current_utc_datetime.isoformat(),
        },
    )

    if not ctx.is_replaying:
        _log(
            f"[WORKFLOW {ctx.instance_id}] Completed with decision={evaluation['decision']}"
        )

    return {
        "instance_id": ctx.instance_id,
        "partner_name": submission["partner_name"],
        "product_area": routing["product_area"],
        "specialist": routing["specialist"],
        "decision": evaluation["decision"],
        "confidence": evaluation["confidence"],
        "rationale": evaluation["rationale"],
        "finance_notification": notification,
        "completed_at": ctx.current_utc_datetime.isoformat(),
    }


@wfr.activity(name="validate_submission")
def validate_submission(
    ctx: wf.WorkflowActivityContext, submission: dict[str, Any]
) -> dict[str, Any]:
    _log(
        f"[STEP 1/4 validate_submission] workflow={ctx.workflow_id} "
        f"partner={submission.get('partner_name')}"
    )
    time.sleep(1)

    issues: list[str] = []
    if not str(submission.get("partner_name", "")).strip():
        issues.append("Missing partner_name")
    if not str(submission.get("proposal_summary", "")).strip():
        issues.append("Blank proposal_summary (blocked by input validation)")
    if not str(submission.get("demo_url", "")).strip():
        issues.append("Missing demo_url")
    if submission.get("product_area") not in PRODUCT_GUIDELINES:
        issues.append(
            f"Unsupported product_area '{submission.get('product_area')}'; "
            f"expected one of {sorted(PRODUCT_GUIDELINES.keys())}"
        )

    result = {"valid": len(issues) == 0, "issues": issues}
    _log(f"[STEP 1/4 validate_submission] DONE -> valid={result['valid']}")
    return result


@wfr.activity(name="route_and_fetch_guidelines")
def route_and_fetch_guidelines(
    ctx: wf.WorkflowActivityContext, submission: dict[str, Any]
) -> dict[str, Any]:
    area = submission["product_area"]
    _log(
        f"[STEP 2/4 route_and_fetch_guidelines] workflow={ctx.workflow_id} "
        f"routing to product_area={area}"
    )
    time.sleep(1)

    guidelines = PRODUCT_GUIDELINES[area]
    result = {
        "product_area": area,
        "specialist": guidelines["specialist"],
        "required_keywords": guidelines["required_keywords"],
        "max_funding_usd": guidelines["max_funding_usd"],
        "criteria": guidelines["criteria"],
    }
    _log(
        f"[STEP 2/4 route_and_fetch_guidelines] DONE -> specialist={result['specialist']}"
    )
    return result


@wfr.activity(name="evaluate_submission")
def evaluate_submission(
    ctx: wf.WorkflowActivityContext, payload: dict[str, Any]
) -> dict[str, Any]:
    submission = payload["submission"]
    routing = payload["routing"]
    _log(
        f"[STEP 3/4 evaluate_submission] STARTED workflow={ctx.workflow_id} "
        f"specialist={routing['specialist']}"
    )

    # Simulated specialist evaluation (gives a clear window to interrupt mid-run)
    for tick in range(1, 5):
        time.sleep(2)
        _log(
            f"[STEP 3/4 evaluate_submission] workflow={ctx.workflow_id} "
            f"evaluating rubric criterion {tick}/4..."
        )

    summary_lower = submission["proposal_summary"].lower()
    matched = [kw for kw in routing["required_keywords"] if kw in summary_lower]
    missing = [kw for kw in routing["required_keywords"] if kw not in summary_lower]
    requested_usd = int(submission.get("requested_funding_usd", 25000))

    if requested_usd > routing["max_funding_usd"]:
        decision = "human_review"
        confidence = 0.72
        rationale = (
            f"Requested ${requested_usd:,} exceeds auto-approval cap of "
            f"${routing['max_funding_usd']:,}; escalated to human reviewer."
        )
    elif missing:
        decision = "more_info"
        confidence = 0.85
        rationale = (
            f"Proposal is missing required technical details for: {', '.join(missing)}."
        )
    else:
        decision = "approved"
        confidence = 0.94
        rationale = (
            f"Proposal satisfies all {routing['product_area']} criteria "
            f"(matched: {', '.join(matched)}) within ${routing['max_funding_usd']:,} cap."
        )

    result = {
        "decision": decision,
        "confidence": confidence,
        "rationale": rationale,
        "evaluated_by_pid": os.getpid(),
    }
    _log(
        f"[STEP 3/4 evaluate_submission] DONE -> decision={decision} "
        f"(confidence={confidence})"
    )
    return result


@wfr.activity(name="notify_finance_and_report")
def notify_finance_and_report(
    ctx: wf.WorkflowActivityContext, payload: dict[str, Any]
) -> dict[str, Any]:
    idempotency_key = f"{ctx.workflow_id}:notify_finance_and_report"
    _log(
        f"[STEP 4/4 notify_finance_and_report] STARTED workflow={ctx.workflow_id} "
        f"key={idempotency_key}"
    )

    STATE_DIR.mkdir(parents=True, exist_ok=True)
    records: dict[str, Any] = {}
    if FINANCE_LOG_FILE.exists():
        records = json.loads(FINANCE_LOG_FILE.read_text())

    if idempotency_key in records:
        _log(
            f"[STEP 4/4 notify_finance_and_report] IDEMPOTENT HIT -> "
            f"already recorded for {idempotency_key}"
        )
        return records[idempotency_key]

    submission = payload["submission"]
    evaluation = payload["evaluation"]
    record = {
        "idempotency_key": idempotency_key,
        "partner_name": submission["partner_name"],
        "decision": evaluation["decision"],
        "requested_funding_usd": submission.get("requested_funding_usd", 25000),
        "finance_action": (
            "queued_for_disbursement_signoff"
            if evaluation["decision"] == "approved"
            else "no_disbursement_action"
        ),
        "reporting_pipeline_updated": True,
        "recorded_at": payload["reviewed_at"],
        "recorded_by_pid": os.getpid(),
    }

    records[idempotency_key] = record
    FINANCE_LOG_FILE.write_text(json.dumps(records, indent=2) + "\n")
    _log(
        f"[STEP 4/4 notify_finance_and_report] DONE -> "
        f"finance_action={record['finance_action']}"
    )
    return record
