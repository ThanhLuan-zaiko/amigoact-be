# Hồ sơ tình nguyện viên công khai

Mỗi người dùng có một hồ sơ công khai ở `GET /users/{user_id}`, là nơi các thành viên xem thông tin cơ bản của nhau — ví dụ khi bấm vào tên người bình luận dưới một bài viết. Mã nguồn ở `src/profiles/`.

## Nguyên tắc riêng tư

- **Khách chưa đăng nhập xem được hồ sơ `public`** như thành viên — hồ sơ công khai giống bài viết công khai. Riêng `email` không bao giờ trả cho khách, kể cả khi chủ tài khoản bật opt-in: trang công khai không cần đăng nhập là nơi bot cào địa chỉ thư.
- Hồ sơ **không bao giờ** chứa: số điện thoại, địa chỉ, ngày sinh, lịch sử đăng nhập. Response không có các khóa này — kiểm tra bởi regression test.
- **Email là opt-in riêng và chỉ dành cho thành viên**: mặc định `email` luôn `null`. Người dùng bật `email_visible` (boolean, mặc định `false`) qua `PATCH /account/me` thì **thành viên đã đăng nhập** mới thấy email tài khoản — khách chưa đăng nhập không bao giờ nhận được. Hồ sơ `private` thì email cũng ẩn theo, kể cả khi đang bật.
- Người dùng chọn chế độ hiển thị qua `profile_visibility` trong `PATCH /account/me`:
  - `public` (mặc định): thành viên khác xem được đầy đủ các mục chi tiết.
  - `private`: người khác chỉ thấy họ tên và avatar — vốn đã công khai trong bình luận. Mọi mục chi tiết trả về rỗng/null và `details_visible` là `false`.
- Chủ tài khoản luôn thấy đầy đủ hồ sơ của chính mình (`is_self: true`), kể cả khi đang `private`.

## Nội dung hồ sơ

Khi `details_visible` là `true`:

| Trường | Nguồn |
| --- | --- |
| `bio` | `users.bio`, người dùng tự sửa qua `PATCH /account/me` (nhiều dòng, tối đa 2000 ký tự) |
| `interests` | `users.interests` — sở thích/kỹ năng tự khai, tối đa 15 mục, mỗi mục tối đa 40 ký tự, trùng nhau (không phân biệt hoa thường) bị loại |
| `total_hours` | Tổng giờ tình nguyện đã duyệt trên mọi tổ chức, cộng từ sổ cái `volunteer_hour_ledger` (append-only) |
| `activities_joined` | Số hoạt động khác nhau có giờ đã duyệt trong sổ cái |
| `organizations` | Các tổ chức người này là thành viên `active` (tổ chức chưa xóa), gồm `slug`, `name`, `logo_url`, xếp theo tên |
| `email` | Email tài khoản, chỉ khi chủ tài khoản bật `email_visible`; ngược lại `null` |

`avatar_url` là đường dẫn tương đối `/media/{id}/file`, giống logo tổ chức.

## Lỗi

- `404 user_not_found`: không có người dùng này, hoặc tài khoản không còn `active`.

## Liên quan

- Bình luận bài viết trả `author_id` để frontend dẫn tới `/users/{author_id}` — xem `docs/posts.md`.
- Tài khoản tự quản hồ sơ qua `GET/PATCH /account/me` — xem `docs/authentication.md`.
