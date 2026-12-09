from typing import Optional
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from a_dal_stores import (
    initialize_stores,
    get_store,
    get_store_table,
    insert_new_store,
    patch_store_table,
    delete_store,
    delete_stores_table
)


stores_router = APIRouter(
    prefix='/stores',
    tags=['stores']
)

class Store(BaseModel):
    store_number: int = Field(...,ge=0)
    store_name: str = Field(...,min_length=1,max_length=50)
    store_area: str = Field(...,min_length=1,max_length=20)

class StoreUpdate(BaseModel):
    store_name: Optional[str] = Field(None,min_length=1,max_length=50)
    store_area: Optional[str] = Field(None,min_length=1,max_length=20)

@stores_router.get('/')
def get_stores():
    stores = get_store_table()
    if stores is None:
        raise HTTPException(status_code=404, detail='לא נמצאו חנויות.')
    return {'status': 'הפעולה הצליחה',
            'stores': stores}
@stores_router.get('/{store_number}')
def get_exists_store(store_number: int):
    store = get_store(store_number)
    if store is None:
        raise HTTPException(status_code=404, detail=f'חנות {store_number} לא נמצאה.')
    return {'status': 'הפעולה הצליחה', 'store': store}

@stores_router.post('/in')
def insert_store(store: Store):
    inserted = insert_new_store(store_number_f=store.store_number,
                                store_name_f=store.store_name,
                                store_area_f=store.store_area)
    if inserted is None:
        raise HTTPException(status_code=409, detail=f'חנות {store.store_number} כבר קיימת.')

    return {'status': 'הפעולה הצליחה', 'store': inserted}

@stores_router.patch('/patch/{store_number}')
def patch_store(store_number:int,update_store: StoreUpdate):
    existing_store = get_store(store_number)
    if existing_store is None:
        raise HTTPException(status_code=404, detail=f"חנות {store_number} לא נמצאה.")

    updated_store = patch_store_table(store_number=store_number,
                                      store_name=update_store.store_name,
                                      store_area=update_store.store_area)
    if updated_store == 0:
        raise HTTPException(status_code=400, detail="לא הוזן שום שינוי. מלא שם חנות, אזור או את שניהם.")

    if updated_store == 1:
        raise HTTPException(status_code=404, detail=f"חנות {store_number} לא נמצאה.")

    if updated_store == 2:
        raise HTTPException(status_code=409, detail=f"לא ניתן היה לעדכן את חנות {store_number}.")

    return {'status': 'הפעולה הצליחה', 'store': updated_store}

# To Change number of store you should first delete store and after insert the updated store as new.
@stores_router.delete('/del/{store_number}')
def delete_existing_store(store_number: int):
    existing_store = get_store(store_number)
    if existing_store is None:
        raise HTTPException(status_code=404, detail=f'חנות {store_number} לא נמצאה.')
    done = delete_store(store_number=store_number)
    if not done:
        raise HTTPException(status_code=409, detail=f'לא ניתן היה למחוק את חנות {store_number}.')
    return {'status': 'הפעולה הצליחה', 'deleted_store': existing_store}
@stores_router.delete('/del/refresh')
def refresh_stores():
    re_done = delete_stores_table()
    if not re_done:
        raise HTTPException(status_code=404, detail='איפוס טבלת החנויות נכשל.')

    initialize_stores()
    return {'status': 'הפעולה הצליחה', 'refresh_stores': get_store_table()}




