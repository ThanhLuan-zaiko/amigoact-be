# Điểm danh và giờ tình nguyện

Tài liệu này mô tả phần điểm danh của backend. Code nằm trong [`src/attendance/`](../src/attendance).

## Phiên điểm danh

Ban quản trị mở một phiên cho một ca, hoặc cho cả hoạt động nếu không có ca. Mỗi lúc chỉ có một phiên mở cho mỗi ca. Phiên kéo dài từ 5 đến 1440 phút và tự đóng khi hết giờ. Khi hoạt động kết thúc hoặc bị hủy, mọi phiên đều đóng. Lúc hủy, ai đã được xác nhận có mặt vẫn được ghi giờ như khi kết thúc (`award_verified` trong `src/attendance/hours.py`); ban quản trị sửa số giờ bằng một dòng điều chỉnh nếu hoạt động dừng giữa chừng. Mã gõ tay còn chờ duyệt thì không được tính, vì hủy không chờ duyệt xong.

Hoạt động không có ca vẫn cần một dòng `activity_schedules`, vì `attendance_sessions.schedule_id` là bắt buộc. Dòng này không có `activity_slots` nên không hiện thành một ca.

## Ba cách điểm danh

| Cách | Mã | Kết quả | Vì sao |
| ---- | ---- | ---- | ---- |
| Quét QR | Mã xoay vòng 30 giây, ký bằng bí mật trong `qr_codes.code` | Tính ngay, `method = 'qr'` | Người quét phải nhìn thấy màn hình tại chỗ, và ảnh chụp cũ hết hạn sau khoảng một phút rưỡi |
| Nhập mã | 6 ký tự trong `attendance_sessions.qr_code` | Chờ xác nhận, `method = 'manual'`, `verified_by` trống | Mã ngắn có thể bị truyền tay |
| Ban quản trị điểm danh hộ | Không cần | Tính ngay, `method = 'manual'`, có `verified_by` | Người không có điện thoại |

- Mã nhập tay không dùng các ký tự dễ nhầm `0`, `O`, `1`, `I`, `L`. Hệ thống nhận cả chữ thường và khoảng trắng thừa.
- Chỉ người có đăng ký `approved` hoặc `attended` đúng ca mới điểm danh được.
- Phiên đã đóng không trả lại mã nữa, và mã cũ không dùng được.
- Mỗi lần thử đều ghi vào `qr_scan_logs`, kể cả mã sai. Điểm danh giới hạn 30 lần mỗi 15 phút cho mỗi người.
- Trang QR của frontend vẫn yêu cầu bấm nút, nên xem trước đường link không tự điểm danh.

### Mã QR xoay vòng

Code nằm trong `src/attendance/qr_rotation.py`. Mỗi phiên có một bí mật ngẫu nhiên (`qr_codes.code`, 24 byte) không bao giờ rời khỏi server. Màn hình chỉ hiện mã suy ra từ bí mật đó:

```text
<session_id base64url>.<số khung>.<HMAC-SHA256(bí mật, "session_id:khung") cắt 16 byte, base64url>
```

- Khung dài 30 giây (`STEP_SECONDS`), tính theo đồng hồ server. `qr_token` trong `SessionResponse` là mã của khung hiện tại; `qr_rotates_at` là lúc màn hình cần tải lại để lấy mã mới.
- Một mã được nhận trong khung của nó và 2 khung sau (`GRACE_STEPS`), tức 60 đến 90 giây. Đủ cho người quét xong phải đăng nhập rồi quay lại, nhưng ảnh chụp gửi cho người vắng mặt sẽ hết hạn sau chừng ấy thời gian.
- Chữ ký sai, khung trong tương lai, hoặc sửa số khung: `checkin_code_invalid` (404). Chữ ký đúng nhưng quá hạn: `checkin_qr_expired` (409), ghi `qr_scan_logs.result = 'expired'`. Phiên đã đóng vẫn báo `checkin_session_closed` trước.
- Mã không được lưu; so chữ ký bằng `hmac.compare_digest`. Không cần thêm cột hay bảng.
- Giới hạn: người có mặt vẫn có thể gọi video trực tiếp cho người vắng mặt quét. Muốn chặn tiếp thì cần vị trí hoặc người kiểm tra tại bàn, chưa làm.

## Giờ tình nguyện

Khi kết thúc hoạt động, hệ thống ghi giờ cho mọi đăng ký có điểm danh hợp lệ và chuyển chúng sang `attended`. Người vắng mặt giữ nguyên `approved` và không có giờ.

| Tình huống | Số giờ gốc |
| ---- | ---- |
| Đăng ký theo ca | Độ dài của ca |
| Đăng ký cả hoạt động | `hours_awarded`. Thiếu giá trị này thì không kết thúc được (`hours_required`) |

Không kết thúc được khi còn mã nhập tay chưa xác nhận (`attendance_pending_review`).

### Quy tắc tính giờ

Mỗi tổ chức có một quy tắc gồm hệ số và giới hạn giờ mỗi kỳ cho mỗi người. Kỳ là nửa năm theo giờ Việt Nam, ví dụ `2026-H1`. Số giờ được tính bằng giờ gốc nhân hệ số, rồi cắt để tổng trong kỳ không vượt giới hạn. Đổi quy tắc chỉ áp dụng cho lần ghi sau. Trước khi đọc tổng giờ trong kỳ, việc ghi giờ lấy khóa advisory theo cặp tổ chức và người (`lock_term_totals`, theo thứ tự cố định), nên hai hoạt động kết thúc cùng lúc không thể cùng vượt giới hạn. Điều chỉnh giờ thủ công là quyết định có lý do của ban quản trị, nên không bị cắt theo giới hạn.

### Sổ cái

`volunteer_hour_ledger` chỉ thêm dòng, không sửa. Điều chỉnh là một dòng `adjustment` có lý do, kèm một dòng trong `hour_adjustments`. Tổng giờ của một người ở một hoạt động không được âm. Bảng `hours_by_student` và các view bảng xếp hạng chưa dùng, vì tổng được tính trực tiếp từ sổ cái.

### Thống kê giờ

`GET /hours/mine/stats` phục vụ dashboard ở `/hours`. Code nằm trong `stats.py` (truy vấn) và `stats_rules.py` (hàm thuần, có unit test). Mọi con số đều cộng thẳng từ sổ cái, chỉ lấy dòng `approved`.

- Một dòng thuộc về ngày bắt đầu của hoạt động theo giờ Việt Nam, giống cách tính kỳ. Dòng không có hoạt động dùng ngày ghi. Vì vậy một điều chỉnh làm sau vẫn nằm cùng tháng với hoạt động.
- `bucket` là `week` (bắt đầu thứ Hai) hoặc `month`, mặc định `month`. `series` có đủ mọi kỳ từ `start` đến `end`, kỳ trống có giá trị 0.
- Thiếu `to` thì lấy hôm nay. Thiếu `from` thì lấy ngày của dòng đầu tiên, nhưng cắt còn 156 tuần hoặc 36 tháng gần nhất. Gửi `from` cụ thể mà quá giới hạn thì bị từ chối (`range_too_long`).
- `totals.awarded` là giờ điểm danh và nhập tay, `totals.adjusted` là tổng các điều chỉnh (có thể âm), `totals.total` là tổng hai phần.
- `by_organization` giữ 8 tổ chức nhiều giờ nhất, phần còn lại cộng vào `other_organizations`.
- `attendance` đếm đăng ký của các hoạt động đã `completed` trong khoảng: `attended` là có mặt, `absent` là vẫn `approved` (không đến). `rate` là `null` khi chưa có đăng ký nào kết thúc.
- `org` chỉ lọc giờ của chính người gọi, nên không cần quyền trong tổ chức.

`GET /organizations/{slug}/hours/stats` là bản cho ban quản trị, cần quyền `attendance.hours` (`require_permission`). Code nằm trong `org_stats.py`; các phần truy vấn dùng chung nằm trong `stats_queries.py`. Cách tính ngày, kỳ và khoảng thời gian giống hệt bản cá nhân. Khác biệt:

- `totals` có `adjustments` (số lần điều chỉnh) và `volunteers` (số người có giờ) thay cho số tổ chức.
- `by_activity` giữ 8 hoạt động nhiều giờ nhất, phần còn lại cộng vào `other_activities`.
- `top_volunteers` là 10 người nhiều giờ nhất trong khoảng, bỏ người có tổng bằng 0. Người có `attendance.hours` vốn đã xem được giờ từng người ở `/activities/{id}/hours`.
- `attendance` đếm mọi đăng ký của các hoạt động đã kết thúc của tổ chức.
- Index `hour_ledger_org_idx` trên `(org_id, recorded_at) WHERE status = 'approved'` phục vụ truy vấn này. Database đang chạy chỉ có index khi được tạo tay hoặc sau lần reset tiếp theo.

## Xuất CSV cho tổ chức

Code nằm trong `src/attendance/exports.py` và `export_router.py`; phần dựng CSV dùng chung với quản trị nền tảng nằm ở `src/csv_export.py`. Tệp có BOM để Excel đọc đúng UTF-8, xuống dòng CRLF, và ô nào bắt đầu bằng `=`, `+`, `-`, `@`, tab hoặc CR được thêm dấu `'` để bảng tính không chạy nó như công thức. Tiêu đề cột là mã tiếng Anh cố định; giao diện đổi sang tiếng Việt. Mỗi tệp tối đa 5000 dòng. Giống các màn hình, tệp chỉ có họ tên, không có email hay số điện thoại.

| Đường dẫn | Quyền | Cột |
| ---- | ---- | ---- |
| `GET /activities/{id}/registrations/export` | `activities.registrations` | `full_name`, `registration_status`, `shift`, `registered_at` (ISO 8601, UTC), `attendance` (`verified`, `pending` hoặc trống), `activity_hours`, `certificate_serial`, `certificate_status` |
| `GET /organizations/{slug}/hours/export?from=&to=` | `attendance.hours` | `full_name`, `activities`, `awarded_hours`, `adjusted_hours`, `total_hours` |

- Tệp đăng ký liệt kê mọi đăng ký ở mọi trạng thái, cũ trước. `activity_hours` là tổng giờ của người đó ở hoạt động, nên người đăng ký nhiều ca thấy cùng một số ở mỗi dòng.
- Tệp giờ dùng đúng quy tắc khoảng ngày của `/hours/stats` (ngày theo giờ Việt Nam, thiếu `from` thì lấy dòng đầu tiên, tối đa 36 tháng, sai thì 422). Xếp theo tổng giờ giảm dần, rồi theo tên. Tên tệp mang khoảng ngày, ví dụ `volunteer-hours-20260101-20260630.csv`.

## Khiếu nại

Sau khi hoạt động bắt đầu, người có đăng ký được duyệt mà chưa có điểm danh hợp lệ có thể gửi khiếu nại kèm lý do. Mỗi người có tối đa một khiếu nại đang chờ cho mỗi hoạt động. Duyệt và từ chối đều khóa dòng hoạt động rồi đọc lại khiếu nại sau khi có khóa, nên hai người duyệt cùng lúc không thể một người duyệt, một người từ chối.

- Chấp nhận: tạo điểm danh đã xác nhận. Nếu hoạt động đã kết thúc thì ghi giờ luôn.
- Từ chối: không đổi gì.
- `attendance_appeals` không có cột đăng ký, nên khi người đó có nhiều ca chưa điểm danh, ban quản trị phải chọn ca bằng `registration_id`.

## API

| Method | Đường dẫn | Quyền |
| ---- | ---- | ---- |
| POST, GET | `/activities/{id}/attendance-sessions` | Ban quản trị |
| POST | `/attendance-sessions/{id}/close` | Ban quản trị |
| GET | `/attendance-sessions/{id}/roster` | Ban quản trị |
| POST | `/attendance-sessions/{id}/records` | Ban quản trị |
| POST | `/attendance-records/{id}/verify` | Ban quản trị |
| DELETE | `/attendance-records/{id}` | Ban quản trị |
| POST | `/attendance/check-in` | Đã đăng nhập |
| POST | `/registrations/{id}/appeals` | Chủ đăng ký |
| GET | `/activities/{id}/appeals?status=` | Ban quản trị |
| POST | `/appeals/{id}/approve`, `/reject` | Ban quản trị |
| GET | `/hours/mine` | Đã đăng nhập |
| GET | `/hours/mine/stats?from=&to=&bucket=&org=` | Đã đăng nhập |
| GET | `/organizations/{slug}/hours/stats?from=&to=&bucket=` | `attendance.hours` |
| GET | `/organizations/{slug}/hours/export?from=&to=` | `attendance.hours` (CSV) |
| GET | `/activities/{id}/registrations/export` | `activities.registrations` (CSV) |
| GET | `/activities/{id}/hours` | Ban quản trị |
| POST | `/activities/{id}/hour-adjustments` | Ban quản trị |
| GET, PUT | `/organizations/{slug}/hour-rule` | Ban quản trị |

Sau khi hoạt động kết thúc, không sửa được điểm danh nữa. Việc sửa đi qua khiếu nại và điều chỉnh giờ. Mỗi dòng trong `entries` của `/hours/mine` có `organization_name` và `organization_slug`; cả hai là `null` khi dòng giờ không gắn với một tổ chức.

## Kiểm tra dữ liệu

| Trường | Quy tắc | Mã lỗi |
| ---- | ---- | ---- |
| `token` | 20 đến 64 ký tự chữ, số, `_`, `-` | `string_pattern_mismatch` |
| `code` | 6 chữ hoặc số | `string_pattern_mismatch` |
| `token` và `code` | Gửi đúng một trong hai | `checkin_input_required` |
| `token` | Đúng dạng mã xoay vòng ở trên | `string_pattern_mismatch` |
| `minutes` | Từ 5 đến 1440 | `greater_than_equal`, `less_than_equal` |
| `shift_id` | UUIDv7, bắt buộc khi hoạt động có ca | `uuid_invalid`, `shift_required` |
| `reason` | 5 đến 1000 ký tự, được xuống dòng | `string_too_short`, `string_too_long`, `text_invalid` |
| `delta_hours` | Khác 0, từ -1000 đến 1000, tối đa 2 số lẻ | `delta_zero`, `decimal_max_places` |
| `multiplier` | Từ 0.1 đến 10, tối đa 3 số lẻ | `greater_than_equal`, `less_than_equal` |
| `cap_hours` | Lớn hơn 0, tối đa 9999, tối đa 2 số lẻ | `greater_than`, `less_than_equal` |
| `user_id`, `registration_id`, `{id}` | Phải là UUIDv7 | `uuid_invalid` |
| `from`, `to` (query) | Ngày dạng `YYYY-MM-DD`, không nhận timestamp hay datetime | `date_invalid` |
| `from` và `to` | `from` không sau `to` | `range_invalid` |
| `from` và `to` | Tối đa 156 tuần hoặc 36 tháng | `range_too_long` |
| `bucket` | `week` hoặc `month` | `literal_error` |
| `org` (query) | UUIDv7 | `uuid_invalid` |

## Mã lỗi nghiệp vụ

| Mã | HTTP |
| ---- | ---- |
| `checkin_code_invalid`, `attendance_session_not_found`, `record_not_found`, `appeal_not_found`, `hours_not_found` | 404 |
| `not_registered_for_session` | 403 |
| `checkin_session_closed`, `checkin_qr_expired`, `session_already_open`, `already_checked_in` | 409 |
| `attendance_pending_review`, `hours_required`, `hours_would_go_negative` | 409 |
| `appeal_not_allowed`, `appeal_already_pending`, `appeal_not_pending` | 409 |

## Chưa có

Điểm danh ra về, quét mã QR cá nhân bằng `checkin_token`, bảng xếp hạng, và duyệt giờ nhập tay theo hàng đợi chưa làm.
