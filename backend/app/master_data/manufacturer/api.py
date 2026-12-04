from typing import List

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db.connection import get_db
from app.master_data.manufacturer.schemas import ManufacturerCreate, ManufacturerRead, ManufacturerUpdate
from app.master_data.manufacturer.service import ManufacturerService
from app.shared.security.dependencies import require

router = APIRouter(prefix="/manufacturers", tags=["Manufacturers"])


@router.post("", response_model=ManufacturerRead, status_code=201, dependencies=[Depends(require("masterdata:write"))])
def create_manufacturer(payload: ManufacturerCreate, db: Session = Depends(get_db)):
    return ManufacturerService(db).create(payload)


@router.get("", response_model=List[ManufacturerRead], dependencies=[Depends(require("masterdata:read"))])
def list_manufacturers(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    search: str | None = None,
    db: Session = Depends(get_db),
):
    service = ManufacturerService(db)
    if search:
        return service.search(search)
    return service.get_page(skip=skip, limit=limit)


@router.get("/{manufacturer_id}", response_model=ManufacturerRead, dependencies=[Depends(require("masterdata:read"))])
def get_manufacturer(manufacturer_id: int, db: Session = Depends(get_db)):
    return ManufacturerService(db).get(manufacturer_id)


@router.put("/{manufacturer_id}", response_model=ManufacturerRead, dependencies=[Depends(require("masterdata:write"))])
def update_manufacturer(manufacturer_id: int, payload: ManufacturerUpdate, db: Session = Depends(get_db)):
    return ManufacturerService(db).update(manufacturer_id, payload)


@router.delete("/{manufacturer_id}", status_code=204, dependencies=[Depends(require("masterdata:delete"))])
def delete_manufacturer(manufacturer_id: int, db: Session = Depends(get_db)):
    ManufacturerService(db).delete(manufacturer_id)


@router.post(
    "/{manufacturer_id}/activate",
    response_model=ManufacturerRead,
    dependencies=[Depends(require("masterdata:write"))],
)
def activate_manufacturer(manufacturer_id: int, db: Session = Depends(get_db)):
    return ManufacturerService(db).activate(manufacturer_id)


@router.post(
    "/{manufacturer_id}/deactivate",
    response_model=ManufacturerRead,
    dependencies=[Depends(require("masterdata:write"))],
)
def deactivate_manufacturer(manufacturer_id: int, db: Session = Depends(get_db)):
    return ManufacturerService(db).deactivate(manufacturer_id)
