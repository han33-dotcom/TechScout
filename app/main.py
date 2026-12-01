"""FastAPI application setup and same-origin buyer workflow API."""
from contextlib import asynccontextmanager
import logging
import os

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.responses import JSONResponse

from app.storage import RUN_LEASE, Storage
from app.buyer_accounts import BuyerAccounts
from app.buyer_api import BodyLimit, router
from app.buyer_runs import BuyerRunService, RunError
from app.source_registry import DEFAULT_REGISTRY

log = logging.getLogger('techscout')


def create_app(storage: Storage | None = None, *, buyer_service=None, account_service=None,
               cookie_secure=None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.storage = storage or Storage()
        app.state.buyer_runs = buyer_service or BuyerRunService(app.state.storage)
        # Quote routes come only from the reviewed registry file; onboarding never adds one (#186).
        app.state.buyer_accounts = account_service or BuyerAccounts(app.state.buyer_runs,
                                                                    quote_registry=DEFAULT_REGISTRY)
        app.state.buyer_runs.recover()
        # Only runs older than the lease: a command-line search may be running on the same database.
        recovered = app.state.storage.recover_interrupted_runs(live_for=RUN_LEASE)
        if recovered:
            log.warning('Marked %d interrupted run(s) as partial: %s', len(recovered), recovered)
        yield
        app.state.storage.engine.dispose()

    app = FastAPI(title='Tech Scout', version='0.1.0', lifespan=lifespan)
    app.add_middleware(BodyLimit)
    secure = os.environ.get('TECHSCOUT_COOKIE_SECURE','1')!='0' if cookie_secure is None else cookie_secure
    app.include_router(router(cookie_secure=secure))

    @app.exception_handler(RunError)
    async def run_error(request,exc):
        return JSONResponse({'detail':exc.detail},status_code=exc.status,headers={'Cache-Control':'no-store'})

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request,exc):
        # Passwords and addresses are never echoed back in validation errors.
        if request.url.path.startswith('/api/account'):
            return JSONResponse({'detail':'The account request is not valid'},status_code=422,
                                headers={'Cache-Control':'no-store'})
        return await request_validation_exception_handler(request,exc)

    @app.middleware('http')
    async def private_responses(request,call_next):
        response=await call_next(request)
        if request.url.path.startswith('/api/'):
            response.headers['Cache-Control']='no-store'
        return response

    @app.get('/health')
    def health():
        try:
            app.state.storage.ping()
        except Exception:
            log.exception('Database health check failed')
            return JSONResponse({'status': 'error', 'database': 'unavailable'}, status_code=503)
        return {'status': 'ok', 'database': 'ok'}

    @app.get('/sources')
    def active_sources():
        # Operational summary only; evidence snapshots are never served over HTTP.
        return [{'id': s.id, 'name': s.name, 'origin': str(s.origin)}
                for s in app.state.storage.list_sources(status='active')]

    return app


app = create_app()
