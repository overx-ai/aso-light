from datetime import datetime

from pydantic import BaseModel, ConfigDict


class PlayCredentialResponse(BaseModel):
    id: int
    name: str
    client_email: str
    created_at: datetime
    apps_count: int = 0


class PlayAppResponse(BaseModel):
    id: int
    name: str
    bundle_id: str
    platform: str
    icon_url: str | None
    play_credential_id: int
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class PlayAppSyncResponse(BaseModel):
    synced: int
    apps: list[PlayAppResponse]
    errors: list[str] = []
