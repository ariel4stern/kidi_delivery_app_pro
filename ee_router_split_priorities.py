from datetime import datetime

import pandas as pd
from fastapi import APIRouter, HTTPException
from typing import Optional,Dict,List

from pydantic import Field, BaseModel,model_validator
from ee_dal_split_priorities import (
    get_table_split_priorities,
    get_row_split_priorities,
    update_row_split_priorities,
    clear_split_priorities_table,
    initialize_split_priorities
)
from b_dal_delivery import (initialize_delivery_table)
split_router= APIRouter(
    prefix="/splitter",
    tags=["splitter"]
)
class PriGetByDay(BaseModel):
    day : str = Field(...,min_length=3,max_length=12)
class PriGetByDayNumber(BaseModel):
    day : str = Field(...,min_length=3,max_length=12)
    store_number: int = Field(...,gt=0)

class UpdatePointPriorities(BaseModel):
    day : str = Field(...,min_length=3,max_length=12)
    store_number: int = Field(...,gt=0)
    priority_number: int = Field(...,gt=0)

@split_router.get("/")
def get_priorities_table():
    t = get_table_split_priorities()
    if t is None:
        raise HTTPException(status_code=404, detail="Table points_priorities not found")
    return {
        'status': 'success',
        'data': t
    }

@split_router.get("/")
def get_priorities_by_day(day_o: PriGetByDay):
    r = get_row_split_priorities(day=day_o.day)
    if r is None:
        raise HTTPException(status_code=404, detail=f"day: {day_o.day} from split_priorities not found")
    return {
        'status': 'success',
        'data': r
    }

@split_router.get("/")
def get_priority_by_day_number(day_number: PriGetByDayNumber):
    existing_priorities = get_row_split_priorities(day=day_number.day)
    if existing_priorities is None:
        raise HTTPException(status_code=404, detail="day mentioned split_priorities not found")
    existing_priorities_store_numbers = existing_priorities['points_priorities']['store_numbers']
    existing_priorities_numbers = existing_priorities['points_priorities']['priority_numbers']
    print(existing_priorities_numbers)
    print(existing_priorities_store_numbers)
    print(day_number.store_number)
    pri_value = existing_priorities_numbers[existing_priorities_store_numbers.index(day_number.store_number)]
    return {
        "status": "success",
        "data": pri_value
    }

@split_router.put("/up")
def update_priorities_dict(to_update: UpdatePointPriorities):
    existing_priorities = get_row_split_priorities(day=to_update.day)
    if existing_priorities is None:
        raise HTTPException(status_code=404, detail="day mentioned split_priorities not found")
    day = to_update.day
    store_number = to_update.store_number
    priority_number = to_update.priority_number
    store_numbers_existing = existing_priorities['points_priorities']['store_numbers']
    if store_number not in store_numbers_existing:
        raise HTTPException(status_code=404, detail=f"store_number: {store_number} from split_priorities day {day} not found")
    priority_numbers_existing = existing_priorities['points_priorities']['priority_numbers']
    store_number_index = store_numbers_existing.index(store_number)
    priority_numbers_existing[store_number_index] = priority_number
    new_p_dict = {
        'store_numbers':store_numbers_existing,
        'priority_numbers':priority_numbers_existing
    }
    updated_priorities = update_row_split_priorities(day=day,points_priorities=new_p_dict)
    if updated_priorities is None:
        raise HTTPException(status_code=404, detail="day mentioned split_priorities Failed during update")
    return {
        'status': 'success',
        'data': updated_priorities
    }
@split_router.delete("/refresh/table")
def refresh_priorities_table():
    d = clear_split_priorities_table()
    if not d:
        raise HTTPException(status_code=404, detail="points_priorities failed during deletion")

    if not initialize_split_priorities():
        raise HTTPException(status_code=404, detail="points_priorities failed during initialization")

    return {
        'status': 'success',
        'data': d
    }


