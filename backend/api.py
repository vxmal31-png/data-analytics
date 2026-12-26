"""FastAPI endpoints with JWT and backend role enforcement."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import os
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, File, HTTPException, Query, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from dotenv import load_dotenv
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pymongo import MongoClient
from pydantic import BaseModel, ConfigDict, Field

from database.auth import (
    create_access_token,
    decode_access_token,
    hash_password,
    validate_credentials,
    verify_password,
)
from database.config import get_mongo_settings
from database.csv_import import analyze_sales_csv, import_sales_csv
from database.errors import (
    AuthenticationError,
    CSVImportError,
    MongoOperationError,
)
from database.mongo_repository import MongoRepository
from backend.analytics import build_dashboard_payload, filters_from_query
from backend.reporting import build_csv_report, build_pdf_report


class RegisterRequest(BaseModel):
    email: str
    password: str


class LoginRequest(BaseModel):
    email: str
    password: str


class PasswordChangeRequest(BaseModel):
    current_password: str
    new_password: str


class ReportRequest(BaseModel):
    report_type: str = "MarketPulse Sales Report"
    filters: dict[str, Any] = Field(default_factory=dict)
    payload: dict[str, Any]


class AuthResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    access_token: str
    token_type: str = "bearer"
    user: dict[str, Any]


@dataclass(frozen=True)
class AuthPrincipal:
    user: dict[str, Any]
    token: str
    token_id: str
    expires_at: datetime


def _public_user(document: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(document["_id"]),
        "email": document["email"],
        "role": document["role"],
        "is_active": document["is_active"],
    }


def create_app(
    repository: MongoRepository | None = None,
    jwt_secret: str | None = None,
    jwt_algorithm: str = "HS256",
    jwt_expire_minutes: int = 60,
) -> FastAPI:
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    app = FastAPI(title="MarketPulse API", version="1.0.0")
    configured_origins = [
        origin.strip()
        for origin in os.getenv("MARKETPULSE_FRONTEND_ORIGINS", "").split(",")
        if origin.strip()
    ]
    allowed_origins = list(
        dict.fromkeys(
            [
                "http://localhost:5173",
                "http://127.0.0.1:5173",
                *configured_origins,
            ]
        )
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    if repository is None:
        settings = get_mongo_settings()
        if settings is None:
            app.state.repository = None
            app.state.jwt_secret = None
            app.state.jwt_algorithm = jwt_algorithm
            app.state.jwt_expire_minutes = jwt_expire_minutes
        else:
            client = MongoClient(settings.uri)
            repository = MongoRepository(client[settings.database])
            app.state.repository = repository
            app.state.jwt_secret = settings.jwt_secret
            app.state.jwt_algorithm = settings.jwt_algorithm
            app.state.jwt_expire_minutes = settings.jwt_expire_minutes
    else:
        app.state.repository = repository
        app.state.jwt_secret = jwt_secret
        app.state.jwt_algorithm = jwt_algorithm
        app.state.jwt_expire_minutes = jwt_expire_minutes

    bearer = HTTPBearer(auto_error=False)

    def _repository() -> MongoRepository:
        repository = app.state.repository
        if repository is None:
            raise HTTPException(
                status_code=503,
                detail="MongoDB configuration is unavailable.",
            )
        return repository

    def _secret() -> str:
        secret = app.state.jwt_secret
        if not secret:
            raise HTTPException(
                status_code=503,
                detail="JWT configuration is unavailable.",
            )
        return secret

    def get_current_user(
        credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    ) -> AuthPrincipal:
        if credentials is None:
            raise HTTPException(status_code=401, detail="Login required.")
        token = credentials.credentials
        try:
            payload = decode_access_token(
                token,
                _secret(),
                app.state.jwt_algorithm,
            )
        except AuthenticationError as error:
            raise HTTPException(status_code=401, detail=str(error)) from error
        repository = _repository()
        try:
            if repository.is_token_revoked(token):
                raise HTTPException(
                    status_code=401,
                    detail="This session has been logged out.",
                )
            user = repository.find_user_by_id(str(payload["sub"]))
        except MongoOperationError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error
        if user is None or not user.get("is_active", False):
            raise HTTPException(status_code=401, detail="Account is inactive.")
        expires_at = datetime.fromtimestamp(
            float(payload["exp"]),
            timezone.utc,
        )
        return AuthPrincipal(
            user=user,
            token=token,
            token_id=str(payload["jti"]),
            expires_at=expires_at,
        )

    def require_admin(
        principal: AuthPrincipal = Depends(get_current_user),
    ) -> AuthPrincipal:
        if principal.user.get("role") != "admin":
            raise HTTPException(
                status_code=403,
                detail="Administrator permission required.",
            )
        return principal

    @app.post("/auth/register", status_code=201)
    def register(request: RegisterRequest) -> dict[str, Any]:
        try:
            email, password = validate_credentials(
                request.email,
                request.password,
            )
        except AuthenticationError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        repository = _repository()
        if repository.find_user_by_email(email):
            raise HTTPException(
                status_code=409,
                detail="A user with this email already exists.",
            )
        try:
            user = repository.create_user(
                email,
                hash_password(password),
                role="staff",
            )
        except MongoOperationError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error
        return {"user": _public_user(user)}

    @app.post("/auth/login", response_model=AuthResponse)
    def login(request: LoginRequest) -> dict[str, Any]:
        try:
            email, password = validate_credentials(
                request.email,
                request.password,
            )
        except AuthenticationError as error:
            raise HTTPException(status_code=401, detail=str(error)) from error
        repository = _repository()
        user = repository.find_user_by_email(email)
        if (
            user is None
            or not user.get("is_active", False)
            or not verify_password(password, str(user["password_hash"]))
        ):
            raise HTTPException(
                status_code=401,
                detail="Email or password is incorrect.",
            )
        token, _ = create_access_token(
            str(user["_id"]),
            user["email"],
            user["role"],
            _secret(),
            app.state.jwt_algorithm,
            app.state.jwt_expire_minutes,
        )
        return {
            "access_token": token,
            "token_type": "bearer",
            "user": _public_user(user),
        }

    @app.get("/auth/me")
    def me(principal: AuthPrincipal = Depends(get_current_user)) -> dict[str, Any]:
        return {"user": _public_user(principal.user)}

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/auth/logout")
    def logout(
        principal: AuthPrincipal = Depends(get_current_user),
    ) -> dict[str, str]:
        try:
            _repository().revoke_token(
                principal.token,
                principal.expires_at,
            )
        except MongoOperationError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error
        return {"status": "logged out"}

    @app.get("/sales")
    def sales(
        principal: AuthPrincipal = Depends(get_current_user),
        page: int = Query(1, ge=1),
        page_size: int = Query(25, ge=1, le=100),
        search: str | None = Query(None, max_length=100),
        start_date: str | None = Query(None),
        end_date: str | None = Query(None),
        branch: str | None = Query(None),
        category: str | None = Query(None),
        payment_method: str | None = Query(None),
        sort_by: str = Query("Date"),
        sort_direction: str = Query("asc"),
    ) -> dict[str, Any]:
        del principal
        try:
            filters = filters_from_query(
                start_date,
                end_date,
                branch,
                category,
                payment_method,
            )
            records, total = _repository().fetch_sales_page(
                filters=filters,
                search=search,
                page=page,
                page_size=page_size,
                sort_by=sort_by,
                sort_direction=1 if sort_direction.lower() == "asc" else -1,
            )
            return {
                "sales": records,
                "total": total,
                "page": page,
                "page_size": page_size,
            }
        except ValueError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        except MongoOperationError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error

    @app.get("/sales/options")
    def sales_options(
        principal: AuthPrincipal = Depends(get_current_user),
    ) -> dict[str, list[str]]:
        del principal
        try:
            return _repository().fetch_sales_options()
        except MongoOperationError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error

    @app.get("/sales/{invoice_id}")
    def sale_details(
        invoice_id: str,
        principal: AuthPrincipal = Depends(get_current_user),
    ) -> dict[str, Any]:
        del principal
        try:
            record = _repository().find_sale_by_invoice(invoice_id)
        except MongoOperationError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error
        if record is None:
            raise HTTPException(status_code=404, detail="Sale record not found.")
        return {"sale": record}

    @app.get("/dashboard/overview")
    def dashboard_overview(
        principal: AuthPrincipal = Depends(get_current_user),
        start_date: str | None = Query(None),
        end_date: str | None = Query(None),
        branch: str | None = Query(None),
        category: str | None = Query(None),
        payment_method: str | None = Query(None),
    ) -> dict[str, Any]:
        del principal
        try:
            filters = filters_from_query(
                start_date,
                end_date,
                branch,
                category,
                payment_method,
            )
            rows = _repository().fetch_sales_data(filters=filters)
            payload = build_dashboard_payload(rows)
            payload["options"] = _repository().fetch_sales_options()
            return payload
        except ValueError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        except MongoOperationError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error

    @app.get("/analysis")
    def analysis(
        principal: AuthPrincipal = Depends(get_current_user),
        start_date: str | None = Query(None),
        end_date: str | None = Query(None),
        branch: str | None = Query(None),
        category: str | None = Query(None),
        payment_method: str | None = Query(None),
    ) -> dict[str, Any]:
        del principal
        try:
            filters = filters_from_query(
                start_date,
                end_date,
                branch,
                category,
                payment_method,
            )
            rows = _repository().fetch_sales_data(filters=filters)
            return build_dashboard_payload(rows)
        except ValueError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        except MongoOperationError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error

    @app.post("/sales/import/preview")
    def preview_csv(
        file: UploadFile = File(...),
        principal: AuthPrincipal = Depends(require_admin),
    ) -> dict[str, Any]:
        del principal
        try:
            analysis = analyze_sales_csv(
                file.file.read(),
                _repository(),
            )
        except CSVImportError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        return {
            "source_rows": analysis.source_rows,
            "valid_rows": analysis.valid_rows,
            "importable_rows": analysis.importable_rows,
            "invalid_rows": analysis.invalid_rows,
            "duplicate_rows": analysis.duplicate_rows,
            "existing_duplicates": analysis.existing_duplicates,
            "columns": analysis.columns,
            "preview": analysis.preview,
            "invalid_details": analysis.invalid_details,
            "missing_values": analysis.missing_values,
        }

    @app.post("/sales/import")
    def import_csv(
        file: UploadFile = File(...),
        principal: AuthPrincipal = Depends(require_admin),
    ) -> dict[str, Any]:
        del principal
        try:
            result = import_sales_csv(
                file.file.read(),
                _repository(),
            )
        except CSVImportError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        return {
            "source_rows": result.source_rows,
            "valid_rows": result.valid_rows,
            "skipped_rows": result.skipped_rows,
            "newly_imported_details": result.newly_imported_details,
            "invalid_rows": result.invalid_rows,
            "duplicate_rows": result.duplicate_rows,
            "existing_duplicates": result.existing_duplicates,
            "invalid_details": result.invalid_details or [],
        }

    @app.post("/auth/password")
    def change_password(
        request: PasswordChangeRequest,
        principal: AuthPrincipal = Depends(get_current_user),
    ) -> dict[str, str]:
        try:
            email, new_password = validate_credentials(
                principal.user["email"],
                request.new_password,
            )
            del email
        except AuthenticationError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        if not verify_password(
            request.current_password,
            str(principal.user["password_hash"]),
        ):
            raise HTTPException(
                status_code=400,
                detail="Current password is incorrect.",
            )
        try:
            changed = _repository().change_password(
                str(principal.user["_id"]),
                hash_password(new_password),
            )
        except ValueError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        except MongoOperationError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error
        if not changed:
            raise HTTPException(status_code=404, detail="Account not found.")
        return {"status": "password changed"}

    @app.post("/reports", status_code=201)
    def save_report(
        request: ReportRequest,
        principal: AuthPrincipal = Depends(get_current_user),
    ) -> dict[str, Any]:
        try:
            report = _repository().save_business_report(
                str(principal.user["_id"]),
                request.report_type,
                request.filters,
                request.payload,
            )
        except MongoOperationError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error
        return {"report": report}

    @app.get("/reports")
    def reports(
        principal: AuthPrincipal = Depends(get_current_user),
    ) -> dict[str, Any]:
        try:
            history = _repository().list_business_reports(
                str(principal.user["_id"])
            )
        except MongoOperationError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error
        return {"reports": history}

    @app.get("/reports/export")
    def export_report(
        principal: AuthPrincipal = Depends(get_current_user),
        format: str = Query("csv", pattern="^(csv|pdf)$"),
        start_date: str | None = Query(None),
        end_date: str | None = Query(None),
        branch: str | None = Query(None),
        category: str | None = Query(None),
        payment_method: str | None = Query(None),
    ) -> Response:
        del principal
        try:
            filters = filters_from_query(
                start_date,
                end_date,
                branch,
                category,
                payment_method,
            )
            rows = _repository().fetch_sales_data(filters=filters)
            if format == "pdf":
                content = build_pdf_report(rows, filters)
                media_type = "application/pdf"
                filename = "marketpulse-report.pdf"
            else:
                content = build_csv_report(rows, filters)
                media_type = "text/csv"
                filename = "marketpulse-sales.csv"
        except ValueError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        except MongoOperationError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error
        return Response(
            content=content,
            media_type=media_type,
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
            },
        )

    return app


app = create_app()
