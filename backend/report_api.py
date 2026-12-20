from typing import Annotated

from fastapi import Depends, HTTPException, Path, Request, Response
from fastapi.responses import JSONResponse

from report_repository import get_report
from report_schema import AgriculturalReport
from report_context import SourceReference, WeatherSnapshot
from pdf_renderer import render_pdf, report_created_at


def register_report_routes(app, require_user, db_path=None):

    def authenticated_user(request: Request):
        return require_user(request)

    def load_report(user, message_id):

        try:

            saved = get_report(
                user["user_id"],
                message_id,
                db_path=db_path
            )

            if saved is None:

                raise HTTPException(
                    status_code=404,
                    detail="Report not found",
                    headers={"Cache-Control": "no-store"}
                )

            return {
                "message_id": saved["message_id"],
                "original_language": saved["original_language"],
                "report_language": "en",
                "report": AgriculturalReport.model_validate(
                    saved["report"]
                ).model_dump(mode="json"),
                "weather": (
                    WeatherSnapshot.model_validate(
                        saved["weather"]
                    ).model_dump(mode="json")
                    if saved["weather"] is not None
                    else None
                ),
                "sources": [
                    SourceReference.model_validate(source)
                    .model_dump(mode="json")
                    for source in saved["sources"]
                ],
                "created_at": report_created_at(
                    saved["created_at"]
                ).isoformat().replace("+00:00", "Z"),
                "pdf_path": f"/reports/{message_id}/pdf"
            }

        except (ValueError, TypeError, KeyError):

            raise HTTPException(
                status_code=503,
                detail="Report temporarily unavailable",
                headers={"Cache-Control": "no-store"}
            ) from None

    @app.get("/reports/{message_id}")
    def preview_report(
        message_id: Annotated[int, Path(gt=0, le=9223372036854775807)],
        user=Depends(authenticated_user)
    ):

        saved = load_report(user, message_id)

        return JSONResponse(
            content=saved,
            headers={
                "Cache-Control": "private, no-store",
                "X-Content-Type-Options": "nosniff"
            }
        )

    @app.get("/reports/{message_id}/pdf")
    def download_report(
        message_id: Annotated[int, Path(gt=0, le=9223372036854775807)],
        user=Depends(authenticated_user)
    ):

        saved = load_report(user, message_id)

        pdf = render_pdf(
            saved["report"],
            original_language=saved["original_language"],
            weather=saved["weather"],
            sources=saved["sources"],
            created_at=saved["created_at"]
        )

        return Response(
            content=pdf,
            media_type="application/pdf",
            headers={
                "Content-Disposition":
                    f'attachment; filename="CropAdvisor_{message_id}.pdf"',
                "Cache-Control": "private, no-store",
                "X-Content-Type-Options": "nosniff"
            }
        )
