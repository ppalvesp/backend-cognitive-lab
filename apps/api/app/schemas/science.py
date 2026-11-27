import uuid

from pydantic import BaseModel, ConfigDict


class ScienceRefRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    authors: str
    year: int
    title: str
    principle_tag: str
    summary: str
    ui_tip: str
