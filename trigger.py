import json
import sys
from typing import Any

import dapr.ext.workflow as wf

APP_ID = "14699641"
PROJECT = "default"

SAMPLE_SUBMISSION: dict[str, Any] = {
    "partner_name": "Acme Commerce Co",
    "product_area": "whatsapp",
    "requested_funding_usd": 25000,
    "proposal_summary": (
        "Customer-facing WhatsApp Business API order updates using approved "
        "message templates and verified webhook delivery callbacks."
    ),
    "demo_url": "https://demos.example.com/acme-whatsapp-v1",
}


def console_url(instance_id: str) -> str:
    return f"https://catalyst.diagrid.io/workflows/{APP_ID}/{instance_id}?project={PROJECT}"


def cmd_start() -> None:
    client = wf.DaprWorkflowClient()
    instance_id = client.schedule_new_workflow(
        workflow="partner_review_workflow",
        input=SAMPLE_SUBMISSION,
    )
    print(f"INSTANCE_ID={instance_id}")
    print(f"\nOpen the run in the Diagrid console:\n\n  {console_url(instance_id)}\n")


def cmd_status(instance_id: str) -> None:
    client = wf.DaprWorkflowClient()
    state = client.get_workflow_state(instance_id, fetch_payloads=True)
    if state is None:
        print(f"Workflow instance {instance_id} not found.")
        sys.exit(1)
    print(f"INSTANCE_ID={state.instance_id}")
    print(f"STATUS={state.runtime_status.name}")
    print(f"CREATED_AT={state.created_at}")
    print(f"LAST_UPDATED_AT={state.last_updated_at}")
    if state.serialized_output:
        try:
            parsed = json.loads(state.serialized_output)
            print("OUTPUT=" + json.dumps(parsed, indent=2))
        except json.JSONDecodeError:
            print(f"OUTPUT={state.serialized_output}")


def cmd_wait(instance_id: str) -> None:
    client = wf.DaprWorkflowClient()
    state = client.wait_for_workflow_completion(
        instance_id,
        timeout_in_seconds=60,
        fetch_payloads=True,
    )
    if state is None:
        print(f"Workflow instance {instance_id} not found.")
        sys.exit(1)
    print(f"INSTANCE_ID={state.instance_id}")
    print(f"STATUS={state.runtime_status.name}")
    if state.serialized_output:
        try:
            parsed = json.loads(state.serialized_output)
            print("OUTPUT=" + json.dumps(parsed, indent=2))
        except json.JSONDecodeError:
            print(f"OUTPUT={state.serialized_output}")
    print(f"\nOpen the run in the Diagrid console:\n\n  {console_url(instance_id)}\n")


def main() -> None:
    if len(sys.argv) < 2:
        print("Usage: trigger.py [start | status <instance_id> | wait <instance_id>]")
        sys.exit(1)

    action = sys.argv[1]
    if action == "start":
        cmd_start()
    elif action == "status" and len(sys.argv) == 3:
        cmd_status(sys.argv[2])
    elif action == "wait" and len(sys.argv) == 3:
        cmd_wait(sys.argv[2])
    else:
        print("Usage: trigger.py [start | status <instance_id> | wait <instance_id>]")
        sys.exit(1)


if __name__ == "__main__":
    main()
