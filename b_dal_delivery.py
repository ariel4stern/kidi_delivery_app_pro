import json
import sqlite3
from contextlib import contextmanager
from typing import List, Iterator, Any ,Dict
from datetime import datetime
DB_NAME = "deliveries_distribution.db"

@contextmanager
def get_connection() -> Iterator[sqlite3.Connection] :
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except sqlite3.OperationalError:
        conn.rollback()
        raise
    finally:
        conn.close()
def rows_exists(table_name:str) -> bool :
    query = f'''SELECT EXISTS(SELECT 1 FROM {table_name});'''
    with get_connection() as conn:
        cursor = conn.execute(query).fetchone()
        return bool(cursor[0])
def get_current_day():
    today = datetime.now()

    day_name = today.strftime("%A")

    return day_name.lower()
def create_distribution_lines() -> None :
    query = '''
    CREATE TABLE IF NOT EXISTS distribution_lines (
        id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT,
        day TEXT NOT NULL UNIQUE,
        stores_numbers TEXT NOT NULL DEFAULT '[]',
        priorities_numbers TEXT NOT NULL DEFAULT '[]',
        distribution_areas TEXT NOT NULL DEFAULT '[]'
    );
    '''
    with get_connection() as conn:
        conn.execute(query)
def insert_existing_distribution_lines() -> int :
    query = '''INSERT INTO distribution_lines(day,stores_numbers,priorities_numbers,distribution_areas) VALUES (?,?,?,?)
    ON CONFLICT(day) DO NOTHING;'''
    distribution_lines_dict = {
        'day': ['sunday', 'monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday'],
        'stores_numbers': [
            [3, 13, 23, 30, 31, 36, 701, 703, 706, 5, 27, 20, 709, 10, 18, 32, 33, 37, 44, 707],
            [17, 21, 24, 25, 34, 39, 22, 26, 1, 710],
            [1, 6, 9, 12, 16, 43, 704, 705, 11, 14, 19, 29, 35, 708],
            [3, 13, 23, 30, 31, 36, 701, 703, 706, 5, 27, 20, 709, 10, 18, 32, 33, 37, 44, 707, 22, 26, 710],
            [1, 6, 9, 12, 16, 43, 704, 705, 11, 14, 19, 29, 35, 708, 17, 21, 24, 25, 34, 39],
            [],
            []],
        'priorities_numbers': [
            [1, 1, 1, 2, 2, 2, 1, 1, 1, 1, 1, 1, 1, 2, 1, 2, 1, 1, 1, 1],
            [1, 1, 1, 2, 2, 1, 1, 1, 2, 1],
            [1, 1, 2, 1, 2, 1, 1, 1, 1, 2, 2, 1, 1, 1],
            [1, 1, 1, 2, 2, 2, 1, 1, 1, 1, 1, 1, 1, 2, 1, 2, 1, 1, 1, 1, 1, 1, 1],
            [1, 1, 2, 1, 2, 1, 1, 1, 1, 2, 2, 1, 1, 1, 1, 1, 1, 2, 2, 1],
            [],
            []],
        'distribution_areas': [
            ['ירושלים', 'בית_שמש', 'ביתר'],
            ['צפון', 'מודיעין'],
            ['בני_ברק', 'דרום'],
            ['ירושלים', 'בית_שמש', 'ביתר', 'מודיעין'],
            ['בני_ברק', 'דרום', 'צפון'],
            [],
            []]

    }

    distribution_lines_zip = list(zip(
        distribution_lines_dict['day'],
        [
            json.dumps(lines, ensure_ascii=False)
            for lines in distribution_lines_dict['stores_numbers']
        ],
        [
            json.dumps(lines, ensure_ascii=False)
            for lines in distribution_lines_dict['priorities_numbers']
        ],
        [
            json.dumps(lines, ensure_ascii=False)
            for lines in distribution_lines_dict['distribution_areas']
        ]
    ))

    with get_connection() as conn:
        cursor = conn.executemany(query, distribution_lines_zip)
        return cursor.rowcount
def initialize_delivery_table() -> bool :
    create_distribution_lines()
    if rows_exists('distribution_lines'):
        print('distribution_lines table already exists')
        return False

    inserted = insert_existing_distribution_lines()
    print(f'Table initialized successfully. {inserted} days added.')
    return True

def get_distribution_line(day: str) -> None | Dict[ str, List[str] | List[int] ] :
    query = '''
    SELECT * FROM distribution_lines WHERE day = ?;
    '''

    with get_connection() as conn:
        row = conn.execute(query, (day,)).fetchone()

        if row is None:
            return None

        result = dict(row)
        result['stores_numbers'] = json.loads(result['stores_numbers'])
        result['distribution_areas'] = json.loads(result['distribution_areas'])
        result['priorities_numbers'] = json.loads(result['priorities_numbers'])

        return result
def get_distribution_lines_table() -> List[Dict[str, List[int] | List[str]]] | None :
    query = '''SELECT * FROM distribution_lines ORDER BY CASE day
        WHEN 'sunday' THEN 1 WHEN 'monday' THEN 2 WHEN 'tuesday' THEN 3
        WHEN 'wednesday' THEN 4 WHEN 'thursday' THEN 5 WHEN 'friday' THEN 6
        WHEN 'saturday' THEN 7 ELSE 8 END, day;'''

    try:
        with get_connection() as conn:
            rows = conn.execute(query).fetchall()

            results = []

            for row in rows:
                result = dict(row)
                # print(type(result['distribution_line'])) = str
                result['stores_numbers'] = json.loads( # represent int array
                    result['stores_numbers'])
                result['distribution_areas'] = json.loads( # represent str array
                    result['distribution_areas'])
                # print(type(result['distribution_line'])) = list
                result['priorities_numbers'] = json.loads(  # represent str array
                    result['priorities_numbers'])
                results.append(result)

            return results

    except sqlite3.OperationalError as e:
        if "no such table" in str(e):
            return []
        return None

def get_today_store_numbers(day:str) -> List[Any] | None :
    query = '''
    SELECT stores_numbers FROM distribution_lines WHERE day = ?;'''
    with get_connection() as conn:
        row = conn.execute(query, (day,)).fetchone()
        if row is None:
            return None
        result = dict(row)
        result['stores_numbers'] = json.loads(result['stores_numbers'])
        today_numbers = list(result['stores_numbers'])
        return today_numbers

def patch_distribution_line(day:str, stores_numbers_l,
            distribution_area_l,pri_list) -> Dict[str, List[str] | List[int]] | int | None :


    if stores_numbers_l is None and distribution_area_l is None and pri_list is None:
        return 0

    query = '''
    UPDATE distribution_lines SET'''
    parameters = []

    if stores_numbers_l is not None:
        query = query + f' stores_numbers = ?,'
        parameters.append(json.dumps(stores_numbers_l, ensure_ascii=False))

    if distribution_area_l is not None:
        query = query + f' distribution_areas = ?,'
        parameters.append(json.dumps(distribution_area_l, ensure_ascii=False))

    if pri_list is not None:
        query = query + f' priorities_numbers = ?,'
        parameters.append(json.dumps(pri_list, ensure_ascii=False))

    query = query.rstrip(", ") + f' WHERE day = ?;'
    parameters.append(day)

    try:
        with get_connection() as conn:
            cursor = conn.execute(query, parameters)
            if cursor.rowcount == 0:
                return 1

    except sqlite3.IntegrityError as e:
        print(str(e))
        return 2

    return 3

def update_delivery_day(day: str, store_number: int) -> bool | None:
    existing_distribution_lines = get_distribution_line(day)

    if existing_distribution_lines is None:
        print('day not exists')
        return None

    numbers = existing_distribution_lines['stores_numbers'].copy()
    numbers.append(store_number)
    priorities = existing_distribution_lines['priorities_numbers'][:len(numbers) - 1]
    priorities.extend([1] * (len(numbers) - 1 - len(priorities)))
    priorities.append(1)

    query = '''
    UPDATE distribution_lines
    SET stores_numbers = ?, priorities_numbers = ?
    WHERE day = ?;
    '''

    with get_connection() as conn:
        cursor = conn.execute(
            query,
            (json.dumps(numbers), json.dumps(priorities), day)
        )

        return cursor.rowcount > 0

def remove_number_from_delivery_day(day: str, store_number: int) -> bool:
    existing_distribution_lines = get_distribution_line(day)

    if existing_distribution_lines is None:
        print('day not exists')
        return False

    numbers = existing_distribution_lines['stores_numbers'].copy()
    pris = existing_distribution_lines['priorities_numbers'][:len(numbers)]
    pris.extend([1] * (len(numbers) - len(pris)))

    if store_number not in numbers:
        print('store number not in distribution lines')
        return False

    i_store_numbers = numbers.index(store_number)
    numbers.pop(i_store_numbers)
    pris.pop(i_store_numbers)

    query = '''
    UPDATE distribution_lines
    SET stores_numbers = ?, priorities_numbers = ?
    WHERE day = ?;
    '''

    with get_connection() as conn:
        cursor = conn.execute(query, (json.dumps(numbers),json.dumps(pris), day))
        return cursor.rowcount > 0

def clear_distribution_line(day:str) -> bool :
    done = patch_distribution_line(day, [],[],[])
    return done == 3

def delete_distribution_line_table() -> bool :
    query = '''
    DELETE FROM distribution_lines;'''

    try:
        with get_connection() as conn:
            conn.execute(query)
            return True

    except sqlite3.OperationalError:
        return False

