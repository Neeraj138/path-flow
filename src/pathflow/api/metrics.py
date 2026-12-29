"""HTTP series belong to this process. Job series are PostgreSQL snapshots."""
from prometheus_client import CollectorRegistry, Counter, Histogram
from prometheus_client.core import GaugeMetricFamily, SummaryMetricFamily
from sqlalchemy import text

from ..db.models import Session, Status

registry = CollectorRegistry()
labels = ["method", "route", "status"]
requests = Counter("pathflow_http_requests", "HTTP responses", labels, registry=registry)
latency = Histogram("pathflow_http_duration_seconds", "HTTP latency", labels, registry=registry)
STAGES = ("qc_s", "tiling_s", "model_load_s", "embedding_s", "aggregation_s")
WARNINGS = ("folded_tissue", "pale_stain", "over_stained", "partial_scan")


class JobMetrics:
    def collect(self):
        # Project only bounded aggregates. Do not fetch tile arrays or job identifiers.
        with Session() as db:
            db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
            db.execute(text("SET LOCAL statement_timeout = '2s'"))
            counts = dict(db.execute(text("SELECT status, count(*) FROM jobs GROUP BY status")).all())
            durations = {key: (count, total) for key, count, total in db.execute(text("""
                SELECT t.key, count(*), sum(t.value::double precision)
                FROM jobs CROSS JOIN LATERAL jsonb_each_text(timings) t
                WHERE t.key = ANY(:keys) AND status IN ('COMPLETED','QC_REJECTED','FAILED')
                    AND t.value IS NOT NULL GROUP BY t.key
            """), {"keys": list(STAGES)})}
            warnings = dict(db.execute(text("""
                SELECT warning, count(*) FROM jobs
                CROSS JOIN LATERAL jsonb_array_elements_text(qc_result->'warnings') warning
                WHERE warning = ANY(:keys) GROUP BY warning
            """), {"keys": list(WARNINGS)}).all())
            hits = db.scalar(text("""
                SELECT count(*) FROM job_events WHERE status='AGGREGATING'
                AND metadata @> '{"model_cache_hit": true}'::jsonb
            """))
        jobs = GaugeMetricFamily("pathflow_jobs", "Current jobs by state", labels=["status"])
        for status in Status:
            jobs.add_metric([status.value], counts.get(status.value, 0))
        yield jobs
        yield GaugeMetricFamily("pathflow_cache_hits", "Warm loads recorded in audit history", value=hits)
        qc = GaugeMetricFamily("pathflow_qc_warnings", "Jobs with each warning", labels=["type"])
        for warning in WARNINGS:
            qc.add_metric([warning], warnings.get(warning, 0))
        yield qc
        stages = SummaryMetricFamily("pathflow_stage_seconds", "Terminal job stage time", labels=["stage"])
        for stage in STAGES:
            stages.add_metric([stage], *durations.get(stage, (0, 0)))
        yield stages


registry.register(JobMetrics())
