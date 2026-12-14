import sqlite3
from contextlib import contextmanager
from typing import Iterator, List, Any, Dict
from datetime import datetime
from b_dal_delivery import (
    get_today_store_numbers
)

DB_NAME = 'deliveries_distribution.db'

@contextmanager
def get_connection() -> Iterator[sqlite3.Connection] :
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")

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

def create_output_table() -> None :
    query = '''
    CREATE TABLE IF NOT EXISTS output_data (
            store_number REAL PRIMARY KEY,
            cartoons_count INTEGER DEFAULT 0,
            bags_count INTEGER DEFAULT 0,
        
            store_count INTEGER GENERATED ALWAYS AS (
                cartoons_count + bags_count
            ) STORED,
        
            driver_id INTEGER DEFAULT NULL,
            driver_name TEXT DEFAULT NULL,
            note TEXT DEFAULT '',
        
            FOREIGN KEY (driver_id)
            REFERENCES drivers (driver_id)
            ON DELETE SET NULL
        );'''
    with get_connection() as conn:
        conn.execute(query)
def insert_auto_fields() -> int :
    today = get_current_day()
    today_numbers = get_today_store_numbers(today)
    if today_numbers is None:
        raise ValueError(f'No delivery line found for {today}.')

    query = '''
    INSERT INTO output_data (store_number)
    VALUES (?)'''
    with get_connection() as conn:
        cursor = conn.executemany(query, [(num,) for num in today_numbers])
        return cursor.rowcount
def initialize_output_table()-> bool | None :
    create_output_table()
    if rows_exists("output_data"):
        print(f'output_data Table already exists.')
        return False

    inserted = insert_auto_fields()
    print(f'output_data Table initialized successfully. {inserted} new row added.')
    return True

def get_row_output(store_number:float) -> Dict[str,Any] | None :
    query = '''
    SELECT * FROM output_data WHERE store_number = ?'''
    with get_connection() as conn:
        row = conn.execute(query, (store_number,)).fetchone()
        if row is None:
            return None
        return dict(row)
def get_all_rows_output() -> List[Dict[str,Any]] | None :
    query = '''
    SELECT * FROM output_data ORDER BY store_number
    '''
    try:
        with get_connection() as conn:
            rows = conn.execute(query).fetchall()
            if not rows:
                return []
            return [dict(row) for row in rows]
    except sqlite3.OperationalError as e:
        if 'not such table' in str(e):
            return None
        raise

def insert_row_output(store_number:float, cartoons_count,bags_count, driver_id ,note) -> Dict[str,Any] | None :
    query = '''
    INSERT INTO output_data (store_number, cartoons_count ,bags_count, driver_id ,note ,driver_name)
    VALUES (?, ?, ? ,? ,?,?)
    '''
    parameters = [store_number, cartoons_count ,bags_count, driver_id,note]
    if driver_id is not None:
        select_query = '''
        SELECT driver_name FROM drivers WHERE driver_id = ?'''
        with get_connection() as conn:
            cursor = conn.execute(select_query, (driver_id,)).fetchone()
            if cursor is None:
                raise ValueError(f"Not such driver_id {driver_id} ")
            driver_name = str(cursor[0])
            parameters.append(driver_name)
    else:
        parameters.append(None)
    with get_connection() as conn:
        cursor = conn.execute(query, parameters)
        if cursor.rowcount == 0:
            return None
    return get_row_output(store_number)

def patch_output_row(store_number,cartoons_count,bags_count,driver_id,note) -> int | Dict[str,Any] | None:
    if all(x is None for x in [cartoons_count,bags_count,driver_id,note]):
        print('store_number must be provided and with him driver_id')
        return 0

    existing_row = get_row_output(store_number)
    if existing_row is None:
        print('Not such row in output table')
        return 1

    query = '''
    UPDATE output_data SET'''
    parameters = []
    changed_values = []


    if cartoons_count is not None:
        query = query + ' cartoons_count = ?,'
        parameters.append(cartoons_count)
        changed_values.append(('cartoons_count', cartoons_count))

    if bags_count is not None:
        query = query + ' bags_count = ?,'
        parameters.append(bags_count)
        changed_values.append(('bags_count', bags_count))

    if driver_id is not None:
        query = query + ' driver_id = ?,'
        parameters.append(driver_id)
        select_query = '''
                SELECT driver_name FROM drivers WHERE driver_id = ?
            '''
        with get_connection() as conn:
            cursor = conn.execute(select_query, (driver_id,)).fetchone()
            if cursor is None:
                raise ValueError(f"Not such driver_id {driver_id} ")
            driver_name = str(cursor[0])
            query = query + ' driver_name = ?,'
            parameters.append(driver_name)
        changed_values.extend((('driver_id', driver_id), ('driver_name', driver_name)))

    if note is not None:
        query = query + ' note = ?,'
        parameters.append(note)
        changed_values.append(('note', note))



    # the row already holds exactly these values (e.g. the allocation writes the same store twice):
    # nothing to update, but it is not a failure
    def same(column, value):
        current = existing_row.get(column)
        if column == 'note':
            return (current or '') == (value or '')
        return current == value

    if all(same(column, value) for column, value in changed_values):
        return existing_row

    query = query.rstrip(', ') + ' WHERE store_number = ?'
    parameters.append(int(store_number))
    query += ' AND (' + ' OR '.join(f'{column} IS NOT ?' for column, _ in changed_values) + ')'
    parameters.extend(value for _, value in changed_values)

    with get_connection() as conn:
        cursor = conn.execute(query, parameters)
        if cursor.rowcount == 0:
            return 2

    return get_row_output(store_number)
def update_output_number(st_number:float,cartoons_count,bags_count,d_id,note) -> Dict[str,Any] | None:
    query = '''
    UPDATE output_data SET
        cartoons_count  = ?,
        bags_count  = ?,
        note = ?,
        driver_id = ?,
        driver_name  = (SELECT driver_name FROM drivers WHERE driver_id = ?)
    WHERE store_number = ?
    '''
    with get_connection() as conn:
        cursor = conn.execute(query, (cartoons_count,bags_count,note,d_id,d_id,st_number,))
        if cursor.rowcount == 0:
            return None

    return get_row_output(st_number)

def update_output_count_driver_null(st_number:float,cartoons_count,bags_count,note=None) -> Dict[str,Any] | None:
    query = '''
    UPDATE output_data SET
        cartoons_count  = ?,
        bags_count  = ?,
        note = ?,
        driver_id = NULL,
        driver_name = NULL
    WHERE store_number = ?
    '''
    with get_connection() as conn:
        cursor = conn.execute(query, (cartoons_count,bags_count,note,st_number))
        if cursor.rowcount == 0:
            return None

    return get_row_output(st_number)

def delete_row_output(store_number:float) -> bool :
    query = '''
    DELETE FROM output_data WHERE store_number = ?'''
    with get_connection() as conn:
        cursor = conn.execute(query, (store_number,))
        return cursor.rowcount > 0

def delete_output_table()-> bool :
    query = '''
    DELETE FROM output_data;'''
    with get_connection() as conn:
        cursor = conn.execute(query)
        return cursor.rowcount > 0





