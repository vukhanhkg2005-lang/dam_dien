"""LangGraph nodes for planning, safe retry, conversation and durable approval."""
import json
import logging
import time
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
from dataclasses import dataclass, field
from functools import wraps
from typing import Any, Callable, Literal, TypedDict

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import ToolNode
from langgraph.runtime import Runtime
from langgraph.types import Command, interrupt
from langsmith import tracing_context

from ..assistant_nlu import extract
from ..assistant_scope import normalize, question_cues
from ..highway import Curve
from ..intent import HOLD, render_answer
from ..manuals.answer import resolve
from ..vehicles import Vehicle
from .dialogue import invoke_tool, route_question
from .safety import validate_plan
from .tools import READ_TOOLS, search_nearby_places

LOG = logging.getLogger("ev")
MAX_PLAN_ATTEMPTS = 3
DRIVING_WORD_LIMIT = 24
NODE_OBSERVER = ContextVar("node_observer", default=lambda _: nullcontext())


class Segment(TypedDict):
    id: str
    km: float
    highway_km: float


class AgentState(TypedDict, total=False):
    action: Literal["plan", "incident", "charge", "ask", "review"]
    vehicle_profile: dict[str, Any]
    soc_current: float
    route_segments: list[Segment]
    weather: str
    active_incident: str | None
    proposed_plan: dict | None
    user_approval_status: Literal["waiting", "accepted", "rejected"]
    driving_mode: bool
    conversation_history: list[dict]
    extraction: dict
    messages: list
    selected_tool: dict
    manual: dict | None
    sources: list[dict]
    retrieval: str | None
    visit_category: str | None
    trial_result: dict
    review: dict
    answer: str
    attempts: int
    excluded_stations: list[str]
    violation: str | None
    option: dict | None
    fingerprint: str
    review_revision: int


@dataclass
class RequestContext:
    trip: dict | None = None
    route: dict | None = None
    vehicle: Vehicle | None = None
    curve: Curve | None = None
    calculate: Callable[[tuple[str, ...]], tuple[dict | None, dict | None]] | None = None
    question: str = ""
    restricted: bool = False
    remote: Callable | None = None
    plan_trip: Callable | None = None
    review_charge: Callable | None = None
    compare_risk: Callable | None = None
    simulate_event: Callable | None = None
    trials: dict = field(default_factory=dict)
    timing: list[dict] = field(default_factory=list)


def traced(node):
    @wraps(node)
    def timed(state: AgentState, runtime: Runtime[RequestContext]):
        start = time.perf_counter_ns()
        try:
            with NODE_OBSERVER.get()(node.__name__):
                return node(state, runtime)
        finally:
            runtime.context.timing.append({"node": node.__name__, "ms": round((time.perf_counter_ns() - start) / 1e6, 3)})
    return timed


def telemetry(context):
    route, vehicle, trip = context.route, context.vehicle, context.trip
    if not trip or not route or not vehicle:
        return {}
    return {
        "vehicle_profile": vehicle.public(), "soc_current": trip["soc"], "weather": trip["weather"],
        "route_segments": [{"id": node["id"], "km": node["km"], "highway_km": node.get("highway_km", 0)}
                           for node in route["nodes"]],
    }


def plan_attempt(state, context):
    excluded = tuple(state.get("excluded_stations", ()))
    candidate, option = context.calculate(excluded)
    return {"proposed_plan": candidate, "option": option, "attempts": state.get("attempts", 0) + 1}


@traced
def telemetry_and_planner_node(state: AgentState, runtime: Runtime[RequestContext]):
    return telemetry(runtime.context) | plan_attempt(state, runtime.context)


@traced
def incident_replan_node(state: AgentState, runtime: Runtime[RequestContext]):
    return telemetry(runtime.context) | plan_attempt(state, runtime.context)


@traced
def safety_validator_node(state: AgentState, runtime: Runtime[RequestContext]):
    context = runtime.context
    violation = validate_plan(context.route, context.vehicle, context.trip, state.get("proposed_plan"))
    if not violation:
        return {"violation": None}
    blocked = list(state.get("excluded_stations", ()))
    if violation.station and violation.station not in blocked:
        blocked.append(violation.station)
    return {"violation": violation.reason, "excluded_stations": blocked, "proposed_plan": None}


def after_validation(state: AgentState):
    reason = state.get("violation")
    if reason and reason != "unreachable" and state["attempts"] < MAX_PLAN_ATTEMPTS:
        return "incident_replan_node"
    return END


@traced
def intent_router_node(state: AgentState, runtime: Runtime[RequestContext]):
    context = runtime.context
    if context.restricted:
        return {"extraction": extract(""), "manual": None}
    active = context.trip and context.trip["state"] in ("active", "pending")
    history = state.get("conversation_history", [])
    manual = resolve(normalize(context.question), history[-1] if history else {},
                     context.vehicle.id if context.vehicle else None)
    remote = context.remote if active and not state["driving_mode"] and not manual else None
    return {"extraction": extract(context.question, remote=remote), "manual": manual}


@traced
def tool_planner_node(state: AgentState, runtime: Runtime[RequestContext]):
    if runtime.context.restricted:
        return {"answer": HOLD}
    return route_question(state, runtime.context)


def trace_tool(request, execute):
    start = time.perf_counter_ns()
    with NODE_OBSERVER.get()(request.tool.name):
        response = execute(request)
    request.runtime.context.timing.append({
        "node": "trip_tools", "tool": request.tool.name, "status": response.status,
        "ms": round((time.perf_counter_ns() - start) / 1e6, 3),
    })
    return response


def after_tool(state: AgentState):
    message = state["messages"][-1]
    if (state.get("visit_category") and not state["driving_mode"] and message.status == "success"
            and json.loads(message.content).get("review")):
        return "plan_visit_node"
    return "response_synthesizer_node"


@traced
def plan_visit_node(state: AgentState, runtime: Runtime[RequestContext]):
    """Use only the selected safe option, never an arbitrary time from the question."""
    result = json.loads(state["messages"][-1].content)
    edit = result["review"]["edit"]
    visit = invoke_tool(search_nearby_places, station_id=edit["station_id"], minutes=edit["minutes"],
                        category=state["visit_category"])
    selection = {**state["selected_tool"], "visit_category": state["visit_category"]}
    return {"messages": visit["messages"], "selected_tool": selection,
            "trial_result": result, "visit_category": None}


def combine_trial_and_visit(trial, visit):
    """Keep the reserve warning intact, even for a long point-of-interest name."""
    for first, second in (("answer", "answer"), ("short", "answer"), ("short", "short")):
        detail = visit[second] if visit else "Chưa kiểm tra được tiện ích tại trạm."
        combined = trial[first].rstrip() + " " + detail
        if len(combined) <= 160:
            return combined
    return trial["short"]


def driving_answer(trip, label):
    if label == "other":
        return HOLD
    if not trip:
        return "Hãy lập hành trình để kiểm tra pin và trạm sạc."
    if trip["state"] == "blocked":
        return "Dừng tại nơi an toàn. Kiểm tra pin và trạm sạc trước khi đi tiếp."
    if trip["state"] == "pending":
        return "Đang chờ duyệt. Hãy dừng xe ở nơi an toàn để xem phương án mới."
    if trip["state"] == "completed":
        return f'Đã đến đích. Pin mô phỏng còn {trip["soc"]:g}%.'
    active = trip["active"]
    first = next(iter(active["stops"]), None)
    if label == "charge" and first:
        total = sum(stop["charge_min"] + stop.get("queue_min", 0) for stop in active["stops"])
        return f'Sạc và chờ tổng {total:g} phút. Lần tới sạc {first["charge_min"]:g} phút.'
    if label == "amenity":
        activity = first.get("activity") if first else None
        if activity and len(activity["name"].split()) <= 10:
            return f'Ghé {activity["name"]}. Cả đi và về {activity["total_min"]:g} phút.'
        return "Xem gợi ý quanh trạm khi xe đã dừng."
    if label == "weather":
        weather = "mưa" if trip["weather"] == "rain" else "khô ráo"
        return f'Thời tiết giả lập: {weather}. Pin thấp nhất dự kiến {active["min_soc"]:g}%.'
    if label == "route" and first and len(first["name"].split()) <= 10:
        return f'Trạm kế tiếp {first["name"]}. Pin khi tới dự kiến {first["arrival_soc"]:g}%.'
    if not first and label in ("charge", "route"):
        return "Theo kế hoạch, đi thẳng đến đích."
    return f'Pin hiện tại {trip["soc"]:g}%. Dự phòng thấp nhất dự kiến {active["min_soc"]:g}%.'


@traced
def response_synthesizer_node(state: AgentState, runtime: Runtime[RequestContext]):
    context = runtime.context
    label = state["extraction"]["intent"]
    turn = {"intent": label}
    review = None
    citations = {}
    if state.get("messages"):
        message = state["messages"][-1]
        output = json.loads(message.content) if message.status == "success" else None
        trial = state.get("trial_result")
        result = trial or output
        if result:
            answer = result["short" if state["driving_mode"] else "answer"]
            turn.update(state["selected_tool"])
            if turn["tool"] == "lookup_manual":
                citations = {"sources": result.get("sources", []), "retrieval": result.get("retrieval")}
                if citations["sources"]:
                    turn["references"] = [item["id"] for item in citations["sources"]]
            if result.get("review"):
                turn["window"] = result["review"]["edit"]["minutes"]
            if not state["driving_mode"]:
                review = result.get("review")
                if trial:
                    answer = combine_trial_and_visit(trial, output)
        else:
            answer = "Chưa kiểm tra được dữ liệu. Hãy thử lại khi xe đã dừng."
    elif state.get("answer"):
        answer = state["answer"]
    elif state["driving_mode"]:
        answer = driving_answer(context.trip, label)
    else:
        cues, _ = question_cues(normalize(context.question))
        answer = render_answer(context.question, context.trip, label, cues)[:160]
    if state["driving_mode"] and len(answer.split()) > DRIVING_WORD_LIMIT:
        answer = "Hãy dừng xe ở nơi an toàn để xem chi tiết hành trình."
    history = state.get("conversation_history", [])
    return {"answer": answer, "review": review, "conversation_history": [*history[-5:], turn], **citations}


@traced
def human_approval_interrupt(state: AgentState, runtime: Runtime[RequestContext]):
    accept = interrupt({"kind": "charge_review", "revision": state["review_revision"]})
    if type(accept) is not bool:
        raise ValueError("approval must be boolean")
    return {"user_approval_status": "accepted" if accept else "rejected"}


def start_node(state: AgentState):
    return {"ask": "intent_router_node", "incident": "incident_replan_node",
            "review": "human_approval_interrupt"}.get(state["action"], "telemetry_and_planner_node")


class AgentGraph:
    def __init__(self, sqlite_path, *, checkpointer=None):
        self.sqlite_path = sqlite_path
        self.checkpointer = checkpointer
        builder = StateGraph(AgentState, context_schema=RequestContext)
        nodes = (telemetry_and_planner_node, incident_replan_node, safety_validator_node,
                 intent_router_node, tool_planner_node, plan_visit_node, response_synthesizer_node,
                 human_approval_interrupt)
        for node in nodes:
            builder.add_node(node.__name__, node)
        builder.add_conditional_edges(START, start_node, [
            "telemetry_and_planner_node", "incident_replan_node", "intent_router_node", "human_approval_interrupt",
        ])
        builder.add_edge("telemetry_and_planner_node", "safety_validator_node")
        builder.add_edge("incident_replan_node", "safety_validator_node")
        builder.add_conditional_edges("safety_validator_node", after_validation, ["incident_replan_node", END])
        builder.add_node("trip_tools", ToolNode(READ_TOOLS, wrap_tool_call=trace_tool,
                                                handle_tool_errors="Tool unavailable"))
        builder.add_edge("intent_router_node", "tool_planner_node")
        builder.add_conditional_edges("tool_planner_node", lambda state: bool(state.get("messages")),
                                      {True: "trip_tools", False: "response_synthesizer_node"})
        builder.add_conditional_edges("trip_tools", after_tool, ["plan_visit_node", "response_synthesizer_node"])
        builder.add_edge("plan_visit_node", "trip_tools")
        builder.add_edge("response_synthesizer_node", END)
        builder.add_edge("human_approval_interrupt", END)
        self.builder = builder
        self.transient = builder.compile()
        self.checkpoint_graph = builder.compile(checkpointer=checkpointer) if checkpointer is not None else None

    @contextmanager
    def keep_open(self):
        if self.checkpointer is not None:
            yield
            return
        with SqliteSaver.from_conn_string(str(self.sqlite_path)) as saver:
            self.checkpoint_graph = self.builder.compile(checkpointer=saver)
            try:
                yield
            finally:
                self.checkpoint_graph = None

    @contextmanager
    def durable(self):
        if self.checkpoint_graph is not None:
            yield self.checkpoint_graph
        else:
            with SqliteSaver.from_conn_string(str(self.sqlite_path)) as saver:
                yield self.builder.compile(checkpointer=saver)

    @staticmethod
    def config(thread_id):
        return {"configurable": {"thread_id": thread_id}}

    @staticmethod
    def emit(action, context, result, *, approval=None):
        attempts = result.get("attempts", 0)
        LOG.info("%s", json.dumps({"event": "agent_trace", "action": action, "nodes": context.timing,
                                   "attempts": attempts, "retries": max(0, attempts - 1), "safety": result.get("violation"),
                                   "approval": approval}, separators=(",", ":")))

    def run(self, state, context):
        with tracing_context(enabled=False):
            result = self.transient.invoke(state, context=context, config={"recursion_limit": 16})
        self.emit(state["action"], context, result)
        return result

    def stage(self, thread_id, state):
        context = RequestContext()
        with tracing_context(enabled=False), self.durable() as graph:
            config = self.config(thread_id)
            graph.invoke(state | {"action": "review", "user_approval_status": "waiting"},
                         config, context=context, durability="exit")
            snapshot = graph.get_state(config)
            if not any(task.interrupts for task in snapshot.tasks):
                raise RuntimeError("missing approval interrupt")
        self.emit("review", context, snapshot.values, approval="interrupted")

    def snapshot(self, thread_id):
        with tracing_context(enabled=False), self.durable() as graph:
            return graph.get_state(self.config(thread_id))

    def resume(self, thread_id, accept, revision, fingerprint):
        context = RequestContext()
        with tracing_context(enabled=False), self.durable() as graph:
            config = self.config(thread_id)
            before = graph.get_state(config)
            if before.values.get("fingerprint") != fingerprint or before.values.get("review_revision") != revision:
                raise RuntimeError("approval checkpoint mismatch")
            expected = "accepted" if accept else "rejected"
            if not before.next and before.values.get("user_approval_status") == expected:
                self.emit("review", context, before.values, approval="recovered")
                return
            if not any(task.interrupts for task in before.tasks):
                raise RuntimeError("approval interrupt missing or already decided")
            graph.invoke(Command(resume=accept), config, context=context, durability="exit")
            after = graph.get_state(config)
            if after.next or after.values.get("user_approval_status") != expected:
                raise RuntimeError("approval did not finish")
        self.emit("review", context, after.values, approval="resumed")
