"""Pydantic request/response models. MongoDB docs use plain string uuids for _id."""
from datetime import datetime, timezone
from typing import List, Literal, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class SignupRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    name: str = Field(min_length=1, max_length=120)
    organization_name: Optional[str] = Field(default=None, max_length=120)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str
    new_password: str = Field(min_length=8, max_length=128)


class UserPublic(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    id: str = Field(alias="_id")
    email: EmailStr
    name: str
    role: str
    organization_id: str


class OrgPublic(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    id: str = Field(alias="_id")
    name: str


class SendTestMessageRequest(BaseModel):
    recipient: str = Field(min_length=6, max_length=32)
    message_type: Literal["template", "text"]
    template_name: Optional[str] = None
    template_language: Optional[str] = None
    text: Optional[str] = None


class WhatsAppStatus(BaseModel):
    status: Literal["connected", "not_configured", "error"]
    phone_number_id: str
    business_account_id: str
    graph_api_version: str
    webhook_url: str
    last_successful_connection_at: Optional[str] = None
    last_webhook_received_at: Optional[str] = None
    message: Optional[str] = None


class TemplateSummary(BaseModel):
    name: str
    language: str
    status: str
    category: Optional[str] = None
    has_variables: bool = False
