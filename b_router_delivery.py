from fastapi import APIRouter,HTTPException
from typing import List, Optional
from pydantic import BaseModel,Field
from b_dal_delivery import (
    initialize_delivery_table,
    patch_distribution_line,
    get_distribution_line,
    get_distribution_lines_table,
    clear_distribution_line,
    delete_distribution_line_table
)

_HE_DAYS = {'sunday': 'ראשון', 'monday': 'שני', 'tuesday': 'שלישי', 'wednesday': 'רביעי',
            'thursday': 'חמישי', 'friday': 'שישי', 'saturday': 'שבת'}


def _he_day(day) -> str:
    """'tuesday' -> 'שלישי' for the Hebrew messages (unknown text is returned as is)."""
    return _HE_DAYS.get(str(day).strip().lower(), str(day))


delivery_router = APIRouter(
    prefix='/delivery',
    tags=['delivery'],
)

class PatchDistributionLine(BaseModel):
    day: str = Field(...,min_length=1,max_length=10)
    stores_numbers: Optional[List[int]] = Field([],min_length=1)
    distribution_areas: Optional[List[str]] = Field([],min_length=1)

@delivery_router.get('/')
def get_all_distribution_line():
    dist_table = get_distribution_lines_table()
    if not dist_table:
        raise HTTPException(status_code=404,detail='טבלת קווי החלוקה לא נמצאה.')
    return {'status': 'הפעולה הצליחה',
            'distribution lines': dist_table}
@delivery_router.get('/{day}')
def get_delivery(day:str):
    dist_line = get_distribution_line(day)
    if dist_line is None:
        raise HTTPException(status_code=404,detail=f'לא נמצא קו חלוקה ליום {_he_day(day)}.')
    return {'status': 'הפעולה הצליחה',
            'distribution line': dist_line}
@delivery_router.patch('/patch')
def patch_existing_distribution_line(updating_distribution_line:PatchDistributionLine):
    existing_distribution_line = get_distribution_line(updating_distribution_line.day)
    if existing_distribution_line is None:
        raise HTTPException(status_code=404,detail=f'היום {_he_day(updating_distribution_line.day)} לא נמצא.')

    patched_distribution_line = patch_distribution_line(day=updating_distribution_line.day,
                                                         stores_numbers_l=updating_distribution_line.stores_numbers,
                                                        distribution_area_l=updating_distribution_line.distribution_areas)
    if patched_distribution_line == 0:
        raise HTTPException(status_code=400,detail='לא הוזן שום שינוי. מלא מספרי חנויות, אזורים או את שניהם.')

    if patched_distribution_line == 1:
        raise HTTPException(status_code=404,detail=f'לא נמצא קו חלוקה ליום {_he_day(updating_distribution_line.day)}.')

    if patched_distribution_line == 2:
        raise HTTPException(status_code=409,detail=f'עדכון קו החלוקה של יום {_he_day(updating_distribution_line.day)} נכשל.')

    return {'status': 'הפעולה הצליחה',
            'distribution line updated': patched_distribution_line}

@delivery_router.delete('/del/{day}')
def clear_existing_distribution_line(day:str):
    done = clear_distribution_line(day)
    if not done:
        raise HTTPException(status_code=409,detail=f'היום {_he_day(day)} לא נמצא.')
    return {'status': 'הפעולה הצליחה',
            'cleared distribution line': get_distribution_line(day)}

@delivery_router.delete('/reset')
def reset_distribution_line():
    done = delete_distribution_line_table()
    if not done:
        raise HTTPException(status_code=409,detail='איפוס טבלת קווי החלוקה נכשל.')
    initialize_delivery_table()
    return {'status': 'הפעולה הצליחה',
            'detail': 'טבלת קווי החלוקה אופסה בהצלחה.'}

