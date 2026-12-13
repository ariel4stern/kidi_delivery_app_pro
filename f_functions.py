import json
import os
from pathlib import Path
from typing import Tuple
import pandas as pd
from a_dal_stores import (
    get_store
)
from a_dal_stores import (
    get_store_table
)
from c_dal_drivers import (
    get_cartoons_count,
    get_max_cartoons,
    get_available_drivers,
    get_possible_cartoons_count_for_driver,
    patch_driver,
    update_driver_count,
    update_driver_available_not
)

from d_dal_points import (
    get_dist_point,
    rows_exists
)

from e_dal_output_table import (
    get_current_day,
    get_all_rows_output,
    update_output_number,
    update_output_count_driver_null
)

from e_router_output_table import (
    PatchOutputData,
    OutputData,
    patch_output_data,
    insert_new_output_row,
    refresh_output_table_data
)
from eb_router_output_table_two import (
    OutputDataTwo,
    PatchOutputDataTwo,
    UpdateOutputDataId,
    update_output_data_two_by_number,
    insert_new_output_two_row
)
from eb_dal_output_table_two import (
    get_all_rows_output_two,
    get_row_output_two,
    insert_row_output_two
)
from ec_dal_counting_table import (
    get_row_counting_table,
    get_all_rows_counting_table,
    insert_row_counting_table,
    upsert_row_counting_table
)
from ed_router_counting_storage import (
    insert_new_counting_row,
    CountingStorage
)
from ee_router_split_priorities import (
    get_priority_by_day_number,
    PriGetByDayNumber
)
BASE_DIR = os.getcwd()
REPORTS_DIR_PATH = Path(BASE_DIR,'distribution_reports')

def counting_confirmation(dataframe: pd.DataFrame):
    """dataframe columns: store_numbers | cartoons_count | bags_count | note.
    - output_data.store_count = cartoons + bags  (the allocation by max_cartoons still uses this sum)
    - counting_table keeps cartoons and bags apart (for the Excel file)."""
    for i in dataframe.index:

        store_number = int(dataframe.loc[i,'store_numbers'])
        cartoons_count = int(dataframe.loc[i,'cartoons_count'])
        bags_count = int(dataframe.loc[i,'bags_count'])
        note = dataframe.loc[i,'note']
        if pd.isna(note):
            note = None

        patched_row = update_output_count_driver_null(st_number=store_number,
                                                      count=cartoons_count + bags_count,
                                                      note=note)
        if patched_row is None:
            print(f"Not such store number: {store_number}")
            return False

        counted_row = upsert_row_counting_table(store_number=store_number,
                                                cartoons_count=cartoons_count,
                                                bags_count=bags_count,
                                                note=note)
        if not isinstance(counted_row,dict):
            print(f"store number {store_number} was not saved in counting_table")
            return False

    return True

def convert_output_table_to_df():
    rows = get_all_rows_output()
    if not rows:
        return None

    dataframe = pd.DataFrame(rows).drop(columns=['driver_id','driver_name'])
    return dataframe
def extract_nan_stores(dataframe: pd.DataFrame)-> Tuple[pd.DataFrame | None, pd.DataFrame | None]:
    not_nan_values = dataframe[dataframe['driver_id'].notna()].copy().sort_values(by=['cartoons_count'],ascending=False).reset_index(drop=True)
    nan_values = dataframe[dataframe['driver_id'].isna()].copy().sort_values(by=['cartoons_count'],ascending=False).reset_index(drop=True)

    if len(nan_values)==0:
        return None,None
    return nan_values,not_nan_values
def approve_driver_count(d_id:int ,cartoons_count:int,bags_count:int ,note:str,point:float) -> bool | None :
    cartoons_count_driver = get_cartoons_count(d_id)

    max_cartoons_per_driver = get_max_cartoons(d_id)

    if max_cartoons_per_driver is None or cartoons_count_driver is None:
        print('Not such driver')
        return None
    sum_items = cartoons_count + bags_count
    if max_cartoons_per_driver < (sum_items + cartoons_count_driver):
        #poss_cartoons = max_cartoons_per_driver - cartoons_count_driver

        data_output_unuse = OutputDataTwo(output_number=point,
                                            cartoons_count=cartoons_count,
                                            bags_count=bags_count,
                                            note=note)


        insert_new_output_two_row(data_output_unuse)

        update_driver_available_not(d_id,'un_available')
        return True

    return False

def allocation_division_distribution_points(dataframe: pd.DataFrame) -> pd.DataFrame | None :

    unfilled_df, filled_df = extract_nan_stores(dataframe)
    if unfilled_df is None:
        print('No unfilled data')
        return None

    today = str(get_current_day())

    for i in unfilled_df.index:
        store_number = int(unfilled_df.loc[i,'store_numbers'])
        cartoons_count = int(unfilled_df.loc[i,'cartoons_count'])
        bags_count = int(unfilled_df.loc[i,'bags_count'])
        note = unfilled_df.loc[i,'note']

        g = GetByDayNumber(day=get_current_day(),store_number=store_number)
        p_number = get_priority_by_day_number(g)['data']

        if p_number > 1:
            data_for_output_two = OutputDataTwo(output_number=store_number,
                                              cartoons_count=cartoons_count,
                                              bags_count=bags_count,
                                              note=note)

            insert_new_output_two_row(data_for_output_two)
            continue

        point = get_dist_point(today, store_number)
        if point is None or point['driver_id'] is None:
            print(f'no driver point today for store {store_number}')
            update_output_count_driver_null(store_number, cartoons_count,bags_count)
            continue

        driver_id = int(point['driver_id'])
        available_ids = [d['driver_id'] for d in (get_available_drivers() or [])]

        if driver_id not in available_ids:          # un_available -> NaN, always
            print(f'driver {driver_id} not in available drivers')
            update_output_count_driver_null(store_number, cartoons_count,bags_count)
            continue

        approved_driver = approve_driver_count(d_id=driver_id, cartoons_count=cartoons_count,bags_count=bags_count, point=store_number)
        if approved_driver:
            print("approved_driver -- checked")
            continue                                # driver filled up, remainder already NaN

        patched_row = patch_output_data(store_number=store_number,
                                        store_data=PatchOutputData(cartoons_count=cartoons_count,
                                                                   bags_count=bags_count,
                                                                    driver_id=driver_id,
                                                                    note=note if note else ''))['updated_row']

        up = update_driver_count(d_id=driver_id, d_cartoons_count=cartoons_count+bags_count)
        if not up:
            raise ValueError('עדכון כמות הקרטונים של הנהג נכשל.')

        unfilled_df.loc[i, "driver_id"] = int(patched_row["driver_id"])
        unfilled_df.loc[i, "driver_name"] = str(patched_row["driver_name"])
        unfilled_df.loc[i, "sum_count"] = cartoons_count+bags_count
        unfilled_df.loc[i, "note"] = str(patched_row["note"])

    unfilled_df = second_allocation(unfilled_df)


    return pd.concat([filled_df, unfilled_df], ignore_index=True)

def second_allocation(dataframe: pd.DataFrame) -> pd.DataFrame :
    nan_df,not_nan_df = extract_nan_stores(dataframe)
    for i in nan_df.index:
        store_number = int(nan_df.loc[i,'point'])
        dist_point = get_dist_point(day=get_current_day(),point=store_number)
        driver_id = dist_point["driver_id"]
        if not dist_point:
            raise ValueError("no point sceond_allocation")
        cartoons_count = int(nan_df.loc[i,'cartoons_count'])
        bags_count = int(nan_df.loc[i,'bags_count'])

        available_ids = [d['driver_id'] for d in (get_available_drivers() or [])]

        if driver_id not in available_ids:  # un_available -> NaN, always
            print(f'driver {driver_id} not in available drivers')
            update_output_count_driver_null(store_number, cartoons_count, bags_count)
            continue

        possible_cartoons_count = int(get_possible_cartoons_count_for_driver(driver_id))
        possible_stores = nan_df[nan_df['cartoons_count']+nan_df['bags_count'] <= possible_cartoons_count].sort_values(by='sum_count')






def merged_output_tables():
    """output_data + output_data_two as one DataFrame.
    A store that has no driver in output_data and was moved
    to output_data_two is shown only once.
    """

    data1 = pd.DataFrame(get_all_rows_output() or [])

    data2 = (
        pd.DataFrame(get_all_rows_output_two() or [])
        if rows_exists("output_data_two")
        else pd.DataFrame()
    )

    if not data1.empty and not data2.empty:
        moved = (
            data1['driver_id'].isna()
            & data1['store_number'].isin(data2['store_number'])
        )
        data1 = data1[~moved]

    if not data1.empty:
        data1.insert(0, 'source', 'output_data')

    if not data2.empty:
        data2.insert(0, 'source', 'output_data_two')

    combined = pd.concat(
        [d for d in (data1, data2) if not d.empty],
        ignore_index=True
    )

    if combined.empty:
        return combined

    combined = combined.sort_values(by=['store_number', 'source'], kind='stable').reset_index(drop=True)
    combined = add_cartoons_bags_columns(combined)
    columns = ['source', 'store_number', 'cartoons_count', 'bags_count', 'store_count',
               'driver_id', 'driver_name', 'note']
    combined = combined[[c for c in columns if c in combined.columns]]

    combined = combined.astype(object)
    return combined.where(combined.notna(), '')

def get_cartoons_bags_count(store_number) -> Tuple[int | None, int | None]:
    """(cartoons, bags) of a store from counting_table. (None, None) = the store was not counted yet."""
    point = get_row_counting_table(store_number)
    if point is None:
        return None, None
    return int(point["cartoons_count"] or 0), int(point["bags_count"] or 0)

def add_cartoons_bags_columns(combined: pd.DataFrame) -> pd.DataFrame:
    """Adds cartoons_count + bags_count to every row.
    A store can have 2 rows (approve_driver_count split it: part in output_data, the rest in
    output_data_two). The store's cartoons/bags are divided between its rows so that
    cartoons + bags of a row == store_count of that row (cartoons first, then bags),
    and the store totals are never counted twice. The last row of the store takes what is left."""
    combined['cartoons_count'] = None
    combined['bags_count'] = None

    for st_number, idx in combined.groupby('store_number', sort=False).groups.items():
        cartoons_left, bags_left = get_cartoons_bags_count(st_number)
        if cartoons_left is None:
            continue
        idx = list(idx)
        for pos, i in enumerate(idx):
            if pos == len(idx) - 1:
                c, b = cartoons_left, bags_left
            else:
                units = int(combined.loc[i, 'store_count'] or 0)
                c = min(cartoons_left, units)
                b = min(bags_left, units - c)
            combined.loc[i, 'cartoons_count'] = c
            combined.loc[i, 'bags_count'] = b
            cartoons_left -= c
            bags_left -= b

    return combined

def add_to_counting_storage(dataframe: pd.DataFrame):
    data = {"stores": dataframe.to_dict(orient='records')}
    counting_data = CountingStorage(**data)
    return insert_new_counting_row(counting_data)





HEBREW_DAYS = ['שני', 'שלישי', 'רביעי', 'חמישי', 'שישי', 'שבת', 'ראשון']   # index = date.weekday() (0 = Monday)
NO_DRIVER = 'ללא נהג'

def export_excel():
    """Excel report, right-to-left:
    row 1  : free text, big font, in fixed blocks (so Excel never wraps the day name to the wrong date):
             A1:B1 "תאריך: today" | C1 "מועד קבלת סחורה בחנות:" | D1:E1 tomorrow's date with its Hebrew
             day name on the line UNDER it | F1 (above 'הערה') the reminder.
    row 2  : the headers
    rows 3+: stores grouped by driver, with repeated driver/store rows combined. After every driver
             one summary row ('סה"כ לנהג:' under 'שם חנות') and one empty row; the final row contains
             the overall cartoons and bags totals."""
    from datetime import date, timedelta
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font
    from openpyxl.utils import get_column_letter

    if not REPORTS_DIR_PATH.exists():
        REPORTS_DIR_PATH.mkdir()

    files = [f for f in REPORTS_DIR_PATH.iterdir() if f.is_file()]

    file_number_str = len(files) + 1

    base_file_path = Path(REPORTS_DIR_PATH, f"distribution_report_{file_number_str}.xlsx")

    dataframe = merged_output_tables()
    if dataframe.empty:
        raise ValueError('אין מה לייצא: הטבלאות של היום ריקות. בצע קודם ספירה.')

    stores_dict = { store['store_number']  :  store['store_name'] for store in get_store_table() }
    dataframe['store_name'] = (dataframe['store_number'].map(stores_dict)
                               .fillna('').astype(str).str.replace('_', ' ', regex=False))

    dataframe['driver_name'] = dataframe['driver_name'].replace('', NO_DRIVER)
    def sum_values(values):
        return pd.to_numeric(values, errors='coerce').fillna(0).sum()

    def combine_notes(values):
        notes = []
        for value in values:
            if value is None or pd.isna(value):
                continue
            note = str(value).strip()
            if note and note not in notes:
                notes.append(note)
        return '; '.join(notes)

    dataframe = dataframe.groupby(['driver_name', 'store_number'], sort=False, as_index=False,
                                  dropna=False).agg(
        store_name=('store_name', 'first'),
        cartoons_count=('cartoons_count', sum_values),
        bags_count=('bags_count', sum_values),
        store_count=('store_count', sum_values),
        note=('note', combine_notes)
    )
    dataframe['_no_driver'] = dataframe['driver_name'] == NO_DRIVER          # stores without a driver go last
    dataframe['_sort_count'] = pd.to_numeric(dataframe['store_count'], errors='coerce')
    dataframe = dataframe.sort_values(by=['_no_driver', 'driver_name', '_sort_count'], kind='stable',
                                      ignore_index=True)

    columns = {
        'store_number': 'מספר חנות',
        'store_name': 'שם חנות',
        'cartoons_count': 'כמות קרטונים',
        'bags_count': 'כמות שקים',
        'driver_name': 'שם נהג',
        'note': 'הערה'
    }
    headers = list(columns.values())
    note_col = headers.index('הערה') + 1

    wb = Workbook()
    ws = wb.active
    ws.title = 'distribution'
    ws.sheet_view.rightToLeft = True          # column A is on the right side
    bold = Font(bold=True)
    big = Font(bold=True, size=16)
    free_text = Alignment(horizontal='right', vertical='center', wrap_text=True)

    # ---- row 1: free text blocks + reminder above 'הערה'
    today = date.today()
    tomorrow = today + timedelta(days=3 if today.weekday() == 3 else 1)   # Thursday -> next Sunday
    centered = Alignment(horizontal='center', vertical='center', wrap_text=True)
    blocks = [  # (first column, last column, text, alignment)
        (1, 2, f"תאריך: {today.strftime('%d/%m/%Y')}\nיום {HEBREW_DAYS[today.weekday()]}", free_text),   # day name UNDER the date
        (3, 3, 'מועד קבלת סחורה בחנות:', free_text),
        (4, 5, f"{tomorrow.strftime('%d/%m/%Y')}\nיום {HEBREW_DAYS[tomorrow.weekday()]}", centered),  # day name UNDER the date
        (note_col, note_col, 'איסוף קופות!!! (בימים:   א,ב,ג)', free_text),
    ]
    for first, last, text, align in blocks:
        if last > first:
            ws.merge_cells(start_row=1, start_column=first, end_row=1, end_column=last)
        c = ws.cell(row=1, column=first, value=text)
        c.font, c.alignment = big, align
    ws.row_dimensions[1].height = 50

    # ---- row 2: headers
    for col, value in enumerate(headers, start=1):
        ws.cell(row=2, column=col, value=value).font = bold

    # ---- stores + one summary row after every driver
    def number(v):
        return int(v) if v not in ('', None) and not pd.isna(v) else 0

    row = 3
    for driver_name, group in dataframe.groupby('driver_name', sort=False):
        for _, r in group.iterrows():
            store_number = r['store_number']
            if isinstance(store_number, float) and store_number.is_integer():
                store_number = int(store_number)
            values = [store_number, r['store_name'], r['cartoons_count'], r['bags_count'],
                      r['driver_name'], r['note']]
            for col, value in enumerate(values, start=1):
                ws.cell(row=row, column=col, value=None if value == '' else value)
            row += 1

        # the sums sit under their own columns. The cells stay NUMBERS (Excel can still sum them);
        # the words "קרטונים:" / "שקים:" are only a display format.
        ws.cell(row=row, column=headers.index('שם חנות') + 1, value='סה"כ לנהג:').font = bold
        for key, label in (('cartoons_count', 'קרטונים: '), ('bags_count', 'שקים: ')):
            c = ws.cell(row=row, column=headers.index(columns[key]) + 1,
                        value=sum(number(v) for v in group[key]))
            c.font, c.number_format = bold, f'"{label}"0'
        # under 'שם נהג': cartoons + bags of this driver together (also a number, shown as "סה״כ: N")
        c = ws.cell(row=row, column=headers.index(columns['driver_name']) + 1,
                    value=sum(number(v) for v in group['cartoons_count']) + sum(number(v) for v in group['bags_count']))
        c.font, c.number_format = bold, '"סה״כ: "0'
        row += 2                                 # summary row + one empty row before the next driver

    # ---- overall totals after the empty row following the final driver
    ws.cell(row=row, column=headers.index('שם חנות') + 1, value='סה"כ כללי:').font = bold
    for key, label in (('cartoons_count', 'סה"כ קרטונים: '), ('bags_count', 'סה"כ שקים: ')):
        c = ws.cell(row=row, column=headers.index(columns[key]) + 1,
                    value=sum(number(v) for v in dataframe[key]))
        c.font, c.number_format = Font(bold=True, size=22), f'"{label}"0'
    ws.cell(row=row, column=headers.index('שם חנות') + 1).font = Font(bold=True, size=22)
    ws.row_dimensions[row].height = (ws.sheet_format.defaultRowHeight or 15) * 2
    row += 1

    # ---- readable widths (column F = 'הערה' is wide enough for the big reminder)
    widths = {1: 12, 2: 22, 3: 18, 4: 16, 5: 16, 6: 40}
    for col, width in widths.items():
        ws.column_dimensions[get_column_letter(col)].width = width
    for cells in ws.iter_rows(min_row=2, max_row=row - 1):
        for c in cells:
            c.alignment = Alignment(horizontal='right')

    wb.save(base_file_path)
    return base_file_path

def insert_to_output_two_all_null() -> int | None :
    """Runs after 'confirm and continue' (counting + allocation).
    Every output_data row that still has no driver (driver_id NULL) is inserted into output_data_two.
    Returns how many rows were inserted (None when output_data is empty)."""
    rows = get_all_rows_output()
    if not rows:
        return None

    dataframe = pd.DataFrame(rows)
    nan_values = (dataframe[dataframe['driver_id'].isna()]
                  .sort_values(by=['cartoons_count'], ascending=False)
                  .reset_index(drop=True))

    inserted = 0
    for i in nan_values.index:
        st_number = float(nan_values.loc[i, 'store_number'])
        cartoons_count = int(nan_values.loc[i, 'cartoons_count'])
        bags_count = int(nan_values.loc[i, 'bags_count'])

        if get_row_output_two(st_number) is not None:   # already there (e.g. confirm pressed twice)
            continue

        result = insert_row_output_two(
            store_number=st_number,
            cartoons_count=cartoons_count,
            bags_count=bags_count,
            driver_id=None,
            note=None,
        )
        if isinstance(result, dict):
            inserted += 1
        else:
            print(f'store {st_number} was not inserted to output_data_two (code {result})')
    return inserted
def driver_name_to_hebrow(name:str)->str:
    drivers_dict = {
        "moshe": "משה",
        "leonid": "לאוניד",
        "uriel": "אוריאל",
        "ishay": "ישי",
        "nobody": "אף_אחד"
    }
    if name in drivers_dict.keys():
        return drivers_dict[name]
    return name


# df_dict ={'store_numbers': [3,23,30,31],
#           'cartoons_count': [120,54,12,72],
#           'driver_id': [None,None,None,None],
#           'driver_name': [None,None,None,None]}
#
# df = pd.DataFrame(df_dict)

# print(first_allocation_division_distribution_points(df))
# print(get_dist_point(get_current_day(),3))
# print(get_dist_point(get_current_day(),31))
# print(get_all_rows_output())
#
# print(get_driver(2))
#
# print(get_available_drivers())
## Physical print file_path
# # # # os.startfile(file_path, "print")