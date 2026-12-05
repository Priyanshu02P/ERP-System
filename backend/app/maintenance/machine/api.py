from typing import List

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db.connection import get_db
from app.maintenance.health.schemas import HealthSnapshotRead
from app.maintenance.machine.schemas import (
    MachineCreate,
    MachineRead,
    MachineSparePartItem,
    MachineSparePartRead,
    MachineUpdate,
    ReplayAdvanceRequest,
)
from app.maintenance.machine.service import MachineService
from app.shared.security.dependencies import get_principal, require
from app.shared.security.policy import Principal

router = APIRouter(prefix="/machines", tags=["Machines"])


@router.get(
    "",
    response_model=List[MachineRead],
    dependencies=[Depends(require("machine:read"))],
)
def list_machines(db: Session = Depends(get_db)):
    return MachineService(db).list_machines()


@router.post(
    "",
    response_model=MachineRead,
    status_code=201,
    dependencies=[Depends(require("machine:write"))],
)
def create_machine(payload: MachineCreate, db: Session = Depends(get_db)):
    return MachineService(db).create_machine(payload)


@router.get(
    "/{machine_id}",
    response_model=MachineRead,
    dependencies=[Depends(require("machine:read"))],
)
def get_machine(machine_id: int, db: Session = Depends(get_db)):
    return MachineService(db).get_machine(machine_id)


@router.put(
    "/{machine_id}",
    response_model=MachineRead,
    dependencies=[Depends(require("machine:write"))],
)
def update_machine(machine_id: int, payload: MachineUpdate, db: Session = Depends(get_db)):
    return MachineService(db).update_machine(machine_id, payload)


@router.post(
    "/{machine_id}/replay/advance",
    response_model=HealthSnapshotRead,
    dependencies=[Depends(require("machine:write"))],
)
def advance_machine_replay(
    machine_id: int,
    payload: ReplayAdvanceRequest,
    db: Session = Depends(get_db),
    me: Principal = Depends(get_principal),
):
    return MachineService(db).advance_replay(machine_id, payload.cycles, actor=me)


@router.get(
    "/{machine_id}/spare-parts",
    response_model=List[MachineSparePartRead],
    dependencies=[Depends(require("machine:read"))],
)
def get_machine_spare_parts(machine_id: int, db: Session = Depends(get_db)):
    return MachineService(db).get_spare_parts(machine_id)


@router.put(
    "/{machine_id}/spare-parts",
    response_model=List[MachineSparePartRead],
    dependencies=[Depends(require("machine:write"))],
)
def set_machine_spare_parts(
    machine_id: int,
    payload: List[MachineSparePartItem],
    db: Session = Depends(get_db),
):
    return MachineService(db).set_spare_parts(machine_id, payload)
