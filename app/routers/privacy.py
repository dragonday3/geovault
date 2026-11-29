"""The privacy notice's machine-readable facts: its version and the contact point.

The notice text is the #/privacy view. The contact comes from configuration
(GEOVAULT_PRIVACY_CONTACT) so no personal address is ever committed to the repository.
"""

from fastapi import APIRouter
from pydantic import BaseModel

from app.deps import AppSettings
from app.privacy import NOTICE_VERSION

router = APIRouter(prefix="/api", tags=["privacy"])


class PrivacyNoticeOut(BaseModel):
    version: str
    contact: str | None


@router.get("/privacy-notice", response_model=PrivacyNoticeOut)
def privacy_notice(settings: AppSettings):
    return PrivacyNoticeOut(version=NOTICE_VERSION, contact=settings.privacy_contact or None)
