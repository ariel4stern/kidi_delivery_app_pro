import sqlite3
from contextlib import contextmanager
from typing import List, Dict, Iterator, Any

DB_NAME = "deliveries_distribution.db"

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

def create_output_table_two() -> None:
    query = '''
        CREATE TABLE IF NOT EXISTS output_data_two (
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

def get_row_output_two(store_number:float) -> Dict[str,Any] | None :
    query = '''
    SELECT * FROM output_data_two WHERE store_number = ?'''
    with get_connection() as conn:
        row = conn.execute(query, (store_number,)).fetchone()
        if row is None:
            return None
        return dict(row)
def get_all_rows_output_two() -> List[Dict[str,Any]] | None :
    query = '''
    SELECT * FROM output_data_two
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

def insert_row_output_two(store_number, cartoons_count,bags_count, driver_id ,note) -> Dict[str,Any] | int | None :
    try:
        with get_connection() as conn:
            if driver_id is not None:

                query = '''
                INSERT INTO output_data_two (store_number, cartoons_count,bags_count, driver_id , note, driver_name )
                VALUES (?, ?, ? ,?,?,?)
                '''

                parameters = [store_number, cartoons_count,bags_count, driver_id ,note]
                select_query = '''
                SELECT driver_name FROM drivers WHERE driver_id = ?'''

                cursor = conn.execute(select_query, (driver_id,)).fetchone()
                if cursor is None:
                    return 1

                driver_name = str(cursor[0])
                parameters.append(driver_name)
            else:
                query = '''INSERT INTO output_data_two (store_number, cartoons_count,bags_count,note)
                VALUES (?, ?,?,?)
                '''
                parameters = [store_number, cartoons_count,bags_count,note]

            cursor2 = conn.execute(query, parameters)
            if cursor2.rowcount == 0:
                return 2

        return get_row_output_two(store_number)

    except sqlite3.IntegrityError as e:
        print(str(e))
        return 3

def patch_output_row_two(store_number,cartoons_count,bags_count,driver_id,note) -> int | Dict[str,Any] | None:
    if all(x is None  for x in [cartoons_count,bags_count,driver_id,note]):
        print('store_number must be provided and with him driver_id')
        return 0

    existing_row = get_row_output_two(store_number)
    if existing_row is None:
        print('Not such row in output table')
        return 1

    query = '''
    UPDATE output_data_two SET'''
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

    query = query.rstrip(', ') + ' WHERE store_number = ?'
    parameters.append(int(store_number))
    query += ' AND (' + ' OR '.join(f'{column} IS NOT ?' for column, _ in changed_values) + ')'
    parameters.extend(value for _, value in changed_values)

    with get_connection() as conn:
        cursor = conn.execute(query, parameters)
        if cursor.rowcount == 0:
            return 2

    return get_row_output_two(store_number)

def update_output_two_row_driver(st_number:float,d_id:int) -> float | int :
    query = '''
    UPDATE output_data_two SET
        driver_id = ?,
        driver_name  = (SELECT driver_name FROM drivers WHERE driver_id = ?)
    WHERE store_number = ?
    '''
    try:
        with get_connection() as conn:
            cursor = conn.execute(query, (d_id,d_id,st_number))
            if cursor.rowcount == 0:
                return 0


    except sqlite3.IntegrityError as e:
        print(str(e))
        return 0

    return st_number

def delete_output_table_two()-> bool :
    query = '''
    DELETE FROM output_data_two;'''
    with get_connection() as conn:
        cursor = conn.execute(query)
        if cursor.rowcount == 0:
            return False
        create_output_table_two()
        return True