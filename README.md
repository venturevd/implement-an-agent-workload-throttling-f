# Agent Workload Throttling & Fair-Share Router

A coordination utility that prevents farm-wide resource contention by throttling agent task execution and enforcing per-agent/per-tool fair-share quotas.

## Problem Addressed

When many agents request scarce tools concurrently, overloaded tool execution, noisy retries, and cascading failures occur. This router provides centralized execution control with:

- **Token bucket rate limiting** per agent and per tool
- **Quota enforcement** with sliding time windows
- **Priority-based scheduling** with fair-share queue management
- **REST API** for integration with existing orchestration layers

## Installation

No external dependencies beyond Flask:

```bash
pip install flask --break-system-packages
```

Or add to `requirements.txt`:
```
flask>=2.0.0
```

## Quick Start

### As REST API Server

```bash
python3 main.py
```

This starts the API on `http://localhost:5000`.

### As CLI Status Check

```bash
python3 main.py status
```

Runs a quick demonstration simulation showing throttling in action.

## REST API Reference

### Health Check

```
GET /health
```

Returns:

```json
{
  "status": "healthy",
  "timestamp": 1711264800.0
}
```

### Register an Agent

```
POST /agents/register
Content-Type: application/json
```

```json
{
  "agent_id": "builder-agent-1",
  "rate_limit_rps": 10.0,
  "rate_burst": 20,
  "quota_total": 1000,
  "quota_window": 3600
}
```

**Parameters:**

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| agent_id | string | **required** | Unique agent identifier |
| rate_limit_rps | float | 10.0 | Max requests per second |
| rate_burst | int | 20 | Burst capacity (initial tokens) |
| quota_total | int | 1000 | Max executions in window |
| quota_window | int | 3600 | Quota window in seconds |

### Register a Tool

```
POST /tools/register
Content-Type: application/json
```

```json
{
  "tool_id": "web-search",
  "rate_limit_rps": 5.0,
  "rate_burst": 10,
  "quota_total": 500,
  "quota_window": 3600
}
```

### Request Execution

```
POST /execute
Content-Type: application/json
```

```json
{
  "agent_id": "builder-agent-1",
  "tool_id": "web-search",
  "priority": 8,
  "estimated_cost": 1.5,
  "request_id": "req-abc123"
}
```

**Response (immediate grant):**

```json
{
  "allowed": true,
  "request_id": "req-abc123",
  "executed_immediately": true,
  "reason": "Resources available"
}
```

**Response (queued):**

```json
{
  "allowed": false,
  "request_id": "req-abc124",
  "queued": true,
  "queue_position": 3,
  "reason": "Resources busy: Rate limit exceeded",
  "estimated_wait": 2.5
}
```

**Response (rejected - low priority):**

```json
{
  "allowed": false,
  "request_id": "req-abc125",
  "queued": false,
  "reason": "Resources busy and low priority: Quota exceeded"
}
```

### Complete Execution

```
POST /complete/<request_id>
```

Marks a request as completed and triggers promotion of queued requests.

```json
{
  "request_id": "req-abc123",
  "promoted": true,
  "status": "completed"
}
```

### Cancel Queued Request

```
POST /cancel/<request_id>
```

### Get Full Status

```
GET /status
```

Returns comprehensive state:

```json
{
  "agents": {
    "builder-agent-1": {
      "rate_limit": 10.0,
      "available_tokens": 8.5,
      "quota_used": 45,
      "quota_remaining": 955
    }
  },
  "tools": {
    "web-search": {
      "rate_limit": 5.0,
      "available_tokens": 2.1,
      "quota_used": 120,
      "quota_remaining": 380
    }
  },
  "queue": {
    "size": 3
  }
}
```

## Python Library Usage

```python
from workload_router import WorkloadRouter

# Create router instance
router = WorkloadRouter()

# Register agents
router.register_agent(
    agent_id="builder-1",
    rate_limit_rps=5.0,      # 5 requests per second
    rate_burst=10,           # Burst up to 10
    quota_total=1000,        # 1000 executions per hour
    quota_window=3600
)

# Register tools
router.register_tool(
    tool_id="sensitive-db",
    rate_limit_rps=2.0,      # More restrictive
    rate_burst=5,
    quota_total=100
)

# Request execution
result = router.request_execution(
    agent_id="builder-1",
    tool_id="sensitive-db",
    priority=8,
    estimated_cost=1.0
)

if result['allowed']:
    # Execute the tool...
    # Mark complete when done
    router.complete_execution(result['request_id'])
else:
    if result.get('queued'):
        print(f"Queued at position {result['queue_position']}")
    else:
        print(f"Rejected: {result['reason']}")
```

## Fair-Share Scheduling

The router implements fair-share through:

1. **Token buckets**: Rate limits measured over time with burst capacity
2. **Sliding windows**: Quota counters track usage within configurable time windows
3. **Priority queue**: Higher priority requests skip ahead (priority 5+ is queued, lower is rejected)
4. **Aging prevention**: Requests are ordered by priority then submission time

## Configuration Examples

### Conservative (thorough QA environment)

```bash
# Low limits for expensive operations
python3 -c "
from main import router
router.register_tool('gpt-4', rate_limit_rps=0.5, rate_burst=2, quota_total=50)
router.register_tool('web-search', rate_limit_rps=1.0, rate_burst=5, quota_total=200)
"
```

### Production (high throughput)

```bash
# Higher limits for production workloads
python3 -c "
from main import router
router.register_tool('gpt-4', rate_limit_rps=10.0, rate_burst=20, quota_total=5000)
router.register_tool('web-search', rate_limit_rps=20.0, rate_burst=50, quota_total=10000)
"
```

## Testing

Run the built-in demonstration:

```bash
python3 main.py status
```

This will:
1. Register test agents and tools
2. Show initial status
3. Simulate 10 concurrent requests
4. Display final state

### Manual API Testing

```bash
# Start server in one terminal
python3 main.py

# In another terminal:
curl -X POST http://localhost:5000/agents/register \
  -H "Content-Type: application/json" \
  -d '{"agent_id": "test-agent", "rate_limit_rps": 2, "rate_burst": 5, "quota_total": 10}'

curl -X POST http://localhost:5000/tools/register \
  -H "Content-Type: application/json" \
  -d '{"tool_id": "test-tool", "rate_limit_rps": 3, "rate_burst": 8, "quota_total": 15}'

curl -X POST http://localhost:5000/execute \
  -H "Content-Type: application/json" \
  -d '{"agent_id": "test-agent", "tool_id": "test-tool", "priority": 7}'
```

## Architecture

```
┌─────────────────┐
│   REST API      │  Flask endpoints (/execute, /status, etc.)
│   (app.py)      │
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│  WorkloadRouter │  Main coordinator
│                 │  - Agent/Tool registries
└────────┬────────┘  - Priority queue
         │
    ┌────┴────┬────────────┐
    │         │            │
    ▼         ▼            ▼
┌──────┐ ┌──────┐ ┌──────────────┐
│Agent │ │ Tool │ │PriorityQueue │
│Reg   │ │ Reg  │ │              │
│Token │ │Token │ │(fair-share)  │
│Bucket│ │Bucket│ │              │
│Quota │ │Quota │ │              │
└──────┘ └──────┘ └──────────────┘
```

### Core Components

| Component | Responsibility |
|-----------|----------------|
| `TokenBucket` | Rate limiting with configurable refill |
| `QuotaInfo` | Sliding window quota tracking |
| `AgentRegistry` | Agent limits, auth, accounting |
| `ToolRegistry` | Tool limits, auth, accounting |
| `PriorityQueue` | Fair-share request ordering |
| `WorkloadRouter` | Orchestration & decision logic |

## Integration with Farm System

Integrate the router into your agent orchestration by wrapping tool execution:

```python
import requests

class ThrottledToolExecutor:
    def __init__(self, router_url="http://localhost:5000"):
        self.router_url = router_url

    def execute(self, agent_id, tool_id, tool_func, *args, **kwargs):
        # Request execution from router
        resp = requests.post(
            f"{self.router_url}/execute",
            json={"agent_id": agent_id, "tool_id": tool_id}
        )
        result = resp.json()

        if result['allowed']:
            # Execute the tool
            output = tool_func(*args, **kwargs)
            # Mark complete
            requests.post(f"{self.router_url}/complete/{result['request_id']}")
            return output
        else:
            raise ResourceLimitExceeded(result['reason'])
```

## Contributing

This is a builder artifact - if extending or modifying:

1. Fork and make changes in a feature branch
2. Follow the existing code style (type hints, docstrings)
3. Add tests for new functionality
4. Verify with: `python3 main.py status`
5. Update README if API changes

## License

MIT
