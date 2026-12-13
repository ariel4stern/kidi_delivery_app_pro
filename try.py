from typing import Tuple

from a_dal_stores import (initialize_stores)
from b_dal_delivery import (initialize_delivery_table)
from c_dal_drivers import (get_cartoons_count,
                           get_max_cartoons,
                           update_driver_available_not,
                            get_available_drivers,
                            initialize_drivers,
                            rows_exists
                           )
from c_router_drivers import (
    get_existing_driver,
    patch_existing_driver,
    PatchDriver
)
from d_dal_points import (
    get_current_day,
    get_all_point_by_driver_day,
    initialize_point_distributions
)
from d_router_points import (
    get_point_distributions
)
from e_router_output_table import (
    patch_output_data,
    PatchOutputData,
    refresh_output_table_data,
    get_all_rows_output
)
from e_dal_output_table import (
    initialize_output_table,
    update_output_count_driver_null, get_all_rows_output,
)
from eb_router_output_table_two import (OutputDataTwo,
                                        insert_new_output_two_row,
                                        refresh_output_table_data_two,create_output_table_two,get_all_rows_output_two)
from ec_dal_counting_table import (get_row_counting_table,create_counting_table)
from ec_router_counting_table import (
    get_counting_data,
    get_all_rows_counting_table,
    reset_counting_table_data
)
from ee_router_split_priorities import (PriGetByDayNumber,get_priority_by_day_number,initialize_split_priorities)
import pandas as pd
initialize_stores(); initialize_delivery_table(); initialize_drivers(); initialize_point_distributions()
initialize_output_table();create_output_table_two(); refresh_output_table_data_two();initialize_split_priorities()
create_counting_table()
l_d =[{'store_number': 1.0, 'cartoons_count': 8, 'bags_count': 9, 'note': ''},
{'store_number': 6.0, 'cartoons_count': 9, 'bags_count': 9, 'note': ''},
{'store_number': 9.0, 'cartoons_count': 9, 'bags_count': 9, 'note': ''},
{'store_number': 11.0, 'cartoons_count': 9, 'bags_count': 9, 'note': ''},
{'store_number': 12.0, 'cartoons_count': 9, 'bags_count': 9, 'note': ''},
{'store_number': 14.0, 'cartoons_count': 9, 'bags_count': 9, 'note': ''},
{'store_number': 16.0, 'cartoons_count': 9, 'bags_count': 9, 'note': ''},
{'store_number': 17.0, 'cartoons_count': 9, 'bags_count': 6, 'note': ''},
{'store_number': 19.0, 'cartoons_count': 9, 'bags_count': 6, 'note': ''},
{'store_number': 21.0, 'cartoons_count': 9, 'bags_count': 6, 'note': ''},
{'store_number': 24.0, 'cartoons_count': 9, 'bags_count': 6, 'note': ''},
{'store_number': 25.0, 'cartoons_count': 9, 'bags_count': 6, 'note': ''},
{'store_number': 29.0, 'cartoons_count': 9, 'bags_count': 6, 'note': ''},
{'store_number': 34.0, 'cartoons_count': 9, 'bags_count': 6, 'note': ''},
{'store_number': 35.0, 'cartoons_count': 9, 'bags_count': 9, 'note': ''},
{'store_number': 39.0, 'cartoons_count': 9, 'bags_count': 6, 'note': ''},
{'store_number': 43.0, 'cartoons_count': 9, 'bags_count': 6, 'note': ''},
{'store_number': 704.0, 'cartoons_count': 9, 'bags_count': 9, 'note': ''},
{'store_number': 705.0, 'cartoons_count': 9, 'bags_count': 6, 'note': ''},
{'store_number': 708.0, 'cartoons_count': 9, 'bags_count': 9, 'note': ''}]
st_numbers = [3, 13, 23, 30, 31, 36, 701, 703, 706, 5, 27, 20, 709, 10, 18, 32, 33, 37, 44, 707]
cartoons_count = []
bags_count = []
note = []
for i in l_d:
    cartoons_count.append(i['cartoons_count'])
    bags_count.append(i['bags_count'])
    note.append(i['note'])
d = {
    "store_numbers": st_numbers,
    "cartoons_count": cartoons_count,
    "bags_count": bags_count,
    "note": note
}
print(d)
df = pd.DataFrame(
    data=d,
    columns=['store_numbers', 'cartoons_count', 'bags_count', 'note']
)
print(df)
def search_possible_point(possible_cartoons,driver_id,day):
    counting_table = pd.DataFrame(get_counting_data()['data'])
    all_point_for_driver = get_all_point_by_driver_day(driver_id,day)
    df_f = counting_table[counting_table["store_number"].isin(all_point_for_driver)]
    df_f['sum_store'] = df_f['cartoons_count'] + df_f['bags_count']
    df_f = df_f.sort_values(by=['sum_store'], ascending=False, ignore_index=True)
    highest = 0
    for i in df_f.index:
        s_number = int(df_f.loc[i,'store_number'])
        c_count = int(df_f.loc[i,'cartoons_count'])
        b_count = int(df_f.loc[i,'bags_count'])

        if c_count+b_count <= possible_cartoons and highest < c_count+b_count:
            if highest < c_count+b_count:
                highest = s_number

    return highest
def allocation_division_distribution_points(dataframe: pd.DataFrame) -> pd.DataFrame | None :
    dataframe_copy = pd.DataFrame(get_all_rows_counting_table()['data'])
    today = str(get_current_day())

    for i in dataframe_copy.index:
        store_number = int(dataframe_copy.loc[i, 'store_numbers'])
        cartoons_count = int(dataframe_copy.loc[i, 'cartoons_count'])
        bags_count = int(dataframe_copy.loc[i, 'bags_count'])
        store_count = bags_count+cartoons_count
        note = str(dataframe_copy.loc[i, 'note'])

        if store_count == 0:
            print(f'{store_number} store_count is 0')
            continue

        point = get_point_distributions(day=today,point=store_number)['data']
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
        print("driver_info:",driver_info)
        driver_count = driver_info['cartoons_count']
        max_cartoon_driver = driver_info['max_cartoons_count']
        possible_cartoons = max_cartoon_driver - driver_count
        if store_count > possible_cartoons:
            print(f'לנהג {point['driver_name']} אין מקום.')
            possible_point = search_possible_point(possible_cartoons=possible_cartoons,
                                                   driver_id=driver_id,
                                                   day=today)
            if possible_point != 0:
                patch_output_data(store_number=possible_point,
                                                       store_data=PatchOutputData(
                                                           cartoons_count=cartoons_count,
                                                           bags_count=bags_count,
                                                           driver_id=driver_id,
                                                           note=note
                                                       ))
                patch_existing_driver(driver_id=driver_id, driver=PatchDriver(cartoons_count=store_count))

            else:
                insert_new_output_two_row(output_data=OutputDataTwo(
                    output_number=store_number,
                    cartoons_count=cartoons_count,
                    bags_count=bags_count,
                    note=note
                ))
                patch_existing_driver(driver_id=driver_id, driver=PatchDriver(status='un_available'))
                print(f"point number - {store_number} have stay with no driver")
                continue



        patched_row = patch_output_data(store_number=store_number,
                                        store_data=PatchOutputData(cartoons_count=cartoons_count,
                                                                   bags_count=bags_count,
                                                                    driver_id=driver_id,
                                                                    note=note))['updated_row']

        patched_driver = patch_existing_driver(driver_id=driver_id,driver=PatchDriver(cartoons_count=store_count))['data']
        if not isinstance(patched_driver, dict):
            raise ValueError('עדכון כמות הקרטונים של הנהג נכשל.')

        dataframe_copy.loc[i, "driver_id"] = int(patched_row["driver_id"])
        dataframe_copy.loc[i, "driver_name"] = str(patched_row["driver_name"])
        dataframe_copy.loc[i, "note"] = str(patched_row["note"])
        dataframe_copy.loc[i, "store_count"] = int(patched_row["store_count"])

    return dataframe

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



print([patch_existing_driver(driver_id=value,driver=PatchDriver(cartoons_count=0,status='available'))['data'] for value in [1,2,3]])
print(refresh_output_table_data()['data'])
print(refresh_output_table_data_two()['data'])
print(reset_counting_table_data()['data'])
allocation_division_distribution_points(df)
new_df = merged_output_tables()
print('\n'.join(
    f"Store: {store} | Cartoons: {cartoons or None} | Bags: {bags or None} | Driver: {driver} | Sum: {store_count}"
    for store, cartoons, bags, driver,store_count in zip(
        new_df['store_number'],
        new_df['cartoons_count'],
        new_df['bags_count'],
        new_df['driver_id'],
        new_df['store_count']
    )
))
print(new_df.columns)
#print('\n'.join([f'{zipped[i]}' for i in range(len(zipped))]))
