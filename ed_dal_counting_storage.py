import json
import sqlite3
from contextlib import contextmanager
from typing import List, Dict, Iterator, Any
from datetime import datetime
from pydantic import model_validator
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

def create_table_counting_storage():
    query = '''CREATE TABLE IF NOT EXISTS counting_storage (
                year INTEGER NOT NULL,
                month INTEGER NOT NULL,
                day INTEGER NOT NULL,
                week_day TEXT NOT NULL,
                counting_table TEXT NOT NULL
                );'''
    with get_connection() as conn:
        conn.execute(query)
def get_table_counting_storage() -> List[Dict[str, Any]] | None:
    query = f'''SELECT * FROM counting_storage ORDER BY year, month, day, rowid;'''
    try:
        with get_connection() as conn:
            rows = conn.execute(query).fetchall()
            if not rows:
                return []
            result = []
            for row in rows:
                row = dict(row)
                row['counting_table'] = json.loads(row['counting_table'])
                result.append(row)
            return result

    except sqlite3.OperationalError as e:
        print(str(e))
        return None

def get_row_counting_storage_date(month,day,year) -> List[Dict[str, Any]] | None | int:
    if year is None:
        year = datetime.now().year
    if all(not x for x in [year,month,day]):
        return 0
    query = f'''SELECT * FROM counting_storage WHERE'''
    params = []
    if year is not None:
        query += ''' year = ?'''
        params.append(year)
    if month is not None:
        query += ''' AND month = ?'''
        params.append(month)
    if day is not None:
        query += ''' AND day = ?'''
        params.append(day)
    query += ''' ORDER BY year, month, day, rowid'''

    with get_connection() as conn:
        rows = conn.execute(query,params).fetchall()
        if not rows:
            return None
        result = []
        for row in rows:
            row = dict(row)
            row['counting_table'] = json.loads(row['counting_table'])
            result.append(row)
        return result
def get_counting_storage_by_number_dal(number,month,day,year):
    if year is None:
        year = datetime.now().year
    if all(not x for x in [year, month, day]):
        return 0

    query = f'''SELECT * FROM counting_storage WHERE'''
    params = []
    if year is not None:
        query += ''' year = ?'''
        params.append(year)
    if month is not None:
        query += ''' AND month = ?'''
        params.append(month)
    if day is not None:
        query += ''' AND day = ?'''
        params.append(day)
    query += ''' ORDER BY year, month, day, rowid'''

    with get_connection() as conn:
        rows = conn.execute(query, params).fetchall()
        if not rows:
            return None
        result = []
        for row in rows:
            row = dict(row)
            row['counting_table'] = json.loads(row['counting_table'])
            result.append(row)

    ret = []
    for row in result:
        row['counting_table']['stores'] = [i for i in row['counting_table']['stores'] if i['store_number'] == number]
        ret.append(row)

    return ret

def insert_counting_storage_row(year,month,day,week_day,counting_data) -> bool:
    query = f'''INSERT INTO counting_storage (year,month,day,week_day,counting_table) VALUES (?,?,?,?,?)'''

    with get_connection() as conn:
        cursor = conn.execute(query, (year, month, day, week_day, counting_data))
        return cursor.rowcount > 0



def update_counting_storage_row(year:int,month:int,day:int,counting_data:Dict[str,Any]) -> int:
    if not all(x for x in [year,month,day,counting_data]):
        return 0
    counting_data = json.dumps(counting_data)
    query='''UPDATE counting_storage SET counting_table = ? WHERE year = ? AND month = ? AND day = ?;'''
    with get_connection() as conn:
        cursor = conn.execute(query, (counting_data, year, month, day))
        if cursor.rowcount == 0:
            print("not such rows")
            return 0
        return cursor.rowcount

def delete_counting_storage_row(year:int,month:int,day:int) -> bool:
    query = '''
    DELETE FROM counting_storage WHERE year = ? AND month = ? AND day = ?;'''
    with get_connection() as conn:
        cursor = conn.execute(query, (year, month, day))
        return cursor.rowcount > 0

def refresh_counting_storage() -> bool:
    query = '''DELETE FROM counting_storage;'''
    with get_connection() as conn:
        conn.execute(query)
        if conn.execute('SELECT * FROM counting_storage;').fetchall():
            return False

        create_table_counting_storage()
        return True

