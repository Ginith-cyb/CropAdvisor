from typing import Annotated, Optional

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints
)

ReportText = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=2000
    )
]

CropName = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=100
    )
]


class AgriculturalReport(BaseModel):

    model_config = ConfigDict(extra="forbid")

    crop: Optional[CropName] = None

    problem_description: ReportText

    possible_causes: list[ReportText] = Field(
        default_factory=list,
        max_length=10
    )

    recommended_solutions: list[ReportText] = Field(
        default_factory=list,
        max_length=10
    )

    maintenance_and_prevention: list[ReportText] = Field(
        default_factory=list,
        max_length=10
    )

    precautions: list[ReportText] = Field(
        default_factory=list,
        max_length=10
    )

    follow_up_question: Optional[ReportText] = None
