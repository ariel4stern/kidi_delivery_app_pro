"""Delivery distribution web app.

Run:  python main_app.py

* mobile_screen.html  -> 'Counting'        (mobile, store counting)
* desktop_screen.html -> 'Admin Dashboard' (desktop, manual data management)
* common.js / style.css are shared by both pages.

The .env file holds NGROK_AUTHTOKEN, NGROK_DOMAIN, HOST, PORT (and optionally APP_USER / ADMIN_PASSWORD).
When ngrok is configured and connects, both the local and the public links are printed,
otherwise the app runs locally only.
"""
import functools
import json
import os
import random
import re
import secrets
import sqlite3
import sys
import traceback
from contextlib import asynccontextmanager
from datetime import date, datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
os.chdir(BASE_DIR)          # the DAL modules use a relative database path / reports folder

from dotenv import load_dotenv

load_dotenv(BASE_DIR / '.env')

import math

import pandas as pd
import uvicorn
from fastapi import APIRouter, Body, Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pydantic import ValidationError

import a_router_store as a_router
import b_router_delivery as b_router
import c_router_drivers as c_router
import d_router_points as d_router
import e_router_output_table as e_router
import eb_router_output_table_two as eb_router
import ec_router_counting_table as ec_router
import ec_dal_counting_table as counting_dal
import ed_router_counting_storage as ed_router

from a_dal_stores import initialize_stores, get_store_name
from b_dal_delivery import (
    initialize_delivery_table,
    get_distribution_line,
    remove_number_from_delivery_day,
    patch_distribution_line,
)
from c_dal_drivers import (
    initialize_drivers,
    get_all_drivers,
    get_drivers_name_ids,
    get_drivers_name_ids_status,
    get_available_drivers,
    update_driver_available_not,
)
from d_dal_points import (
    initialize_point_distributions,
    get_dist_point,
    get_all_dist_point,
    get_all_points_by_day,
    clear_day_point,
    insert_day_points_arr,
)
from e_dal_output_table import (
    initialize_output_table,
    get_current_day,
    get_all_rows_output,
    get_row_output,
    update_output_count_driver_null,
    patch_output_row,
)
from eb_dal_output_table_two import (
    create_output_table_two,
    get_all_rows_output_two,
    get_row_output_two,
    patch_output_row_two,
)
from ec_dal_counting_table import create_counting_table, get_all_rows_counting_table, upsert_row_counting_table
from ed_dal_counting_storage import create_table_counting_storage
from f_functions import (
    REPORTS_DIR_PATH,
    allocation_division_distribution_points,
    convert_output_table_to_df,
    driver_name_to_hebrow,
    export_excel,
    get_cartoons_bags_count,
    insert_to_output_two_all_null,
    merged_output_tables,
)

WEEK_DAYS = ['sunday', 'monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday']
HE_DAYS = {'sunday': 'ראשון', 'monday': 'שני', 'tuesday': 'שלישי', 'wednesday': 'רביעי',
           'thursday': 'חמישי', 'friday': 'שישי', 'saturday': 'שבת'}
HEBREW_RE = re.compile(r'[\u0590-\u05FF]')

DAY_DRIVERS_FILE = BASE_DIR / 'day_drivers.json'     # the drivers available today (kept over a server restart)

# in-memory state of the admin dashboard
STATE = {
    'auto_unavailable': [],          # drivers the allocation itself marked as un_available (full)
}


# ----------------------------------------------------------------------------------------------
# helpers
# ----------------------------------------------------------------------------------------------
class Fail(Exception):
    """A readable (Hebrew) error that is returned to the screen as is."""


def clean(obj):
    """Makes anything JSON friendly (NaN -> None, numpy -> python, 3.0 -> 3)."""
    if isinstance(obj, dict):
        return {str(k): clean(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple, set)):
        return [clean(v) for v in obj]
    if isinstance(obj, pd.DataFrame):
        return clean(obj.to_dict('records'))
    if isinstance(obj, Path):
        return str(obj)
    if obj is None or isinstance(obj, (str, bool)):
        return obj
    if hasattr(obj, 'item'):
        try:
            obj = obj.item()
        except Exception:
            pass
    if isinstance(obj, float):
        if math.isnan(obj) or math.isinf(obj):
            return None
        return int(obj) if obj.is_integer() else obj
    if isinstance(obj, int):
        return obj
    try:
        if pd.isna(obj):
            return None
    except Exception:
        pass
    return str(obj)


def ok(message, **data):
    return {'ok': True, 'message': message, **clean(data)}


def fail(message, **data):
    return {'ok': False, 'message': message, **clean(data)}


FIELD_LABELS = {
    'store_number': 'מספר חנות', 'store_name': 'שם חנות', 'store_area': 'אזור חנות',
    'name': 'שם', 'phone': 'טלפון', 'day': 'יום', 'point': 'חנות', 'd_id': 'מספר נהג',
    'cartoons_count': 'כמות קרטונים', 'bags_count': 'כמות שקים', 'note': 'הערה',
    'driver_id': 'מספר נהג', 'status': 'סטטוס', 'max_cartoons': 'מקסימום קרטונים',
    'output_number': 'מספר חנות', 'year': 'שנה', 'month': 'חודש', 'stores': 'חנויות',
    'stores_numbers': 'מספרי חנויות', 'distribution_areas': 'אזורי חלוקה',
}


def validation_message(error: ValidationError) -> str:
    parts = []
    for item in error.errors():
        loc = [str(x) for x in item.get('loc', []) if not isinstance(x, int)]
        field = FIELD_LABELS.get(loc[-1], loc[-1]) if loc else 'שדה'
        parts.append(f"הערך בשדה '{field}' אינו תקין")
    return '; '.join(dict.fromkeys(parts)) + '.'


def safe(fn):
    """Every screen action returns {'ok': bool, 'message': hebrew text, ...} - never a raw crash."""

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except Fail as e:
            return fail(str(e))
        except HTTPException as e:
            return fail(str(e.detail))
        except ValidationError as e:
            return fail(validation_message(e))
        except sqlite3.Error as e:
            traceback.print_exc()
            return fail(f'שגיאה במסד הנתונים: {e}')
        except Exception as e:
            traceback.print_exc()
            if HEBREW_RE.search(str(e)):
                return fail(str(e))
            return fail(f'אירעה שגיאה בלתי צפויה בביצוע הפעולה: {e}')

    return wrapper


def blank(v) -> bool:
    return v is None or (isinstance(v, str) and not v.strip())


def to_int(v, label, required=True, minimum=None):
    if blank(v):
        if required:
            raise Fail(f"השדה '{label}' הוא שדה חובה.")
        return None
    try:
        if isinstance(v, bool):
            raise ValueError
        number = float(str(v).strip())
        if not number.is_integer():
            raise ValueError
        number = int(number)
    except ValueError:
        raise Fail(f"השדה '{label}' חייב להיות מספר שלם.")
    if minimum is not None and number < minimum:
        raise Fail(f"השדה '{label}' חייב להיות לפחות {minimum}.")
    return number


def to_float(v, label, required=True):
    if blank(v):
        if required:
            raise Fail(f"השדה '{label}' הוא שדה חובה.")
        return None
    try:
        return float(str(v).strip())
    except ValueError:
        raise Fail(f"השדה '{label}' חייב להיות מספר.")


def to_str(v, label, required=True):
    if blank(v):
        if required:
            raise Fail(f"השדה '{label}' הוא שדה חובה.")
        return None
    return str(v).strip()


def to_day(v, label='יום', required=True):
    v = to_str(v, label, required)
    if v is None:
        return None
    v = v.lower()
    if v not in WEEK_DAYS:
        raise Fail(f"השדה '{label}' חייב להיות אחד מימות השבוע.")
    return v


def to_list(v, label, kind, required=True):
    if blank(v):
        if required:
            raise Fail(f"השדה '{label}' הוא שדה חובה.")
        return None
    if isinstance(v, (list, tuple)):
        items = [str(x).strip() for x in v if str(x).strip()]
    else:
        items = [x for x in re.split(r'[,\s;]+', str(v).strip()) if x]
    if not items:
        if required:
            raise Fail(f"השדה '{label}' הוא שדה חובה.")
        return None
    if kind == 'int':
        return [to_int(x, label) for x in items]
    return items


def num(v):
    """3.0 -> 3 (store numbers are stored as REAL)."""
    try:
        f = float(v)
        return int(f) if f.is_integer() else f
    except (TypeError, ValueError):
        return v


def today_info():
    day = get_current_day()
    return {'day': day, 'day_he': HE_DAYS.get(day, day), 'date': datetime.now().strftime('%d/%m/%Y')}


def df_records(df):
    if df is None or len(df) == 0:
        return []
    df = df.astype(object).where(df.notna(), None)
    return clean(df.to_dict('records'))


def get_merged_df():
    try:
        return merged_output_tables()
    except ValueError:          # both tables are empty
        return pd.DataFrame()


def store_label(store_number) -> str:
    name = get_store_name(num(store_number)) or ''
    return name.replace('_', ' ')


def merged_rows():
    rows = df_records(get_merged_df())
    for r in rows:
        r['store_name'] = store_label(r['store_number'])
    return rows


def drivers_list():
    rows = get_drivers_name_ids() or []
    return [{'driver_id': r['driver_id'], 'driver_name': driver_name_to_hebrow(r['driver_name'])} for r in rows]


def output_two_rows():
    try:
        return clean(eb_router.get_output_data_two()['data'])
    except HTTPException:
        return []


def fill_unassigned_counts(row):
    """A store without a driver can be saved with 0 cartoons/bags: take its amounts from today's counting table."""
    if (row.get('cartoons_count') or 0) + (row.get('bags_count') or 0) > 0 or row.get('driver_id') not in (None, ''):
        return
    main_row = get_row_output(row['store_number'])
    if main_row is not None and main_row.get('driver_id') is not None:
        return                      # the store is split between a driver and this table: keep the stored values
    cartoons, bags = get_cartoons_bags_count(row['store_number'])
    if cartoons is not None:
        row['cartoons_count'], row['bags_count'], row['store_count'] = cartoons, bags, cartoons + bags


def output_two_unassigned():
    """All the rows of get_output_data_two() (the stores that had no driver after the allocation) for the screen:
    with the store name and the driver (empty while the store still needs a driver)."""
    rows = output_two_rows()
    for r in rows:
        r['store_number'] = num(r['store_number'])
        fill_unassigned_counts(r)
        r['store_name'] = store_label(r['store_number'])
        if r.get('driver_name'):
            r['driver_name'] = driver_name_to_hebrow(r['driver_name'])
    rows.sort(key=lambda r: (r.get('driver_id') not in (None, ''), r['store_number']))     # still without a driver first
    return rows


def random_phone() -> str:
    """A random 9 digits phone number that no driver uses yet."""
    existing = {str(d['driver_phone']) for d in (get_all_drivers() or [])}
    phone = ''.join(random.choices('0123456789', k=9))
    while phone in existing:
        phone = ''.join(random.choices('0123456789', k=9))
    return phone


def all_drivers_rows():
    """All the driver details, taken from get_drivers() of c_router_drivers.py."""
    try:
        rows = clean(c_router.get_drivers()['drivers'])
    except HTTPException:
        return []
    for r in rows:
        r['driver_name'] = driver_name_to_hebrow(r['driver_name'])
    return rows


# ----------------------------------------------------------------------------------------------
# business flows
# ----------------------------------------------------------------------------------------------
def refresh_base_tables():
    """'רענון טבלאות בסיס': refresh_output_table_data() and right after it refresh_output_table_data_two()."""
    e_router.refresh_output_table_data()
    eb_router.refresh_output_table_data_two()


def restore_auto_unavailable():
    for driver_id in STATE['auto_unavailable']:
        update_driver_available_not(driver_id, 'available')
    STATE['auto_unavailable'] = []


def load_day_drivers():
    """The ids of the drivers saved as available for today, or None when nothing was saved today yet."""
    import json
    try:
        saved = json.loads(DAY_DRIVERS_FILE.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    if saved.get('date') != datetime.now().strftime('%Y-%m-%d'):
        return None
    return [int(i) for i in saved.get('driver_ids', [])]


def save_day_drivers(driver_ids):
    import json
    DAY_DRIVERS_FILE.write_text(json.dumps({'date': datetime.now().strftime('%Y-%m-%d'),
                                            'driver_ids': sorted(int(i) for i in driver_ids)}), encoding='utf-8')


def forget_day_drivers(driver_ids=None):
    """No ids: the next allocation counts as the first one of the day again. With ids: they leave today's list."""
    saved = load_day_drivers()
    if driver_ids is None or saved is None:
        DAY_DRIVERS_FILE.unlink(missing_ok=True)
        return
    save_day_drivers([i for i in saved if i not in {int(x) for x in driver_ids}])


def reset_day_drivers(allow_empty=False):
    """First allocation of the day: the available drivers are saved. Every allocation (so also the ones after it):
    the saved drivers are reset with patch_existing_driver() to cartoons_count=0 and status 'available',
    and the allocation may run only when all of them are really available with 0 cartoons.
    Empty counting data may prepare without any available drivers or an empty saved selection."""
    saved = load_day_drivers()
    if saved is None:
        saved = sorted(d['driver_id'] for d in (get_available_drivers() or []))
        if not saved:
            if allow_empty:
                STATE['auto_unavailable'] = []
                return []
            raise Fail('אין נהגים זמינים להיום, לכן אי אפשר לבצע חלוקה.')
        save_day_drivers(saved)
    existing = {d['driver_id'] for d in (get_all_drivers() or [])}
    relevant = [i for i in saved if i in existing]
    if not relevant and allow_empty:
        STATE['auto_unavailable'] = []
        return []
    for driver in get_all_drivers() or []:
        if driver['driver_id'] not in relevant:
            c_router.patch_existing_driver(driver['driver_id'], c_router.PatchDriver(cartoons_count=0))
    for driver_id in relevant:
        c_router.patch_existing_driver(driver_id, c_router.PatchDriver(cartoons_count=0, status='available'))
    by_id = {d['driver_id']: d for d in (get_all_drivers() or [])}
    bad = [i for i in relevant if by_id[i]['driver_status'] != 'available' or int(by_id[i]['cartoons_count']) != 0]
    if bad or not relevant:
        raise Fail('החלוקה לא בוצעה: לא כל הנהגים של היום זמינים עם 0 קרטונים' +
                   (': ' + ', '.join(map(str, bad)) if bad else '') + '.')
    STATE['auto_unavailable'] = []
    return relevant


def build_counting_df(rows):
    size = len(rows)
    return pd.DataFrame({
        'store_numbers': [r['store_number'] for r in rows],
        'cartoons_count': [r['cartoons_count'] for r in rows],
        'bags_count': [r['bags_count'] for r in rows],
        'note': [r['note'] or '' for r in rows],
        'driver_id': [None] * size,
        'driver_name': [None] * size,
    })


def apply_notes(rows):
    """allocation_division_distribution_points keeps the note only for stores that got a driver.
    The note of the other stores is written to the table they ended up in."""
    for r in rows:
        note = r['note']
        if not note:
            continue
        main_row = get_row_output(r['store_number'])
        if main_row is not None and not main_row.get('note'):
            patch_output_row(r['store_number'], None, None, None, note)
        two_row = get_row_output_two(r['store_number'])
        if two_row is not None and not two_row.get('note'):
            patch_output_row_two(r['store_number'], None, None, None, note)


def run_allocation(rows):
    """Every call does, in this order:
    1. refresh_output_table_data() and refresh_output_table_data_two() (both output tables start clean)
    2. patch_existing_driver(cartoons_count=0, status='available') for every driver that was available today
    3. the allocation itself (+ the stores without a driver into output_data_two)
    4. delete_counting_storage_by_date() for today and right after it insert_row_from_dal_counting_table()
       (the storage of today is the same as today's counting table)."""
    allocation_day = date.today().isoformat()
    refresh_base_tables()
    reset_day_drivers(allow_empty=not rows)

    before = {d['driver_id'] for d in (get_available_drivers() or [])}
    if rows:
        allocation_division_distribution_points(rows)
    after = {d['driver_id'] for d in (get_available_drivers() or [])}
    STATE['auto_unavailable'] = sorted(before - after)

    if rows:
        insert_to_output_two_all_null()
        apply_notes(rows)
        save_today_counting_to_storage()
    counting_dal.save_allocation_snapshot(rows, allocation_day)


def serialized_allocation(fn):
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        conn = sqlite3.connect(str(counting_dal.DB_NAME) + '.allocation-lock', timeout=30)
        try:
            with conn:
                conn.execute('BEGIN EXCLUSIVE')
                return fn(*args, **kwargs)
        finally:
            conn.close()
    return wrapper


def save_today_counting_to_storage(year=None, month=None, day=None):
    """delete_counting_storage_by_date() and right after it insert_row_from_dal_counting_table()."""
    now = datetime.now()
    year, month, day = year or now.year, month or now.month, day or now.day
    deleted = True
    try:
        ed_router.delete_counting_storage_by_date(ed_router.DeleteDateCounting(year=year, month=month, day=day))
    except HTTPException:
        deleted = False                     # there was no row for this date: that's fine
    ed_router.insert_row_from_dal_counting_table()
    return deleted


def allocation_summary():
    assigned = len([r for r in (get_all_rows_output() or []) if r['driver_id'] is not None])
    unassigned = len(output_two_rows())
    return assigned, unassigned


# ----------------------------------------------------------------------------------------------
# app + auth
# ----------------------------------------------------------------------------------------------
def init_database():
    initialize_stores()
    initialize_delivery_table()
    initialize_drivers()
    initialize_point_distributions()
    create_output_table_two()
    create_counting_table()
    create_table_counting_storage()
    try:
        initialize_output_table()
    except Exception as e:
        print(f'output_data table was not initialized: {e}')


@asynccontextmanager
async def lifespan(_app):
    init_database()
    yield


app = FastAPI(title='Delivery distribution', lifespan=lifespan)
security = HTTPBasic(auto_error=False)


@app.middleware('http')
async def no_cache(request: Request, call_next):
    """The pages, the css and the js are never cached by the browser, so a new version shows at once."""
    response = await call_next(request)
    response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    response.headers['Pragma'] = 'no-cache'
    return response


def require_admin(credentials: HTTPBasicCredentials | None = Depends(security)):
    """The admin dashboard changes data and is published to the internet: it is protected with the
    APP_USER / ADMIN_PASSWORD from .env (set ADMIN_AUTH=off in .env to disable)."""
    user, password = os.getenv('APP_USER'), os.getenv('ADMIN_PASSWORD')
    if not user or not password or os.getenv('ADMIN_AUTH', '').lower() == 'off':
        return
    valid = credentials is not None \
        and secrets.compare_digest(credentials.username.encode(), user.encode()) \
        and secrets.compare_digest(credentials.password.encode(), password.encode())
    if not valid:
        raise HTTPException(status_code=401, detail='נדרשת הזדהות.', headers={'WWW-Authenticate': 'Basic realm="Admin"'})


mobile = APIRouter(prefix='/api/mobile')
admin = APIRouter(prefix='/api/admin', dependencies=[Depends(require_admin)])


@app.get('/', include_in_schema=False)
def index(request: Request):
    agent = request.headers.get('user-agent', '').lower()
    if any(x in agent for x in ('mobi', 'android', 'iphone', 'ipad')):
        return RedirectResponse('/mobile')
    return RedirectResponse('/admin')


@app.get('/mobile', include_in_schema=False)
def mobile_page():
    return FileResponse(BASE_DIR / 'mobile_screen.html')


@app.get('/admin', include_in_schema=False, dependencies=[Depends(require_admin)])
def admin_page():
    return FileResponse(BASE_DIR / 'desktop_screen.html')


@app.get('/style.css', include_in_schema=False)
def style_file():
    return FileResponse(BASE_DIR / 'style.css', media_type='text/css')


@app.get('/common.js', include_in_schema=False)
def common_file():
    return FileResponse(BASE_DIR / 'common.js', media_type='application/javascript')


# ----------------------------------------------------------------------------------------------
# mobile screen: Counting
# ----------------------------------------------------------------------------------------------
@mobile.get('/stores')
@safe
def mobile_stores():
    df = convert_output_table_to_df()
    if df is None or df.empty:
        return fail("אין חנויות לספירה היום. יש לבקש מהמנהל ללחוץ על 'רענון טבלאות בסיס' במסך הניהול.", **today_info())
    stores = sorted({num(x) for x in df['store_number']})
    rows = [{'store_number': s, 'store_name': store_label(s)} for s in stores]
    return ok('הטבלה נטענה.', stores=rows, **today_info())


@mobile.post('/confirm')
@safe
@serialized_allocation
def mobile_confirm(body: dict | None = Body(default=None)):
    """'Confirm And Continue': allocation -> insert_new_counting_row for every store -> storage."""
    body = body or {}
    raw_rows = body.get('rows') or []
    df = convert_output_table_to_df()
    if df is None or df.empty:
        raise Fail("אין חנויות לספירה היום. יש לבקש מהמנהל ללחוץ על 'רענון טבלאות בסיס'.")

    rows, seen = [], set()
    for r in raw_rows:
        store_number = to_int(r.get('store_number'), 'מספר חנות', minimum=1)
        cartoons = to_int(r.get('cartoons_count'), f'קרטונים בחנות {store_number}', minimum=0)
        bags = to_int(r.get('bags_count'), f'שקים בחנות {store_number}', minimum=0)
        note = to_str(r.get('note'), 'הערה', required=False) or ''
        if store_number in seen:
            raise Fail(f'חנות {store_number} מופיעה פעמיים.')
        seen.add(store_number)
        rows.append({'store_number': store_number, 'cartoons_count': cartoons, 'bags_count': bags, 'note': note})

    missing = sorted({num(x) for x in df['store_number']} - seen)
    if missing:
        raise Fail('חסרה ספירה עבור חנויות: ' + ', '.join(str(m) for m in missing) + '.')

    # same concept as 'עדכון כמות חנות' + 'חלוקת סחורה לנהגים מחדש':
    # 1. delete today's counting from the storage and save the counting table to the storage
    try:
        save_today_counting_to_storage()
    except HTTPException:
        pass                                # the counting table was still empty: nothing to save yet

    # 2. the counting table is updated to the confirmed values of every store
    for r in rows:
        saved = upsert_row_counting_table(r['store_number'], r['cartoons_count'], r['bags_count'], r['note'])
        if not isinstance(saved, dict):
            raise Fail(f"שמירת הספירה של חנות {r['store_number']} נכשלה.")

    # 3. the allocation runs again and the drivers are re-allocated for the stores
    counted, _ = counting_dal.counting_state()
    run_allocation(counted)

    # 4. (inside run_allocation) the storage of today was deleted and saved again from the counting table
    assigned, unassigned = allocation_summary()
    return ok(f'הספירה נשמרה והחלוקה בוצעה בהצלחה. {assigned} חנויות שויכו לנהגים, {unassigned} חנויות נשארו ללא נהג.',
              assigned=assigned, unassigned=unassigned, reallocation_enabled=counting_dal.counting_state()[1], rows=merged_rows())


# ----------------------------------------------------------------------------------------------
# admin dashboard: "קדם תהליך ספירה"
# ----------------------------------------------------------------------------------------------
@admin.get('/state')
@safe
def admin_state():
    return ok('המצב נטען.', reallocation_enabled=counting_dal.counting_state()[1], **today_info())


@admin.get('/drivers')
@safe
def admin_drivers():
    return ok('רשימת הנהגים נטענה.', drivers=drivers_list())


@admin.post('/refresh-base')
@safe
def admin_refresh_base():
    refresh_base_tables()
    return ok('טבלאות הבסיס רועננו בהצלחה: הטבלה הראשית של היום נבנתה מחדש וטבלת החנויות ללא נהג אופסה.')


@admin.post('/reset-counting')
@safe
def admin_reset_counting():
    try:
        ec_router.reset_counting_table_data()
    except HTTPException as e:
        return fail(f'לא בוצע איפוס: {e.detail}')
    return ok('הספירה היומית אותחלה: כל נתוני הספירה של היום נמחקו.')


@admin.post('/reset-drivers')
@safe
def admin_reset_drivers():
    drivers = get_all_drivers() or []
    if not drivers:
        raise Fail('לא נמצאו נהגים בטבלת הנהגים.')
    done, errors = 0, []
    for d in drivers:
        try:
            c_router.patch_existing_driver(d['driver_id'], c_router.PatchDriver(cartoons_count=0, status='available'))
            done += 1
        except HTTPException as e:
            errors.append(f"נהג {d['driver_id']}: {e.detail}")
    STATE['auto_unavailable'] = []
    forget_day_drivers()                    # the next allocation saves today's available drivers again
    if errors:
        return fail(f'אופסו {done} נהגים, אך היו שגיאות: ' + ' | '.join(errors))
    return ok(f'כמויות הנהגים אופסו ו-{done} נהגים סומנו כזמינים.')


@admin.get('/point-assignments')
@safe
def admin_point_assignments():
    df = convert_output_table_to_df()
    if df is None or df.empty:
        raise Fail("הטבלה הראשית של היום ריקה. לחץ קודם על 'רענון טבלאות בסיס'.")
    day = get_current_day()
    rows = []
    for store in sorted({num(x) for x in df['store_number']}):
        driver_id, driver_name = None, None
        try:
            point = d_router.get_point_distributions(day=day, point=int(store))['data']
            driver_id = point.get('driver_id')
            driver_name = driver_name_to_hebrow(point['driver_name']) if point.get('driver_name') else None
        except HTTPException:
            pass
        rows.append({'store_number': store, 'store_name': store_label(store),
                     'driver_id': driver_id, 'driver_name': driver_name})
    return ok('השיוכים נטענו.', rows=rows, drivers=drivers_list(), **today_info())


@admin.post('/assign-point')
@safe
def admin_assign_point(body: dict | None = Body(default=None)):
    body = body or {}
    store = to_int(body.get('point'), 'חנות', minimum=1)
    driver_id = to_int(body.get('driver_id'), 'נהג חדש', minimum=1)
    day = get_current_day()
    try:
        d_router.get_point_distributions(day=day, point=store)
        exists = True
    except HTTPException:
        exists = False
    if exists:
        d_router.update_day_point(d_router.UpdatePoint(d_id=driver_id, day=day, point=store))
        return ok(f'נהג {driver_id} שויך לחנות {store} להיום.')
    d_router.insert_point(d_router.Point(d_id=driver_id, day=day, point=store))
    return ok(f'לחנות {store} לא היה שיוך היום, ולכן נוסף שיוך חדש לנהג {driver_id}.')


@admin.get('/counting')
@safe
def admin_counting():
    data = ec_router.get_counting_data()['data']
    if not data:
        return fail('אין עדיין נתוני ספירה להיום.', rows=[], cartoons=0, bags=0, total=0)
    rows = [{**r, 'store_number': num(r['store_number']), 'store_name': store_label(r['store_number'])} for r in data]
    cartoons = sum(int(r.get('cartoons_count') or 0) for r in rows)
    bags = sum(int(r.get('bags_count') or 0) for r in rows)
    return ok('טבלת הספירה היומית נטענה.', rows=rows, cartoons=cartoons, bags=bags, total=cartoons + bags)


@admin.get('/drivers-status')
@safe
def admin_drivers_status():
    rows = get_drivers_name_ids_status() or []
    rows = [{**r, 'driver_name': driver_name_to_hebrow(r['driver_name'])} for r in rows]
    return ok('רשימת הנהגים נטענה.', rows=rows)


@admin.post('/mark-unavailable')
@safe
def admin_mark_unavailable(body: dict | None = Body(default=None)):
    ids = (body or {}).get('driver_ids') or []
    if not ids:
        raise Fail('לא נבחר אף נהג.')
    done, missing = 0, []
    for raw in ids:
        driver_id = to_int(raw, 'נהג', minimum=1)
        if update_driver_available_not(driver_id, 'un_available'):
            forget_day_drivers([driver_id])  # he is not available today any more
            done += 1
        else:
            missing.append(driver_id)
    if missing:
        return fail(f'סומנו {done} נהגים כלא זמינים. נהגים שלא נמצאו: ' + ', '.join(map(str, missing)) + '.')
    return ok(f'{done} נהגים סומנו כלא זמינים.')


# ----------------------------------------------------------------------------------------------
# admin dashboard: "טבלת החלוקה לאחר חלוקה ראשונית"
# ----------------------------------------------------------------------------------------------
@admin.get('/merged')
@safe
def admin_merged():
    df = get_merged_df()
    if df is None or df.empty:
        return ok('טבלת החלוקה ריקה כרגע. בצע ספירה במסך המובייל או חלוקה מחדש.', rows=[])
    rows = df_records(df)
    for r in rows:
        r['store_name'] = store_label(r['store_number'])
    return ok('טבלת החלוקה רועננה.', rows=rows)


@admin.post('/export-excel')
@safe
def admin_export_excel():
    if get_merged_df().empty:
        raise Fail('אין מה לייצא: הטבלאות של היום ריקות. בצע קודם ספירה.')
    path = Path(export_excel())
    return ok('קובץ האקסל נוצר בהצלחה וההורדה מתחילה.', file=path.name)


@admin.get('/download/{name}')
def admin_download(name: str):
    path = Path(REPORTS_DIR_PATH, Path(name).name)
    if not path.is_file():
        raise HTTPException(status_code=404, detail='הקובץ לא נמצא.')
    return FileResponse(path, filename=path.name)


@admin.post('/update-store-count')
@safe
def admin_update_store_count(body: dict | None = Body(default=None)):
    body = body or {}
    store = to_int(body.get('store_number'), 'מספר חנות', minimum=1)
    cartoons = to_int(body.get('cartoons_count'), 'כמות קרטונים', required=False, minimum=0)
    bags = to_int(body.get('bags_count'), 'כמות שקים', required=False, minimum=0)
    note = to_str(body.get('note'), 'הערה', required=False)
    if cartoons is None and bags is None and note is None:
        raise Fail('לא הוזן שום שינוי. מלא כמות קרטונים, כמות שקים או הערה.')
    ec_router.patch_counting_data(store, ec_router.PatchCountingData(
        cartoons_count=cartoons, bags_count=bags, note=note))
    refresh_base_tables()
    # then: delete_counting_storage_by_date() for the current date and right after it insert_row_from_dal_counting_table()
    save_today_counting_to_storage()
    return ok(f"הספירה של חנות {store} עודכנה, טבלאות הבסיס רועננו, והספירה של היום נמחקה מהאחסון ונשמרה בו מחדש. "
              "כעת אפשר ללחוץ על 'חלוקת סחורה לנהגים מחדש'.",
              reallocation_enabled=counting_dal.counting_state()[1])


@admin.post('/reallocate')
@safe
@serialized_allocation
def admin_reallocate():
    counted, enabled = counting_dal.counting_state()
    if not enabled:
        raise Fail('נתוני הספירה לא השתנו מאז החלוקה האחרונה.')
    today_stores = {num(r['store_number']) for r in (get_all_rows_output() or [])}
    rows = [{'store_number': num(r['store_number']), 'cartoons_count': int(r['cartoons_count'] or 0),
             'bags_count': int(r['bags_count'] or 0), 'note': r.get('note') or ''}
            for r in counted if num(r['store_number']) in today_stores]
    if counted and not rows:
        raise Fail("אף אחת מהחנויות שנספרו לא נמצאת בטבלה הראשית של היום. לחץ על 'רענון טבלאות בסיס'.")
    run_allocation(counted)
    assigned, unassigned = allocation_summary()
    return ok(f'החלוקה בוצעה מחדש. {assigned} חנויות שויכו לנהגים, {unassigned} חנויות נשארו ללא נהג.',
              reallocation_enabled=counting_dal.counting_state()[1], rows=merged_rows())


def counting_totals() -> int:
    """Total cartoons + bags in today's counting table."""
    return sum(int(r.get('cartoons_count') or 0) + int(r.get('bags_count') or 0)
               for r in (get_all_rows_counting_table() or []))


@admin.get('/save-storage-state')
@safe
def admin_save_storage_state():
    total = counting_totals()
    return ok('נטען.', total=total, can_save=total > 2)


@admin.post('/save-storage')
@safe
def admin_save_storage(body: dict | None = Body(default=None)):
    body = body or {}
    now = datetime.now()
    year = to_int(body.get('year'), 'שנה', required=False) or now.year
    month = to_int(body.get('month'), 'חודש', required=False) or now.month
    day = to_int(body.get('day'), 'יום בחודש', required=False) or now.day
    if not 1 <= month <= 12 or not 1 <= day <= 31:
        raise Fail('התאריך שהוזן אינו תקין.')
    if year <= 2025:
        raise Fail('השנה חייבת להיות 2026 ומעלה.')
    total = counting_totals()
    if total <= 2:
        raise Fail(f'לא ניתן לשמור לאחסון: סך הקרטונים והשקים בספירה היומית הוא {total}, והוא חייב להיות גדול מ-2.')
    deleted = save_today_counting_to_storage(year, month, day)
    prefix = f'הספירה הקודמת בתאריך {day:02d}/{month:02d}/{year} נמחקה, ו' if deleted \
        else f'לא הייתה ספירה שמורה בתאריך {day:02d}/{month:02d}/{year}, ו'
    return ok(prefix + 'הספירה היומית של היום נשמרה באחסון.')


# ----------------------------------------------------------------------------------------------
# admin dashboard: "שנה נהג\הערה"
# ----------------------------------------------------------------------------------------------
@admin.post('/change-driver-note')
@safe
def admin_change_driver_note(body: dict | None = Body(default=None)):
    body = body or {}
    store = to_int(body.get('store_number'), 'מספר חנות', minimum=1)
    driver_id = to_int(body.get('driver_id'), 'נהג', required=False, minimum=1)
    note = to_str(body.get('note'), 'הערה', required=False)
    if driver_id is None and note is None:
        raise Fail('לא הוזן שום שינוי. בחר נהג, כתוב הערה או את שניהם.')

    main_row = get_row_output(store)
    # a store without a driver lives in output_data_two: its driver/note must be changed there,
    # otherwise the same store would appear twice in the distribution table
    goes_to_two = main_row is not None and main_row.get('driver_id') is None and get_row_output_two(store) is not None

    if not goes_to_two:
        try:
            e_router.patch_output_data(store, e_router.PatchOutputData(
                cartoons_count=None, bags_count=None, driver_id=driver_id, note=note))
            return ok(f'חנות {store} עודכנה בהצלחה בטבלה הראשית.',
                      rows=df_records(get_merged_df()), two=output_two_unassigned())
        except HTTPException:
            pass            # nothing changed in output_data: try output_data_two
    try:
        eb_router.patch_output_two_data(store, eb_router.PatchOutputDataTwo(
            cartoons_count=None, bags_count=None, driver_id=driver_id, note=note))
    except HTTPException as e:
        return fail(f'לא בוצע שינוי: {e.detail}', rows=df_records(get_merged_df()), two=output_two_unassigned())
    return ok(f'חנות {store} עודכנה בהצלחה בטבלת החנויות ללא נהג.',
              rows=df_records(get_merged_df()), two=output_two_unassigned())


@admin.get('/output-two')
@safe
def admin_output_two():
    rows = output_two_unassigned()
    if not rows:
        return ok('טבלת החנויות ללא נהג ריקה.', rows=[])
    return ok('טבלת החנויות ללא נהג נטענה.', rows=rows)


# ----------------------------------------------------------------------------------------------
# admin dashboard: "פעולות בבסיס הנתונים" - wizards (each step can be undone)
# ----------------------------------------------------------------------------------------------
@admin.post('/db/insert-store')
@safe
def db_insert_store(body: dict | None = Body(default=None)):
    body = body or {}
    store = a_router.Store(store_number=to_int(body.get('store_number'), 'מספר חנות', minimum=0),
                           store_name=to_str(body.get('store_name'), 'שם חנות'),
                           store_area=to_str(body.get('store_area'), 'אזור חנות'))
    a_router.insert_store(store)
    return ok(f'חנות {store.store_number} ({store.store_name}) נוספה בהצלחה.',
              undo={'type': 'store', 'store_number': store.store_number})


@admin.post('/db/delivery-day')
@safe
def db_delivery_day(body: dict | None = Body(default=None)):
    body = body or {}
    day = to_day(body.get('day'))
    store = to_int(body.get('store_number'), 'מספר חנות', minimum=1)
    line = get_distribution_line(day)
    if line is None:
        raise Fail(f'היום {HE_DAYS[day]} לא נמצא בטבלת קווי החלוקה.')
    if store in line['stores_numbers']:
        raise Fail(f'חנות {store} כבר נמצאת בקו החלוקה של יום {HE_DAYS[day]}.')
    return ok(f'חנות {store} נוספה לקו החלוקה של יום {HE_DAYS[day]}.',
              undo={'type': 'delivery_day', 'day': day, 'store_number': store})


@admin.post('/db/point')
@safe
def db_point(body: dict | None = Body(default=None)):
    body = body or {}
    day = to_day(body.get('day'))
    point = to_int(body.get('point'), 'חנות', minimum=1)
    d_id = to_int(body.get('d_id'), 'נהג', required=False, minimum=1)
    if get_dist_point(day, point) is not None:
        raise Fail(f'לחנות {point} כבר יש שיוך ביום {HE_DAYS[day]}.')
    d_router.insert_point(d_router.Point(d_id=d_id, day=day, point=point))
    who = f'לנהג {d_id}' if d_id else 'ללא נהג'
    return ok(f'חנות {point} שויכה {who} ביום {HE_DAYS[day]}.', undo={'type': 'point', 'day': day, 'point': point})


@admin.post('/db/driver')
@safe
def db_driver(body: dict | None = Body(default=None)):
    body = body or {}
    name = to_str(body.get('name'), 'שם הנהג')
    phone = to_str(body.get('phone'), 'טלפון', required=False)
    generated = False
    if phone is None:
        phone = random_phone()
        generated = True
    elif not re.fullmatch(r'\d{9}', phone):
        raise Fail('הטלפון חייב להכיל 9 ספרות בלבד.')
    result = c_router.insert_new_driver(c_router.NewDriver(name=name, phone=phone))
    driver = result['driver']
    extra = f' (הטלפון {phone} נבחר אקראית)' if generated else ''
    return ok(f"הנהג {name} נוסף בהצלחה עם מספר {driver['driver_id']}{extra}.",
              driver=driver, undo={'type': 'driver', 'driver_id': driver['driver_id']})


def undo_action(a):
    kind = a.get('type')
    if kind == 'point':
        d_router.delete_point(a['day'], int(a['point']))
        return f"השיוך של חנות {a['point']} ביום {HE_DAYS.get(a['day'], a['day'])} בוטל"
    if kind == 'delivery_day':
        if not remove_number_from_delivery_day(a['day'], int(a['store_number'])):
            raise Fail(f"חנות {a['store_number']} לא נמצאה בקו החלוקה של יום {HE_DAYS.get(a['day'], a['day'])}")
        return f"חנות {a['store_number']} הוסרה מקו החלוקה של יום {HE_DAYS.get(a['day'], a['day'])}"
    if kind == 'store':
        a_router.delete_existing_store(int(a['store_number']))
        return f"חנות {a['store_number']} נמחקה"
    if kind == 'driver':
        c_router.delete_existing_driver(int(a['driver_id']))
        return f"נהג {a['driver_id']} נמחק"
    if kind == 'line_patch':
        patch_distribution_line(a['day'], a['stores'] or [], a['areas'] or [], a.get('priorities') or [])
        return f"קו החלוקה של יום {HE_DAYS.get(a['day'], a['day'])} הוחזר למצבו הקודם"
    if kind == 'line_clear':
        clear_day_point(a['day'])           # no duplicates if the new points were already added
        for p in a.get('points') or []:
            d_router.insert_point(d_router.Point(d_id=p.get('driver_id'), day=a['day'], point=int(p['point'])))
        return f"הנקודות המשויכות של יום {HE_DAYS.get(a['day'], a['day'])} הוחזרו"
    raise Fail('פעולה לא מוכרת לביטול')


@admin.post('/db/rollback')
@safe
def db_rollback(body: dict | None = Body(default=None)):
    """The opposite function of every step that was already done, newest first."""
    actions = (body or {}).get('actions') or []
    done, errors = [], []
    for a in reversed(actions):
        try:
            done.append(undo_action(a))
        except HTTPException as e:
            errors.append(str(e.detail))
        except Fail as e:
            errors.append(str(e))
        except Exception as e:
            errors.append(str(e))
    if not actions:
        return ok('לא בוצעו שינויים, אין מה לבטל.')
    if errors:
        return fail('השינויים בוטלו חלקית. ' + ' | '.join(errors), done=done)
    return ok('כל השינויים שבוצעו בתהליך בוטלו: ' + ', '.join(done) + '.', done=done)


# ---- wizard 3: "שינוי קו חלוקה"
@admin.post('/line/step1')
@safe
def line_step1(body: dict | None = Body(default=None)):
    body = body or {}
    day = to_day(body.get('day'))
    stores = to_list(body.get('stores_numbers'), 'מספרי חנויות', 'int')
    if len(set(stores)) != len(stores):
        raise Fail('יש מספרי חנויות שחוזרים יותר מפעם אחת.')
    previous = b_router.get_delivery(day)['data']
    kwargs = {'day': day, 'stores_numbers': stores}
    if previous['distribution_areas']:
        kwargs['distribution_areas'] = previous['distribution_areas']      # keep the areas as they are
    b_router.patch_existing_distribution_line(b_router.PatchDistributionLine(**kwargs))
    return ok(f'קו החלוקה של יום {HE_DAYS[day]} עודכן ל-{len(stores)} חנויות.',
              undo={'type': 'line_patch', 'day': day, 'stores': previous['stores_numbers'],
                    'areas': previous['distribution_areas'], 'priorities': previous['priorities_numbers']})


@admin.post('/line/points')
@safe
def line_points(body: dict | None = Body(default=None)):
    day = to_day((body or {}).get('day'))
    day_rows = [r for r in (get_all_dist_point() or []) if r['day'] == day]
    names = {r['point']: r for r in day_rows}
    rows = []
    for item in get_all_points_by_day(day) or []:
        point = item['point']
        driver_name = names.get(point, {}).get('driver_name')
        rows.append({'point': point, 'store_name': store_label(point),
                     'driver_name': driver_name_to_hebrow(driver_name) if driver_name else None})
    saved = [{'driver_id': r['driver_id'], 'point': r['point']} for r in day_rows]
    return ok('הנקודות המשויכות נטענו.' if rows else f'אין נקודות משויכות ליום {HE_DAYS[day]}.', rows=rows, saved=saved)


@admin.post('/line/clear')
@safe
def line_clear(body: dict | None = Body(default=None)):
    body = body or {}
    day = to_day(body.get('day'))
    saved = [{'driver_id': r['driver_id'], 'point': r['point']}
             for r in (get_all_dist_point() or []) if r['day'] == day]
    cleared = clear_day_point(day)
    msg = f'הנקודות המשויכות של יום {HE_DAYS[day]} הוסרו.' if cleared \
        else f'לא היו נקודות משויכות ליום {HE_DAYS[day]}, אפשר להמשיך.'
    return ok(msg, undo={'type': 'line_clear', 'day': day, 'points': saved})


@admin.post('/line/step3-data')
@safe
def line_step3_data(body: dict | None = Body(default=None)):
    day = to_day((body or {}).get('day'))
    stores = b_router.get_delivery(day)['data']['stores_numbers']
    rows = [{'store_number': s, 'store_name': store_label(s)} for s in dict.fromkeys(stores)]
    return ok('החנויות של הקו נטענו.' if rows else f'בקו החלוקה של יום {HE_DAYS[day]} אין חנויות.',
              rows=rows, drivers=drivers_list())


@admin.post('/line/finish')
@safe
def line_finish(body: dict | None = Body(default=None)):
    body = body or {}
    day = to_day(body.get('day'))
    assignments = body.get('assignments') or []
    if not assignments:
        raise Fail('אין חנויות לשיוך.')
    if any(r['day'] == day for r in (get_all_dist_point() or [])):
        raise Fail(f'עדיין יש נקודות משויכות ליום {HE_DAYS[day]}. חזור לצעד 2 והסר אותן.')
    points = []
    for a in assignments:
        point = to_int(a.get('point'), 'חנות', minimum=1)
        driver_id = to_int(a.get('driver_id'), f'נהג לחנות {point}', minimum=1)
        points.append({'driver_id': driver_id, 'point': point})
    if not insert_day_points_arr(day, points):
        clear_day_point(day)
        raise Fail('שיוך הנהגים נכשל (ייתכן שנבחר נהג שלא קיים). לא נשמר שום שיוך ליום זה, נסה שוב.')
    return ok(f'השינויים נשמרו: {len(points)} חנויות שויכו לנהגים ביום {HE_DAYS[day]}.')


# ----------------------------------------------------------------------------------------------
# admin dashboard: "פעולות נוספות" - one generic runner for the 8 routers
# ----------------------------------------------------------------------------------------------
def P(name, label, kind='int', required=True, hint=''):
    return {'name': name, 'label': label, 'type': kind, 'required': required, 'hint': hint}


def _patch_line(p):
    return b_router.patch_existing_distribution_line(b_router.PatchDistributionLine(
        day=p['day'], stores_numbers=p['stores_numbers'], distribution_areas=p['distribution_areas'],
        distribution_priorities=p['distribution_priorities']))


def _insert_counting_storage(p):
    """The screen sends a list of rows (a table of input cells); the JSON format is handled here."""
    stores = []
    for i, row in enumerate(p['stores'], start=1):
        stores.append({
            'store_number': to_int(row.get('store_number'), f'מספר חנות בשורה {i}', minimum=1),
            'cartoons_count': to_int(row.get('cartoons_count'), f'קרטונים בשורה {i}', required=False, minimum=0) or 0,
            'bags_count': to_int(row.get('bags_count'), f'שקים בשורה {i}', required=False, minimum=0) or 0,
            'note': to_str(row.get('note'), 'הערה', required=False) or '',
        })
    return ed_router.insert_new_counting_row(ed_router.CountingStorage(stores=stores))


def _storage_rows(response):
    """Flatten the counting storage answer (one entry per saved day) into one row per store."""
    data = response.get('data') if isinstance(response, dict) else response
    if isinstance(data, dict):
        data = [data]
    rows = []
    for entry in data or []:
        table = entry.get('counting_table') or {}
        if isinstance(table, str):
            try:
                table = json.loads(table)
            except ValueError:
                table = {}
        for s in table.get('stores', []):
            rows.append({'date': f"{int(entry['day']):02d}.{int(entry['month']):02d}.{entry['year']}",
                         'store_number': s.get('store_number'), 'cartoons_count': s.get('cartoons_count'),
                         'bags_count': s.get('bags_count'), 'note': s.get('note') or ''})
    return rows


def _storage_date(p):
    return ed_router.DateCounting(year=p['year'], month=p['month'], day=p['day'])


def _reset_drivers(p):
    result = admin_reset_drivers()
    if not result['ok']:
        raise Fail(result['message'])
    return result


def _reset_points_day(p):
    result = line_clear({'day': p['day']})
    if not result['ok']:
        raise Fail(result['message'])
    return result


REGISTRY = [
    {'id': 'a_router_store', 'label': 'חנויות', 'functions': [
        {'id': 'get_stores', 'label': 'הצגת טבלת החנויות (get_stores)', 'hint': 'מציג את כל החנויות בטבלת החנויות.',
         'params': [], 'run': lambda p: a_router.get_stores()},
        {'id': 'get_exists_store', 'label': 'הצגת חנות לפי מספר (get_exists_store)',
         'hint': 'מציג את הפרטים של חנות אחת לפי מספר חנות.',
         'params': [P('store_number', 'מספר חנות')], 'run': lambda p: a_router.get_exists_store(p['store_number'])},
        {'id': 'insert_store', 'label': 'הכנסת חנות (insert_store)', 'hint': 'מוסיף חנות חדשה לטבלת החנויות.',
         'params': [P('store_number', 'מספר חנות'), P('store_name', 'שם חנות', 'str'), P('store_area', 'אזור', 'str')],
         'run': lambda p: a_router.insert_store(a_router.Store(
             store_number=p['store_number'], store_name=p['store_name'], store_area=p['store_area']))},
        {'id': 'patch_store', 'label': 'עדכון חנות (patch_store)',
         'hint': 'מעדכן שם ו/או אזור של חנות קיימת. מלא לפחות שדה אחד.',
         'params': [P('store_number', 'מספר חנות'), P('store_name', 'שם חנות חדש', 'str', False),
                    P('store_area', 'אזור חדש', 'str', False)],
         'run': lambda p: a_router.patch_store(p['store_number'], a_router.StoreUpdate(
             store_name=p['store_name'], store_area=p['store_area']))},
        {'id': 'delete_existing_store', 'label': 'מחיקת חנות (delete_existing_store)', 'hint': 'מוחק חנות מהטבלה.',
         'params': [P('store_number', 'מספר חנות')],
         'run': lambda p: a_router.delete_existing_store(p['store_number'])},
        {'id': 'refresh_stores', 'label': 'איפוס חנויות לברירת מחדל',
         'hint': 'מוחק את כל החנויות ומשחזר את רשימת ברירת המחדל, כולל מחיקת חנויות מותאמות.',
         'params': [], 'run': lambda p: a_router.refresh_stores()},
    ]},
    {'id': 'b_router_delivery', 'label': 'קווי חלוקה', 'functions': [
        {'id': 'get_all_distribution_line', 'label': 'הצגת טבלת קווי החלוקה (get_all_distribution_line)',
         'hint': 'מציג את קווי החלוקה של כל ימות השבוע.',
         'params': [], 'run': lambda p: b_router.get_all_distribution_line()},
        {'id': 'get_delivery', 'label': 'הצגת קו חלוקה ליום (get_delivery)',
         'hint': 'מציג את קו החלוקה של יום אחד.',
         'params': [P('day', 'יום', 'day')], 'run': lambda p: b_router.get_delivery(p['day'])},
        {'id': 'patch_existing_distribution_line', 'label': 'עדכון קו חלוקה (patch_existing_distribution_line)',
         'hint': 'מעדכן חנויות, עדיפויות או אזורים. שדה ריק נשאר ללא שינוי. העדיפויות חייבות להתאים לסדר החנויות.',
         'params': [P('day', 'יום', 'day'), P('stores_numbers', 'מספרי חנויות', 'int_list', False, 'לדוגמה: 1,3,5'),
                    P('distribution_priorities', 'עדיפויות לפי סדר החנויות', 'int_list', False, 'לדוגמה: 1,2,1'),
                    P('distribution_areas', 'אזורי חלוקה', 'str_list', False, 'לדוגמה: ירושלים,ביתר')],
         'run': _patch_line},
        {'id': 'update_priorities_store', 'label': 'עדכון עדיפות לחנות',
         'hint': 'בחר יום וחנות והזן את העדיפות החדשה.',
         'params': [P('day', 'יום', 'day'), P('store_number', 'חנות', 'delivery_store'),
                    P('priority_number', 'עדיפות חדשה', 'int')],
         'run': lambda p: b_router.update_priorities_store(b_router.UpdatePointPriorities(**p))},
        {'id': 'reset_distribution_line', 'label': 'איפוס כל קווי החלוקה',
         'hint': 'מחליף את כל הקווים, החנויות, האזורים והעדיפויות בברירות המחדל.',
         'params': [], 'run': lambda p: b_router.reset_distribution_line()},
    ]},
    {'id': 'c_router_drivers', 'label': 'נהגים', 'functions': [
        {'id': 'get_drivers', 'label': 'הצגת טבלת הנהגים (get_drivers)', 'hint': 'מציג את כל הנהגים בטבלת הנהגים.',
         'params': [], 'run': lambda p: c_router.get_drivers()},
        {'id': 'get_existing_driver', 'label': 'הצגת נהג לפי מספר (get_existing_driver)',
         'hint': 'מציג את הפרטים של נהג אחד לפי מספר נהג.',
         'params': [P('driver_id', 'מספר נהג')], 'run': lambda p: c_router.get_existing_driver(p['driver_id'])},
        {'id': 'insert_new_driver', 'label': 'הכנסת נהג (insert_new_driver)', 'hint': 'מוסיף נהג חדש. הטלפון באורך 9-10 ספרות.',
         'params': [P('name', 'שם', 'str'),
                    P('phone', 'טלפון (9 ספרות)', 'str', False, 'מספר אקראי בן 9 ספרות. אפשר לשנות. אם תמחק אותו יוגרל מספר אקראי.')],
         'run': lambda p: c_router.insert_new_driver(c_router.NewDriver(
             name=p['name'], phone=p['phone'] or random_phone()))},
        {'id': 'patch_existing_driver', 'label': 'עדכון נהג (patch_existing_driver)',
         'hint': 'מעדכן פרטי נהג. מלא לפחות שדה אחד. סטטוס: available או un_available.',
         'params': [P('driver_id', 'מספר נהג'), P('name', 'שם', 'str', False), P('phone', 'טלפון', 'str', False),
                    P('status', 'סטטוס', 'str', False, 'available / un_available'),
                    P('cartoons_count', 'כמות קרטונים', 'int', False), P('max_cartoons', 'מקסימום קרטונים', 'int', False)],
         'run': lambda p: c_router.patch_existing_driver(p['driver_id'], c_router.PatchDriver(
             name=p['name'], phone=p['phone'], status=p['status'],
             cartoons_count=p['cartoons_count'], max_cartoons=p['max_cartoons']))},
        {'id': 'delete_existing_driver', 'label': 'מחיקת נהג (delete_existing_driver)', 'hint': 'מוחק נהג מהטבלה.',
         'params': [P('driver_id', 'מספר נהג')],
         'run': lambda p: c_router.delete_existing_driver(p['driver_id'])},
        {'id': 'reset_drivers', 'label': 'איפוס נהגים יומי',
         'hint': 'מאפס את כמויות כל הנהגים ומסמן אותם כזמינים.',
         'params': [], 'run': _reset_drivers},
    ]},
    {'id': 'd_router_points', 'label': 'שיוך נקודות לנהגים', 'functions': [
        {'id': 'get_points', 'label': 'הצגת טבלת השיוכים (get_points)', 'hint': 'מציג את כל שיוכי החנויות לנהגים בכל הימים.',
         'params': [], 'run': lambda p: d_router.get_points()},
        {'id': 'get_point_distributions', 'label': 'הצגת שיוך של חנות ביום (get_point_distributions)',
         'hint': 'מציג לאיזה נהג משויכת חנות מסוימת ביום מסוים.',
         'params': [P('day', 'יום', 'day'), P('point', 'מספר חנות')],
         'run': lambda p: d_router.get_point_distributions(p['day'], p['point'])},
        {'id': 'insert_point', 'label': 'הכנסת נקודה (insert_point)',
         'hint': 'משייך חנות לנהג ביום. אם לא בוחרים נהג החנות נשארת ללא נהג.',
         'params': [P('d_id', 'מספר נהג', 'int', False), P('day', 'יום', 'day'), P('point', 'מספר חנות')],
         'run': lambda p: d_router.insert_point(d_router.Point(d_id=p['d_id'], day=p['day'], point=p['point']))},
        {'id': 'update_day_point', 'label': 'החלפת נהג בנקודה (update_day_point)', 'hint': 'מחליף את הנהג של חנות ביום.',
         'params': [P('d_id', 'מספר נהג'), P('day', 'יום', 'day'), P('point', 'מספר חנות')],
         'run': lambda p: d_router.update_day_point(d_router.UpdatePoint(d_id=p['d_id'], day=p['day'], point=p['point']))},
        {'id': 'delete_point', 'label': 'מחיקת נקודה (delete_point)', 'hint': 'מוחק שיוך של חנות ביום.',
         'params': [P('day', 'יום', 'day'), P('point', 'מספר חנות')],
         'run': lambda p: d_router.delete_point(p['day'], p['point'])},
        {'id': 'reset_points_day', 'label': 'איפוס שיוכים ליום',
         'hint': 'מוחק את כל שיוכי הנהגים ביום שנבחר בלבד.',
         'params': [P('day', 'יום', 'day')], 'run': _reset_points_day},
    ]},
    {'id': 'e_router_output_table', 'label': 'הטבלה הראשית של היום', 'functions': [
        {'id': 'get_output_data_by_number', 'label': 'הצגת שורה לפי חנות (get_output_data_by_number)',
         'hint': 'מציג את השורה של חנות אחת בטבלה הראשית.',
         'params': [P('store_number', 'מספר חנות')],
         'run': lambda p: e_router.get_output_data_by_number(p['store_number'])},
        {'id': 'get_output_data', 'label': 'הצגת הטבלה (get_output_data)', 'hint': 'מציג את כל השורות בטבלה הראשית.',
         'params': [], 'run': lambda p: e_router.get_output_data()},
        {'id': 'insert_new_output_row', 'label': 'הכנסת שורה (insert_new_output_row)', 'hint': 'מוסיף שורה לטבלה הראשית.',
         'params': [P('store_number', 'מספר חנות', 'float'), P('cartoons_count', 'קרטונים'), P('bags_count', 'שקים'),
                    P('driver_id', 'מספר נהג', 'int', False), P('note', 'הערה', 'str', False)],
         'run': lambda p: e_router.insert_new_output_row(e_router.OutputData(
             store_number=p['store_number'], cartoons_count=p['cartoons_count'], bags_count=p['bags_count'],
             driver_id=p['driver_id'], note=p['note'] or ''))},
        {'id': 'patch_output_data', 'label': 'עדכון שורה (patch_output_data)', 'hint': 'מעדכן שורה בטבלה הראשית. מלא לפחות שדה אחד.',
         'params': [P('store_number', 'מספר חנות'), P('cartoons_count', 'קרטונים', 'int', False),
                    P('bags_count', 'שקים', 'int', False), P('driver_id', 'מספר נהג', 'int', False),
                    P('note', 'הערה', 'str', False)],
         'run': lambda p: e_router.patch_output_data(p['store_number'], e_router.PatchOutputData(
             cartoons_count=p['cartoons_count'], bags_count=p['bags_count'], driver_id=p['driver_id'], note=p['note']))},
        {'id': 'delete_output_data_by_number', 'label': 'מחיקת שורה (delete_output_data_by_number)',
         'hint': 'מוחק שורה של חנות מהטבלה הראשית.',
         'params': [P('store_number', 'מספר חנות')],
         'run': lambda p: e_router.delete_output_data_by_number(p['store_number'])},
        {'id': 'refresh_output_table_data', 'label': 'איפוס הטבלה (refresh_output_table_data)',
         'hint': 'מוחק את הטבלה הראשית ובונה אותה מחדש לפי קו החלוקה של היום.',
         'params': [], 'run': lambda p: e_router.refresh_output_table_data()},
    ]},
    {'id': 'eb_router_output_table_two', 'label': 'טבלת חנויות ללא נהג', 'functions': [
        {'id': 'get_output_data_two', 'label': 'הצגת הטבלה (get_output_data_two)',
         'hint': 'מציג את כל השורות בטבלת החנויות ללא נהג.',
         'params': [], 'run': lambda p: eb_router.get_output_data_two()},
        {'id': 'get_output_data_two_by_number', 'label': 'הצגת שורה לפי חנות (get_output_data_two_by_number)',
         'hint': 'מציג את השורה של חנות אחת בטבלת החנויות ללא נהג.',
         'params': [P('store_number', 'מספר חנות')],
         'run': lambda p: eb_router.get_output_data_two_by_number(p['store_number'])},
        {'id': 'patch_output_two_data', 'label': 'עדכון שורה (patch_output_two_data)',
         'hint': 'מעדכן שורה בטבלת החנויות ללא נהג. מלא לפחות שדה אחד.',
         'params': [P('store_number', 'מספר חנות'), P('cartoons_count', 'קרטונים', 'int', False),
                    P('bags_count', 'שקים', 'int', False), P('driver_id', 'מספר נהג', 'int', False),
                    P('note', 'הערה', 'str', False)],
         'run': lambda p: eb_router.patch_output_two_data(p['store_number'], eb_router.PatchOutputDataTwo(
             cartoons_count=p['cartoons_count'], bags_count=p['bags_count'], driver_id=p['driver_id'], note=p['note']))},
        {'id': 'refresh_output_table_data_two', 'label': 'איפוס הטבלה (refresh_output_table_data_two)',
         'hint': 'מוחק את כל השורות בטבלת החנויות ללא נהג.',
         'params': [], 'run': lambda p: eb_router.refresh_output_table_data_two()},
    ]},
    {'id': 'ec_router_counting_table', 'label': 'טבלת הספירה', 'functions': [
        {'id': 'patch_counting_data', 'label': 'עדכון ספירה (patch_counting_data)',
         'hint': 'מעדכן את הספירה של חנות. מלא לפחות שדה אחד.',
         'params': [P('counting_number', 'מספר חנות'), P('cartoons_count', 'קרטונים', 'int', False),
                    P('bags_count', 'שקים', 'int', False), P('note', 'הערה', 'str', False)],
         'run': lambda p: ec_router.patch_counting_data(p['counting_number'], ec_router.PatchCountingData(
             cartoons_count=p['cartoons_count'], bags_count=p['bags_count'], note=p['note']))},
        {'id': 'reset_counting_table_data', 'label': 'איפוס הספירה (reset_counting_table_data)',
         'hint': 'מוחק את כל נתוני הספירה של היום.',
         'params': [], 'run': lambda p: ec_router.reset_counting_table_data()},
        {'id': 'insert_new_counting_row', 'label': 'הכנסת ספירה (insert_new_counting_row)',
         'hint': 'מוסיף ספירה של חנות. אם החנות כבר נספרה ההוספה נכשלת.',
         'params': [P('output_number', 'מספר חנות', 'float'), P('cartoons_count', 'קרטונים', 'int', False),
                    P('bags_count', 'שקים', 'int', False), P('note', 'הערה', 'str', False)],
         'run': lambda p: ec_router.insert_new_counting_row(ec_router.CountingData(
             output_number=p['output_number'], cartoons_count=p['cartoons_count'] or 0,
             bags_count=p['bags_count'] or 0, note=p['note'] or ''))},
        {'id': 'get_counting_data', 'label': 'הצגת הספירה (get_counting_data)', 'hint': 'מציג את טבלת הספירה של היום.',
         'params': [], 'run': lambda p: ec_router.get_counting_data()},
        {'id': 'get_counting_data_by_number', 'label': 'הצגת ספירה לפי חנות (get_counting_data_by_number)',
         'hint': 'מציג את הספירה של חנות אחת.',
         'params': [P('counting_number', 'מספר חנות')],
         'run': lambda p: ec_router.get_counting_data_by_number(p['counting_number'])},
    ]},
    {'id': 'ed_router_counting_storage', 'label': 'אחסון ספירות', 'functions': [
        {'id': 'get_counting_storage_table', 'label': 'הצגת כל הספירות השמורות (get_counting_storage_table)',
         'hint': 'מציג את כל הספירות שנשמרו באחסון, שורה לכל חנות בכל תאריך.',
         'params': [], 'run': lambda p: _storage_rows(ed_router.get_counting_storage_table())},
        {'id': 'get_counting_storage_by_date', 'label': 'הצגת ספירה שמורה לפי תאריך (get_counting_storage_by_date)',
         'hint': 'מציג ספירות שמורות לפי תאריך. שנה (2026 ומעלה) וחודש חובה, יום אופציונלי (בלי יום יוצגו כל ימי החודש).',
         'params': [P('year', 'שנה'), P('month', 'חודש'), P('day', 'יום בחודש', 'int', False)],
         'run': lambda p: _storage_rows(ed_router.get_counting_storage_by_date(_storage_date(p)))},
        {'id': 'get_counting_storage_by_number', 'label': 'הצגת ספירה שמורה לפי חנות (get_counting_storage_by_number)',
         'hint': 'מציג את הספירות השמורות של חנות אחת. שנה (2026 ומעלה) וחודש חובה, יום אופציונלי.',
         'params': [P('number', 'מספר חנות'), P('year', 'שנה'), P('month', 'חודש'),
                    P('day', 'יום בחודש', 'int', False)],
         'run': lambda p: _storage_rows(ed_router.get_counting_storage_by_number(p['number'], _storage_date(p)))},
        {'id': 'delete_counting_storage_by_date', 'label': 'מחיקת ספירה לפי תאריך (delete_counting_storage_by_date)',
         'hint': 'מוחק את הספירה השמורה בתאריך מסוים. השנה חייבת להיות 2026 ומעלה.',
         'params': [P('year', 'שנה'), P('month', 'חודש'), P('day', 'יום בחודש')],
         'run': lambda p: ed_router.delete_counting_storage_by_date(ed_router.DeleteDateCounting(
             year=p['year'], month=p['month'], day=p['day']))},
        {'id': 'reset_counting_storage_date', 'label': 'איפוס ספירות שמורות לתאריך',
         'hint': 'מוחק לצמיתות את כל הספירות השמורות בתאריך שנבחר בלבד.',
         'params': [P('year', 'שנה'), P('month', 'חודש'), P('day', 'יום בחודש')],
         'run': lambda p: ed_router.delete_counting_storage_by_date(ed_router.DeleteDateCounting(**p))},
        {'id': 'insert_new_counting_row', 'label': 'הכנסת ספירה לאחסון (insert_new_counting_row)',
         'hint': 'שומר ספירה באחסון לתאריך של היום. מלא בטבלה שורה לכל חנות (אפשר להוסיף שורות).',
         'params': [P('stores', 'חנויות', 'stores_table', True)],
         'run': _insert_counting_storage},
        {'id': 'insert_row_from_dal_counting_table', 'label': 'שמירת הספירה היומית (insert_row_from_dal_counting_table)',
         'hint': 'שומר באחסון את טבלת הספירה של היום כפי שהיא.',
         'params': [], 'run': lambda p: ed_router.insert_row_from_dal_counting_table()},
    ]},
]


def parse_param(spec, raw):
    kind, label, required = spec['type'], spec['label'], spec['required']
    if kind in ('int', 'delivery_store'):
        return to_int(raw, label, required)
    if kind == 'float':
        return to_float(raw, label, required)
    if kind == 'day':
        return to_day(raw, label, required)
    if kind == 'stores_table':
        rows = [r for r in (raw or []) if isinstance(r, dict) and any(not blank(v) for v in r.values())]
        if required and not rows:
            raise Fail(f'חובה למלא לפחות שורה אחת בטבלת {label}.')
        return rows
    if kind == 'int_list':
        return to_list(raw, label, 'int', required)
    if kind == 'str_list':
        return to_list(raw, label, 'str', required)
    return to_str(raw, label, required)


@admin.get('/generic/registry')
@safe
def generic_registry():
    groups = [{'id': g['id'], 'label': g['label'],
               'functions': [{k: v for k, v in f.items() if k != 'run'} for f in g['functions']]}
              for g in REGISTRY]
    return ok('רשימת הפעולות נטענה.', groups=groups,
              days=[{'value': d, 'label': HE_DAYS[d]} for d in WEEK_DAYS])


@admin.post('/generic/call')
@safe
def generic_call(body: dict | None = Body(default=None)):
    body = body or {}
    group = next((g for g in REGISTRY if g['id'] == body.get('router')), None)
    function = next((f for f in group['functions'] if f['id'] == body.get('function')), None) if group else None
    if function is None:
        raise Fail('הפעולה שנבחרה לא קיימת.')
    if function['id'].startswith(('reset', 'refresh')) and body.get('confirmed') is not True:
        raise Fail('נדרש אישור מפורש לפעולת האיפוס או הרענון.')
    raw = body.get('params') or {}
    params = {spec['name']: parse_param(spec, raw.get(spec['name'])) for spec in function['params']}
    if group['id'] == 'c_router_drivers':
        return run_driver_function(group, function, params)
    result = function['run'](params)
    return ok(f"הפעולה '{function['label']}' בוצעה בהצלחה.", result=result)


def run_driver_function(group, function, params):
    """Every driver function answers with the DataFrame of all the drivers (get_drivers())."""
    try:
        result = function['run'](params)
    except HTTPException as e:
        return fail(str(e.detail), drivers=all_drivers_rows())
    except Fail as e:
        return fail(str(e), drivers=all_drivers_rows())
    except ValidationError as e:
        return fail(validation_message(e), drivers=all_drivers_rows())
    return ok(f"הפעולה '{function['label']}' בוצעה בהצלחה.", result=result, drivers=all_drivers_rows())


@admin.get('/drivers-table')
@safe
def admin_drivers_table():
    return ok('טבלת הנהגים נטענה.', drivers=all_drivers_rows())


@admin.post('/counting-storage-view')
@safe
def admin_counting_storage_view(body: dict | None = Body(default=None)):
    """'צפייה בטבלאות ספירה': year (optional, default current), month (required), day (optional),
    store_number (optional, but required when no day was picked)."""
    body = body or {}
    year = to_int(body.get('year'), 'שנה', required=False) or datetime.now().year
    month = to_int(body.get('month'), 'חודש')
    day = to_int(body.get('day'), 'יום', required=False)
    store = to_int(body.get('store_number'), 'מספר חנות', required=False, minimum=1)
    if year <= 2025:
        raise Fail('השנה חייבת להיות 2026 ומעלה.')
    if not 1 <= month <= 12:
        raise Fail('החודש חייב להיות בין 1 ל-12.')
    if day is not None and not 1 <= day <= 31:
        raise Fail('היום בחודש חייב להיות בין 1 ל-31.')
    if day is None and store is None:
        raise Fail('לא נבחר יום, ולכן חובה להזין מספר חנות.')
    date = ed_router.DateCounting(year=year, month=month, day=day)
    try:
        if store is not None:
            data = ed_router.get_counting_storage_by_number(store, date)['data']
        else:
            data = ed_router.get_counting_storage_by_date(date)['data']
    except HTTPException:
        data = []
    rows = []
    for entry in data or []:
        for s in (entry.get('counting_table') or {}).get('stores', []):
            cartoons, bags = int(s.get('cartoons_count') or 0), int(s.get('bags_count') or 0)
            rows.append({'date': f"{entry['day']:02d}.{entry['month']:02d}.{entry['year']}",
                         'number': num(s['store_number']), 'cartoons_count': cartoons, 'bags_count': bags,
                         'store_count': cartoons + bags, 'note': s.get('note') or '',
                         '_sort': (entry['year'], entry['month'], entry['day'], num(s['store_number']))})
    rows.sort(key=lambda r: r['_sort'])
    for r in rows:
        del r['_sort']
    if not rows:
        return ok('לא נמצאו ספירות שמורות לפי הבחירה שלך.', rows=[])
    return ok(f'נמצאו {len(rows)} שורות.', rows=rows)


app.include_router(mobile)
app.include_router(admin)


# ----------------------------------------------------------------------------------------------
# run (local + ngrok)
# ----------------------------------------------------------------------------------------------
def start_ngrok(port: int):
    token = os.getenv('NGROK_AUTHTOKEN')
    domain = os.getenv('NGROK_DOMAIN')
    if not token:
        print('NGROK_AUTHTOKEN was not found in .env - running local only.')
        return None
    try:
        from pyngrok import ngrok
        from pyngrok.conf import PyngrokConfig
        try:
            ngrok.set_auth_token(token)
        except Exception as e:          # e.g. "Authtoken already set in configuration file" - not a problem
            if 'already set' not in str(e):
                print(f'ngrok auth token note: {str(e).strip()[:120]}')
        domain = (domain or '').replace('https://', '').replace('http://', '').strip('/ ')
        options = {'url': f'https://{domain}'} if domain else {}       # ngrok v3 endpoint: the reserved domain
        tunnel = ngrok.connect(port, 'http', pyngrok_config=PyngrokConfig(auth_token=token), **options)
        return tunnel.public_url.replace('http://', 'https://')
    except Exception as e:
        print(f'ngrok publish failed ({e}) - running local only.')
        return None


def main():
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    host = os.getenv('HOST', '127.0.0.1')
    port = int(os.getenv('PORT', '8000'))
    shown_host = 'localhost' if host in ('0.0.0.0', '::') else host

    public_url = start_ngrok(port)

    print('=' * 70)
    print(f'Local link  : http://{shown_host}:{port}')
    print(f'  mobile    : http://{shown_host}:{port}/mobile')
    print(f'  admin     : http://{shown_host}:{port}/admin')
    if public_url:
        print(f'Public link : {public_url}')
        print(f'  mobile    : {public_url}/mobile')
        print(f'  admin     : {public_url}/admin')
    else:
        print('Public link : not published (local only)')
    print('=' * 70)

    try:
        uvicorn.run(app, host=host, port=port)
    finally:
        if public_url:
            try:
                from pyngrok import ngrok
                ngrok.kill()
            except Exception:
                pass


if __name__ == '__main__':
    main()
