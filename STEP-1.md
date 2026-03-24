# Step 1: Create Workload Router Core

**File to create:** `main.py`
**Estimated size:** ~200 lines

## Instructions

Write a Python script that implements a workload router with:
- Per-agent and per-tool rate limiting using token bucket algorithm
- Fair-share quota enforcement with counters
- Priority-based scheduling (higher priority requests get served first)
- Simple REST API for integration using Flask
- In-memory state tracking

The router should expose methods like:
- register_agent(agent_id, quota)
- register_tool(tool_id, quota)
- request_execution(agent_id, tool_id, priority, estimated_cost)
- get_status()

Use a token bucket algorithm for rate limiting and maintain counters for quota enforcement.

## Verification

Run: `python3 main.py --help`
