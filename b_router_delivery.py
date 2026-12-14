from fastapi import APIRouter,HTTPException
from typing import List, Optional
from pydantic import BaseModel,Field
from b_dal_delivery import (
    initialize_delivery_table,
    patch_distribution_line,
    get_distribution_line,
    get_distribution_lines_table,
    clear_distribution_line,
    delete_distribution_line_table,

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
class PriGetByDayNumber(BaseModel):
    day : str = Field(...,min_length=3,max_length=12)
    store_number: int = Field(...,gt=0)

class PatchDistributionLine(BaseModel):
    day: str = Field(...,min_length=1,max_length=10)
    stores_numbers: Optional[List[int]] = None
    distribution_priorities: Optional[List[int]] = None
    distribution_areas: Optional[List[str]] = None

class UpdatePointPriorities(BaseModel):
    day : str = Field(...,min_length=3,max_length=12)
    store_number: int = Field(...,gt=0)
    priority_number: int = Field(...,gt=0)

@delivery_router.get('/')
def get_all_distribution_line():
    dist_table = get_distribution_lines_table()
    if not dist_table:
        raise HTTPException(status_code=404,detail='טבלת קווי החלוקה לא נמצאה.')
    return {'status': 'הפעולה הצליחה',
            'data': dist_table}

@delivery_router.get('/{day}')
def get_delivery(day:str):
    dist_line = get_distribution_line(day)
    if dist_line is None:
        raise HTTPException(status_code=404,detail=f'לא נמצא קו חלוקה ליום {_he_day(day)}.')
    return {'status': 'הפעולה הצליחה',
            'data': dist_line}

@delivery_router.post('/priority')
def get_priority_by_day_number(day_number: PriGetByDayNumber):
    existing_priorities = get_distribution_line(day=day_number.day)
    if existing_priorities is None:
        raise HTTPException(status_code=404, detail="day mentioned split_priorities not found")
    existing_priorities_store_numbers = existing_priorities['stores_numbers']
    existing_priorities_numbers = existing_priorities['priorities_numbers']
    if day_number.store_number not in existing_priorities_store_numbers:
        raise HTTPException(status_code=404, detail='החנות לא נמצאה בקו החלוקה.')
    index = existing_priorities_store_numbers.index(day_number.store_number)
    if index >= len(existing_priorities_numbers):
        raise HTTPException(status_code=409, detail='לא הוגדרה עדיפות לחנות זו.')
    pri_value = existing_priorities_numbers[index]
    return {
        "status": "success",
        "data": pri_value
    }

@delivery_router.patch('/patch')
def patch_existing_distribution_line(updating_distribution_line:PatchDistributionLine):
    existing_distribution_line = get_distribution_line(updating_distribution_line.day)
    if existing_distribution_line is None:
        raise HTTPException(status_code=404,detail=f'היום {_he_day(updating_distribution_line.day)} לא נמצא.')

    stores = updating_distribution_line.stores_numbers
    priorities = updating_distribution_line.distribution_priorities
    if stores is not None and (any(n <= 0 for n in stores) or len(stores) != len(set(stores))):
        raise HTTPException(status_code=400, detail='מספרי החנויות חייבים להיות חיוביים וללא כפילויות.')
    if stores is not None and priorities is None:
        previous = dict(zip(existing_distribution_line['stores_numbers'], existing_distribution_line['priorities_numbers']))
        priorities = [previous.get(n, 1) for n in stores]
    effective_stores = stores if stores is not None else existing_distribution_line['stores_numbers']
    if priorities is not None and (len(priorities) != len(effective_stores) or any(n <= 0 for n in priorities)):
        raise HTTPException(status_code=400, detail='יש להזין עדיפות חיובית אחת לכל חנות.')

    patched_distribution_line = patch_distribution_line(day=updating_distribution_line.day,
                                                         stores_numbers_l=stores,
                                                        distribution_area_l=updating_distribution_line.distribution_areas,
                                                        pri_list=priorities,)
    if patched_distribution_line == 0:
        raise HTTPException(status_code=400,detail='לא הוזן שום שינוי. מלא מספרי חנויות, עדיפויות או אזורים.')

    if patched_distribution_line == 1:
        raise HTTPException(status_code=404,detail=f'לא נמצא קו חלוקה ליום {_he_day(updating_distribution_line.day)}.')

    if patched_distribution_line == 2:
        raise HTTPException(status_code=409,detail=f'עדכון קו החלוקה של יום {_he_day(updating_distribution_line.day)} נכשל.')

    return {'status': 'הפעולה הצליחה',
            'data': patched_distribution_line}


@delivery_router.post('/update')
def update_priorities_store(to_update: UpdatePointPriorities):
    existing_priorities = get_distribution_line(day=to_update.day)
    if existing_priorities is None:
        raise HTTPException(status_code=404, detail="day mentioned split_priorities not found")
    day = to_update.day
    store_number = to_update.store_number
    priority_number = to_update.priority_number
    store_numbers_existing = existing_priorities['stores_numbers']
    if store_number not in store_numbers_existing:
        raise HTTPException(status_code=404, detail=f"store_number: {store_number} from delivery_router, day {day} not found")
    priority_numbers_existing = existing_priorities['priorities_numbers'][:len(store_numbers_existing)]
    priority_numbers_existing.extend([1] * (len(store_numbers_existing) - len(priority_numbers_existing)))
    store_number_index = store_numbers_existing.index(store_number)
    priority_numbers_existing[store_number_index] = priority_number
    updated_priorities = patch_distribution_line(day=day,stores_numbers_l=None,distribution_area_l=None,pri_list=priority_numbers_existing)
    if updated_priorities != 3:
        raise HTTPException(status_code=404, detail="day mentioned split_priorities Failed during update")
    return {
        'status': 'success',
        'data': get_distribution_line(day)
    }

@delivery_router.delete('/del/{day}')
def clear_existing_distribution_line(day:str):
    done = clear_distribution_line(day)
    if not done:
        raise HTTPException(status_code=409,detail=f'היום {_he_day(day)} לא נמצא.')
    return {'status': 'הפעולה הצליחה',
            'data': get_distribution_line(day)}

@delivery_router.delete('/reset')
def reset_distribution_line():
    done = delete_distribution_line_table()
    if not done:
        raise HTTPException(status_code=409,detail='איפוס טבלת קווי החלוקה נכשל.')
    initialize_delivery_table()
    return {'status': 'הפעולה הצליחה',
            'data': 'טבלת קווי החלוקה אופסה בהצלחה.'}

