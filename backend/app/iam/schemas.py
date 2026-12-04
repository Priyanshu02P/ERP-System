from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, Field

from app.shared.schemas_common import ORMBase


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=100)
    password: str = Field(..., min_length=1, max_length=256)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., min_length=1, max_length=256)
    new_password: str = Field(..., min_length=12, max_length=128)


class SandboxInfo(BaseModel):
    id: int
    schema_name: str
    status: str
    source: str
    source_snapshot_at: Optional[datetime] = None
    expires_at: datetime
    idle_expires_at: datetime


class AuthMeResponse(BaseModel):
    user_id: int
    username: str
    display_name: str
    roles: List[str]
    permissions: List[str]
    own_permissions: List[str]
    must_change_password: bool
    account_expires_at: Optional[datetime] = None
    csrf_token: str
    sandbox: Optional[SandboxInfo] = None


class UserCreate(BaseModel):
    username: str = Field(..., min_length=3, max_length=50)
    display_name: str = Field(..., min_length=1, max_length=100)
    password: str = Field(..., min_length=12, max_length=128)
    roles: List[str] = Field(..., min_length=1)
    must_change_password: bool = False
    account_expires_at: Optional[datetime] = None


class UserUpdate(BaseModel):
    display_name: Optional[str] = Field(None, min_length=1, max_length=100)
    roles: Optional[List[str]] = Field(None, min_length=1)
    account_expires_at: Optional[datetime] = None


class UserRead(ORMBase):
    id: int
    username: str
    display_name: str
    is_active: bool
    must_change_password: bool
    failed_login_count: int
    locked_until: Optional[datetime] = None
    account_expires_at: Optional[datetime] = None
    roles: List[str]
    created_at: datetime
    updated_at: datetime


class PasswordResetResponse(BaseModel):
    user_id: int
    username: str
    temporary_password: str
    must_change_password: bool


class SessionRead(ORMBase):
    id: int
    user_id: int
    username: Optional[str] = None
    created_at: datetime
    last_seen_at: datetime
    expires_at: datetime
    revoked_at: Optional[datetime] = None
    ip_address: Optional[str] = None
    user_agent: Optional[str] = None


class ApiKeyCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=100)
    permissions: List[str] = Field(..., min_length=1)
    allowed_ips: Optional[List[str]] = None
    expires_at: Optional[datetime] = None


class ApiKeyRead(ORMBase):
    id: int
    name: str
    key_prefix: str
    permissions: List[str]
    allowed_ips: Optional[List[str]] = None
    expires_at: Optional[datetime] = None
    revoked_at: Optional[datetime] = None
    last_used_at: Optional[datetime] = None
    created_by_user_id: Optional[int] = None
    created_at: datetime


class ApiKeyCreateResponse(ApiKeyRead):
    raw_key: str


class SandboxRead(ORMBase):
    id: int
    user_id: int
    username: Optional[str] = None
    schema_name: str
    status: str
    source: str
    source_snapshot_at: Optional[datetime] = None
    created_at: datetime
    last_activity_at: datetime
    idle_expires_at: datetime
    expires_at: datetime
    dropped_at: Optional[datetime] = None
