"""Explicit spans only. Never record user text, raw URLs, cookies, query strings or exceptions."""
from contextlib import contextmanager
from math import isfinite
from time import perf_counter

from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.trace import StatusCode
from prometheus_client import CollectorRegistry, Counter, Histogram, generate_latest

from .agent.graph import NODE_OBSERVER

BUCKETS = (.001, .005, .01, .025, .05, .1, .15, .2, .3, .4, .5, 1, 2, 5, 10)


class Monitor:
    def __init__(self, exporter=None, endpoint=None, hourly_usd=None):
        self.registry = CollectorRegistry()
        self.http = Histogram("damdien_http_seconds", "Server latency until response headers",
                              ["route", "status"], registry=self.registry, buckets=BUCKETS)
        self.agent = Histogram("damdien_agent_seconds", "Graph node and tool wall time",
                               ["step"], registry=self.registry, buckets=BUCKETS)
        self.cache = Counter("damdien_catalog", "Public cache access", ["outcome"], registry=self.registry)
        self.cost = Counter("damdien_inference_estimated_usd", "Router and retrieval wall-time allocation in USD",
                            registry=self.registry)
        self.trips = Counter("damdien_trips", "Created trips", registry=self.registry)
        self.hourly = hourly_usd
        if hourly_usd is not None and (not isfinite(hourly_usd) or hourly_usd < 0):
            raise ValueError("Invalid compute rate")
        self.provider = TracerProvider(resource=Resource({"service.name":"damdien-api"}), shutdown_on_exit=False)
        if endpoint and exporter is None:
            from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
            exporter = OTLPSpanExporter(endpoint=endpoint, timeout=2)
        if exporter is not None:
            self.provider.add_span_processor(BatchSpanProcessor(exporter, schedule_delay_millis=1000))
        self.tracer = self.provider.get_tracer("damdien")
        self.charged_seconds = Counter("damdien_inference_seconds", "Router and retrieval seconds",
                                       registry=self.registry)
        self.priced = Counter("damdien_priced_requests", "Inferences with an explicit compute rate",
                              registry=self.registry)

    def render(self):
        return generate_latest(self.registry)

    def span(self, name):
        return self.tracer.start_as_current_span(name, record_exception=False, set_status_on_exception=False)

    @contextmanager
    def node(self, name):
        start = perf_counter()
        with self.span(name) as span:
            try:
                yield
            except Exception as exc:
                if type(exc).__name__ != "GraphInterrupt":
                    span.set_status(StatusCode.ERROR)
                raise
            finally:
                seconds = perf_counter() - start
                self.agent.labels(name).observe(seconds)
                if name in ("intent_router_node", "lookup_manual"):
                    self.charged_seconds.inc(seconds)
                    if self.hourly is not None:
                        self.priced.inc()
                        self.cost.inc(seconds * self.hourly / 3600)

    async def observe(self, request, call_next):
        if request.url.path in {"/metrics", "/healthz", "/readyz"}:
            return await call_next(request)
        start = perf_counter()
        token = NODE_OBSERVER.set(self.node)
        with self.span("http") as span:
            status = 503
            try:
                result = await call_next(request)
                status = result.status_code
                if "x-catalog-cache" in result.headers:
                    self.cache.labels(result.headers["x-catalog-cache"]).inc()
                return result
            finally:
                NODE_OBSERVER.reset(token)
                method = request.method if request.method in ("GET", "POST") else "OTHER"
                template = getattr(request.scope.get("route"), "path", "unmatched")
                name = method + " " + template
                span.update_name(name)
                span.set_attribute("http.response.status_code", status)
                if status >= 500:
                    span.set_status(StatusCode.ERROR)
                if status == 201 and template == "/api/trips":
                    self.trips.inc()
                self.http.labels(name, str(status)).observe(perf_counter() - start)
