/* Shared helpers for mobile_screen.html and desktop_screen.html */
'use strict';

const COLUMN_LABELS = {
    store_number: 'מספר חנות',
    store_name: 'שם חנות',
    cartoons_count: 'קרטונים',
    bags_count: 'שקים',
    store_count: 'סה"כ פריטים',
    date: 'תאריך (יום.חודש.שנה)',
    number: 'מספר חנות',
    driver_id: 'מספר נהג',
    driver_name: 'שם נהג',
    driver_status: 'סטטוס נהג',
    driver_phone: 'טלפון',
    note: 'הערה',
    source: 'מקור',
    point: 'חנות',
    day: 'יום',
    status: 'סטטוס',
    store_area: 'אזור',
    max_cartoons_count: 'מקסימום קרטונים',
    week_day: 'יום בשבוע',
    year: 'שנה',
    month: 'חודש',
    id: 'מזהה',
    stores_numbers: 'מספרי חנויות',
    priorities_numbers: 'מספרי עדיפויות',
    priority_number: 'עדיפות',
    distribution_areas: 'אזורי חלוקה',
};

const VALUE_LABELS = {
    output_data: 'טבלה ראשית',
    output_data_two: 'ללא נהג',
    available: 'זמין',
    un_available: 'לא זמין',
    sunday: 'ראשון', monday: 'שני', tuesday: 'שלישי', wednesday: 'רביעי',
    thursday: 'חמישי', friday: 'שישי', saturday: 'שבת',
};

function escapeHtml(value) {
    return String(value).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
}

function formatValue(value) {
    if (value === null || value === undefined || value === '') return '';
    if (Array.isArray(value)) return value.map(formatValue).join(value.some(v => v !== null && typeof v === 'object') ? ' | ' : ', ');
    if (typeof value === 'object') {      /* readable text, never JSON */
        return Object.entries(value).map(([k, v]) => (COLUMN_LABELS[k] || k) + ': ' + formatValue(v)).join(', ');
    }
    if (typeof value === 'string' && VALUE_LABELS[value]) return VALUE_LABELS[value];
    return String(value);
}

/* calls the server; always resolves with {ok, message, ...} so the screen can show a message */
async function api(url, method = 'GET', body = null) {
    try {
        const options = {method, headers: {}};
        if (body !== null) {
            options.headers['Content-Type'] = 'application/json';
            options.body = JSON.stringify(body);
        }
        const response = await fetch(url, options);
        const text = await response.text();
        let data;
        try {
            data = JSON.parse(text);
        } catch (e) {
            data = null;
        }
        if (response.status === 401) return {ok: false, message: 'נדרשת הזדהות. רענן את הדף והזן שם משתמש וסיסמה.'};
        if (data && typeof data.ok === 'boolean') return data;
        if (data && data.detail) return {ok: false, message: typeof data.detail === 'string' ? data.detail : 'הבקשה נכשלה.'};
        return {ok: false, message: 'השרת החזיר תשובה לא צפויה. נסה שוב.'};
    } catch (e) {
        return {ok: false, message: 'אין חיבור לשרת. בדוק את החיבור לרשת ונסה שוב.'};
    }
}

/* shows a success / error / info message inside an element */
function showMessage(target, kind, text) {
    const el = typeof target === 'string' ? document.getElementById(target) : target;
    if (!el) return;
    if (!text) {
        el.className = 'message';
        el.textContent = '';
        return;
    }
    el.className = 'message ' + kind;
    el.textContent = text;
}

function showResult(target, result) {
    showMessage(target, result.ok ? 'ok' : 'error', result.message);
}

/* renders rows (array of objects) as a table. options: columns [keys], labels {key: text} */
function renderTable(target, rows, options = {}) {
    const el = typeof target === 'string' ? document.getElementById(target) : target;
    if (!rows || rows.length === 0) {
        el.innerHTML = '<div class="empty-state">' + escapeHtml(options.empty || 'אין נתונים להצגה.') + '</div>';
        return;
    }
    const columns = options.columns || Object.keys(rows[0]);
    const labels = Object.assign({}, COLUMN_LABELS, options.labels || {});
    let html = '<div class="table-wrap"><table class="data"><thead><tr>';
    columns.forEach(c => html += '<th>' + escapeHtml(labels[c] || c) + '</th>');
    html += '</tr></thead><tbody>';
    rows.forEach(r => {
        html += '<tr>';
        columns.forEach(c => html += '<td>' + escapeHtml(formatValue(r[c])) + '</td>');
        html += '</tr>';
    });
    html += '</tbody></table></div>';
    el.innerHTML = html;
}

function setBusy(button, busy) {
    if (!button) return;
    button.disabled = busy;
    const spinner = button.querySelector('.spinner');
    if (busy && !spinner) button.insertAdjacentHTML('beforeend', '<span class="spinner"></span>');
    if (!busy && spinner) spinner.remove();
}

/* runs an async action while the button is busy (prevents double clicks) */
async function withBusy(button, action) {
    setBusy(button, true);
    try {
        return await action();
    } finally {
        setBusy(button, false);
    }
}

function isNonNegativeInt(text) {
    return /^\d+$/.test(String(text).trim());
}
