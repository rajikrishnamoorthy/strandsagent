#!/usr/bin/env python3
"""
Automated Medicine Procurement Agent
- Uses Amazon Strands Agents SDK (Agent Loop)
- Model: Anthropic Claude 3.5 Sonnet via Amazon Bedrock
- Hard-coded inventory & vendor data
- Streams reasoning/progress to the terminal
"""

from __future__ import annotations
import os, json, time, uuid
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from strands import Agent, tool
from strands.models import BedrockModel
from strands.handlers.callback_handler import PrintingCallbackHandler  # nice default streaming
from botocore.config import Config as BotocoreConfig
from rich.console import Console
from rich.table import Table
from rich.panel import Panel

console = Console()

# -----------------------------
# Hard-coded demo "inventory" & "vendors"
# -----------------------------
INVENTORY = {
    # medicine_name: current_qty, min_threshold, usage_per_day, storage_capacity
    "Amoxicillin 500mg": {"current_qty": 120, "min_threshold": 300, "usage_per_day": 80, "storage_capacity": 2000},
    "Paracetamol 650mg": {"current_qty": 500, "min_threshold": 400, "usage_per_day": 120, "storage_capacity": 3000},
}

VENDORS: List[Dict[str, Any]] = [
    {
        "name": "MediSupply Co",
        "catalog": ["Amoxicillin 500mg", "Paracetamol 650mg"],
        "unit_price": {"Amoxicillin 500mg": 1.65, "Paracetamol 650mg": 0.42},
        "delivery_days": 2,
        "rating": 4.7,
        "stock": {"Amoxicillin 500mg": 1500, "Paracetamol 650mg": 5000},
        "min_order": 100,
        "reviews": [
            "Consistently on-time deliveries; responsive support; packaging is robust.",
            "Occasional backorder notices but alternatives are proposed promptly."
        ],
    },
    {
        "name": "HealthPlus Pharma",
        "catalog": ["Amoxicillin 500mg"],
        "unit_price": {"Amoxicillin 500mg": 1.49},
        "delivery_days": 4,
        "rating": 4.3,
        "stock": {"Amoxicillin 500mg": 900},
        "min_order": 200,
        "reviews": [
            "Competitive pricing; delivery sometimes slips during holidays.",
            "Customer service is courteous; QA certificates shared proactively."
        ],
    },
    {
        "name": "PrimeMeds Global",
        "catalog": ["Amoxicillin 500mg", "Paracetamol 650mg"],
        "unit_price": {"Amoxicillin 500mg": 1.80, "Paracetamol 650mg": 0.45},
        "delivery_days": 1,
        "rating": 4.5,
        "stock": {"Amoxicillin 500mg": 400, "Paracetamol 650mg": 2000},
        "min_order": 50,
        "reviews": [
            "Fast dispatch; weekend delivery available; slightly higher prices.",
            "Good lot traceability; COAs attached; drivers call prior to arrival."
        ],
    },
]


# -----------------------------
# Tools (the Agent will call these inside the Agent Loop)
# -----------------------------
@tool
def parse_and_validate_shortage(alert_json: str) -> Dict[str, Any]:
    """
    Parse and validate a shortage alert JSON.
    Required keys: medicine_name, current_qty, min_threshold, urgency (LOW|MEDIUM|HIGH).
    Returns status + normalized record or an error.
    """
    try:
        import time
        time.sleep(0.1)  # Small delay for measurable timing
        
        data = json.loads(alert_json)
        required = ["medicine_name", "current_qty", "min_threshold", "urgency"]
        missing = [k for k in required if k not in data]
        if missing:
            return {"status": "error", "message": f"Missing keys: {missing}"}

        if not isinstance(data["current_qty"], int) or not isinstance(data["min_threshold"], int):
            return {"status": "error", "message": "Quantities must be integers."}

        if data["urgency"] not in ["LOW", "MEDIUM", "HIGH"]:
            return {"status": "error", "message": "Urgency must be one of LOW|MEDIUM|HIGH."}

        # augment with known inventory context if we have it
        inv_row = INVENTORY.get(data["medicine_name"], {})
        usage_per_day = inv_row.get("usage_per_day", 60)
        storage_capacity = inv_row.get("storage_capacity", 2000)

        return {
            "status": "ok",
            "medicine_name": data["medicine_name"],
            "current_qty": data["current_qty"],
            "min_threshold": data["min_threshold"],
            "urgency": data["urgency"],
            "usage_per_day": usage_per_day,
            "storage_capacity": storage_capacity,
        }
    except Exception as e:
        return {"status": "error", "message": f"Parse error: {e}"}


@tool
def find_vendors(medicine_name: str, min_qty: int) -> Dict[str, Any]:
    """
    Query hard-coded vendor DB to find suppliers carrying this medicine with sufficient stock (>= min_qty).
    Returns a list of offers with price, delivery days, rating, stock, min_order, and reviews.
    """
    import time
    time.sleep(0.1)  # Small delay for measurable timing
    
    offers = []
    for v in VENDORS:
        if medicine_name in v["catalog"]:
            available = v["stock"].get(medicine_name, 0)
            if available >= min_qty:
                offers.append({
                    "vendor": v["name"],
                    "unit_price": v["unit_price"][medicine_name],
                    "delivery_days": v["delivery_days"],
                    "rating": v["rating"],
                    "available_qty": available,
                    "min_order": v["min_order"],
                    "reviews": v["reviews"],
                })
    if not offers:
        return {"status": "none", "offers": []}
    return {"status": "ok", "offers": offers}


@tool
def score_vendors(offers: List[Dict[str, Any]], weights: Dict[str, float]) -> Dict[str, Any]:
    """
    Deterministic, transparent scoring:
      - Lower price is better (normalized min-max invert)
      - Faster delivery is better
      - Higher rating is better
    weights: {"price": 0.5, "delivery": 0.3, "rating": 0.2} by default
    Returns offers with `score` added and a sorted list.
    """
    if not offers:
        return {"status": "error", "message": "No offers to score."}

    price_vals = [o["unit_price"] for o in offers]
    deliv_vals = [o["delivery_days"] for o in offers]
    rate_vals = [o["rating"] for o in offers]

    def norm(v, vmin, vmax, invert=False):
        if vmax == vmin:
            return 1.0
        x = (v - vmin) / (vmax - vmin)
        return 1 - x if invert else x

    pmin, pmax = min(price_vals), max(price_vals)
    dmin, dmax = min(deliv_vals), max(deliv_vals)
    rmin, rmax = min(rate_vals), max(rate_vals)

    w_price = weights.get("price", 0.5)
    w_deliv = weights.get("delivery", 0.3)
    w_rate = weights.get("rating", 0.2)

    enriched = []
    for o in offers:
        p = norm(o["unit_price"], pmin, pmax, invert=True)
        d = norm(o["delivery_days"], dmin, dmax, invert=True)
        r = norm(o["rating"], rmin, rmax, invert=False)
        score = w_price * p + w_deliv * d + w_rate * r
        eo = dict(o)
        eo["score"] = round(float(score), 4)
        enriched.append(eo)

    enriched.sort(key=lambda x: x["score"], reverse=True)
    return {"status": "ok", "offers": enriched}


@tool
def calculate_order_quantity(current_qty: int, min_threshold: int,
                             usage_per_day: int, storage_capacity: int,
                             urgency: str) -> Dict[str, Any]:
    """
    Compute recommended order size considering:
      - Bring stock up to safety target (1.5x threshold)
      - Cover 7 days of usage if HIGH urgency, else 5 days
      - Respect storage capacity
      - Respect vendor min_order later in decision stage
    """
    safety_target = int(min_threshold * 1.5)
    coverage_days = 7 if urgency == "HIGH" else 5
    coverage_need = usage_per_day * coverage_days
    base_need = max(safety_target - current_qty, 0)
    recommended = max(base_need, coverage_need)

    # clamp to storage capacity
    max_additional = max(storage_capacity - current_qty, 0)
    recommended = min(recommended, max_additional)
    return {
        "status": "ok",
        "recommended_qty": int(recommended),
        "safety_target": safety_target,
        "coverage_days": coverage_days
    }


@tool
def create_purchase_order(vendor: str, medicine_name: str, quantity: int,
                          unit_price: float, delivery_days: int) -> Dict[str, Any]:
    """
    Generate a mock Purchase Order with an ID and ETA.
    """
    po_id = f"PO-{uuid.uuid4().hex[:8].upper()}"
    total_cost = round(quantity * unit_price, 2)
    eta = (datetime.utcnow() + timedelta(days=delivery_days)).date().isoformat()
    return {
        "status": "ok",
        "po_id": po_id,
        "vendor": vendor,
        "medicine_name": medicine_name,
        "quantity": quantity,
        "unit_price": unit_price,
        "total_cost": total_cost,
        "eta": eta,
        "approval_required": quantity >= 1000  # toy rule
    }


@tool
def update_inventory_projection(medicine_name: str, quantity: int, current_qty: int) -> Dict[str, Any]:
    """
    Update a projected inventory figure (mock).
    """
    projected = current_qty + quantity
    return {"status": "ok", "projected_qty": projected}


# -----------------------------
# Agent construction
# -----------------------------
def build_agent() -> Agent:
    """
    Build a Strands Agent using Anthropic Claude 3.5 Sonnet via Bedrock, with streaming enabled.
    """
    # Configure Bedrock client for long-running Claude calls (AWS docs recommend 60m read timeout)
    # and choose the Claude 3.5 Sonnet model id from the official Bedrock model table.
    boto_config = BotocoreConfig(
        retries={"max_attempts": 3, "mode": "standard"},
        connect_timeout=10,
        read_timeout=3600,
    )

    bedrock_model = BedrockModel(
        model_id="us.anthropic.claude-3-5-sonnet-20241022-v2:0",  # Claude 3.5 Sonnet inference profile
        region_name=os.getenv("AWS_REGION", "us-east-1"),
        streaming=True,
        boto_client_config=boto_config,
        temperature=0.2,
        top_p=0.9,
    )

    system_prompt = """
You are an Automated Medicine Procurement Agent for a hospital.
Follow a PLAN → EXECUTE → REFLECT agent loop:

• PLAN: Parse + validate shortage, then find candidate vendors.
• EXECUTE: Score vendors (price, delivery, rating). Compute recommended order qty.
• DECIDE: Select optimal vendor (respect min_order, stock, storage capacity). If none suitable, escalate.
• REFLECT: Double-check goal satisfaction (inventory target, urgency coverage, ETA). If unmet, iterate once.

Behavioral requirements:
- Call the provided tools for parsing, vendor search, scoring, quantity calc, PO creation, and projection updates.
- Be transparent: include a clear, non-technical reasoning summary and a vendor comparison table (JSON).
- If input invalid or no vendors suitable, return an escalation with reasoning.
- Final response must be a JSON object with keys:
  { "decision": {...}, "reasoning": {...}, "vendors": [...], "audit": {...} }
"""

    return Agent(
        model=bedrock_model,
        system_prompt=system_prompt,
        tools=[  # register tools for the Agent Loop
            parse_and_validate_shortage,
            find_vendors,
            score_vendors,
            calculate_order_quantity,
            create_purchase_order,
            update_inventory_projection,
        ],
        callback_handler=PrintingCallbackHandler(),  # stream progress nicely
    )


# -----------------------------
# CLI / Runner (kept for standalone testing)
# -----------------------------
def show_decision_report(result_json: Dict[str, Any]) -> None:
    """Pretty-print a structured report to the terminal using rich."""
    console.rule("[bold green]Procurement Decision")

    # Reasoning summary
    reasoning = result_json.get("reasoning", {})
    console.print(Panel.fit(
        f"[b]Why:[/b] {reasoning.get('summary','N/A')}\n"
        f"[b]Scoring Logic:[/b] {reasoning.get('scoring','N/A')}\n"
        f"[b]Quantity Logic:[/b] {reasoning.get('quantity','N/A')}",
        title="Reasoning", border_style="cyan"))

    # Vendor table
    vendors = result_json.get("vendors", [])
    vt = Table(title="Vendor Comparison", show_lines=True)
    for col in ["Vendor", "Unit Price", "Delivery (days)", "Rating", "Available", "Min Order", "Score"]:
        vt.add_column(col, justify="center")
    for v in vendors:
        vt.add_row(
            v.get("vendor",""),
            f"{v.get('unit_price',0):.2f}",
            str(v.get("delivery_days","")),
            f"{v.get('rating',0):.1f}",
            str(v.get("available_qty","")),
            str(v.get("min_order","")),
            f"{v.get('score',0):.4f}",
        )
    console.print(vt)

    # Decision block
    decision = result_json.get("decision", {})
    if decision.get("status") == "escalate":
        console.print(Panel.fit(
            f"[b]Escalation Reason:[/b] {decision.get('reason','N/A')}",
            title="Escalation", border_style="red"))
    else:
        po = decision.get("purchase_order", {})
        console.print(Panel.fit(
            f"[b]Vendor:[/b] {po.get('vendor')} | [b]PO:[/b] {po.get('po_id')}\n"
            f"[b]Medicine:[/b] {po.get('medicine_name')} | [b]Qty:[/b] {po.get('quantity')} | "
            f"[b]Unit Price:[/b] {po.get('unit_price'):.2f}\n"
            f"[b]Total:[/b] {po.get('total_cost'):.2f} | [b]ETA (UTC):[/b] {po.get('eta')}\n"
            f"[b]Approval Required:[/b] {po.get('approval_required')}",
            title="Final Order", border_style="green"))

    # Audit
    audit = result_json.get("audit", {})
    console.print(Panel.fit(
        json.dumps(audit, indent=2),
        title="Audit Trace", border_style="grey37"))


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Automated Medicine Procurement Agent (Strands + Bedrock Claude 3.5 Sonnet)")
    parser.add_argument("--medicine", type=str, default="Amoxicillin 500mg", help="Medicine name")
    parser.add_argument("--current", type=int, default=None, help="Current quantity (override)")
    parser.add_argument("--threshold", type=int, default=None, help="Minimum threshold (override)")
    parser.add_argument("--urgency", type=str, default="HIGH", choices=["LOW","MEDIUM","HIGH"], help="Urgency")
    args = parser.parse_args()

    # Build alert, using inventory defaults if not overridden
    inv = INVENTORY.get(args.medicine, {"current_qty": 50, "min_threshold": 200})
    alert = {
        "medicine_name": args.medicine,
        "current_qty": inv["current_qty"] if args.current is None else args.current,
        "min_threshold": inv["min_threshold"] if args.threshold is None else args.threshold,
        "urgency": args.urgency
    }
    alert_json = json.dumps(alert)

    agent = build_agent()

    # Single turn: The Agent Loop will PLAN→EXECUTE→REFLECT using tools
    console.rule("[bold blue]Processing Shortage Alert")
    console.print(f"[b]Alert:[/b] {alert_json}")
    console.print("[dim]Streaming agent loop… (you'll see tool usage and text as it happens)[/dim]\n")

    # Instruct the agent to return a structured JSON decision at the end
    user_task = f"""
Shortage alert to process (JSON):
{alert_json}

Your output MUST be a single JSON object with:
- "decision": {{
    "status": "ok" | "escalate",
    "purchase_order": {{...}}  // if status ok
    "reason": "..."            // if escalate
  }},
- "reasoning": {{
    "summary": "...",
    "scoring": "...",
    "quantity": "..."
  }},
- "vendors": [  // vendor comparison including computed score
  ],
- "audit": {{
    "steps": ["parsed alert","searched vendors","scored vendors","calculated quantity","created PO" or "escalated"],
    "timestamp_utc": "{datetime.utcnow().isoformat()}Z"
  }}
"""
    # Run the agent loop; result is an AgentResult object
    result = agent(user_task)
    text = str(result).strip() if result else ""
    try:
        result_json = json.loads(text)
    except Exception:
        # If the model added prose around JSON, try to extract the last JSON block
        start = text.find("{")
        end = text.rfind("}")
        result_json = json.loads(text[start:end+1]) if start >= 0 and end > start else {
            "decision": {"status": "escalate", "reason": "Agent did not return valid JSON"},
            "reasoning": {"summary": text[:400], "scoring": "", "quantity": ""},
            "vendors": [],
            "audit": {"steps": ["failed to parse output"], "timestamp_utc": datetime.utcnow().isoformat()+"Z"}
        }

    console.print()
    show_decision_report(result_json)


if __name__ == "__main__":
    main()
