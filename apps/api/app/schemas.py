from typing import Any, Literal
from uuid import UUID
from datetime import datetime
from pydantic import BaseModel, Field


class SegmentFilter(BaseModel):
    bairros: list[str] = Field(default_factory=list)
    regioes: list[str] = Field(default_factory=list)
    liderancas: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    status: str | None = None
    search: str | None = None


class ContactCreate(BaseModel):
    phone: str = Field(..., min_length=8)
    full_name: str | None = None
    bairro: str | None = None
    regiao: str | None = None
    lideranca: str | None = None
    tags: list[str] = Field(default_factory=list)
    status: Literal["active", "opted_out", "invalid_number", "blocked"] = "active"
    opt_in_source: str | None = None
    notes: str | None = None


class ContactUpdate(BaseModel):
    phone: str | None = None
    full_name: str | None = None
    bairro: str | None = None
    regiao: str | None = None
    lideranca: str | None = None
    tags: list[str] | None = None
    status: Literal["active", "opted_out", "invalid_number", "blocked"] | None = None
    opt_in_source: str | None = None
    notes: str | None = None


class ColumnMapping(BaseModel):
    phone: str
    full_name: str | None = None
    bairro: str | None = None
    regiao: str | None = None
    lideranca: str | None = None
    tags: str | None = None
    opt_in_source: str | None = None
    notes: str | None = None


class SegmentPreviewRequest(BaseModel):
    segment_filter: SegmentFilter = Field(default_factory=SegmentFilter)
    category_meta: str = "UTILITY"


class CampaignCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=200)
    template_id: UUID
    segment_filter: SegmentFilter = Field(default_factory=SegmentFilter)
    batch_size: int = Field(default=250, ge=1, le=5000)
    interval_minutes: int = Field(default=30, ge=1, le=1440)
    daily_limit: int = Field(default=1000, ge=1, le=100000)
    scheduled_at: datetime | None = None
    start_immediately: bool = False


class WhatsAppSettingsUpdate(BaseModel):
    current_tier_limit: int | None = Field(default=None, ge=1, le=100000)
    quality_rating: Literal["GREEN", "YELLOW", "RED"] | None = None
    auto_reply_enabled: bool | None = None
    auto_reply_text: str | None = None


class UserRoleUpdate(BaseModel):
    role: Literal["admin", "operator"]


class GenericResponse(BaseModel):
    ok: bool = True
    data: Any = None
