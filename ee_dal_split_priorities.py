import json
import sqlite3
from contextlib import contextmanager
from typing import List, Dict, Iterator, Any
from b_dal_delivery import get_distribution_lines_table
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

def create_table_split_priorities() -> None :
    query = '''CREATE TABLE IF NOT EXISTS split_priorities (
                day TEXT PRIMARY KEY,
                points_priorities TEXT NOT NULL DEFAULT '{}'
                )'''
    with get_connection() as conn:
        conn.execute(query)

def insert_auto_split_priorities() -> int:
    distribution_lines = get_distribution_lines_table()

    if distribution_lines is None:
        raise Exception('Distribution lines table not created')

    result = []

    for d in distribution_lines:
        new_d = {
            "day": d['day'],
            "points_priorities": json.dumps({
                "store_numbers": d['stores_numbers'],
                "priority_numbers": [1] * len(d['stores_numbers'])
            })
        }
        result.append(new_d)

    query = '''
        INSERT OR IGNORE INTO split_priorities
        (day, points_priorities)
        VALUES (?, ?);
    '''

    with get_connection() as conn:
        cursor = conn.executemany(query,[(d['day'], d['points_priorities']) for d in result])
        if cursor.rowcount == 0:
            return 0
        return cursor.rowcount

def initialize_split_priorities() :
    create_table_split_priorities()

    inserted = insert_auto_split_priorities()

    if inserted == 0:
        return False

    print(f'split_priorities table initialized successfully with {inserted} rows')
    return True


def get_table_split_priorities() -> List[Dict[str, Any]] | None:
    query = '''SELECT * FROM split_priorities;'''
    try:
        with get_connection() as conn:
            rows = conn.execute(query).fetchall()
            if not rows:
                return []
            results_priorities = []
            for d in rows:
                d = dict(d)
                d['points_priorities'] = json.loads(d['points_priorities'])
                results_priorities.append(d)

            return results_priorities
    except sqlite3.OperationalError as e:
        print(str(e))
        return None
def get_row_split_priorities(day) -> Dict[str, Any] | None:
    query = '''SELECT * FROM split_priorities WHERE day = ?;'''
    with get_connection() as conn:
        row = conn.execute(query,(day,)).fetchone()
        if not row:
            return None
        row = dict(row)
        row['points_priorities'] = json.loads(row['points_priorities'])
        return row

def insert_split_priorities_row(day, points_priorities) -> Dict[str,Any] | None :
    query = '''INSERT INTO split_priorities (day, points_priorities) VALUES (?, ?)'''
    points_priorities = json.dumps(points_priorities)
    try:
        with get_connection() as conn:
            cursor = conn.execute(query, (day, points_priorities))
            if cursor.rowcount == 0:
                return None
        return get_row_split_priorities(day)
    except sqlite3.IntegrityError as e:
        print(str(e))
        return None

def update_row_split_priorities(day, points_priorities):
    points_priorities_js = json.dumps(points_priorities)
    query = '''UPDATE split_priorities SET points_priorities = ? WHERE day = ?;'''
    with get_connection() as conn:
        cursor = conn.execute(query, (points_priorities_js,day))
        if cursor.rowcount == 0:
            return None

    return get_row_split_priorities(day)

def clear_split_priorities_table() -> bool:
    query = '''DELETE FROM split_priorities;'''
    with get_connection() as conn:
        cursor = conn.execute(query)
        if cursor.rowcount == 0:
            return False
        return True
