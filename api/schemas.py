from pydantic import BaseModel, Field


class SettingsUpdate(BaseModel):

    streaks_enabled: bool | None = None
    analytics_enabled: bool | None = None


class InvitationCreate(BaseModel):

    peer_id: int = Field(
        gt=0,
        le=9223372036854775807,
    )