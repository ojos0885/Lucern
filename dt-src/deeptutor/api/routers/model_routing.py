"""Account-scoped routing and billing views backed by the durable usage ledger."""

from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Query, Response
from pydantic import BaseModel, ConfigDict, Field

from deeptutor.multi_user.context import current_account_id
from deeptutor.services.model_router.policy import Strategy, Tier
from deeptutor.services.model_router.settings import get_policy, set_policy
from deeptutor.services.settings import billing_policy, billing_report
from deeptutor.services.settings.provider_funds_store import FundsConflict, FundsUnavailable

from .billing import PriceSave, authorize, save_price, translate

routing = APIRouter()
billing = APIRouter()


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ModelTier(Strict):
    profile_id: str = Field(min_length=1, max_length=256)
    model_id: str = Field(min_length=1, max_length=256)
    tier: Tier


class Policy(Strict):
    strategy: Strategy
    tasks: dict[str, Tier] = Field(default_factory=dict, max_length=200)
    models: list[ModelTier] = Field(default_factory=list, max_length=200)


class PolicyView(Policy):
    version: int


class PolicyUpdate(Policy):
    expected_version: int = Field(ge=0)


class ProviderHealth(Strict):
    provider_id: str
    retry_after_seconds: float
    failures: int


class Health(Strict):
    providers: list[ProviderHealth]


@routing.get("/policy")
def read_routing_policy(response: Response) -> PolicyView:
    authorize(response, read_own=True)
    return PolicyView(**get_policy())


@routing.put("/policy")
def update_routing_policy(body: PolicyUpdate, response: Response) -> PolicyView:
    authorize(response)
    try:
        data = set_policy(
            body.model_dump(mode="json", exclude={"expected_version"}),
            expected_version=body.expected_version,
        )
        return PolicyView(**data)
    except (KeyError, ValueError, FundsConflict, FundsUnavailable) as exc:
        translate(exc)


@routing.get("/health")
def routing_health(response: Response) -> Health:
    from deeptutor.services.model_router.runtime import _router

    authorize(response, read_own=True)
    return Health(providers=_router.health(current_account_id()))


class CurrencyBounds(BaseModel):
    currency: str
    lower: str
    upper: str


class CurrencyTotal(CurrencyBounds):
    priced_calls: int


class Overview(BaseModel):
    total_calls: int
    total_tokens: int
    unknown_cost_calls: int
    pending_calls: int
    estimated_usage_calls: int
    currencies: list[CurrencyTotal]
    cache_read_savings: list[CurrencyBounds]
    provider_confirmed_charge_calls: int


class MediaUsage(BaseModel):
    quantity: int = Field(ge=0)
    unit: Literal["characters", "bytes", "images", "videos", "documents", "items"]


class UsageRow(BaseModel):
    tier: Tier | None = None
    modality: (
        Literal["llm", "tts", "stt", "image", "video", "rerank", "embedding", "ocr"] | None
    ) = None
    media_usage: MediaUsage | None = None
    call_id: str | None
    started_at: float
    task_kind: str
    model: str | None
    provider_id: str | None
    session_id: str | None
    turn_id: str | None
    status: str
    material_id: str | None
    tokens: dict[str, int | None] | None
    cost_state: str
    cost: CurrencyBounds | None
    cost_reason: str | None
    usage_basis: str


class Ledger(BaseModel):
    month: str
    timezone: str
    rows: list[UsageRow]
    offset: int
    limit: int
    has_more: bool
    summary: Overview


def _report(month, timezone, offset, limit):
    try:
        month = month or datetime.now(ZoneInfo(timezone)).strftime("%Y-%m")
        return billing_report.report(month, timezone, offset=offset, limit=limit)
    except (ValueError, FundsUnavailable, ZoneInfoNotFoundError) as exc:
        translate(exc)


@billing.get("/overview")
def overview(response: Response, month: str | None = None, timezone: str = "UTC") -> Overview:
    authorize(response, read_own=True)
    return Overview(**_report(month, timezone, 0, 0)["summary"])


@billing.get("/ledger")
def ledger(
    response: Response,
    month: str | None = None,
    timezone: str = "UTC",
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
) -> Ledger:
    authorize(response, read_own=True)
    return Ledger(**_report(month, timezone, offset, limit))


class Tariff(BaseModel):
    price_id: str
    model: str
    currency: str
    source: str
    unit_tokens: int
    valid_from: float
    expires_at: float
    rates: dict[str, list[str] | None]


class Tariffs(BaseModel):
    version: int
    prices: list[Tariff]
    builtin_prices: list[Tariff]


@billing.get("/tariffs")
def tariffs(response: Response) -> Tariffs:
    from deeptutor.services.llm.billing_prices import BUILTIN_TARIFFS

    authorize(response, read_own=True)
    policy = billing_policy.read_policy()
    return Tariffs(
        version=policy["version"], prices=policy["prices"], builtin_prices=BUILTIN_TARIFFS
    )


@billing.post("/tariffs")
def add_tariff(body: PriceSave, response: Response) -> Tariffs:
    save_price(body, response)
    return tariffs(response)
