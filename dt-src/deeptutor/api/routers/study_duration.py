"""Account-scoped, read-only forecasts; only explicit pace settings are writable."""

from typing import Literal

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field

from deeptutor.api.contracts.responses import settings as settings_responses
from deeptutor.multi_user.context import get_current_user
from deeptutor.services.settings import study_duration, study_duration_policy
from deeptutor.services.settings.provider_funds_store import FundsConflict, FundsUnavailable

router=APIRouter()
class Strict(BaseModel):model_config=ConfigDict(extra='forbid')
class Plan(Strict):
    profile_id:str=Field(min_length=1,max_length=256)
    model_id:str=Field(min_length=1,max_length=256)
    capability:Literal['immersive_reading','chat','deep_solve']
    material_id:str=Field('',max_length=256)
    currency:Literal['CNY','USD','EUR','GBP','JPY','HKD']
    funding_source:Literal['official_balance','manual_snapshot']
    tasks_per_hour_min:str=Field(min_length=1,max_length=32)
    tasks_per_hour_max:str=Field(min_length=1,max_length=32)
class SavePlan(Strict):
    expected_version:int=Field(ge=0,le=2**53-1)
    request_id:str=Field(min_length=8,max_length=100,pattern=r'^[\w-]+$')
    expected_context_revision:str=Field(pattern=r'^[a-f0-9]{64}$')
    plan:Plan|None

def authorize(response):
    response.headers['Cache-Control']='no-store'
    if not get_current_user().is_admin:raise HTTPException(403,'Administrator access required.')


@router.get(
    "", response_model=settings_responses.GetForecastResponse, response_model_exclude_unset=True
)
async def get_forecast(response: Response):
    authorize(response)
    try:return await study_duration.forecast()|{'account_id':getattr(get_current_user(),'id',None)}
    except FundsUnavailable:raise HTTPException(503,'Study duration evidence could not be read. No zero or unlimited time was substituted.') from None
    except (ValueError,KeyError,TypeError):raise HTTPException(503,'Study duration evidence is incomplete or invalid. Refresh its sources.') from None


@router.put(
    "/plan", response_model=settings_responses.SavePlanResponse, response_model_exclude_unset=True
)
def save_plan(payload: SavePlan, response: Response):
    authorize(response)
    try:return study_duration_policy.save_policy(payload.expected_version,payload.request_id,payload.expected_context_revision,payload.plan.model_dump() if payload.plan else None)
    except FundsConflict:raise HTTPException(409,'Learning pace or model routing changed. Reload and compare your draft.') from None
    except FundsUnavailable:raise HTTPException(503,'Learning pace could not be read or confirmed. Your draft should be retained.') from None
    except (ValueError,KeyError,TypeError):raise HTTPException(400,'Invalid learning pace or saved model selection.') from None
