import sqlite3
import json
from datetime import date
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

def create_counting_table() -> None:
    query = '''
        CREATE TABLE IF NOT EXISTS counting_table (
            store_number REAL PRIMARY KEY,
            cartoons_count INTEGER DEFAULT 0,
            bags_count INTEGER DEFAULT 0,
            note TEXT DEFAULT ''
            )
            '''


    with get_connection() as conn:
        conn.execute(query)
        conn.execute('CREATE TABLE IF NOT EXISTS counting_day (id INTEGER PRIMARY KEY CHECK (id = 1), day TEXT NOT NULL)')
        conn.execute("INSERT OR IGNORE INTO counting_day VALUES (1, date('now', 'localtime'))")
        conn.execute('CREATE TABLE IF NOT EXISTS allocation_snapshot (id INTEGER PRIMARY KEY CHECK (id = 1), day TEXT NOT NULL, data TEXT NOT NULL)')
        for operation in ('INSERT', 'UPDATE', 'DELETE'):
            conn.execute(f'''CREATE TRIGGER IF NOT EXISTS counting_day_{operation.lower()}
                AFTER {operation} ON counting_table BEGIN
                UPDATE counting_day SET day = date('now', 'localtime') WHERE id = 1;
                END''')

def counting_state():
    today = date.today().isoformat()
    with get_connection() as conn:
        day = conn.execute('SELECT day FROM counting_day WHERE id = 1').fetchone()
        rows = ([dict(row) for row in conn.execute('SELECT * FROM counting_table ORDER BY store_number')]
                if day and day[0] == today else [])
        snapshot = conn.execute('SELECT data FROM allocation_snapshot WHERE id = 1 AND day = ?', (today,)).fetchone()
    data = json.dumps(rows, ensure_ascii=False, sort_keys=True)
    return rows, not rows or snapshot is None or snapshot[0] != data

def save_allocation_snapshot(rows, day):
    data = json.dumps(rows, ensure_ascii=False, sort_keys=True)
    with get_connection() as conn:
        conn.execute('INSERT OR REPLACE INTO allocation_snapshot (id, day, data) VALUES (1, ?, ?)', (day, data))

def get_row_counting_table(store_number:float) -> Dict[str,Any] | None :
    query = '''
    SELECT * FROM counting_table WHERE store_number = ?'''
    with get_connection() as conn:
        row = conn.execute(query, (store_number,)).fetchone()
        if row is None:
            return None
        return dict(row)
def get_all_rows_counting_table() -> List[Dict[str,Any]] | None :
    query = '''
    SELECT * FROM counting_table ORDER BY store_number
    '''
    try:
        with get_connection() as conn:
            rows = conn.execute(query).fetchall()
            if not rows:
                return []
            return [dict(row) for row in rows]
    except sqlite3.OperationalError as e:
        if 'no such table' in str(e):
            return None
        raise

def upsert_row_counting_table(store_number:float, cartoons_count:int, bags_count:int, note) -> Dict[str,Any] | None :
    """Insert the count of a store, or overwrite it when the store was already counted
    (re-count / 'Confirm and continue' pressed again)."""
    query = '''
    INSERT INTO counting_table (store_number, cartoons_count, bags_count, note)
    VALUES (?, ?, ?, ?)
    ON CONFLICT(store_number) DO UPDATE SET
        cartoons_count = excluded.cartoons_count,
        bags_count = excluded.bags_count,
        note = excluded.note
    '''
    with get_connection() as conn:
        conn.execute(query, (store_number, cartoons_count, bags_count, note))
    return get_row_counting_table(store_number)

def insert_row_counting_table(store_number:float, cartoons_count:int,bags_count:int,note) -> Dict[str,Any] | int | None :
    try:
        with get_connection() as conn:

            query = '''INSERT INTO counting_table (store_number, cartoons_count,bags_count,note)
            VALUES (?, ?,?,?)
            '''
            parameters = [store_number, cartoons_count,bags_count,note]

            cursor2 = conn.execute(query, parameters)
            if cursor2.rowcount == 0:
                return 2

        return get_row_counting_table(store_number)

    except sqlite3.IntegrityError as e:
        print(str(e))
        return 3

def patch_counting_table(store_number,cartoons_count,bags_count,note) -> int | Dict[str,Any] | None:
    if all(x is None for x in [cartoons_count,bags_count,note]):   # 0 is a valid count
        print('store_number must be provided and with him driver_id')
        return 0

    existing_row = get_row_counting_table(store_number)
    if existing_row is None:
        print('Not such row in output table')
        return 1

    query = '''
    UPDATE counting_table SET'''
    parameters = []


    if cartoons_count is not None:
        query = query + ' cartoons_count = ?,'
        parameters.append(cartoons_count)

    if bags_count is not None:
        query = query + ' bags_count = ?,'
        parameters.append(bags_count)

    if note is not None:
        query = query + ' note = ?,'
        parameters.append(note)

    query = query.rstrip(', ') + ' WHERE store_number = ?'
    parameters.append(int(store_number))

    with get_connection() as conn:
        cursor = conn.execute(query, parameters)
        if cursor.rowcount == 0:
            return 2

    return get_row_counting_table(store_number)

def refresh_output_counting_table()-> bool :
    query = '''
    DELETE FROM counting_table;'''
    with get_connection() as conn:
        cursor = conn.execute(query)
        if cursor.rowcount == 0:
            return False

        return True