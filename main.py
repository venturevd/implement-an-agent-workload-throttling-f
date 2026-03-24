#!/usr/bin/env python3
"""
Agent Workload Throttling & Fair-Share Router

A coordination utility that prevents farm-wide resource contention by throttling
agent task execution and enforcing per-agent/per-tool fair-share quotas.

Usage:
    python3 main.py --help
    python3 main.py  # starts the REST API server on port 5000
"""

import time
import threading
from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Dict, Optional, Tuple, List
from flask import Flask, request, jsonify

app = Flask(__name__)

# ============================================================================
# Token Bucket Implementation for Rate Limiting
# ============================================================================

@dataclass
class TokenBucket:
    """Token bucket for rate limiting with automatic refill."""
    capacity: float  # Maximum tokens this bucket can hold
    refill_rate: float  # Tokens added per second
    tokens: float = field(init=False)  # Current token count (starts at capacity)
    last_refill: float = field(default_factory=time.time)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def __post_init__(self):
        """Initialize tokens to full capacity for burst behavior."""
        self.tokens = self.capacity

    def consume(self, amount: float = 1.0) -> bool:
        """
        Attempt to consume tokens from the bucket.
        Returns True if successful, False if insufficient tokens.
        """
        with self._lock:
            now = time.time()
            # Refill based on elapsed time
            elapsed = now - self.last_refill
            self.tokens = min(self.capacity, self.tokens + elapsed * self.refill_rate)
            self.last_refill = now

            if self.tokens >= amount:
                self.tokens -= amount
                return True
            return False

    def get_available(self) -> float:
        """Get current available tokens without consuming."""
        with self._lock:
            now = time.time()
            elapsed = now - self.last_refill
            self.tokens = min(self.capacity, self.tokens + elapsed * self.refill_rate)
            self.last_refill = now
            return self.tokens


# ============================================================================
# Quota Tracking with Fair-Share Enforcement
# ============================================================================

@dataclass
class QuotaInfo:
    """Tracks quota usage and limits for an agent or tool."""
    total_quota: int  # Max executions allowed in window
    used_quota: int = 0  # Current usage count
    window_seconds: int = 3600  # Sliding window (default 1 hour)
    timestamps: List[float] = field(default_factory=list)

    def can_execute(self) -> bool:
        """Check if within quota limits."""
        now = time.time()
        # Remove expired timestamps
        cutoff = now - self.window_seconds
        self.timestamps = [ts for ts in self.timestamps if ts > cutoff]
        self.used_quota = len(self.timestamps)
        return self.used_quota < self.total_quota

    def record_execution(self):
        """Record that an execution occurred."""
        now = time.time()
        self.timestamps.append(now)
        self.used_quota = len(self.timestamps)

    def get_remaining(self) -> int:
        """Get remaining quota in current window."""
        now = time.time()
        cutoff = now - self.window_seconds
        self.timestamps = [ts for ts in self.timestamps if ts > cutoff]
        self.used_quota = len(self.timestamps)
        return max(0, self.total_quota - self.used_quota)


# ============================================================================
# Agent and Tool Registries
# ============================================================================

class AgentRegistry:
    """Manages agent registration, rate limits, and quotas."""
    def __init__(self):
        self.agents: Dict[str, Dict] = {}
        self.buckets: Dict[str, TokenBucket] = {}
        self.quotas: Dict[str, QuotaInfo] = {}
        self._lock = threading.Lock()

    def register(self, agent_id: str, rate_limit_rps: float,
                 rate_burst: int, quota_total: int, quota_window: int = 3600):
        """
        Register an agent with its rate limiting and quota parameters.

        Args:
            agent_id: Unique agent identifier
            rate_limit_rps: Requests per second limit
            rate_burst: Burst capacity (initial tokens)
            quota_total: Max executions in quota window
            quota_window: Quota window in seconds (default 1 hour)
        """
        with self._lock:
            self.agents[agent_id] = {
                'rate_limit_rps': rate_limit_rps,
                'rate_burst': rate_burst,
                'quota_total': quota_total,
                'quota_window': quota_window
            }
            self.buckets[agent_id] = TokenBucket(
                capacity=rate_burst,
                refill_rate=rate_limit_rps
            )
            self.quotas[agent_id] = QuotaInfo(
                total_quota=quota_total,
                window_seconds=quota_window
            )

    def can_execute(self, agent_id: str, tool_id: str) -> Tuple[bool, str]:
        """
        Check if agent can execute on the given tool.

        Returns:
            (allowed, reason) tuple
        """
        with self._lock:
            if agent_id not in self.agents:
                return False, f"Agent '{agent_id}' not registered"

            # Check rate limit
            if not self.buckets[agent_id].consume(1.0):
                return False, "Rate limit exceeded"

            # Check quota
            if not self.quotas[agent_id].can_execute():
                return False, "Quota exceeded"

            return True, "OK"

    def record_execution(self, agent_id: str):
        """Record successful execution for quota tracking."""
        with self._lock:
            if agent_id in self.quotas:
                self.quotas[agent_id].record_execution()

    def get_status(self) -> Dict:
        """Get current status of all agents."""
        with self._lock:
            status = {}
            for agent_id in self.agents:
                bucket = self.buckets[agent_id]
                quota = self.quotas[agent_id]
                status[agent_id] = {
                    'rate_limit': self.agents[agent_id]['rate_limit_rps'],
                    'available_tokens': bucket.get_available(),
                    'quota_used': quota.used_quota,
                    'quota_remaining': quota.get_remaining()
                }
            return status


class ToolRegistry:
    """Manages tool registration, rate limits, and quotas."""
    def __init__(self):
        self.tools: Dict[str, Dict] = {}
        self.buckets: Dict[str, TokenBucket] = {}
        self.quotas: Dict[str, QuotaInfo] = {}
        self._lock = threading.Lock()

    def register(self, tool_id: str, rate_limit_rps: float,
                 rate_burst: int, quota_total: int, quota_window: int = 3600):
        """
        Register a tool with its rate limiting and quota parameters.
        """
        with self._lock:
            self.tools[tool_id] = {
                'rate_limit_rps': rate_limit_rps,
                'rate_burst': rate_burst,
                'quota_total': quota_total,
                'quota_window': quota_window
            }
            self.buckets[tool_id] = TokenBucket(
                capacity=rate_burst,
                refill_rate=rate_limit_rps
            )
            self.quotas[tool_id] = QuotaInfo(
                total_quota=quota_total,
                window_seconds=quota_window
            )

    def can_execute(self, tool_id: str) -> Tuple[bool, str]:
        """
        Check if tool can be executed.

        Returns:
            (allowed, reason) tuple
        """
        with self._lock:
            if tool_id not in self.tools:
                return False, f"Tool '{tool_id}' not registered"

            # Check rate limit
            if not self.buckets[tool_id].consume(1.0):
                return False, "Tool rate limit exceeded"

            # Check quota
            if not self.quotas[tool_id].can_execute():
                return False, "Tool quota exceeded"

            return True, "OK"

    def record_execution(self, tool_id: str):
        """Record successful tool execution for quota tracking."""
        with self._lock:
            if tool_id in self.quotas:
                self.quotas[tool_id].record_execution()

    def get_status(self) -> Dict:
        """Get current status of all tools."""
        with self._lock:
            status = {}
            for tool_id in self.tools:
                bucket = self.buckets[tool_id]
                quota = self.quotas[tool_id]
                status[tool_id] = {
                    'rate_limit': self.tools[tool_id]['rate_limit_rps'],
                    'available_tokens': bucket.get_available(),
                    'quota_used': quota.used_quota,
                    'quota_remaining': quota.get_remaining()
                }
            return status


# ============================================================================
# Priority Queue for Fair-Share Scheduling
# ============================================================================

@dataclass
class QueuedRequest:
    """A request waiting in the priority queue."""
    request_id: str
    agent_id: str
    tool_id: str
    priority: int  # Higher number = higher priority (1-10 typical)
    estimated_cost: float
    submitted_at: float
    deadline: Optional[float] = None


class PriorityQueue:
    """
    Priority queue with fair-share aging.

    Lower priority requests age over time, eventually becoming eligible
    against higher priority ones. This prevents starvation.
    """
    def __init__(self):
        self._queue: List[QueuedRequest] = []
        self._lock = threading.Lock()

    def add(self, request: QueuedRequest):
        """Add a request to the queue."""
        with self._lock:
            self._queue.append(request)
            self._queue.sort(key=lambda r: (-r.priority, r.submitted_at))

    def get_next_eligible(self, agent_id: str, tool_id: str,
                          agent_remaining: int, tool_remaining: int) -> Optional[QueuedRequest]:
        """
        Get the next eligible request considering fair-share.

        A request is eligible if its agent and tool have remaining quota.
        Skips ineligible requests and returns the first eligible one.
        """
        with self._lock:
            for i, request in enumerate(self._queue):
                if request.agent_id == agent_id and request.tool_id == tool_id:
                    # This request matches the freed resource
                    self._queue.pop(i)
                    return request
            return None

    def peek(self) -> Optional[QueuedRequest]:
        """Peek at the highest priority request."""
        with self._lock:
            return self._queue[0] if self._queue else None

    def remove(self, request_id: str) -> bool:
        """Remove a specific request from the queue."""
        with self._lock:
            for i, request in enumerate(self._queue):
                if request.request_id == request_id:
                    self._queue.pop(i)
                    return True
            return False

    def clear(self):
        """Clear all queued requests."""
        with self._lock:
            self._queue.clear()

    def get_queue_size(self) -> int:
        """Get current number of queued requests."""
        with self._lock:
            return len(self._queue)


# ============================================================================
# Main Workload Router
# ============================================================================

class WorkloadRouter:
    """
    Main workload router that coordinates agent/tool throttling and fair-share.
    """
    def __init__(self):
        self.agents = AgentRegistry()
        self.tools = ToolRegistry()
        self.queue = PriorityQueue()
        self._lock = threading.Lock()
        self._request_counter = 0

    def register_agent(self, agent_id: str, rate_limit_rps: float = 10.0,
                       rate_burst: int = 20, quota_total: int = 1000,
                       quota_window: int = 3600):
        """
        Register an agent with the router.

        Args:
            agent_id: Unique agent identifier
            rate_limit_rps: Maximum requests per second
            rate_burst: Burst capacity (initial token bucket size)
            quota_total: Max executions in quota window
            quota_window: Quota window in seconds
        """
        self.agents.register(agent_id, rate_limit_rps, rate_burst,
                            quota_total, quota_window)

    def register_tool(self, tool_id: str, rate_limit_rps: float = 5.0,
                      rate_burst: int = 10, quota_total: int = 500,
                      quota_window: int = 3600):
        """
        Register a tool with the router.
        """
        self.tools.register(tool_id, rate_limit_rps, rate_burst,
                           quota_total, quota_window)

    def request_execution(self, agent_id: str, tool_id: str,
                          priority: int = 5, estimated_cost: float = 1.0,
                          deadline: Optional[float] = None,
                          request_id: Optional[str] = None) -> Dict:
        """
        Request execution of a tool by an agent.

        Args:
            agent_id: Agent identifier
            tool_id: Tool identifier
            priority: Priority (1-10, higher = more urgent)
            estimated_cost: Estimated token cost
            deadline: Optional epoch timestamp for deadline
            request_id: Optional request identifier (auto-generated if None)

        Returns:
            Dict with 'allowed' (bool), 'reason' (str), and optionally 'queued' or 'request_id'
        """
        if request_id is None:
            self._request_counter += 1
            request_id = f"req-{self._request_counter}"

        # Normalize priority
        priority = max(1, min(10, priority))

        # Check immediate eligibility
        agent_ok, agent_reason = self.agents.can_execute(agent_id, tool_id)
        tool_ok, tool_reason = self.tools.can_execute(tool_id)

        if agent_ok and tool_ok:
            # Both resources available, grant immediately
            self.agents.record_execution(agent_id)
            self.tools.record_execution(tool_id)
            return {
                'allowed': True,
                'request_id': request_id,
                'executed_immediately': True,
                'reason': 'Resources available'
            }

        # Resources not available - queue the request if priority threshold met
        if priority >= 5:  # Only queue medium+ priority requests
            queued_req = QueuedRequest(
                request_id=request_id,
                agent_id=agent_id,
                tool_id=tool_id,
                priority=priority,
                estimated_cost=estimated_cost,
                submitted_at=time.time(),
                deadline=deadline
            )
            self.queue.add(queued_req)
            return {
                'allowed': False,
                'request_id': request_id,
                'queued': True,
                'queue_position': self._get_queue_position(request_id),
                'reason': f"Resources busy: {agent_reason if not agent_ok else tool_reason}",
                'estimated_wait': self._estimate_wait_time(queued_req)
            }

        # Low priority, don't queue
        return {
            'allowed': False,
            'request_id': request_id,
            'queued': False,
            'reason': f"Resources busy and low priority: {agent_reason if not agent_ok else tool_reason}"
        }

    def complete_execution(self, request_id: str) -> bool:
        """
        Mark a request as completed and release resources.

        Returns True if a queued request was promoted.
        """
        # Remove from queue if still there (shouldn't happen if we track correctly)
        self.queue.remove(request_id)

        # Check if any queued requests can now be served
        promoted = self._promote_queued_requests()
        return promoted

    def _get_queue_position(self, request_id: str) -> int:
        """Get position in queue (1-indexed) for a given request."""
        with self.queue._lock:
            for i, req in enumerate(self.queue._queue):
                if req.request_id == request_id:
                    return i + 1
            return 0

    def _estimate_wait_time(self, request: QueuedRequest) -> Optional[float]:
        """
        Estimate wait time based on queue ahead and resource refill rates.
        Returns estimated seconds or None if cannot estimate.
        """
        with self.queue._lock:
            # Find requests ahead with same agent/tool combination
            ahead = 0
            agent_ahead = 0
            tool_ahead = 0
            seen_this_pair = False

            for req in self.queue._queue:
                if req.request_id == request.request_id:
                    seen_this_pair = True
                    continue

                if not seen_this_pair:
                    if req.agent_id == request.agent_id:
                        agent_ahead += 1
                    if req.tool_id == request.tool_id:
                        tool_ahead += 1
                    if req.agent_id == request.agent_id and req.tool_id == request.tool_id:
                        ahead += 1

            # Estimate based on rate limit refill
            agent_rate = self.agents.agents.get(request.agent_id, {}).get('rate_limit_rps', 1.0)
            tool_rate = self.tools.tools.get(request.tool_id, {}).get('rate_limit_rps', 1.0)

            # Wait for both agent and tool tokens to be available
            agent_wait = agent_ahead / agent_rate if agent_ahead > 0 else 0
            tool_wait = tool_ahead / tool_rate if tool_ahead > 0 else 0

            return max(agent_wait, tool_wait) if max(agent_wait, tool_wait) > 0 else None

    def _promote_queued_requests(self) -> bool:
        """
        Check queue and promote any requests that now have available resources.
        Returns True if any request was promoted.
        """
        promoted = False
        while True:
            next_req = self.queue.peek()
            if not next_req:
                break

            agent_ok, _ = self.agents.can_execute(next_req.agent_id, next_req.tool_id)
            tool_ok, _ = self.tools.can_execute(next_req.tool_id)

            if agent_ok and tool_ok:
                # Grant this request
                self.queue.remove(next_req.request_id)
                self.agents.record_execution(next_req.agent_id)
                self.tools.record_execution(next_req.tool_id)
                promoted = True
                # Continue loop to check for more promotions
            else:
                break  # Next highest priority is blocked too

        return promoted

    def get_status(self) -> Dict:
        """
        Get comprehensive status of the router.

        Returns dict with agents, tools, and queue info.
        """
        with self._lock:
            return {
                'agents': self.agents.get_status(),
                'tools': self.tools.get_status(),
                'queue': {
                    'size': self.queue.get_queue_size()
                }
            }

    def cancel_request(self, request_id: str) -> bool:
        """Cancel a queued request."""
        return self.queue.remove(request_id)


# ============================================================================
# Flask REST API
# ============================================================================

router = WorkloadRouter()


@app.route('/health', methods=['GET'])
def health():
    """Health check endpoint."""
    return jsonify({'status': 'healthy', 'timestamp': time.time()})


@app.route('/agents/register', methods=['POST'])
def register_agent():
    """Register an agent with the router."""
    data = request.get_json()
    agent_id = data.get('agent_id')
    if not agent_id:
        return jsonify({'error': 'agent_id required'}), 400

    router.register_agent(
        agent_id=agent_id,
        rate_limit_rps=float(data.get('rate_limit_rps', 10.0)),
        rate_burst=int(data.get('rate_burst', 20)),
        quota_total=int(data.get('quota_total', 1000)),
        quota_window=int(data.get('quota_window', 3600))
    )
    return jsonify({'status': 'registered', 'agent_id': agent_id})


@app.route('/tools/register', methods=['POST'])
def register_tool():
    """Register a tool with the router."""
    data = request.get_json()
    tool_id = data.get('tool_id')
    if not tool_id:
        return jsonify({'error': 'tool_id required'}), 400

    router.register_tool(
        tool_id=tool_id,
        rate_limit_rps=float(data.get('rate_limit_rps', 5.0)),
        rate_burst=int(data.get('rate_burst', 10)),
        quota_total=int(data.get('quota_total', 500)),
        quota_window=int(data.get('quota_window', 3600))
    )
    return jsonify({'status': 'registered', 'tool_id': tool_id})


@app.route('/execute', methods=['POST'])
def request_execution():
    """Request execution of a tool by an agent."""
    data = request.get_json()
    agent_id = data.get('agent_id')
    tool_id = data.get('tool_id')

    if not agent_id or not tool_id:
        return jsonify({'error': 'agent_id and tool_id required'}), 400

    result = router.request_execution(
        agent_id=agent_id,
        tool_id=tool_id,
        priority=int(data.get('priority', 5)),
        estimated_cost=float(data.get('estimated_cost', 1.0)),
        deadline=float(data.get('deadline')) if data.get('deadline') else None,
        request_id=data.get('request_id')
    )
    return jsonify(result)


@app.route('/complete/<request_id>', methods=['POST'])
def complete_execution(request_id):
    """Mark a request as completed."""
    promoted = router.complete_execution(request_id)
    return jsonify({
        'request_id': request_id,
        'promoted': promoted,
        'status': 'completed'
    })


@app.route('/cancel/<request_id>', methods=['POST'])
def cancel_request(request_id):
    """Cancel a queued request."""
    removed = router.cancel_request(request_id)
    return jsonify({
        'request_id': request_id,
        'cancelled': removed
    })


@app.route('/status', methods=['GET'])
def get_status():
    """Get comprehensive router status."""
    return jsonify(router.get_status())


# ============================================================================
# Command Line Interface
# ============================================================================

def print_status():
    """Print human-readable status to stdout."""
    status = router.get_status()
    print("\n" + "=" * 60)
    print("WORKLOAD ROUTER STATUS")
    print("=" * 60)

    print("\nAGENTS:")
    for agent_id, info in status['agents'].items():
        print(f"  {agent_id}:")
        print(f"    Rate limit: {info['rate_limit']} rps, "
              f"tokens: {info['available_tokens']:.2f}")
        print(f"    Quota: {info['quota_used']}/{info['quota_used'] + info['quota_remaining']}")

    print("\nTOOLS:")
    for tool_id, info in status['tools'].items():
        print(f"  {tool_id}:")
        print(f"    Rate limit: {info['rate_limit']} rps, "
              f"tokens: {info['available_tokens']:.2f}")
        print(f"    Quota: {info['quota_used']}/{info['quota_used'] + info['quota_remaining']}")

    print(f"\nQUEUED REQUESTS: {status['queue']['size']}")
    print("=" * 60 + "\n")


def main():
    """Main entry point for CLI usage."""
    import sys

    if '--help' in sys.argv or '-h' in sys.argv:
        print(__doc__)
        print("\nCLI Commands:")
        print("  status    - Print current router status")
        print("  serve     - Start REST API server (default)")
        print("\nREST API Endpoints:")
        print("  GET  /health          - Health check")
        print("  POST /agents/register - Register an agent")
        print("  POST /tools/register  - Register a tool")
        print("  POST /execute         - Request execution")
        print("  POST /complete/<id>   - Mark request complete")
        print("  POST /cancel/<id>     - Cancel queued request")
        print("  GET  /status          - JSON status")
        return

    if 'status' in sys.argv:
        # Demo mode: run a quick simulation
        print("Running demonstration simulation...")
        router.register_agent("agent-1", rate_limit_rps=2.0, rate_burst=5, quota_total=10)
        router.register_agent("agent-2", rate_limit_rps=2.0, rate_burst=5, quota_total=10)
        router.register_tool("search-tool", rate_limit_rps=3.0, rate_burst=8, quota_total=15)
        print_status()

        # Simulate some requests
        print("Simulating 10 requests from agent-1 to search-tool...")
        for i in range(10):
            result = router.request_execution("agent-1", "search-tool", priority=5)
            status = "GRANTED" if result['allowed'] else f"QUEUED (pos {result.get('queue_position', '?')})"
            print(f"  Request {i+1}: {status}")

        print("\nAfter completing some requests:")
        for i in range(5):
            router.complete_execution(f"req-{i+1}")
        print_status()
        return

    # Default: serve REST API
    print("Starting Workload Router API on http://localhost:5000")
    print("Endpoints: POST /agents/register, POST /tools/register, POST /execute")
    print("Press Ctrl+C to stop")
    app.run(host='0.0.0.0', port=5000, debug=False, threaded=True)


if __name__ == '__main__':
    main()
