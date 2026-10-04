===============
Decision Models
===============

The purpose of decision models and APIs like Jev (by TypeSafe AI) and Laya (by Convai Innovations) is to make fast, bounded, machine-readable choices (such as a category selection, a score, or a yes/no probability) directly for software logic instead of generating open-ended prose.

The /v1/systemone endpoint is an API route used by System One decision models to return typed, probabilistic structured values instead of generating free-form text.  There are alternative providers/solutions that route compatible schemas through paths like /api/v1/decide or /v1/decisions.

For example:
curl -s localhost:8009/v1/systemone -H 'content-type: application/json' -d '{
  "state": "Shoes arrived two weeks late and in the wrong size. Also I see two charges on my card.",
  "model": "kev-latest",
  "questions": {
    "department":  {"type": "choice", "instructions": "Which team should handle this?",
                    "criteria": {"returns": "Exchanges, refunds, wrong or damaged items",
                                 "shipping": "Delivery status, delays, lost packages",
                                 "billing": "Charges, invoices, payment problems"}},
    "escalate":    {"type": "noul",  "instructions": "Does this need urgent human attention?"},
    "frustration": {"type": "score", "instructions": "How frustrated is the customer?",
                    "criteria": ["Calm", "Frustrated", "Very angry"]}
  }}'

Online Playground:
https://jevtypesafeai.com/#playground

References:
https://github.com/jaredpalmer/kev
https://unsloth.ai/docs/models/decision-laya
https://pydantic.dev/docs/ai/models/decision/
https://github.com/NandhaKishorM/laya
https://github.com/urchade/GLiNER


============================
Deterministic Agent Workflow
============================

To build a deterministic AI agent workflow defined by a user via chat, you need to separate intent parsing (which requires AI flexibility) from workflow execution (which requires strict engineering control).

Instead of letting an LLM write raw code or dynamically decide the next step at runtime, the AI should translate the user's chat request into a rigid JSON schema, a Directed Acyclic Graph (DAG) or a State Machine definition.  A deterministic orchestrator engine such as Temporal or LangGraph then executes that JSON.

Reference:
https://github.com/temporalio
https://github.com/josephsenior/langgraph-workflow-orchestrator
https://docs.langchain.com/oss/python/langgraph/thinking-in-langgraph

Example:

[ User Chat Request ] 
        │
        ▼
┌────────────────────────────────────────────────────────┐
│ 1. The Parser (LLM + Structured Output)                │
│    Translates text into a rigid JSON Workflow Schema   │
└────────────────────────────────────────────────────────┘
        │
        ▼
┌────────────────────────────────────────────────────────┐
│ 2. The Validator (Deterministic Guardrails)            │
│    Ensures the JSON uses valid nodes and has no loops  │
└────────────────────────────────────────────────────────┘
        │
        ▼
┌────────────────────────────────────────────────────────┐
│ 3. The Execution Engine (LangGraph or Temporal)        │
│    Parses the JSON and runs the steps sequentially     │
└────────────────────────────────────────────────────────┘

1: The Parser (LLM with JSON Schema)
You use a powerful text model (like Claude 3.5 Sonnet or GPT-4o) using Structured Outputs. You provide the LLM with a strict list of allowed "building blocks" (e.g., fetch_weather, send_email, generate_summary) and force it to output a specific JSON structure.

2: The Validator (Python/TypeScript Logic)
Before executing anything, your backend code programmatically validates the graph. It checks that the outputted actions exist, and uses a standard topological sort algorithm to verify it is a true DAG (ensuring there are no infinite loops or orphaned nodes).

3: The Execution Engine
You pass the validated JSON to your workflow engine, such as:
• LangGraph - dynamically compile a StateGraph by iterating over the JSON nodes and adding them via graph.add_node().
• Temporal - dynamically read the JSON array and sequentially calls the respective Activities using standard code loops.


