#!/usr/bin/env python3
"""
Auto Odoo Timesheet - Tự động bật timesheet lúc 8h30 mỗi ngày.

Hỗ trợ nhiều project/task, config theo ngày trong tuần.
Sử dụng Odoo XML-RPC API.
"""

import xmlrpc.client
import json
import os
import sys
from datetime import datetime, date
from pathlib import Path

# ============================================================
# CONFIG
# ============================================================

ODOO_URL = os.getenv("ODOO_URL", "https://odoo.hungnamecommerce.com")
ODOO_DB = os.getenv("ODOO_DB", "")  # sẽ auto-detect nếu để trống
ODOO_USER = os.getenv("ODOO_USER", "phongpg@magenest.com")
ODOO_PASSWORD = os.getenv("ODOO_PASSWORD", "")  # set trong .env hoặc env var

CONFIG_FILE = Path(__file__).parent / "schedule.json"

# ============================================================
# Schedule config mẫu - sửa file schedule.json
# ============================================================
DEFAULT_SCHEDULE = {
    "_comment": "Map ngày trong tuần (mon-fri) sang project/task. Dùng lệnh: python auto_timesheet.py list để xem danh sách project/task",
    "mon": {"project_id": None, "task_id": None, "description": "Working on project X"},
    "tue": {"project_id": None, "task_id": None, "description": "Working on project X"},
    "wed": {"project_id": None, "task_id": None, "description": "Working on project X"},
    "thu": {"project_id": None, "task_id": None, "description": "Working on project X"},
    "fri": {"project_id": None, "task_id": None, "description": "Working on project X"},
}


def get_config():
    if CONFIG_FILE.exists():
        return json.loads(CONFIG_FILE.read_text())
    # Tạo file mẫu
    CONFIG_FILE.write_text(json.dumps(DEFAULT_SCHEDULE, indent=2, ensure_ascii=False))
    print(f"[!] Đã tạo file config mẫu: {CONFIG_FILE}")
    print(f"    Hãy sửa project_id, task_id trong file này.")
    print(f"    Chạy: python {sys.argv[0]} list  -- để xem danh sách project/task")
    sys.exit(1)


def connect():
    """Kết nối Odoo XML-RPC, trả về (uid, models_proxy)"""
    common = xmlrpc.client.ServerProxy(f"{ODOO_URL}/xmlrpc/2/common", allow_none=True)

    # Auto-detect database nếu chưa set
    db = ODOO_DB
    if not db:
        db_proxy = xmlrpc.client.ServerProxy(f"{ODOO_URL}/xmlrpc/2/db", allow_none=True)
        try:
            dbs = db_proxy.list()
            if len(dbs) == 1:
                db = dbs[0]
            elif dbs:
                print(f"[!] Nhiều database: {dbs}")
                print(f"    Set ODOO_DB=<tên db> trong .env")
                sys.exit(1)
        except:
            # Nếu list bị chặn, thử version
            version = common.version()
            print(f"[i] Odoo version: {version.get('server_serie', '?')}")
            print(f"[!] Không thể auto-detect DB. Set ODOO_DB trong .env")
            sys.exit(1)

    password = ODOO_PASSWORD
    if not password:
        import getpass
        password = getpass.getpass(f"Password cho {ODOO_USER}@{db}: ")

    uid = common.authenticate(db, ODOO_USER, password, {})
    if not uid:
        print("[✗] Đăng nhập thất bại! Kiểm tra user/password.")
        sys.exit(1)

    print(f"[✓] Đăng nhập thành công: uid={uid}, db={db}")
    models = xmlrpc.client.ServerProxy(f"{ODOO_URL}/xmlrpc/2/object", allow_none=True)
    return db, uid, password, models


def list_projects(db, uid, password, models):
    """Liệt kê projects và tasks có thể log timesheet"""
    projects = models.execute_kw(db, uid, password,
        'project.project', 'search_read',
        [[['active', '=', True]]],
        {'fields': ['id', 'name'], 'order': 'name', 'limit': 100}
    )
    print(f"\n{'='*60}")
    print(f"DANH SÁCH PROJECTS ({len(projects)})")
    print(f"{'='*60}")
    for p in projects:
        print(f"  ID={p['id']:>4}  {p['name']}")

        # Lấy tasks cho project này
        tasks = models.execute_kw(db, uid, password,
            'project.task', 'search_read',
            [[['project_id', '=', p['id']], ['active', '=', True]]],
            {'fields': ['id', 'name'], 'order': 'name', 'limit': 50}
        )
        for t in tasks:
            print(f"           └─ task_id={t['id']:>4}  {t['name']}")

    print(f"\n[i] Copy project_id và task_id vào {CONFIG_FILE}")


def start_timesheet(db, uid, password, models, project_id, task_id, description, dry_run=False):
    """Tạo timesheet entry (bắt đầu timer)"""
    today = date.today().isoformat()

    # Lấy employee_id của user hiện tại
    employees = models.execute_kw(db, uid, password,
        'hr.employee', 'search_read',
        [[['user_id', '=', uid]]],
        {'fields': ['id', 'name'], 'limit': 1}
    )
    if not employees:
        print("[✗] Không tìm thấy employee cho user này!")
        sys.exit(1)

    employee = employees[0]
    print(f"[i] Employee: {employee['name']} (id={employee['id']})")

    # Lấy tên project/task
    proj_info = models.execute_kw(db, uid, password,
        'project.project', 'read', [project_id], {'fields': ['name']})
    proj_name = proj_info[0]['name'] if proj_info else f"ID={project_id}"

    task_name = ""
    if task_id:
        task_info = models.execute_kw(db, uid, password,
            'project.task', 'read', [task_id], {'fields': ['name']})
        task_name = task_info[0]['name'] if task_info else f"ID={task_id}"

    print(f"[i] Project: {proj_name}")
    if task_name:
        print(f"[i] Task: {task_name}")

    # Kiểm tra đã có timesheet với unit_amount=0 (đang chạy) hôm nay chưa
    # Cho phép nhiều entry/ngày (sáng 8h30 + chiều 12h55) nhưng không tạo trùng
    # nếu đã có entry đang chạy (unit_amount=0)
    existing_running = models.execute_kw(db, uid, password,
        'account.analytic.line', 'search_read',
        [[
            ['employee_id', '=', employee['id']],
            ['date', '=', today],
            ['project_id', '=', project_id],
            ['task_id', '=', task_id] if task_id else ['task_id', '=', False],
            ['unit_amount', '=', 0],
        ]],
        {'fields': ['id', 'name', 'unit_amount'], 'limit': 5}
    )
    if existing_running:
        print(f"[!] Đã có timesheet đang chạy (0h) hôm nay:")
        for e in existing_running:
            print(f"    id={e['id']} | {e['name']}")
        print(f"    Bỏ qua, không tạo trùng.")
        return

    # Tạo timesheet entry
    vals = {
        'employee_id': employee['id'],
        'project_id': project_id,
        'date': today,
        'name': description or '/',
        'unit_amount': 0,
    }
    if task_id:
        vals['task_id'] = task_id

    if dry_run:
        print(f"\n[DRY-RUN] SẼ tạo timesheet entry với:")
        print(f"    Employee: {employee['name']}")
        print(f"    Project:  {proj_name} (id={project_id})")
        print(f"    Task:     {task_name or '(none)'} (id={task_id})")
        print(f"    Date:     {today}")
        print(f"    Desc:     {description}")
        print(f"    → Không tạo thật. Bỏ --dry-run để chạy thật.")
        return

    entry_id = models.execute_kw(db, uid, password,
        'account.analytic.line', 'create', [vals]
    )
    print(f"[✓] Đã tạo timesheet entry id={entry_id}")
    print(f"    Project: {proj_name} | Task: {task_name or '(none)'}")
    print(f"    Date: {today} | Description: {description}")
    print(f"    → Vào Odoo để update giờ hoặc dùng timer")


def cmd_test():
    """Test kết nối + xem timesheet gần đây, KHÔNG tạo gì"""
    db, uid, password, models = connect()

    # Lấy employee
    employees = models.execute_kw(db, uid, password,
        'hr.employee', 'search_read',
        [[['user_id', '=', uid]]],
        {'fields': ['id', 'name'], 'limit': 1}
    )
    if not employees:
        print("[✗] Không tìm thấy employee!")
        return
    emp = employees[0]
    print(f"[✓] Employee: {emp['name']} (id={emp['id']})")

    # Xem timesheet gần đây
    recent = models.execute_kw(db, uid, password,
        'account.analytic.line', 'search_read',
        [[['employee_id', '=', emp['id']]]],
        {'fields': ['date', 'name', 'unit_amount', 'project_id', 'task_id'],
         'order': 'date desc', 'limit': 10}
    )
    print(f"\n  TIMESHEET GẦN ĐÂY ({len(recent)} entries):")
    print(f"  {'Date':<12} {'Hours':>5}  {'Project':<30} {'Task':<25} Description")
    print(f"  {'-'*90}")
    for r in recent:
        proj = r['project_id'][1] if r['project_id'] else '-'
        task = r['task_id'][1] if r['task_id'] else '-'
        print(f"  {r['date']:<12} {r['unit_amount']:>5.1f}  {proj:<30} {task:<25} {r['name']}")

    print(f"\n[✓] Test OK! Kết nối Odoo thành công, không tạo/sửa gì.")


def cmd_run(dry_run=False):
    """Chạy auto timesheet theo schedule hôm nay"""
    schedule = get_config()
    day_key = datetime.now().strftime('%a').lower()[:3]  # mon, tue, ...

    if day_key not in schedule:
        print(f"[i] Hôm nay ({day_key}) không có trong schedule. Nghỉ!")
        return

    entry = schedule[day_key]
    project_id = entry.get("project_id")
    task_id = entry.get("task_id")
    description = entry.get("description", "/")

    if not project_id:
        print(f"[!] Chưa set project_id cho {day_key} trong {CONFIG_FILE}")
        return

    db, uid, password, models = connect()
    start_timesheet(db, uid, password, models, project_id, task_id, description, dry_run=dry_run)


def cmd_list():
    """Liệt kê projects/tasks"""
    db, uid, password, models = connect()
    list_projects(db, uid, password, models)


def cmd_now(project_id, task_id=None, description="Working", dry_run=False):
    """Tạo timesheet ngay, không cần schedule"""
    db, uid, password, models = connect()
    start_timesheet(db, uid, password, models, int(project_id),
                    int(task_id) if task_id else None, description, dry_run=dry_run)


def _parse_hhmm(s):
    """Parse chuỗi HH:MM, trả về (h, m) hoặc exit nếu sai định dạng"""
    try:
        h, m = map(int, s.split(':'))
        if not (0 <= h <= 23 and 0 <= m <= 59):
            raise ValueError
        return h, m
    except ValueError:
        print(f"[✗] Định dạng giờ sai: '{s}'. Dùng HH:MM, vd: 08:30")
        sys.exit(1)


def _to_utc_str(h, m, s=0):
    """Chuyển giờ local HH:MM:SS sang UTC string (Odoo lưu UTC)"""
    import time as _time
    from datetime import timedelta
    utc_offset_sec = -_time.timezone if not _time.daylight else -_time.altzone
    today = date.today()
    local_dt = datetime(today.year, today.month, today.day, h, m, s)
    utc_dt = local_dt - timedelta(seconds=utc_offset_sec)
    return utc_dt.strftime('%Y-%m-%d %H:%M:%S')


def cmd_update(start_str, end_str=None, dry_run=False):
    """Cập nhật giờ bắt đầu (và kết thúc) của timesheet hôm nay.

    Odoo 13 fields:
      date_start  — giờ bật timer / bắt đầu (datetime UTC)
      date_end    — giờ kết thúc (datetime UTC), nếu có
      unit_amount — số giờ, tự tính từ (date_end - date_start) hoặc set tay

    Ví dụ:
      python auto_timesheet.py update 08:30           # chỉ sửa giờ bắt đầu
      python auto_timesheet.py update 08:30 12:00     # sửa cả bắt đầu + kết thúc (tính ra 3.5h)
    """
    start_h, start_m = _parse_hhmm(start_str)
    start_utc = _to_utc_str(start_h, start_m)

    end_h = end_m = end_utc = None
    unit_amount = None
    if end_str:
        end_h, end_m = _parse_hhmm(end_str)
        end_utc = _to_utc_str(end_h, end_m)
        unit_amount = round((end_h * 60 + end_m - start_h * 60 - start_m) / 60, 4)
        if unit_amount <= 0:
            print(f"[✗] Giờ kết thúc ({end_str}) phải sau giờ bắt đầu ({start_str})!")
            sys.exit(1)

    db, uid, password, models = connect()

    # Tìm employee
    employees = models.execute_kw(db, uid, password,
        'hr.employee', 'search_read',
        [[['user_id', '=', uid]]],
        {'fields': ['id', 'name'], 'limit': 1}
    )
    if not employees:
        print("[✗] Không tìm thấy employee!")
        sys.exit(1)
    emp = employees[0]

    # Lấy tất cả timesheet hôm nay, ưu tiên entry đang chạy (unit_amount=0)
    today = date.today()
    entries = models.execute_kw(db, uid, password,
        'account.analytic.line', 'search_read',
        [[
            ['employee_id', '=', emp['id']],
            ['date', '=', today.isoformat()],
        ]],
        {'fields': ['id', 'name', 'project_id', 'unit_amount', 'date_start', 'date_end'],
         'order': 'id desc', 'limit': 10}
    )

    if not entries:
        print(f"[!] Không tìm thấy timesheet nào hôm nay ({today}).")
        print(f"    Kiểm tra bằng: python {sys.argv[0]} test")
        return

    # Ưu tiên entry đang chạy (0h), nếu không có thì lấy mới nhất
    target = next((e for e in entries if e['unit_amount'] == 0), entries[0])
    proj = target['project_id'][1] if target['project_id'] else '-'

    print(f"[i] Timesheet hôm nay ({today}) — {len(entries)} entry, chọn:")
    print(f"    id={target['id']} | project={proj}")
    print(f"    date_start hiện tại : {target.get('date_start') or 'chưa set'}")
    print(f"    date_end   hiện tại : {target.get('date_end') or 'chưa set'}")
    print(f"    unit_amount hiện tại: {target['unit_amount']:.2f}h")

    # Build vals
    vals = {'date_start': start_utc}
    if end_utc:
        vals['date_end'] = end_utc
        vals['unit_amount'] = unit_amount

    print(f"\n[i] Sẽ update:")
    print(f"    date_start  → {start_str} (local) = {start_utc} (UTC)")
    if end_str:
        print(f"    date_end    → {end_str} (local) = {end_utc} (UTC)")
        print(f"    unit_amount → {unit_amount:.2f}h  ({start_str} → {end_str})")

    if dry_run:
        print(f"\n[DRY-RUN] Bỏ --dry-run để chạy thật.")
        return

    try:
        models.execute_kw(db, uid, password,
            'account.analytic.line', 'write',
            [[target['id']], vals]
        )
        print(f"\n[✓] Đã update timesheet id={target['id']}")
        if end_str:
            print(f"    {start_str} → {end_str} = {unit_amount:.2f}h")
        else:
            print(f"    Giờ bắt đầu → {start_str}")
    except Exception as ex:
        print(f"[✗] Lỗi khi update: {ex}")
        print(f"    Ghi chú: Odoo 13 dùng field 'date_start'/'date_end'.")
        print(f"    Nếu vẫn lỗi, vào Odoo web sửa tay tại: Timesheets → My Timesheets")


# Alias giữ backward compatibility
def cmd_backdate(time_str, dry_run=False):
    """Alias của cmd_update, chỉ sửa giờ bắt đầu (giữ tương thích lệnh cũ)"""
    cmd_update(time_str, dry_run=dry_run)


def _load_env():
    env_file = Path(__file__).parent / ".env"
    if env_file.exists():
        for line in env_file.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith('#') and '=' in line:
                k, v = line.split('=', 1)
                os.environ.setdefault(k.strip(), v.strip())
    global ODOO_URL, ODOO_DB, ODOO_USER, ODOO_PASSWORD
    ODOO_URL = os.getenv("ODOO_URL", ODOO_URL)
    ODOO_DB = os.getenv("ODOO_DB", ODOO_DB)
    ODOO_USER = os.getenv("ODOO_USER", ODOO_USER)
    ODOO_PASSWORD = os.getenv("ODOO_PASSWORD", ODOO_PASSWORD)


def main():
    _load_env()
    args = sys.argv[1:]
    dry_run = "--dry-run" in args
    args = [a for a in args if a != "--dry-run"]
    cmd = args[0] if args else "run"

    if cmd == "test":
        cmd_test()
    elif cmd == "list":
        cmd_list()
    elif cmd == "run":
        cmd_run(dry_run=dry_run)
    elif cmd == "now":
        if len(args) < 2:
            print("Usage: python auto_timesheet.py now <project_id> [task_id] [description] [--dry-run]")
            sys.exit(1)
        cmd_now(
            args[1],
            args[2] if len(args) > 2 else None,
            " ".join(args[3:]) if len(args) > 3 else "Working",
            dry_run=dry_run,
        )
    elif cmd == "update":
        if len(args) < 2:
            print("Usage: python auto_timesheet.py update HH:MM [HH:MM] [--dry-run]")
            print("       Cập nhật giờ bắt đầu (và kết thúc) timesheet hôm nay")
            print("  vd:  python auto_timesheet.py update 08:30          # chỉ sửa giờ bắt đầu")
            print("  vd:  python auto_timesheet.py update 08:30 12:00    # sửa cả bắt đầu + kết thúc")
            sys.exit(1)
        start = args[1]
        end = args[2] if len(args) > 2 else None
        cmd_update(start, end, dry_run=dry_run)
    elif cmd == "backdate":
        if len(args) < 2:
            print("Usage: python auto_timesheet.py backdate HH:MM [--dry-run]")
            sys.exit(1)
        cmd_backdate(args[1], dry_run=dry_run)
    else:
        print("Usage:")
        print(f"  python {sys.argv[0]} test                        -- Test kết nối (KHÔNG tạo gì)")
        print(f"  python {sys.argv[0]} list                        -- Xem danh sách project/task")
        print(f"  python {sys.argv[0]} run                         -- Chạy theo schedule hôm nay")
        print(f"  python {sys.argv[0]} run --dry-run               -- Xem sẽ tạo gì (KHÔNG tạo thật)")
        print(f"  python {sys.argv[0]} now <pid> [tid]             -- Tạo timesheet ngay")
        print(f"  python {sys.argv[0]} update 08:30                -- Sửa giờ bắt đầu")
        print(f"  python {sys.argv[0]} update 08:30 12:00          -- Sửa giờ bắt đầu + kết thúc (tính 3.5h)")
        print(f"  python {sys.argv[0]} update 08:30 12:00 --dry-run  -- Xem sẽ sửa gì (KHÔNG sửa thật)")


if __name__ == "__main__":
    main()
