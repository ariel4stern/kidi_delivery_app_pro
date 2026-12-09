from datetime import datetime

import pandas as pd
from fastapi import APIRouter, HTTPException
from typing import Optional,Dict,List

from pydantic import Field, BaseModel,model_validator

from ed_dal_counting_storage import (
    get_table_counting_storage,
    get_row_counting_storage_date,
    insert_counting_storage_row,
    delete_counting_storage_row,
    create_table_counting_storage,
    get_counting_storage_by_number_dal
)
from ec_dal_counting_table import (
    get_all_rows_counting_table
)
counting_storage_router = APIRouter(
    prefix='/counting_storage',
    tags=['Counting Storage'],
)
class DateCounting(BaseModel):
    year: Optional[int] = Field(None,gt=2025)
    month: Optional[int] = Field(None,ge=1,le=12)
    day: Optional[int] = Field(None,ge=1,le=31)

class StoreCounting(BaseModel):
    store_number: int = Field(gt=0)
    cartoons_count: int = Field(ge=0)
    bags_count: int = Field(ge=0)
    note : Optional[str] = Field(None)
class CountingStorage(BaseModel):

    stores: List[StoreCounting] = Field(
        min_length=1,
        max_length=500
    )

    @model_validator(mode='after')
    def check_duplicate_stores(self):

        store_numbers = [
            store.store_number
            for store in self.stores
        ]

        if len(store_numbers) != len(set(store_numbers)):
            raise ValueError("Duplicate store numbers")

        return self

class DeleteDateCounting(BaseModel):
    year: int = Field(...,gt=2025)
    month: int = Field(...,ge=1,le=12)
    day: int = Field(...,ge=1,le=31)

@counting_storage_router.get('/')
def get_counting_storage_table():
    counting_storage_t = get_table_counting_storage()
    if counting_storage_t is None:
        raise HTTPException(status_code=404, detail="Counting Storage Table not found")

    return {
        'status':'Success',
        'data': counting_storage_t
    }

@counting_storage_router.get('/date')
def get_counting_storage_by_date(date:DateCounting):
    counting_storage_r = get_row_counting_storage_date(year=date.year,month=date.month,day=date.day)
    if counting_storage_r is None:
        raise HTTPException(status_code=404, detail="Counting Storage Row not found")
    return {
        'status': 'Success',
        'data': counting_storage_r}
@counting_storage_router.get('/number')
def get_counting_storage_by_number(number:int,date:DateCounting):
    counting_storage_list = get_counting_storage_by_number_dal(number,month=date.month,day=date.day,year=date.year)
    if counting_storage_list is None:
        raise HTTPException(status_code=404, detail="Counting Storage Row not found")
    return {
        'status': 'Success',
        'data': counting_storage_list
    }

@counting_storage_router.post('/in/auto')
def insert_row_from_dal_counting_table():
    data = pd.DataFrame(get_all_rows_counting_table())
    if data.empty:
        raise HTTPException(status_code=404, detail="Today Counting table Not Found")
    data = {"stores": data.to_dict(orient='records')}
    to_insert = CountingStorage(**data)
    return insert_new_counting_row(to_insert)
@counting_storage_router.post('/in')
def insert_new_counting_row(counting_data:CountingStorage):
    week_day = str(datetime.now().strftime('%A'))
    year = int(datetime.now().strftime('%Y'))
    month = int(datetime.now().strftime('%m'))
    day = int(datetime.now().strftime('%d'))
    json_data = counting_data.model_dump_json()
    inserted = insert_counting_storage_row(counting_data=json_data,year=year,month=month,day=day,week_day=week_day)
    if not inserted:
        raise HTTPException(status_code=404, detail="Counting Storage Row Failed to be inserted")
    return {
        'status':'Success',
        'data': get_row_counting_storage_date(year=year,month=month,day=day)
    }

@counting_storage_router.delete('/delete')
def delete_counting_storage_by_date(date:DeleteDateCounting):
    deleted = delete_counting_storage_row(year=date.year,month=date.month,day=date.day)
    if not deleted:
        raise HTTPException(status_code=404, detail="Counting Storage Row Failed to be deleted")
    return {
        'status':'Success',
        'table': get_table_counting_storage()
    }
