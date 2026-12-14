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
from b_router_delivery import (
    PriGetByDayNumber,
    get_priority_by_day_number,
    initialize_delivery_table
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
from c_router_drivers import (
    get_available_drivers,
    get_existing_driver,
    patch_existing_driver,
    PatchDriver,
    rows_exists
)
from d_dal_points import (
    get_dist_point,
    rows_exists

)
from d_router_points import (
    get_all_point_by_driver_day,
    get_current_day,
    get_point_distributions,
    initialize_point_distributions
)
from e_router_output_table import (
    patch_output_data,
    PatchOutputData,
    refresh_output_table_data,
    get_all_rows_output,
    initialize_output_table
)

from e_router_output_table import (
    PatchOutputData,
    OutputData,
    patch_output_data,
    insert_new_output_row,
    refresh_output_table_data
)
from eb_router_output_table_two import (OutputDataTwo,
                                        insert_new_output_two_row,
                                        refresh_output_table_data_two,create_output_table_two,get_all_rows_output_two)

from eb_dal_output_table_two import (
    get_all_rows_output_two,
    get_row_output_two,
    insert_row_output_two
)

from ec_router_counting_table import (
    get_counting_data_by_number,
    get_counting_data,
    insert_new_counting_row

)
from ec_dal_counting_table import (
    get_row_counting_table,
    insert_row_counting_table,
    upsert_row_counting_table,
)

from ec_router_counting_table import (
    get_counting_data,
    get_all_rows_counting_table,
    create_counting_table,
    reset_counting_table_data
)
from ed_router_counting_storage import (
    CountingStorage
)

BASE_DIR = os.getcwd()
REPORTS_DIR_PATH = Path(BASE_DIR,'distribution_reports')

def convert_output_table_to_df():
    rows = get_all_rows_output()
    if not rows:
        return None

    dataframe = pd.DataFrame(rows).drop(columns=['driver_id','driver_name'])
    return dataframe

def search_possible_point(possible_cartoons,driver_id,day, counting_rows=None):
    counting_table = pd.DataFrame(get_counting_data()['data'] if counting_rows is None else counting_rows)
    all_point_for_driver = get_all_point_by_driver_day(driver_id,day)
    df_f = counting_table[counting_table["store_number"].isin(all_point_for_driver)]
    df_f['sum_store'] = df_f['cartoons_count'] + df_f['bags_count']
    df_f = df_f.sort_values(by=['sum_store'], ascending=False, ignore_index=True)
    highest = 0
    cartoon_count = 0
    bags_count = 0
    for i in df_f.index:
        s_number = int(df_f.loc[i,'store_number'])
        c_count = int(df_f.loc[i,'cartoons_count'])
        b_count = int(df_f.loc[i,'bags_count'])

        if c_count+b_count <= possible_cartoons and highest < c_count+b_count:
            highest = s_number
            cartoon_count = c_count
            bags_count = b_count

    return {"highest":highest,"cartoons_count":cartoon_count,"bags_count":bags_count}

def allocation_division_distribution_points(counting_rows=None) -> pd.DataFrame | None :
    today = str(get_current_day())
    dataframe_copy = pd.DataFrame(get_counting_data()['data'] if counting_rows is None else counting_rows)
    print(dataframe_copy)
    if dataframe_copy.empty:
        raise ValueError("Table counting is empty")
    store_numbers_with_first_priorities = []
    store_numbers_with_second_priorities = []
    for i in dataframe_copy.index:
        store_number = dataframe_copy.loc[i,'store_number']
        pri = get_priority_by_day_number(day_number=PriGetByDayNumber(day=today,store_number=store_number))['data']
        if not isinstance(pri,int):
            raise ValueError(f"Priority number {pri} is not an integer")

        if pri == 1:
            store_numbers_with_first_priorities.append(store_number)
        elif pri == 2:
            store_numbers_with_second_priorities.append(store_number)
    # print("store_numbers_with_first_priorities:",store_numbers_with_first_priorities)
    # print("store_numbers_with_second_priorities:",store_numbers_with_second_priorities)
    first_df_pri = dataframe_copy[dataframe_copy['store_number'].isin(store_numbers_with_first_priorities)].copy()
    print(first_df_pri)
    second_df_pri = dataframe_copy[dataframe_copy['store_number'].isin(store_numbers_with_second_priorities)].copy()
    print(second_df_pri)
    #sort_values(by='store_count',ignore_index=True))
    # print('first_df_pri:',first_df_pri)
    # print("second_df_pri:",second_df_pri)

    for i in first_df_pri.index:
        store_number = int(first_df_pri.loc[i, 'store_number'])
        cartoons_count = int(first_df_pri.loc[i, 'cartoons_count'])
        bags_count = int(first_df_pri.loc[i, 'bags_count'])
        store_count = bags_count+cartoons_count
        note = str(first_df_pri.loc[i, 'note'])

        if store_count == 0:
            print(f'{store_number} store_count is 0')
            continue

        point = get_point_distributions(day=today,point=store_number)['data']
        print("point:",point['point'])
        if point['driver_id'] is None:
            print(f'no driver point today for store {store_number}')
            patch_output_data(store_number=store_number, store_data=PatchOutputData(
                cartoons_count=cartoons_count,
                bags_count=bags_count,
                note=note,
                driver_id=None
            ))
            continue

        driver_id = int(point['driver_id'])
        available_ids = [d['driver_id'] for d in (get_available_drivers() or [])]
        if not available_ids:
            raise ValueError("אין נהגים זמינים!")

        if driver_id not in available_ids:  # un_available -> NaN, always
            print(f'driver {driver_id} not in available drivers')
            patch_output_data(store_number=store_number, store_data=PatchOutputData(
                cartoons_count=cartoons_count,
                bags_count=bags_count,
                note=note,
                driver_id=None
            ))
            continue

        driver_info = get_existing_driver(driver_id)['data']
        driver_count = driver_info['cartoons_count']
        max_cartoon_driver = driver_info['max_cartoons_count']
        possible_cartoons = max_cartoon_driver - driver_count
        print("store_count:",store_count)
        print("possible_cartoons:", possible_cartoons)
        print("store_count > possible_cartoons:",store_count > possible_cartoons)
        if store_count > possible_cartoons:
            print(f'לנהג {point['driver_name']} אין מקום.')
            possible_point = search_possible_point(possible_cartoons=possible_cartoons,
                                                   driver_id=driver_id,
                                                   day=today, counting_rows=counting_rows)
            print("possible_point:",possible_point)
            if possible_point["highest"] != 0:
                patch_output_data(store_number=possible_point['highest'],
                                                       store_data=PatchOutputData(
                                                           cartoons_count=possible_point['cartoons_count'],
                                                           bags_count=possible_point['bags_count'],
                                                           driver_id=driver_id,
                                                           note=note
                                                       ))
                patch_existing_driver(driver_id=driver_id, driver=PatchDriver(cartoons_count=possible_point['cartoons_count']+possible_point['bags_count']))
                print(f"driver {driver_info['driver_name']} allocated to store {store_number} with {cartoons_count} cartoons and {bags_count} bags\n")
                continue

            else:
                insert_new_output_two_row(output_data=OutputDataTwo(
                    output_number=store_number,
                    cartoons_count=cartoons_count,
                    bags_count=bags_count,
                    note=note
                ))
                patch_existing_driver(driver_id=driver_id, driver=PatchDriver(status='un_available'))
                print(f"point number: {store_number} .  have stay with no driver")
                continue



        patched_row = patch_output_data(store_number=store_number,
                                        store_data=PatchOutputData(cartoons_count=cartoons_count,
                                                                   bags_count=bags_count,
                                                                    driver_id=driver_id,
                                                                    note=note))['updated_row']

        patched_driver = patch_existing_driver(driver_id=driver_id,driver=PatchDriver(cartoons_count=store_count))['data']
        print(
            f"driver {driver_info['driver_name']} allocated to store {store_number} with {cartoons_count} cartoons and {bags_count} bags\n")

        if not isinstance(patched_driver, dict):
            raise ValueError('עדכון כמות הקרטונים של הנהג נכשל.')

        first_df_pri.loc[i, "driver_id"] = int(patched_row["driver_id"])
        first_df_pri.loc[i, "driver_name"] = str(patched_row["driver_name"])
        first_df_pri.loc[i, "note"] = str(patched_row["note"])
        first_df_pri.loc[i, "store_count"] = int(patched_row["store_count"])


    for i in second_df_pri.index:
        store_number = int(second_df_pri.loc[i, 'store_number'])
        cartoons_count = int(second_df_pri.loc[i, 'cartoons_count'])
        bags_count = int(second_df_pri.loc[i, 'bags_count'])
        store_count = bags_count+cartoons_count
        note = str(second_df_pri.loc[i, 'note'])

        if store_count == 0:
            print(f'{store_number} store_count is 0')
            continue

        point = get_point_distributions(day=today,point=store_number)['data']
        print("point:",point['point'])
        if point['driver_id'] is None:
            print(f'no driver point today for store {store_number}')
            patch_output_data(store_number=store_number, store_data=PatchOutputData(
                cartoons_count=cartoons_count,
                bags_count=bags_count,
                note=note,
                driver_id=None
            ))
            continue

        driver_id = int(point['driver_id'])
        available_ids = [d['driver_id'] for d in (get_available_drivers() or [])]
        if not available_ids:
            raise ValueError("אין נהגים זמינים!")

        if driver_id not in available_ids:  # un_available -> NaN, always
            print(f'driver {driver_id} not in available drivers')
            patch_output_data(store_number=store_number, store_data=PatchOutputData(
                cartoons_count=cartoons_count,
                bags_count=bags_count,
                note=note,
                driver_id=None
            ))
            continue

        driver_info = get_existing_driver(driver_id)['data']
        driver_count = driver_info['cartoons_count']
        max_cartoon_driver = driver_info['max_cartoons_count']
        possible_cartoons = max_cartoon_driver - driver_count
        print("store_count:",store_count)
        print("possible_cartoons:", possible_cartoons)
        print("store_count > possible_cartoons:",store_count > possible_cartoons)
        if store_count > possible_cartoons:
            print(f'לנהג {point['driver_name']} אין מקום.')
            possible_point = search_possible_point(possible_cartoons=possible_cartoons,
                                                   driver_id=driver_id,
                                                   day=today, counting_rows=counting_rows)
            print("possible_point:",possible_point)
            if possible_point['highest'] != 0:
                patch_output_data(store_number=possible_point['highest'],
                                                       store_data=PatchOutputData(
                                                           cartoons_count=possible_point['cartoons_count'],
                                                           bags_count=possible_point['bags_count'],
                                                           driver_id=driver_id,
                                                           note=note
                                                       ))
                patch_existing_driver(driver_id=driver_id, driver=PatchDriver(cartoons_count=possible_point['cartoons_count']+possible_point['bags_count']))
                print(f"driver {driver_info['driver_name']} allocated to store {store_number} with {cartoons_count} cartoons and {bags_count} bags\n")
                continue

            else:
                insert_new_output_two_row(output_data=OutputDataTwo(
                    output_number=store_number,
                    cartoons_count=cartoons_count,
                    bags_count=bags_count,
                    note=note
                ))
                patch_existing_driver(driver_id=driver_id, driver=PatchDriver(status='un_available'))
                print(f"point number: {store_number} .  have stay with no driver")
                continue



        patched_row = patch_output_data(store_number=store_number,
                                        store_data=PatchOutputData(cartoons_count=cartoons_count,
                                                                   bags_count=bags_count,
                                                                    driver_id=driver_id,
                                                                    note=note))['updated_row']

        patched_driver = patch_existing_driver(driver_id=driver_id,driver=PatchDriver(cartoons_count=store_count))['data']
        print(
            f"driver {driver_info['driver_name']} allocated to store {store_number} with {cartoons_count} cartoons and {bags_count} bags\n")

        if not isinstance(patched_driver, dict):
            raise ValueError('עדכון כמות הקרטונים של הנהג נכשל.')

        second_df_pri.loc[i, "driver_id"] = int(patched_row["driver_id"])
        second_df_pri.loc[i, "driver_name"] = str(patched_row["driver_name"])
        second_df_pri.loc[i, "note"] = str(patched_row["note"])
        second_df_pri.loc[i, "store_count"] = int(patched_row["store_count"])

    return pd.concat([first_df_pri, second_df_pri], ignore_index=True)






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
    # store_count of a store without a driver can be stored as 0 (its amounts were never written to the row):
    # the total is always cartoons + bags of the row
    counted = combined['cartoons_count'].notna()
    combined.loc[counted, 'store_count'] = (combined.loc[counted, 'cartoons_count'].astype(int)
                                            + combined.loc[counted, 'bags_count'].astype(int))
    columns = ['source', 'store_number', 'cartoons_count', 'bags_count', 'store_count',
               'driver_id', 'driver_name', 'note']
    combined = combined[[c for c in columns if c in combined.columns]]

    combined = combined.astype(object)
    return combined.where(combined.notna(), '')


def get_cartoons_bags_count(store_number) -> Tuple[int | None, int | None]:
    """(cartoons, bags) of a store from counting_table. (None, None) = the store was not counted yet."""
    point = get_counting_data_by_number(counting_number=store_number)['data']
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

        # a store that never got a driver keeps 0 in output_data: its real amounts are in the counting table
        counted_cartoons, counted_bags = get_cartoons_bags_count(st_number)
        if counted_cartoons is not None:
            cartoons_count, bags_count = counted_cartoons, counted_bags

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