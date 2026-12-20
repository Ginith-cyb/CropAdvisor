from datetime import date
from typing import Optional

from pydantic import (
    BaseModel,
    AwareDatetime,
    ConfigDict,
    Field,
    HttpUrl,
    model_validator
)


class WeatherSnapshot(BaseModel):

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    location: str = Field(min_length=1, max_length=150)
    timezone: str = Field(min_length=1, max_length=100)
    retrieved_at: AwareDatetime
    forecast_date: date

    minimum_temperature: Optional[float] = None
    maximum_temperature: Optional[float] = None

    max_hourly_rain_probability: Optional[float] = Field(
        default=None, ge=0, le=100
    )

    forecast_rainfall_mm: Optional[float] = Field(
        default=None, ge=0
    )

    past_7_day_rainfall_mm: Optional[float] = Field(
        default=None, ge=0
    )

    past_7_day_average_max_temperature: Optional[float] = None

    @model_validator(mode="after")
    def validate_temperature_range(self):

        if (
            self.minimum_temperature is not None
            and self.maximum_temperature is not None
            and self.minimum_temperature > self.maximum_temperature
        ):
            raise ValueError("Invalid temperature range")

        return self


class SourceReference(BaseModel):

    model_config = ConfigDict(extra="forbid")

    source_name: str = Field(min_length=1, max_length=200)
    source_url: Optional[HttpUrl] = None
    review_status: Optional[str] = Field(
        default=None, max_length=200
    )
    last_verified: Optional[date] = None


def weather_lines(weather=None):

    if weather is None:
        return [
            "Weather information was not available "
            "for this advisory."
        ]

    weather = WeatherSnapshot.model_validate(weather)

    lines = [
        f"Location: {weather.location}",
        "Weather data provider: Open-Meteo",
        f"Timezone: {weather.timezone}",
        f"Data retrieved: {weather.retrieved_at.isoformat()}",
        f"Forecast date: {weather.forecast_date}"
    ]

    fields = [
        (
            "Minimum temperature",
            weather.minimum_temperature,
            "C"
        ),
        (
            "Maximum temperature",
            weather.maximum_temperature,
            "C"
        ),
        (
            "Maximum hourly precipitation probability",
            weather.max_hourly_rain_probability,
            "%"
        ),
        (
            "Forecast rainfall",
            weather.forecast_rainfall_mm,
            "mm"
        ),
        (
            "Previous seven-day estimated rainfall",
            weather.past_7_day_rainfall_mm,
            "mm"
        ),
        (
            "Previous seven-day average maximum temperature",
            weather.past_7_day_average_max_temperature,
            "C"
        )
    ]

    for label, value, unit in fields:

        if value is not None:
            lines.append(
                f"{label}: {value:g} {unit}"
            )

    lines.extend([
        "Forecasts are estimates and may change.",
        "Rainfall probability is not a guarantee of rain.",
        "Historical weather estimates are not direct "
        "measurements from the farmer's field.",
        "Check actual field conditions before taking action.",
        "This is the saved weather snapshot, not a live update."
    ])

    return lines


def source_lines(sources=None):

    if not sources:
        return [
            "No agricultural source references "
            "were supplied for this advisory."
        ]

    lines = []
    seen = set()

    for item in sources:

        source = SourceReference.model_validate(item)
        url = (
            str(source.source_url)
            if source.source_url is not None
            else None
        )

        key = (
            ("url", url)
            if url
            else ("name", source.source_name.casefold())
        )

        if key in seen:
            continue

        seen.add(key)

        description = (
            f"{source.source_name} - {url}"
            if url
            else f"{source.source_name} | Link not provided"
        )

        if source.review_status:
            description += (
                " | Review status: "
                + source.review_status.replace("_", " ")
            )
        else:
            description += " | Review status: Not supplied"

        if source.last_verified:
            description += (
                f" | Source checked: {source.last_verified}"
            )

        lines.append(description)

    return lines
