from typing import Annotated

from fastapi import (
    Depends,
    HTTPException,
    Path,
    Request,
    Response
)

from report_repository import get_report
from pdf_renderer import render_pdf


def register_report_routes(app, require_user, db_path=None):

    def authenticated_user(request: Request):
        return require_user(request)

    @app.get("/reports/{message_id}/pdf")
    def download_report(
        message_id: Annotated[int, Path(gt=0, le=9223372036854775807)],
        user=Depends(authenticated_user)
    ):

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

        pdf = render_pdf(
            saved["report"],
            original_language=saved["original_language"],
            weather=saved["weather"],
            sources=saved["sources"]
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
