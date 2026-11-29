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

Backend luôn kiểm tra quyền trên từng request. Giao diện chỉ dùng `GET /platform/access` để quyết định có hiển thị khu vực quản trị hay không.

## API

Tất cả route nằm dưới `/platform` và cần đăng nhập:

- `GET /platform/access`: quyền và vai trò nền tảng của người đang đăng nhập.
- `GET /platform/stats`: số liệu tổng quan.
- `GET /platform/organizations`: tìm và lọc tổ chức, bao gồm cả tổ chức đình chỉ và đã xóa.
- `GET /platform/organizations/{org_id}`: hồ sơ chi tiết và thông tin pháp lý.
- `PATCH /platform/organizations/{org_id}/verification`: đặt `legal_status` thành `none`, `pending` hoặc `verified`.
- `POST /platform/organizations/{org_id}/suspend` và `/unsuspend`: đình chỉ hoặc khôi phục.
- `POST /platform/organizations/{org_id}/hide` và `/unhide`: ẩn hoặc hiện lại trong danh mục công khai.
- `GET /platform/admins`, `POST /platform/admins`, `DELETE /platform/admins/{user_id}`: quản lý vai trò nền tảng.
- `GET /platform/audit-logs`: nhật ký kiểm soát, lọc theo hành động, tổ chức và người thực hiện.
- `GET /platform/audit-logs/summary?days=N` (1–90, mặc định 30): tổng hợp trong N ngày UTC gần nhất — tổng số thao tác, số người thực hiện, top 8 hành động theo số lần, và chuỗi theo ngày đủ N mốc (ngày không có thao tác vẫn xuất hiện với 0). Cùng quyền `platform.audit.read`.

Thu hồi vai trò `platform_admin` cuối cùng bị chặn với `platform_last_admin` khi không còn lá chắn nào: không còn grant `platform_admin` nào khác còn hạn của một tài khoản active, và không có quản trị viên bootstrap **hiệu dụng** — tức email nằm trong `PLATFORM_ADMIN_EMAILS` nhưng tài khoản phải đã đăng ký, đã xác minh email và còn active. Một email chỉ mới ghi trong `.env` mà chưa ai đăng ký hay chưa xác minh không được tính là lá chắn. Nếu chính người bị thu hồi là quản trị viên bootstrap hiệu dụng thì thao tác vẫn được cho phép, vì họ giữ nguyên quyền qua `.env`.

## Quy tắc kiểm duyệt

- Chỉ quản trị nền tảng thay đổi được `legal_status`; chủ tổ chức vẫn không tự đặt trạng thái này.
- Xác minh (`verified`) cần ít nhất tên pháp lý và một trong hai mã định danh: mã số thuế hoặc số giấy phép. Ràng buộc `organizations_tax_code_verified_uq` vẫn ngăn hai tổ chức verified cùng một mã số thuế.
- Đình chỉ đặt `organizations.status = 'suspended'`. Như trước, các truy vấn public và membership loader coi tổ chức như không tồn tại. Backend thu hồi các topic realtime của thành viên.
- Ẩn nền tảng dùng `organizations.platform_hidden`. Chủ tổ chức không nhìn thấy hay sửa cờ này; danh mục công khai loại tổ chức bị ẩn ngay cả khi chủ sở hữu bật `listed_publicly`.
- Các hành động trên tổ chức đã xóa mềm bị từ chối với `organization_deleted`.
- Đình chỉ và ẩn yêu cầu lý do tối thiểu 5 ký tự. Khôi phục, hiện lại và thay đổi xác minh nhận ghi chú không bắt buộc.

Chủ tổ chức nhận thông báo trong app và email cho xác minh, từ chối/thu hồi xác minh, đình chỉ/khôi phục và ẩn/hiện lại.

## Audit log

Mỗi hành động quản trị thành công ghi một dòng append-only vào `access_audit_logs` với actor, action, tổ chức, resource, IP và metadata JSON (trạng thái trước/sau hoặc lý do). Bảng cố ý không có foreign key để dữ liệu kiểm toán không bị xóa theo người dùng hoặc tổ chức.

Hiện tại nhật ký ghi các hành động thành công. Các lần bị từ chối quyền không được ghi; nếu cần điều tra brute-force quyền quản trị, cần bổ sung middleware riêng và quyết định rõ metadata không chứa dữ liệu nhạy cảm.

## Mã lỗi mới

- `platform_forbidden`
- `platform_role_not_found`
- `platform_role_already_granted`
- `platform_admin_not_found`
- `platform_cannot_revoke_self`
- `platform_last_admin`
- `organization_deleted`
- `verification_state_unchanged`
- `legal_details_incomplete`
- `tax_code_verified_elsewhere`
- `organization_already_suspended`
- `organization_not_suspended`
- `organization_already_hidden`
- `organization_not_hidden`
