"""Personal spending reports and administrator-managed billing settings."""

from typing import Literal
from zoneinfo import ZoneInfoNotFoundError

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field

from deeptutor.api.contracts.responses import settings as settings_responses
from deeptutor.multi_user.context import get_current_user
from deeptutor.services.settings import billing_policy, billing_report
from deeptutor.services.settings.provider_funds_store import FundsConflict, FundsUnavailable

from .provider_funds import ProviderRef

router=APIRouter()
Currency=Literal['CNY','USD','EUR','GBP','JPY','HKD']

class Strict(BaseModel):model_config=ConfigDict(extra='forbid')
class Rates(Strict):
    input:tuple[str,str]
    output:tuple[str,str]
    cache_read:tuple[str,str]|None=None
    cache_write:tuple[str,str]|None=None
class PriceRecord(Strict):
    ref:ProviderRef
    connection_revision:str=Field(pattern=r'^[a-f0-9]{64}$')
    model:str=Field(min_length=1,max_length=256)
    currency:Currency
    rates:Rates
    source_url:str=Field('',max_length=500)
    observed_at:float=Field(ge=946684800,allow_inf_nan=False)
    expires_at:float=Field(ge=946684800,allow_inf_nan=False)
class BudgetRecord(Strict):
    amount:str=Field(min_length=1,max_length=32)
    currency:Currency
    threshold_percent:int=Field(ge=10,le=100)
    hard_stop: bool = False
    timezone:str=Field(min_length=1,max_length=80)
class PriceSave(Strict):
    expected_version:int=Field(ge=0,le=2**53-1)
    request_id:str=Field(min_length=8,max_length=100,pattern=r'^[\w-]+$')
    record:PriceRecord
class BudgetSave(Strict):
    expected_version:int=Field(ge=0,le=2**53-1)
    request_id:str=Field(min_length=8,max_length=100,pattern=r'^[\w-]+$')
    record:BudgetRecord|None

def authorize(response, *, read_own=False):
    response.headers['Cache-Control']='no-store'
    user = get_current_user()
    if user.is_admin:
        return
    if read_own:
        from deeptutor.core.identities import is_partner_user_id
        from deeptutor.multi_user.context import get_current_user_or_none
        from deeptutor.multi_user.learning_access import current_learning_policy

        if get_current_user_or_none() is not None and not is_partner_user_id(user.id) and current_learning_policy() is None:
            return
    raise HTTPException(403,'Administrator access required.')
def translate(exc):
    if isinstance(exc,FundsConflict):raise HTTPException(409,'Saved billing settings changed. Reload and compare your draft.') from None
    if isinstance(exc,FundsUnavailable):raise HTTPException(503,'Billing records could not be read or confirmed. No empty result was substituted.') from None
    raise HTTPException(400,'Invalid billing range or settings.') from None


@router.get(
    "", response_model=settings_responses.GetReportResponse, response_model_exclude_unset=True
)
def get_report(
    response: Response,
    month: str = Query(pattern=r"^\d{4}-\d{2}$"),
    timezone: str = Query("UTC", max_length=80),
    group_by: str = "task_kind",
    task_kind: str | None = None,
    model: str | None = None,
    material_id: str | None = None,
    session_id: str | None = None,
    provider_id: str | None = None,
    status: str | None = None,
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    export: bool = False,
):
    authorize(response, read_own=True)
    try:return billing_report.report(month,timezone,group_by,dict(task_kind=task_kind,model=model,material_id=material_id,session_id=session_id,provider_id=provider_id,status=status),offset,limit,export)
    except (ValueError,FundsUnavailable,ZoneInfoNotFoundError) as exc:translate(exc)

@router.get(
    "/policy", response_model=settings_responses.PolicyResponse, response_model_exclude_unset=True
)
def policy(response: Response):
    authorize(response)
    try:
        from deeptutor.services.llm.billing_prices import BUILTIN
        value=billing_policy.read_policy()
        return {k:value[k] for k in ['version','prices','budget']}|{'builtin_prices':[BUILTIN]}
    except (ValueError,FundsUnavailable) as exc:translate(exc)

@router.put(
    "/prices",
    response_model=settings_responses.SavePriceResponse,
    response_model_exclude_unset=True,
)
def save_price(payload: PriceSave, response: Response):
    authorize(response)
    try:
        value=billing_policy.save_policy(payload.expected_version,payload.request_id,'price',payload.record.model_dump(mode='json',exclude_none=True))
        return {k:value[k] for k in ['version','prices','budget']}
    except (ValueError,FundsUnavailable) as exc:translate(exc)

@router.put(
    "/budget",
    response_model=settings_responses.SaveBudgetResponse,
    response_model_exclude_unset=True,
)
def save_budget(payload: BudgetSave, response: Response):
    authorize(response)
    try:
        value=billing_policy.save_policy(payload.expected_version,payload.request_id,'budget',payload.record.model_dump() if payload.record else None)
        return {k:value[k] for k in ['version','prices','budget']}
    except (ValueError,FundsUnavailable,ZoneInfoNotFoundError) as exc:translate(exc)

@router.get(
    "/budget-status",
    response_model=settings_responses.BudgetResponse,
    response_model_exclude_unset=True,
)
def budget(response: Response):
    authorize(response, read_own=True)
    try:return billing_report.budget_status()|{'account_id':getattr(get_current_user(),'id',None)}
    except (ValueError,FundsUnavailable,ZoneInfoNotFoundError) as exc:translate(exc)
