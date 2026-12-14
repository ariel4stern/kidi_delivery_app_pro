from fastapi import APIRouter, HTTPException
from pydantic import BaseModel,Field
from typing import Optional


from ec_dal_counting_table import (
    create_counting_table,
    get_row_counting_table,
    get_all_rows_counting_table,
    insert_row_counting_table,
    patch_counting_table,
    refresh_output_counting_table,

)

counting_router = APIRouter(
    prefix="/counting_data",
    tags=["counting_data"]
)

class CountingData(BaseModel):
    output_number : float = Field(...,gt=0)
    cartoons_count : int = Field(default=0)
    bags_count : int = Field(default=0)
    note : Optional[str] = Field(default='')

class PatchCountingData(BaseModel):
    cartoons_count : Optional[int] = Field(default=None,ge=0)
    bags_count : Optional[int] = Field(default=None,ge=0)
    note : Optional[str] = Field(default=None)


@counting_router.get("/")
def get_counting_data():
    output_data = get_all_rows_counting_table()
    if output_data is None:
        raise HTTPException(status_code=404, detail="טבלת הספירה לא נמצאה.")
    return {
        'status':'הפעולה הצליחה',
        'data': output_data
    }

@counting_router.get("/{counting_number}")
def get_counting_data_by_number(counting_number:int):
    output_row = get_row_counting_table(counting_number)
    if output_row is None:
        raise HTTPException(status_code=404, detail=f"לחנות {counting_number} אין ספירה שמורה.")

    return {
        'status':'הפעולה הצליחה',
        'data': output_row
    }

@counting_router.post("/in")
def insert_new_counting_row(counting_data:CountingData):
    inserted = insert_row_counting_table(store_number=counting_data.output_number,
                                 cartoons_count=counting_data.cartoons_count,
                                 bags_count=counting_data.bags_count,
                                 note=counting_data.note)
    if inserted is None:
        raise HTTPException(status_code=404, detail=f"שמירת הספירה של חנות {counting_data.output_number} נכשלה (ייתכן שכבר נספרה).")

    return {
        'status':'הפעולה הצליחה',
        'data': inserted
    }

@counting_router.patch("/patch/{counting_number}")
def patch_counting_data(counting_number:int,counting_data:PatchCountingData):
    patched_row = patch_counting_table(store_number=counting_number,
                                   cartoons_count=counting_data.cartoons_count,
                                    bags_count=counting_data.bags_count,
                                   note=counting_data.note)

    if patched_row == 0:
        raise HTTPException(status_code=404, detail="לא הוזן שום שינוי. מלא קרטונים, שקים או הערה.")

    if patched_row == 1:
        raise HTTPException(status_code=404, detail=f"לחנות {counting_number} אין ספירה שמורה.")

    if patched_row == 2:
        raise HTTPException(status_code=404, detail=f"עדכון הספירה של חנות {counting_number} נכשל.")

    return {
        'status':'הפעולה הצליחה',
        'updated_row': patched_row
    }

@counting_router.delete("/delete/table")
def reset_counting_table_data():
    deleted_table = refresh_output_counting_table()
    if not deleted_table:
        print("טבלת הספירה כבר ריקה, אין מה למחוק.")
    create_counting_table()
    return {
        'status':'הפעולה הצליחה',
        'data': "טבלת הספירה נמחקה בהצלחה."
    }

#[{'store_number': 1.0, 'cartoons_count': 8, 'bags_count': 9, 'note': ''},
# {'store_number': 6.0, 'cartoons_count': 9, 'bags_count': 9, 'note': ''},
# {'store_number': 9.0, 'cartoons_count': 9, 'bags_count': 9, 'note': ''},
# {'store_number': 11.0, 'cartoons_count': 9, 'bags_count': 9, 'note': ''},
# {'store_number': 12.0, 'cartoons_count': 9, 'bags_count': 9, 'note': ''},
# {'store_number': 14.0, 'cartoons_count': 9, 'bags_count': 9, 'note': ''},
# {'store_number': 16.0, 'cartoons_count': 9, 'bags_count': 9, 'note': ''},
# {'store_number': 17.0, 'cartoons_count': 9, 'bags_count': 6, 'note': ''},
# {'store_number': 19.0, 'cartoons_count': 9, 'bags_count': 6, 'note': ''},
# {'store_number': 21.0, 'cartoons_count': 9, 'bags_count': 6, 'note': ''},
# {'store_number': 24.0, 'cartoons_count': 9, 'bags_count': 6, 'note': ''},
# {'store_number': 25.0, 'cartoons_count': 9, 'bags_count': 6, 'note': ''},
# {'store_number': 29.0, 'cartoons_count': 9, 'bags_count': 6, 'note': ''},
# {'store_number': 34.0, 'cartoons_count': 9, 'bags_count': 6, 'note': ''},
# {'store_number': 35.0, 'cartoons_count': 9, 'bags_count': 9, 'note': ''},
# {'store_number': 39.0, 'cartoons_count': 9, 'bags_count': 6, 'note': ''},
# {'store_number': 43.0, 'cartoons_count': 9, 'bags_count': 6, 'note': ''},
# {'store_number': 704.0, 'cartoons_count': 9, 'bags_count': 9, 'note': ''},
# {'store_number': 705.0, 'cartoons_count': 9, 'bags_count': 6, 'note': ''},
# {'store_number': 708.0, 'cartoons_count': 9, 'bags_count': 9, 'note': ''}]}

