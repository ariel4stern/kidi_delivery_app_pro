import os
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel,Field
from typing import Optional


from eb_dal_output_table_two import (
    create_output_table_two,
    get_all_rows_output_two,
    get_row_output_two,
    insert_row_output_two,
    patch_output_row_two,
    update_output_two_row_driver,
    delete_output_table_two
)

output_two_router = APIRouter(
    prefix="/output_data_two",
    tags=["output_data_two"]
)

BASE_DIR = os.getcwd()
REPORTS_DIR_PATH = os.path.join(BASE_DIR,"distribution_reports")

class OutputDataTwo(BaseModel):
    output_number : float = Field(...,gt=0)
    cartoons_count : int = Field(...,ge=0)
    bags_count : int = Field(...,ge=0)
    driver_id : Optional[int] = Field(None,gt=0)
    note : Optional[str] = Field(None)

class PatchOutputDataTwo(BaseModel):
    cartoons_count : Optional[int] = Field(default=None,ge=0)
    bags_count : Optional[int] = Field(default=None,ge=0)
    driver_id : Optional[int] = Field(None,gt=0)
    note : Optional[str] = Field(default=None)

class UpdateOutputDataId(BaseModel):
    output_driver_id : int = Field(...,gt=0)

@output_two_router.get("/")
def get_output_data_two():
    output_data = get_all_rows_output_two()
    if output_data is None:
        raise HTTPException(status_code=404, detail="טבלת החנויות בלי נהג ריקה.")
    return {
        'status':'הפעולה הצליחה',
        'data': output_data
    }

@output_two_router.get("/{store_number}")
def get_output_data_two_by_number(store_number:int):
    output_row = get_row_output_two(store_number)
    if output_row is None:
        raise HTTPException(status_code=404, detail=f"חנות {store_number} לא נמצאה בטבלת החנויות בלי נהג.")

    return {
        'status':'הפעולה הצליחה',
        'data': output_row
    }

@output_two_router.post("/in")
def insert_new_output_two_row(output_data:OutputDataTwo):
    inserted = insert_row_output_two(store_number=output_data.output_number,
                                 cartoons_count=output_data.cartoons_count,
                                 bags_count=output_data.bags_count,
                                 driver_id=output_data.driver_id,
                                    note=output_data.note)

    if inserted == 1:
        raise HTTPException(status_code=404, detail=f"נהג מספר {output_data.driver_id} לא נמצא.")
    if inserted == 2:
        raise HTTPException(status_code=404, detail=f"הוספת חנות {output_data.output_number} לטבלת החנויות בלי נהג נכשלה.")
    if inserted == 3:
        raise HTTPException(status_code=404, detail=f"חנות {output_data.output_number} כבר נמצאת בטבלת החנויות בלי נהג.")

    return {
        'status':'הפעולה הצליחה',
        'inserted_row': inserted
    }



@output_two_router.put("/up/{store_number}")
def update_output_data_two_by_number(store_number:float,up_driver_id:UpdateOutputDataId):
    updated_row = get_row_output_two(store_number)
    if updated_row is None:
        raise HTTPException(status_code=404, detail=f"חנות {store_number} לא נמצאה בטבלת החנויות בלי נהג.")
    updated_driver = update_output_two_row_driver(store_number,up_driver_id.output_driver_id)
    if updated_driver == 0:
        raise HTTPException(status_code=404, detail="מספר הנהג שהוזן לא קיים.")

    return {
        'status':'הפעולה הצליחה',
        'updated_row': get_row_output_two(store_number)
    }

@output_two_router.patch("/patch/{store_number}")
def patch_output_two_data(store_number:int,output_data:PatchOutputDataTwo):
    patched_row_two = patch_output_row_two(store_number=store_number,
                                            cartoons_count=output_data.cartoons_count,
                                            bags_count=output_data.bags_count,
                                            driver_id=output_data.driver_id,
                                            note=output_data.note)
    if patched_row_two == 0:
        raise HTTPException(status_code=404, detail="לא הוזן שום שינוי. מלא מספר נהג, הערה או את שניהם.")

    if patched_row_two == 1:
        raise HTTPException(status_code=404, detail=f"חנות {store_number} לא נמצאה בטבלת החנויות בלי נהג.")

    if patched_row_two == 2:
        raise HTTPException(status_code=404, detail=f"עדכון חנות {store_number} בטבלת החנויות בלי נהג נכשל.")

    return {
        'status':'הפעולה הצליחה',
        'updated_row': patched_row_two
    }


@output_two_router.delete("/delete/table")
def refresh_output_table_data_two():
    deleted_table = delete_output_table_two()
    if not deleted_table:
        create_output_table_two()
        print("טבלת החנויות בלי נהג ריקה, אין מה לאפס.")

    create_output_table_two()

    return {
        'status':'הפעולה הצליחה',
        'data': "Table output_data_two deleted successfully."
    }



