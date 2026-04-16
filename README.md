# Auto Odoo Timesheet

Tự động bật timesheet trên Odoo lúc **8:30 sáng** và **12:55 chiều** (thứ 2 - thứ 6).

## Tại sao cần?

Odoo tự tắt timesheet lúc **12:00 trưa** và **17:30 chiều**. Script này tự động bật lại để không bị quên.

## Flow hàng ngày

```
08:30  →  Cron tạo timesheet entry (0h) cho buổi sáng
12:00  →  Odoo tự tắt → entry sáng có giờ (vd: 3.5h)
12:55  →  Cron tạo timesheet entry mới (0h) cho buổi chiều
17:30  →  Odoo tự tắt → entry chiều có giờ (vd: 4.5h)
```

## Chống trùng

- Nếu đã có entry **đang chạy** (0h) cho cùng project/task hôm đó → bỏ qua
- Nếu entry cũ đã có giờ (Odoo tắt rồi) → tạo entry mới bình thường

## Cấu trúc file

```
odoo-timesheet-auto/
├── auto_timesheet.py   # Script chính
├── schedule.json       # Config project/task theo ngày trong tuần
├── .env                # Thông tin đăng nhập Odoo (KHÔNG commit)
├── .env.example        # File mẫu cho .env
├── cron.log            # Log output của cron job
└── README.md
```

## Cài đặt

### 1. Config `.env`

```bash
cp .env.example .env
# Sửa .env, điền password
```

```
ODOO_URL=https://odoo.hungnamecommerce.com
ODOO_DB=odoomagenest13
ODOO_USER=phongpg@magenest.com
ODOO_PASSWORD=your_password
```

### 2. Config `schedule.json`

Mỗi ngày trong tuần map tới 1 project/task:

```json
{
  "mon": {"project_id": 1569, "task_id": 183854, "description": "Fix test case"},
  "tue": {"project_id": 1569, "task_id": 183854, "description": "Fix test case"},
  "wed": {"project_id": 1569, "task_id": 183854, "description": "Fix test case"},
  "thu": {"project_id": 1569, "task_id": 183854, "description": "Fix test case"},
  "fri": {"project_id": 1569, "task_id": 183854, "description": "Fix test case"}
}
```

Để xem danh sách project/task và lấy ID:

```bash
python3 auto_timesheet.py list
```

### 3. Cron job (đã setup sẵn)

```
30 8  * * 1-5  /usr/bin/python3 /home/phong/PROJECT/odoo-timesheet-auto/auto_timesheet.py run >> /home/phong/PROJECT/odoo-timesheet-auto/cron.log 2>&1
55 12 * * 1-5  /usr/bin/python3 /home/phong/PROJECT/odoo-timesheet-auto/auto_timesheet.py run >> /home/phong/PROJECT/odoo-timesheet-auto/cron.log 2>&1
```

Xem/sửa cron:

```bash
crontab -l          # xem
crontab -e          # sửa
crontab -r          # xoá hết
```

## Các lệnh

```bash
# Test kết nối + xem timesheet gần đây (KHÔNG tạo gì)
python3 auto_timesheet.py test

# Xem danh sách project/task để lấy ID
python3 auto_timesheet.py list

# Chạy theo schedule hôm nay
python3 auto_timesheet.py run

# Chạy dry-run (xem sẽ tạo gì, KHÔNG tạo thật)
python3 auto_timesheet.py run --dry-run

# Tạo timesheet ngay cho 1 project/task cụ thể
python3 auto_timesheet.py now <project_id> <task_id>

# Tạo dry-run cho 1 project/task
python3 auto_timesheet.py now <project_id> <task_id> --dry-run

# Sửa giờ bắt đầu timesheet hôm nay
python3 auto_timesheet.py update 08:30

# Sửa cả giờ bắt đầu + kết thúc (tự tính unit_amount)
python3 auto_timesheet.py update 08:30 12:00

# Xem sẽ sửa gì (KHÔNG sửa thật)
python3 auto_timesheet.py update 08:30 12:00 --dry-run
```

## Sửa giờ timesheet (update)

Dùng khi **quên bật timesheet đúng giờ**, hoặc cần điều chỉnh lại giờ bắt đầu/kết thúc.

```bash
# Chỉ sửa giờ bắt đầu (entry đang chạy vẫn tiếp tục)
python3 auto_timesheet.py update 08:30

# Sửa cả bắt đầu + kết thúc → tự tính số giờ (3.5h)
python3 auto_timesheet.py update 08:30 12:00

# Kiểm tra trước khi sửa thật
python3 auto_timesheet.py update 08:30 12:00 --dry-run
```

Script tự tìm entry hôm nay, **ưu tiên entry đang chạy** (0h). Nếu không có entry đang chạy thì lấy entry mới nhất trong ngày.

**Các field được update trên Odoo 13:**

| Field | Ý nghĩa | Ghi chú |
|---|---|---|
| `date_start` | Giờ bật timer / bắt đầu | Lưu UTC |
| `date_end` | Giờ kết thúc | Lưu UTC, chỉ set khi truyền end time |
| `unit_amount` | Số giờ làm việc | Tự tính = end - start |

> **Lưu ý:** Odoo 13 dùng `date_start` / `date_end`. Odoo 14+ dùng `timer_start`. Script này đã dùng đúng field cho Odoo 13.
>
> Giờ local ICT (UTC+7) → UTC = local − 7h. Ví dụ: `08:30 ICT` = `01:30 UTC`.

## Lưu ý

- **Máy tắt**: Cron không chạy bù. Bật máy lên chạy tay: `python3 auto_timesheet.py run`
- **Tắt màn hình**: Không ảnh hưởng, cron vẫn chạy bình thường
- **Đổi task**: Sửa `schedule.json`, không cần restart gì
- **Xem log**: `cat ~/PROJECT/odoo-timesheet-auto/cron.log`
