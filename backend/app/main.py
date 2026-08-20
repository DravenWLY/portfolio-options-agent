from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI

from app.api.routes import (
    accounts,
    agent_team,
    broker_sync,
    economic_calendar,
    imports,
    market_context,
    portfolio,
    reports,
    symbols,
    trade_reviews,
    users,
)
from app.core.access_guard import require_local_access
from app.observability import configure_agent_team_logging
from app.services.skyframe_fixtures import SkyframeFixtureMiddleware
from app.services.symbol_directory import run_symbol_directory_startup_refresh_if_enabled


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    # First, so a failure anywhere later in startup is itself diagnosable. The
    # agent-team run-shape lines are INFO and are discarded without this: nothing
    # else in the app configures logging, so Python's default leaves root at
    # WARNING with no handlers.
    configure_agent_team_logging()
    run_symbol_directory_startup_refresh_if_enabled()
    yield


app = FastAPI(
    title="portfolio-options-agent",
    description="Manual trading decision support API.",
    version="0.1.0",
    lifespan=lifespan,
)
app.add_middleware(SkyframeFixtureMiddleware)

protected = [Depends(require_local_access)]

app.include_router(users.router, dependencies=protected)
app.include_router(accounts.router, dependencies=protected)
app.include_router(portfolio.router, dependencies=protected)
app.include_router(broker_sync.router, dependencies=protected)
app.include_router(imports.router, dependencies=protected)
app.include_router(reports.router, dependencies=protected)
app.include_router(trade_reviews.router, dependencies=protected)
app.include_router(agent_team.router, dependencies=protected)
app.include_router(symbols.router, dependencies=protected)
app.include_router(economic_calendar.router, dependencies=protected)
app.include_router(market_context.router, dependencies=protected)
# The command route remains unregistered until the application has a reviewed
# acting-user resolver. The admission service is intentionally usable only by
# an authenticated orchestration boundary, not by a caller-controlled path ID.


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
