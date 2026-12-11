"""JSON contracts for the two endpoints."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

MAX_URL_LENGTH = 2048


class Health(BaseModel):
    status: Literal["ok"] = "ok"


class ScanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    url: str = Field(min_length=1, max_length=MAX_URL_LENGTH)
    permission_confirmed: bool


class FailedRequest(BaseModel):
    url: str
    method: str
    status_code: int | None = None
    error: str


class ScanResult(BaseModel):
    url: str
    title: str
    status_code: int
    internal_links: list[str]
    javascript_errors: list[str]
    failed_requests: list[FailedRequest]
    load_duration_ms: int = Field(ge=0)
    screenshot_base64: str = Field(description="Base64-encoded viewport PNG")
