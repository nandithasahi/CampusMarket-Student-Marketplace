from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.marketplace import Category
from app.schemas.marketplace import CategoryResponse

router = APIRouter(prefix="/api/v1/categories", tags=["categories"])


@router.get("", response_model=list[CategoryResponse])
def list_categories(db: Session = Depends(get_db)) -> list[Category]:
    """Return all marketplace categories ordered alphabetically."""
    return list(db.scalars(select(Category).order_by(Category.name)).all())
