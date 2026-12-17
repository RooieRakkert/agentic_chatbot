"""Wire the real dependencies from settings. Used as a uvicorn factory."""

from fastapi import FastAPI

from knowledge_platform.api.app import create_app
from knowledge_platform.chat import ChatService
from knowledge_platform.config import get_settings
from knowledge_platform.db.session import get_sessionmaker
from knowledge_platform.domains import discover_domain_dirs, load_domain
from knowledge_platform.embedding import embedders
from knowledge_platform.generation.llm import llms
from knowledge_platform.observability.logging import configure_logging
from knowledge_platform.observability.tracing import configure_tracing
from knowledge_platform.retrieval import HybridRetriever


def build() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_format)
    sessions = get_sessionmaker()
    configs = map(load_domain, discover_domain_dirs(settings.domains_dir))
    domains = {config.id: config for config in configs if not config.test_only}
    service = ChatService(
        sessions=sessions,
        retriever=HybridRetriever(sessions, embedders.create(settings.embedder)),
        llm=llms.create(settings.llm),
        domains=domains,
        settings=settings,
    )
    app = create_app(service)
    if configure_tracing(settings.otel_endpoint):
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

        FastAPIInstrumentor.instrument_app(app, excluded_urls="health/.*,metrics")
    return app
