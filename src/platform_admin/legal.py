"""The legal checklist the platform team reads before verifying an organization."""

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from src.models.organizations import Organization
from src.models.platform import ContentReport
from src.platform_admin.schemas import LegalChecklist


def checklist(
    *,
    legal_name: str | None,
    tax_code: str | None,
    license_number: str | None,
    rep_name: str | None,
    tax_code_taken: bool,
) -> LegalChecklist:
    """The rule set_verification enforces: a legal name and one identifier, and a
    tax code no other verified organization holds. The representative is advice."""
    has_name = bool(legal_name and legal_name.strip())
    has_identifier = bool(
        (tax_code and tax_code.strip()) or (license_number and license_number.strip())
    )
    free = not tax_code_taken
    return LegalChecklist(
        legal_name=has_name,
        identifier=has_identifier,
        representative=bool(rep_name and rep_name.strip()),
        tax_code_free=free,
        ready=has_name and has_identifier and free,
    )


def legal_checklist(db: Session, org: Organization) -> LegalChecklist:
    taken = False
    if org.tax_code:
        taken = (
            db.scalar(
                select(Organization.id)
                .where(
                    Organization.tax_code == org.tax_code,
                    Organization.legal_status == "verified",
                    Organization.deleted_at.is_(None),
                    Organization.id != org.id,
                )
                .limit(1)
            )
            is not None
        )
    return checklist(
        legal_name=org.legal_name,
        tax_code=org.tax_code,
        license_number=org.license_number,
        rep_name=org.legal_rep_name,
        tax_code_taken=taken,
    )


def open_report_count(db: Session, org: Organization) -> int:
    """Open reports about the organization itself or about its posts."""
    return (
        db.scalar(
            select(func.count())
            .select_from(ContentReport)
            .where(
                ContentReport.status == "open",
                or_(
                    ContentReport.org_id == org.id,
                    (ContentReport.target_type == "organization")
                    & (ContentReport.target_id == org.id),
                ),
            )
        )
        or 0
    )
