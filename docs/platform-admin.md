# Quản trị nền tảng

Tài liệu này mô tả trung tâm quản trị dành cho đội vận hành AmigoACT. Đây không phải quyền quản trị trong một tổ chức: vai trò tổ chức vẫn nằm ở `user_roles`, còn quyền nền tảng nằm ở `platform_user_roles` và các vai trò hệ thống có `roles.org_id IS NULL`.

## Quản trị viên đầu tiên

Biến `PLATFORM_ADMIN_EMAILS` trong `.env` nhận một hoặc nhiều email, cách nhau bằng dấu phẩy. Một tài khoản có email trùng danh sách này nhận toàn bộ quyền nền tảng **sau khi email của tài khoản đã được xác minh**. Quyền này không lưu thành một dòng database, nên gỡ email khỏi biến môi trường sẽ thu hồi quyền bootstrap ở lần đọc cấu hình tiếp theo. Quản trị viên bootstrap có thể cấp quyền database cho người khác để quyền không phụ thuộc vào `.env`.

Ví dụ:

```dotenv
PLATFORM_ADMIN_EMAILS=
PLATFORM_ADMIN_PASSWORD=
PLATFORM_ADMIN_FULL_NAME=
```

Không ghi email hoặc mật khẩu thật vào `.env.example`; người triển khai tự điền trong `.env` riêng. `PLATFORM_ADMIN_PASSWORD` chỉ dùng cho script provisioning một lần và nên xóa sau khi tạo tài khoản.

## Script tạo tài khoản quản trị

Script `scripts/create_platform_admin.py` tạo hoặc sửa tài khoản root một cách idempotent:

- email mặc định là mục đầu tiên của `PLATFORM_ADMIN_EMAILS`, hoặc một email trong danh sách khi truyền `--email`;
- nếu tài khoản chưa tồn tại, script tạo tài khoản cá nhân, hash mật khẩu bằng Argon2id và đánh dấu email đã xác minh;
- nếu tài khoản đã tồn tại, script chỉ bảo đảm email đã xác minh và vai trò `platform_admin` còn hiệu lực; nó không đổi mật khẩu trừ khi có `--reset-password`;
- script gán cả vai trò `platform_admin` trong database, nên quyền vẫn xuất hiện trong danh sách quản trị viên và không phụ thuộc hoàn toàn vào bootstrap `.env`;
- script từ chối nếu email không nằm trong `PLATFORM_ADMIN_EMAILS` hoặc tài khoản trùng email đang không active.

Chạy dry run trước:

```bash
uv run python scripts/create_platform_admin.py
```

Ghi thay đổi:

```bash
uv run python scripts/create_platform_admin.py --apply
```

Chọn một email khác trong danh sách:

```bash
uv run python scripts/create_platform_admin.py --email second@example.com --apply
```

Đặt lại mật khẩu của tài khoản đã tồn tại:

```bash
uv run python scripts/create_platform_admin.py --apply --reset-password
```

Script không in mật khẩu. Sau khi provisioning xong, hãy xóa `PLATFORM_ADMIN_PASSWORD` khỏi `.env`.

## Vai trò và quyền

Có hai vai trò hệ thống cố định:

- `platform_admin`: toàn bộ quyền nền tảng.
- `platform_moderator`: đọc và kiểm duyệt tổ chức, đọc nhật ký, nhưng không quản lý quản trị viên.

Các quyền đều ở module `platform`:

- `platform.organizations.read`
- `platform.organizations.verify`
- `platform.organizations.suspend`
- `platform.organizations.hide`
- `platform.admins.read`
- `platform.admins.manage`
- `platform.audit.read`
- `platform.users.read`: tìm tài khoản, xem tổ chức họ tham gia
- `platform.users.suspend`: khóa và mở khóa tài khoản (chỉ `platform_admin`)
- `platform.reports.read`, `platform.reports.manage`: xem và xử lý báo cáo vi phạm
- `platform.system.read`: xem tình trạng hệ thống (chỉ `platform_admin`)

Kiểm duyệt viên có thêm `platform.users.read`, `platform.reports.read` và `platform.reports.manage`.

Backend luôn kiểm tra quyền trên từng request. Giao diện chỉ dùng `GET /platform/access` để quyết định có hiển thị khu vực quản trị hay không.

## API

Tất cả route nằm dưới `/platform` và cần đăng nhập:

- `GET /platform/access`: quyền và vai trò nền tảng của người đang đăng nhập.
- `GET /platform/stats`: số liệu tổng quan, gồm `users_suspended` và `reports_open`.
- `GET /platform/stats/trends?days=N` (1–90, mặc định 30): số người dùng, tổ chức, hoạt động mới trong N ngày gần nhất (`current`) và N ngày trước đó (`previous`), chuỗi theo ngày đủ N mốc, và `oldest_pending_at` (ngày tạo của tổ chức chờ xác minh lâu nhất). Ngày tính theo giờ Việt Nam như số liệu giờ tình nguyện. `organizations_hidden` chỉ đếm tổ chức bị nền tảng ẩn; `organizations_unlisted` đếm tổ chức do chủ sở hữu tự tắt hiển thị.
- `GET /platform/organizations`: tìm và lọc tổ chức, bao gồm cả tổ chức đình chỉ và đã xóa. `visibility` nhận `all`, `public`, `hidden` (nền tảng ẩn, `platform_hidden`) và `unlisted` (chủ tổ chức tự tắt `listed_publicly`, nền tảng không ẩn). Từ khóa `q` so khớp nguyên văn: `%` và `_` không phải ký tự đại diện. Số thành viên và số hoạt động của cả trang được đếm trong hai truy vấn gộp.
  Thêm các tham số: `org_type`, `created_from` và `created_to` (ngày `YYYY-MM-DD` theo giờ Việt Nam, gồm cả hai đầu; `created_from` sau `created_to` trả 422 `date_range_invalid`), `sort` (`created_at`, `name`, `member_count`, `activity_count`, `verified_at`) và `dir` (`asc`, `desc`).
- `GET /platform/organizations/export`: cùng bộ lọc, trả CSV (tối đa 5000 dòng). Xem phần Xuất dữ liệu.
- `POST /platform/organizations/bulk`: một thao tác trên nhiều tổ chức. Xem phần Thao tác hàng loạt.
- `GET /platform/organizations/{org_id}`: hồ sơ chi tiết và thông tin pháp lý, kèm `verified_by_name`, `legal_checklist` (`legal_name`, `identifier`, `representative`, `tax_code_free`, `ready`: cùng luật với `set_verification`) và `open_reports` (báo cáo đang mở về tổ chức hoặc bài viết của nó).
- `PATCH /platform/organizations/{org_id}/verification`: đặt `legal_status` thành `none`, `pending` hoặc `verified`.
- `POST /platform/organizations/{org_id}/suspend` và `/unsuspend`: đình chỉ hoặc khôi phục.
- `POST /platform/organizations/{org_id}/hide` và `/unhide`: ẩn hoặc hiện lại trong danh mục công khai.
- `GET /platform/admins`, `POST /platform/admins`, `PATCH /platform/admins/{user_id}`, `DELETE /platform/admins/{user_id}`: quản lý vai trò nền tảng. `DELETE` bắt buộc `{"reason": "..."}` (5–1000 ký tự), lưu vào nhật ký (`metadata.reason`); người bị thu hồi (trừ quản trị viên bootstrap) nhận `platform.revoked` kèm lý do trên `user:<id>`, trang `/platform` đang mở hiện lý do rồi về trang chủ.
  - `POST` chỉ cấp cho tài khoản active **đã xác minh email** (`platform_email_unverified`), giống điều kiện của quản trị viên bootstrap. Nhận `expires_at` không bắt buộc (có múi giờ): phải ở tương lai (`expires_at_past`) và không quá 366 ngày (`expires_at_too_far`). Grant đã hết hạn của cùng vai trò được thay thế, nên cấp lại sau khi hết hạn không vướng khóa chính.
  - Danh sách trả thêm `last_login_at`. Đổi vai trò giữ nguyên ngày hết hạn sớm nhất của các grant cũ.
  - `PATCH` với `{"role": ...}` thay mọi grant còn hạn của người đó bằng một grant vai trò mới. Không tự đổi vai trò của mình (`platform_cannot_change_self`), đổi sang đúng vai trò đang có trả `platform_role_unchanged`. Hạ một `platform_admin` xuống kiểm duyệt viên chịu cùng lá chắn `platform_last_admin` như thu hồi. Ghi `platform.admin.role_change` với metadata `from`, `to`, `email`.
  - `DELETE` xóa **mọi** grant nền tảng còn hạn của người đó và ghi metadata `roles`, `email`.
  - Cấp, đổi và thu hồi đều lấy khóa `pg_advisory_xact_lock` trước khi kiểm tra, nên hai quản trị viên thu hồi hoặc hạ cấp lẫn nhau cùng lúc không thể cùng vượt qua lá chắn quản trị viên cuối cùng.
  - Danh sách chỉ hiện quản trị viên bootstrap có tài khoản active.
- `GET /platform/audit-logs/export`: cùng bộ lọc, trả CSV.
- `GET /platform/audit-logs`: nhật ký kiểm soát, lọc theo hành động, kết quả (`result`: `allowed` hoặc `denied`), tổ chức, người thực hiện và khoảng thời gian `since` (gồm) / `until` (không gồm), dạng ISO 8601; thời điểm không có múi giờ được hiểu là UTC. Với dòng có `resource_type = user`, phản hồi kèm `target_name` và `target_email` của người bị tác động.
- `GET /platform/audit-logs/summary?days=N` (1–90, mặc định 30): tổng hợp trong N ngày UTC gần nhất — tổng số thao tác, số người thực hiện, top 8 hành động theo số lần, và chuỗi theo ngày đủ N mốc (ngày không có thao tác vẫn xuất hiện với 0), và `action_types` là số loại hành động khác nhau (không bị giới hạn 8). Nhận thêm `org_id` và `actor_id` để tổng hợp theo cùng bộ lọc với danh sách. Cùng quyền `platform.audit.read`.

- `GET /platform/users` (`platform.users.read`): tìm theo họ tên, email hoặc đúng số điện thoại; lọc `state` (`all`, `active`, `suspended`, `deleted`); sắp xếp `sort` (`created_at`, `name`, `last_login_at`) và `dir`.
- `GET /platform/users/{user_id}`: hồ sơ, số phiên đăng nhập còn hiệu lực, số báo cáo đã gửi và các tổ chức người đó sở hữu hoặc tham gia.
- `POST /platform/users/{user_id}/suspend` (`platform.users.suspend`, lý do tối thiểu 5 ký tự) và `/unsuspend` (ghi chú không bắt buộc). Xem phần Khóa tài khoản.
- `GET /platform/reports` (`platform.reports.read`): hàng đợi báo cáo, lọc `state` (mặc định `open`, cũ nhất trước; trạng thái khác mới nhất trước), `target_type`, `org_id`.
- `POST /platform/reports/{report_id}/resolve` và `/dismiss` (`platform.reports.manage`, ghi chú không bắt buộc). `resolve` nhận thêm `action` để xử lý nội dung ngay trong hàng đợi. Xem phần Báo cáo vi phạm.
- `GET /platform/system` (`platform.system.read`): độ trễ và dung lượng database, phiên bản PostgreSQL, số phiên hoạt động 24 giờ qua, số socket realtime của tiến trình này, SMTP đã cấu hình chưa, phiên bản ứng dụng và Python, thời điểm khởi động.
- `GET /platform/search?q=` (1–100 ký tự, để giao diện tìm ngay từ ký tự đầu tiên; `platform.organizations.read`): tối đa 6 tổ chức theo tên hoặc đường dẫn, và tối đa 6 tài khoản nếu người xem có `platform.users.read`.

Ngoài `/platform`, mọi người đăng nhập đều gọi được `POST /reports` để báo cáo vi phạm.

Thu hồi vai trò `platform_admin` cuối cùng bị chặn với `platform_last_admin` khi không còn lá chắn nào: không còn grant `platform_admin` nào khác còn hạn của một tài khoản active, và không có quản trị viên bootstrap **hiệu dụng** — tức email nằm trong `PLATFORM_ADMIN_EMAILS` nhưng tài khoản phải đã đăng ký, đã xác minh email và còn active. Một email chỉ mới ghi trong `.env` mà chưa ai đăng ký hay chưa xác minh không được tính là lá chắn. Nếu chính người bị thu hồi là quản trị viên bootstrap hiệu dụng thì thao tác vẫn được cho phép, vì họ giữ nguyên quyền qua `.env`.

## Quy tắc kiểm duyệt

- Hàng chờ xác minh đến từ chủ tổ chức: họ gửi yêu cầu (`none` → `pending`) hoặc tổ chức đã xác minh tự quay về `pending` khi chủ đổi tên pháp lý, mã số thuế hoặc số giấy phép. Xem [organizations.md](organizations.md).

- Chỉ quản trị nền tảng thay đổi được `legal_status`; chủ tổ chức vẫn không tự đặt trạng thái này.
- Xác minh (`verified`) cần ít nhất tên pháp lý và một trong hai mã định danh: mã số thuế hoặc số giấy phép. Ràng buộc `organizations_tax_code_verified_uq` vẫn ngăn hai tổ chức verified cùng một mã số thuế; vi phạm trả 409 `tax_code_verified_elsewhere` và không đổi gì.
- Đình chỉ đặt `organizations.status = 'suspended'`. Như trước, các truy vấn public và membership loader coi tổ chức như không tồn tại. Backend thu hồi các topic realtime của thành viên. Ngay trước khi thu hồi, mỗi thành viên đang hoạt động và chủ tổ chức nhận `{"type": "organization.suspended", "org_id", "slug", "name", "reason"}` trên `user:<id>` của mình (cả khi đình chỉ hàng loạt); ai đang mở trang của tổ chức đó thấy lý do trong 5 giây rồi được đưa ra ngoài. Hiện lại và khôi phục không gửi gì.
- Ẩn nền tảng dùng `organizations.platform_hidden`. Chủ tổ chức không nhìn thấy hay sửa cờ này; danh mục công khai loại tổ chức bị ẩn ngay cả khi chủ sở hữu bật `listed_publicly`. Khi ẩn, thành viên và chủ tổ chức nhận `organization.hidden` (cùng các trường như `organization.suspended`) trên `user:<id>`; ai đang mở trang của tổ chức thấy lý do trong 5 giây rồi hộp thoại tự đóng, họ vẫn ở lại vì trang vẫn mở được. Topic của tổ chức không bị cắt.
- Các hành động trên tổ chức đã xóa mềm bị từ chối với `organization_deleted`.
- Đình chỉ và ẩn yêu cầu lý do tối thiểu 5 ký tự. Khôi phục, hiện lại và thay đổi xác minh nhận ghi chú không bắt buộc.

Chủ tổ chức nhận thông báo trong app và email cho xác minh, từ chối/thu hồi xác minh, đình chỉ/khôi phục và ẩn/hiện lại.

## Khóa tài khoản

- Không tự khóa mình (`platform_cannot_suspend_self`). Không khóa người đang có quyền nền tảng (`platform_user_protected`): thu hồi vai trò trước. Tài khoản đã xóa trả `user_deleted`; khóa lại trả `user_already_suspended`, mở khóa tài khoản không bị khóa trả `user_not_suspended`.
- Khóa đặt `users.status = 'suspended'`, thu hồi mọi phiên đăng nhập và cắt các topic realtime của người đó. Ngay trước khi cắt, socket đang mở của người đó nhận `{"type": "account.suspended", "reason": "<lý do>"}` trên `user:<id>`; app hiện lý do trong 5 giây rồi đăng xuất. Request tiếp theo với token cũ nhận `account_disabled` hoặc `session_revoked`. Tổ chức họ sở hữu không bị đình chỉ theo; đình chỉ tổ chức là thao tác riêng.

## Báo cáo vi phạm

- `POST /reports` nhận `target_type` (`organization`, `post`, `comment` hoặc `user` cho hồ sơ người dùng), `target_id`, `reason` (`spam`, `scam`, `harassment`, `inappropriate`, `misinformation`, `other`) và `details` không bắt buộc (tối đa 1000 ký tự).
- Đối tượng phải còn hiển thị với người báo cáo: tổ chức đang vận hành; bài viết đã đăng, chưa xóa, chưa bị ẩn, và bài chỉ dành cho thành viên thì người báo cáo phải là thành viên; bình luận chưa xóa và nằm dưới một bài viết như vậy; hồ sơ của tài khoản active và công khai. Không thấy thì trả 404 `report_target_not_found`, giống như không tồn tại.
- Không báo cáo tổ chức hay bài viết của chính mình (`report_own_content`). Mỗi người chỉ có một báo cáo đang mở cho mỗi đối tượng (`report_already_open`). Tối đa 10 báo cáo mỗi giờ.
- Xử lý một báo cáo (`resolved` hoặc `dismissed`) đóng luôn mọi báo cáo đang mở khác về cùng đối tượng; phản hồi trả `closed`, `action` và `notified`. Báo cáo đã xử lý trả `report_already_handled`.
- `resolve` nhận `action` (mặc định `none`: chỉ đóng báo cáo, dùng khi đã xử lý ở trang khác). Mỗi biện pháp chỉ hợp với một loại đối tượng và cần quyền tương ứng:

  | `action` | Đối tượng | Quyền | Làm gì |
  | --- | --- | --- | --- |
  | `hide_organization` | tổ chức | `platform.organizations.hide` | Như `POST /platform/organizations/{id}/hide` |
  | `suspend_organization` | tổ chức | `platform.organizations.suspend` | Như `POST /platform/organizations/{id}/suspend` |
  | `hide_post` | bài viết | `platform.reports.manage` | Ẩn bài khỏi bảng tin như quản trị viên tổ chức (bỏ ghim, phát `post.hidden` kèm lý do). Bài đã ẩn thì giữ nguyên |
  | `delete_comment` | bình luận | `platform.reports.manage` | Xóa mềm như quản trị viên tổ chức. Bình luận đã xóa thì giữ nguyên |
  | `suspend_user` | hồ sơ | `platform.users.suspend` | Như `POST /platform/users/{id}/suspend` |

  Biện pháp khác `none` cần `note` từ 5 ký tự: đây là lý do chủ nội dung đọc. Sai loại đối tượng trả 422 `report_action_invalid` (trường `action`), thiếu hoặc ngắn trả 422 `missing` / `string_too_short` (trường `note`), thiếu quyền trả 403 `platform_forbidden`. Đối tượng không còn trả 409 `report_target_gone`; lỗi của chính thao tác (ví dụ `organization_already_hidden`, `user_already_suspended`, `platform_user_protected`) trả nguyên mã. Báo cáo, biện pháp và thông báo cùng một giao dịch: thao tác lỗi thì báo cáo vẫn mở và không ai nhận thông báo.
- Biện pháp được lưu ở `content_reports.action` của mọi báo cáo được đóng, trả về trong hàng đợi và ghi vào nhật ký (`metadata.action`). Thao tác trên tổ chức hoặc tài khoản còn ghi dòng nhật ký riêng của nó.
- Mỗi người đã gửi một trong các báo cáo được đóng nhận một thông báo `report_handled` (xem `docs/notifications.md`) với kết quả `resolved` hoặc `dismissed`. Thông báo không kèm ghi chú hay biện pháp.
- Báo cáo lưu chủ nội dung (`target_owner_id`: chủ tổ chức, tác giả bài hoặc bình luận, chủ hồ sơ). Hàng đợi trả `target_owner_id`, `target_owner_name` và `owner_violations`: số nội dung của người đó đã bị xác nhận vi phạm (báo cáo `resolved`, mỗi nội dung tính một lần). Báo cáo cũ được điền chủ nội dung khi chạy lại `schema.sql`.
- Hàng đợi trả `context_id`: với bình luận là bài viết chứa nó, để giao diện mở đúng chỗ. Báo cáo bình luận mang `org_id` của bài viết, nên được tính vào `open_reports` của tổ chức; báo cáo hồ sơ không gắn tổ chức. Lọc `target_type` nhận thêm `comment` và `user`.
- Các loại đối tượng nằm trong ràng buộc có tên `content_reports_target_type_check`; `schema.sql` xóa và tạo lại nó, nên database cũ cũng nhận loại mới.

## Thao tác hàng loạt

- `POST /platform/organizations/bulk` nhận `action` (`verify`, `reject`, `suspend`, `unsuspend`, `hide`, `unhide`), `org_ids` (1 đến 50, trùng thì bỏ) và `reason`.
- Người gọi phải có quyền ứng với thao tác, như route đơn lẻ. `suspend` và `hide` cần lý do tối thiểu 5 ký tự (422 `string_too_short`, không đổi gì); thao tác khác coi `reason` là ghi chú.
- Mỗi tổ chức đi qua đúng hàm của thao tác đơn lẻ, trong giao dịch riêng, với dòng nhật ký, thông báo và email riêng. Tổ chức nào lỗi thì ghi mã lỗi và làm tiếp tổ chức sau. `reject` chỉ áp cho tổ chức đang chờ xác minh (`verification_not_requested` nếu không).
- Phản hồi có `results` (mỗi tổ chức một dòng `org_id`, `ok`, `code`), `succeeded`, `failed`. Một dòng nhật ký tổng `platform.organization.bulk` ghi thao tác, số yêu cầu, số thành công và lý do.

## Nhắc trước khi hết hạn quyền

- Khi người có grant hết hạn trong vòng 3 ngày gọi `GET /platform/access` (mọi trang và màn hình quản trị đều gọi), backend gửi thông báo `platform_role_expiring` (`role`, `expires_at`, `days`). Backend không có tác vụ định kỳ, nên đây là lúc sớm nhất chắc chắn người đó đang dùng app.
- Mỗi grant chỉ nhắc một lần: dòng nhật ký `platform.admin.expiry_reminder` mang `expires_at` đánh dấu đã nhắc, kể cả khi người đó tắt thông báo trong app, nên email không lặp lại. Cấp lại hay đổi hạn thì `expires_at` mới được nhắc lại.

## Xuất dữ liệu

- CSV có BOM UTF-8 để Excel đọc đúng tiếng Việt, dòng kết thúc bằng CRLF, tối đa 5000 dòng.
- Tiêu đề cột là mã tiếng Anh cố định (`name`, `slug`, `org_type`, …); giao diện dịch sang tiếng Việt.
- Ô bắt đầu bằng `=`, `+`, `-`, `@`, tab hoặc CR được thêm dấu `'` ở đầu để bảng tính không chạy như công thức.
- Mỗi lần xuất ghi `platform.export` vào nhật ký với `kind` và `rows`.

## Realtime

Mọi thao tác kiểm duyệt, cấp/đổi/thu hồi vai trò, khóa/mở khóa tài khoản, báo cáo mới, xử lý báo cáo và yêu cầu xác minh của chủ tổ chức đều phát `platform.changed` trên topic `platform:` (xem `docs/realtime.md`), để các trang quản trị đang mở tải lại.

## Audit log

Mỗi hành động quản trị thành công ghi một dòng append-only vào `access_audit_logs` với actor, action, tổ chức, resource, IP và metadata JSON (trạng thái trước/sau hoặc lý do). Bảng cố ý không có foreign key để dữ liệu kiểm toán không bị xóa theo người dùng hoặc tổ chức.

Lần bị từ chối quyền (`platform_forbidden`) cũng được ghi, với `action = platform.access.denied`, `result = denied` và metadata chỉ có mã quyền bị thiếu. Mỗi người và mỗi quyền chỉ ghi một dòng trong 10 phút, để một trang thử lại liên tục không làm phình nhật ký. Dòng này được commit riêng trước khi request trả 403.

## Mã lỗi mới

- `platform_forbidden`
- `platform_role_not_found`
- `platform_role_already_granted`
- `platform_admin_not_found`
- `platform_cannot_revoke_self`
- `platform_cannot_change_self`
- `platform_role_unchanged`
- `platform_email_unverified`
- `platform_last_admin`
- `organization_deleted`
- `verification_state_unchanged`
- `legal_details_incomplete`
- `tax_code_verified_elsewhere`
- `organization_already_suspended`
- `organization_not_suspended`
- `organization_already_hidden`
- `organization_not_hidden`
- `organization_already_verified`
- `verification_already_requested`
- `verification_not_requested`
- `expires_at_past`, `expires_at_too_far` (lỗi kiểm tra trường `expires_at`)
- `date_range_invalid` (lỗi kiểm tra tham số `created_to`)
- `user_not_found`, `user_deleted`, `user_already_suspended`, `user_not_suspended`
- `platform_cannot_suspend_self`, `platform_user_protected`
- `report_target_not_found`, `report_own_content`, `report_already_open`, `report_not_found`, `report_already_handled`, `report_target_gone`
- `report_action_invalid` (lỗi kiểm tra trường `action`)
