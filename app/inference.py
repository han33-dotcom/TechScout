"""Runtime model inference: the one pinned OpenRouter route.

The configuration lives outside git (``var/inference.json`` by default, or the path in TECHSCOUT_INFERENCE_CONFIG)
and is separate from the evaluation configuration (config/evaluation.json). The route cannot name a fallback. A missing
configuration or price fails explicitly with InferenceUnavailable before anything is reserved or sent. The key is read
from the backend environment only.
"""
from collections.abc import Mapping
from datetime import date
from decimal import Decimal
import json
import os
from pathlib import Path
from typing import Literal

from pydantic import Field, StrictBool, ValidationError, model_validator

from app.contracts import Model
from app.openrouter import ENDPOINTS, OpenRouterConfig, Route, _bound

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PATH = ROOT / 'var' / 'inference.json'
PATH_VARIABLE = 'TECHSCOUT_INFERENCE_CONFIG'
KEY_VARIABLE = 'OPENROUTER_API_KEY'
ROLE_PROMPT_VERSION, WRITER_PROMPT_VERSION = 'roles-v1', 'writer-v1'
# app.accounting keeps the last USD 0.25 of a buyer run's USD 1 for its final phase (named 'writer' in the file, after
# the retired flow's last step); everything before it shares USD 0.75.
FINAL_RESERVE_USD = Decimal('0.25')
RESEARCH_SPEND_USD = Decimal('0.75')
Role = Literal['roles', 'writer']


class InferenceUnavailable(ValueError):
    """Inference is not configured; nothing was reserved or sent."""


class RoleLimits(Model):
    """Token allowances and the per-call wait for one group of roles."""
    max_input_tokens: int = Field(strict=True, ge=8192, le=100000)
    max_output_tokens: int = Field(strict=True, ge=16, le=16000)
    timeout_seconds: float = Field(default=30, gt=0, le=30)


class InferenceConfig(Model):
    """The single pinned route. Unknown keys (an API key, a fallback list,
    a second route) are rejected, so neither a credential nor a fallback can be configured here."""
    provider: Literal['openrouter'] = 'openrouter'
    route: Route
    pricing_checked_on: date
    endpoint: Literal[ENDPOINTS] = ENDPOINTS[0]
    data_collection: Literal['allow', 'deny'] = 'deny'
    zdr: StrictBool = False
    effort: Literal['none', 'minimal', 'low', 'medium', 'high', 'xhigh', 'max'] | None = None
    # The product's calls use ``roles``. ``writer`` belonged to the retired flow; the section stays so that existing
    # configuration files and the evaluation's configuration load unchanged.
    roles: RoleLimits = RoleLimits(max_input_tokens=16384, max_output_tokens=2048)
    writer: RoleLimits = RoleLimits(max_input_tokens=32768, max_output_tokens=4096)

    @model_validator(mode='after')
    def _fits_the_buyer_ledger(self):
        # The adapter's own rules (positive verified rates, an explicit model, no router or
        # variant IDs) apply now, when the file is loaded, not at the first paid call.
        self.provider_config('roles'), self.provider_config('writer')
        roles, writer = self.reservation('roles'), self.reservation('writer')
        if roles > RESEARCH_SPEND_USD:
            raise ValueError(f'One role call would reserve USD {roles}, above the USD {RESEARCH_SPEND_USD} '
                             'research allowance of a buyer run')
        if writer > FINAL_RESERVE_USD:
            raise ValueError(f'One writer call would reserve USD {writer}, above the USD {FINAL_RESERVE_USD} '
                             'final-phase reserve; lower writer.max_input_tokens or max_output_tokens')
        return self

    def provider_config(self, role: Role, *, timeout_seconds: float | None = None) -> OpenRouterConfig:
        limits = self.roles if role == 'roles' else self.writer
        return OpenRouterConfig(
            enabled=True, purpose='buyer', endpoint=self.endpoint, routes=(self.route,),
            data_collection=self.data_collection, zdr=self.zdr, effort=self.effort,
            max_input_tokens=limits.max_input_tokens, max_output_tokens=limits.max_output_tokens,
            timeout_seconds=limits.timeout_seconds if timeout_seconds is None else timeout_seconds,
            prompt_version=ROLE_PROMPT_VERSION if role == 'roles' else WRITER_PROMPT_VERSION,
            pricing_checked_on=self.pricing_checked_on)

    def reservation(self, role: Role) -> Decimal:
        """What one call of this role reserves before it is sent (USD)."""
        limits = self.roles if role == 'roles' else self.writer
        return _bound(self.route.rates, limits)


def _problems(exc: ValidationError) -> str:
    """Field locations and messages only; never the submitted values."""
    parts = []
    for error in exc.errors()[:5]:
        where = '.'.join(str(p) for p in error.get('loc', ())) or 'inference'
        parts.append(f"{where}: {error.get('msg', 'invalid')}")
    return '; '.join(parts)


def config_path(environ: Mapping[str, str] = os.environ) -> Path:
    value = (environ.get(PATH_VARIABLE) or '').strip()
    return Path(value) if value else DEFAULT_PATH


def load_inference_config(path=None, *, environ: Mapping[str, str] = os.environ) -> InferenceConfig:
    """The validated runtime route, or InferenceUnavailable naming what is missing."""
    path = Path(path) if path is not None else config_path(environ)
    if not path.is_file():
        raise InferenceUnavailable('No runtime inference configuration (var/inference.json or the file in '
                                   f'{PATH_VARIABLE}); copy config/inference.example.json and fill the confirmed route')
    try:
        raw = json.loads(path.read_text(encoding='utf-8-sig'))
    except (OSError, UnicodeDecodeError, ValueError):
        raise InferenceUnavailable('The runtime inference configuration is not readable JSON') from None
    if not isinstance(raw, dict) or set(raw) != {'inference'} or not isinstance(raw['inference'], dict):
        raise InferenceUnavailable('The runtime inference configuration needs exactly one "inference" section')
    try:
        return InferenceConfig.model_validate(raw['inference'])
    except ValidationError as exc:
        raise InferenceUnavailable('Invalid runtime inference configuration: ' + _problems(exc)) from None
    except ValueError as exc:  # validators that raise outside pydantic's wrapping
        raise InferenceUnavailable(f'Invalid runtime inference configuration: {exc}') from None


def load_env_file(path=None, *, names=(KEY_VARIABLE,), environ=None) -> tuple[str, ...]:
    """Copy the named variables from the repository's .env into this backend process.

    Only for a worker started on the host; Compose passes its own environment. A variable
    already set is never replaced. Returns the names it set, never their values.
    """
    environ = os.environ if environ is None else environ
    path = Path(path) if path is not None else ROOT / '.env'
    try:
        text = path.read_text(encoding='utf-8-sig')
    except (OSError, UnicodeDecodeError):
        return ()
    loaded = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        name, value = line.split('=', 1)
        name = name.strip()
        if name.startswith('export '):
            name = name[len('export '):].strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in '\'"':
            value = value[1:-1]
        if name in names and value and not (environ.get(name) or '').strip():
            environ[name] = value
            loaded.append(name)
    return tuple(loaded)
