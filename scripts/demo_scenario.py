"""
A ready-made end-to-end scenario for the quick-check session and the demo video.
Prints every step so a judge can follow goal -> steps -> tools -> action -> approval.

Run:
    python scripts/demo_scenario.py
    python scripts/demo_scenario.py --decision reject
"""
import argparse
import json
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from app import agent  # noqa: E402


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--hospital-id", type=int, default=1)
    parser.add_argument("--blood-type", default="O-")
    parser.add_argument("--decision", choices=["approve", "modify", "reject"], default="approve")
    args = parser.parse_args()

    print(f"[event] stock drop reported: hospital_id={args.hospital_id}, blood_type={args.blood_type}")
    print(f"[agent mode] {agent.MODE}\n")

    result = agent.run_coordinator(args.hospital_id, args.blood_type)

    print("[trace] steps the agent took on its own:")
    for step in result["trace"]:
        print(f"  - {step['step']}")
    print()

    if result["status"] == "no_action_needed":
        print("[result] no shortage detected, nothing to approve.")
        return

    plan = result["plan"]
    print("[plan awaiting human approval]")
    print(json.dumps(plan, indent=2, ensure_ascii=False))
    print()

    print(f"[human approval point] simulating officer decision = '{args.decision}'")
    outcome = agent.approve_plan(result["request_id"], approver="demo-officer", decision=args.decision)
    print(json.dumps(outcome, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
