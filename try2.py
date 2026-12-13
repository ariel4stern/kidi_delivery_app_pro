import pandas as pd

from d_dal_points import (
    get_all_point_by_driver_day
)
from ec_router_counting_table import (
    get_counting_data,
    insert_new_counting_row,
    CountingData,
    get_counting_data_by_number
)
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

c = CountingData(
    output_number=707,
    cartoons_count=7,
    bags_count=2
)
#print(insert_new_counting_row(c)['data'])
print(get_counting_data_by_number(707))
print(search_possible_point(9,1,day='sunday'))