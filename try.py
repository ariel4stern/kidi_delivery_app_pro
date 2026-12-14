from typing import Tuple

from a_router_store import (initialize_stores)
from b_router_delivery import (
    PriGetByDayNumber,
    get_priority_by_day_number,
    initialize_delivery_table
)

from c_router_drivers import (
    get_available_drivers,
    get_existing_driver,
    patch_existing_driver,
    PatchDriver,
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

from eb_router_output_table_two import (OutputDataTwo,
                                        insert_new_output_two_row,
                                        refresh_output_table_data_two,create_output_table_two,get_all_rows_output_two)

from ec_router_counting_table import (
    get_counting_data,
    get_all_rows_counting_table,
    create_counting_table,
    reset_counting_table_data
)
import pandas as pd

##initialize_stores(); initialize_delivery_table(); initialize_drivers(); initialize_point_distributions()
##initialize_output_table();create_output_table_two(); refresh_output_table_data_two();initialize_split_priorities()
##create_counting_table()








print([patch_existing_driver(driver_id=value,driver=PatchDriver(cartoons_count=0,status='available')) for value in [1,2,3]])
print(refresh_output_table_data()['data'])
print(refresh_output_table_data_two()['data'])
allocation_division_distribution_points()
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
