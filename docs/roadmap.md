# Lộ trình phát triển

Tài liệu này ghi kế hoạch theo giai đoạn của toàn bộ AmigoACT, gồm backend và frontend. Hai repo giữ cùng một bản, nên khi đổi lộ trình hãy cập nhật cả hai file `docs/roadmap.md`.

## Mục tiêu sản phẩm

AmigoACT giúp các tổ chức quản lý hoạt động tình nguyện và ghi nhận đóng góp của người tham gia. Vòng giá trị cốt lõi là:

**Tổ chức đăng hoạt động → tình nguyện viên đăng ký → điểm danh → cộng giờ → cấp chứng nhận.**

Tính năng nào không nằm trên vòng này thì làm sau. Mỗi giai đoạn làm trọn cả backend lẫn frontend, để có thứ dùng được thật.

## Quyết định sản phẩm

| Câu hỏi | Quyết định |
| ---- | ---- |
| Ai được tạo tổ chức? | Mọi người dùng đã đăng nhập, và trở thành chủ sở hữu. Không cần duyệt |
| Tình nguyện viên là ai? | Bất kỳ ai cùng chí hướng, không bắt buộc là sinh viên |
| Đăng ký hoạt động có cần vào tổ chức không? | Không |
| Điểm danh bằng cách nào? | Quét QR (tính ngay), hoặc nhập mã (chờ ban quản trị duyệt) |
| Khóa chính | UUIDv7 ở mọi bảng |
| Kiểm tra dữ liệu | Chi tiết theo từng trường, mỗi lỗi có mã cố định để dịch sang tiếng Việt |
| Giao diện | Phẳng, một màu nhấn teal, không đổ bóng và không nền tô khác màu, ưu tiên icon thay cho chữ |

## Tổng quan

| Giai đoạn | Nội dung | Trạng thái |
| ---- | ---- | ---- |
| Nền tảng | Tài khoản, phiên đăng nhập, CI | Xong |
| 1 | Tổ chức và thành viên | Xong |
| 2 | Hoạt động và đăng ký | Xong |
| 3 | Điểm danh và giờ tình nguyện | Xong |
| 4 | Chứng nhận và thông báo | Xong |
| 5 | Bảng tin, tải tệp, rồi chat | Xong, còn vài việc nhỏ |
| 6 | Báo cáo, đánh giá, quản trị nền tảng | Đang làm: quản trị nền tảng và xuất CSV xong |

Ứng dụng di động (`amigoact-mobile`) đã có bản cho cả 50 màn hình của web, đi qua gateway; xem `amigoact-mobile/docs/web-parity.md`.

## Đối chiếu với đề bài

| Yêu cầu | Ở đâu |
| ---- | ---- |
| Mô hình hóa quan hệ nhiều – nhiều Sinh viên – Hoạt động bằng ORM | Bảng nối `registrations` ánh xạ thành association object `Registration` (SQLAlchemy 2), với `User.registrations`, `Activity.registrations`, proxy `User.activities` và `Activity.participants`. Xem mục "Mô hình ORM" trong `amigoact-be/docs/activities.md` |
| Đăng ký sự kiện | Giai đoạn 2: ca, sức chứa, danh sách chờ, duyệt, lịch sử trạng thái, khóa dòng |
| Điểm danh bằng mã QR | Giai đoạn 3: QR theo phiên (tính ngay), mã nhập tay (chờ duyệt), máy quét QR trên di động, nhật ký mọi lần quét |
| Xuất chứng nhận PDF | Giai đoạn 4 và 5: PDF dựng từ mẫu bằng ReportLab, số serial, trang xác minh công khai |
| Quản lý giờ tình nguyện tích lũy | Giai đoạn 3: sổ giờ chỉ thêm, điều chỉnh có lý do, hệ số và giới hạn mỗi kỳ, dashboard cá nhân |
| Báo cáo thống kê | Giai đoạn 3 và 6: thống kê giờ của tổ chức và cá nhân, xuất CSV người đăng ký và giờ, thống kê và xu hướng toàn nền tảng |

## Đã xong

### Nền tảng

Đăng ký, đăng nhập, refresh token xoay vòng, quản lý phiên, đổi và đặt lại mật khẩu, xác minh email, hồ sơ cá nhân. Chi tiết trong `docs/authentication.md`.

### Giai đoạn 1: tổ chức và thành viên

- Tạo và sửa hồ sơ tổ chức, danh bạ có tìm kiếm.
- Tham gia ngay với tổ chức mở, gửi yêu cầu với tổ chức cần duyệt. Bị từ chối thì chờ 7 ngày mới gửi lại được.
- Vai trò tùy biến kiểu Discord với quyền chi tiết "module.action"; chủ sở hữu có mọi quyền. Chi tiết trong `docs/roles.md`.
- Lớp kiểm tra dữ liệu dùng chung trong `src/validation.py` và kiểu `Uuid7` cho ID trên đường dẫn.
- Chi tiết trong `docs/organizations.md`.

Đã thêm sau: xóa mềm, thùng rác và xóa vĩnh viễn tổ chức, logo, ảnh bìa và bộ sưu tập ảnh.

Còn lại: chuyển quyền sở hữu, mời thành viên, câu hỏi khi xin tham gia.

### Giai đoạn 2: hoạt động và đăng ký

- Vòng đời hoạt động: bản nháp, đăng, kết thúc, hủy.
- Ca với số chỗ riêng, chặn đăng ký hai ca trùng giờ.
- Sức chứa, danh sách chờ tự chuyển lên, duyệt hoặc từ chối, lịch sử mọi lần đổi trạng thái.
- Khóa dòng để hai người không thể cùng lấy chỗ cuối.
- Chi tiết trong `docs/activities.md`.

Đã thêm sau: thẻ, ảnh bìa, tìm kiếm hoạt động, thùng rác cho bản nháp.

Còn lại: danh mục, câu hỏi khi đăng ký.

### Giai đoạn 3: điểm danh và giờ tình nguyện

- Phiên điểm danh theo ca hoặc cả hoạt động, có mã QR và mã nhập tay.
- Ban quản trị xác nhận mã nhập tay hoặc điểm danh hộ. Mọi lần thử đều được ghi lại.
- Sổ giờ chỉ thêm, không sửa. Ghi giờ khi kết thúc hoạt động, có điều chỉnh kèm lý do.
- Quy tắc tính giờ của tổ chức: hệ số và giới hạn mỗi kỳ.
- Khiếu nại điểm danh.
- Chi tiết trong `docs/attendance.md`.

Đã thêm sau: thống kê giờ của cá nhân và của tổ chức theo tuần hoặc tháng; khóa theo cặp tổ chức và người để hai hoạt động kết thúc cùng lúc không vượt giới hạn giờ của kỳ.

Còn lại: điểm danh ra về, quét QR cá nhân bằng `checkin_token`, bảng xếp hạng, nhập giờ thủ công ngoài hoạt động.

## Giai đoạn 4: chứng nhận và thông báo

Đây là bước cuối của vòng giá trị cốt lõi.

### Chứng nhận

Bảng: `certificates`, `certificate_revocations`, `certificate_templates`.

- Khi hoạt động kết thúc, ban quản trị cấp chứng nhận cho những người có đăng ký `attended`. Mỗi người có một chứng nhận cho mỗi hoạt động, theo ràng buộc của schema.
- Mỗi chứng nhận có một số serial duy nhất, không đoán được.
- Trang xác minh công khai theo serial, không cần đăng nhập. Trang chỉ hiện tên người nhận, hoạt động, tổ chức, số giờ, ngày cấp và trạng thái.
- Thu hồi cần lý do và được ghi vào `certificate_revocations`. Chứng nhận đã thu hồi vẫn tra được và hiện rõ trạng thái.
- Tình nguyện viên xem danh sách chứng nhận của mình và in từ trình duyệt ra PDF.
- Mẫu chứng nhận tùy biến và lưu file PDF cần phần tải tệp, nên để sang giai đoạn 5.

### Thông báo

Bảng: `notifications`, `notification_preferences`.

- Thông báo trong ứng dụng, có chuông trên header, số chưa đọc và trang danh sách.
- Các sự kiện cần báo: đăng ký được duyệt hoặc từ chối, được chuyển lên từ danh sách chờ, hoạt động bị hủy, yêu cầu vào tổ chức được duyệt hoặc từ chối, giờ được ghi, khiếu nại được xử lý, chứng nhận được cấp hoặc thu hồi.
- Thông báo gửi email qua `Mailer` đã có, nếu người dùng bật.
- Người dùng tắt được từng loại và từng kênh trong trang tài khoản.
- Thông báo được ghi cùng giao dịch với sự kiện, nên sự kiện thất bại thì không có thông báo. Email gửi sau khi giao dịch thành công.

### Hoàn thành khi

- Người có mặt nhận được chứng nhận, và ai có đường link đều xác minh được.
- Mỗi sự kiện trên đều tạo thông báo cho đúng người, và chuông hiện đúng số chưa đọc.
- Có đủ test unit, integration và regression cho mọi endpoint mới.

### Trạng thái

- Backend xong: cấp, thu hồi, hoàn tác thu hồi, trang xác minh công khai, chứng nhận của tôi, thông báo trong ứng dụng, tùy chọn theo kênh và theo loại, gửi email. Chi tiết trong `docs/certificates.md` và `docs/notifications.md`.
- Giao diện chứng nhận xong: cấp, thu hồi và hoàn tác ở trang hoạt động, chứng nhận của tôi (`/certificates`), trang xác minh công khai (`/certificates/verify/[serial]`) và nút in từ trình duyệt. Chi tiết trong `amigoact-fe/docs/certificates.md`.
- Giao diện thông báo xong: chuông trên header, trang `/notifications` (lịch sử, lọc chưa đọc, đánh dấu đã đọc, cập nhật trực tiếp) và cài đặt tại `/account/notifications`. Chi tiết trong `amigoact-fe/docs/notifications.md`. Mẫu chứng nhận đã làm ở bước 2 của giai đoạn 5.

## Giai đoạn 5: bảng tin, tải tệp, rồi chat

Làm theo thứ tự này, vì bảng tin và chat đều cần tải tệp.

1. **Tải tệp** (`media_assets`, `media_moderation`): ảnh đại diện, logo tổ chức, ảnh bìa hoạt động, file PDF chứng nhận. Backend đã có tải ảnh, đọc ảnh và gắn ảnh vào đại diện, logo, ảnh bìa, lưu trên ổ đĩa, xem [`media.md`](media.md). Còn lại: kiểm duyệt, xóa tệp, giao diện. PDF chứng nhận đã xong, xem [`certificates.md`](certificates.md).
2. **Mẫu chứng nhận** (`certificate_templates`): phần còn lại của giai đoạn 4, vì cần ảnh nền. Backend đã có mẫu và gắn mẫu khi cấp chứng nhận, xem [`certificates.md`](certificates.md). Giao diện đã có thẻ "Chứng nhận" trong trang tổ chức, chỉnh vị trí chữ bằng số và xem trước trực tiếp. File PDF dựng từ mẫu đã xong (`GET /certificates/verify/{serial}/pdf`), kèm giới hạn tần suất cho tra cứu công khai.
3. **Bảng tin** (`org_posts`, `post_tags`, `org_post_media`, `org_post_comments`): bài đăng và bình luận của tổ chức. Xong cả backend lẫn giao diện: bài nằm trong tổ chức tại `/org/{slug}/posts` trên web (chủ tổ chức thấy `/organizations/{slug}/posts`; API vẫn là `/organizations/{slug}/posts`), thay cho `/compose`, có nháp, sửa, ghim, bình luận sửa trong 15 phút, xóa mềm bài vào thùng rác 30 ngày, khôi phục, xóa vĩnh viễn chỉ chủ sở hữu, bảng tin trang chủ và thẻ phổ biến, xem [`posts.md`](posts.md). Còn lại: khối nội dung, theo dõi tổ chức, lọc theo thẻ.
4. **Chat** (`org_room_messages`, `org_dm_pairs`, `org_chat_channels` và các bảng liên quan): cần WebSocket và `ws_tickets`, nên phức tạp nhất và làm cuối. Xong cả backend lẫn giao diện: phòng chung, kênh, tin nhắn riêng, gửi, trả lời, sửa, xóa, cảm xúc, ghim, số chưa đọc, cập nhật trực tiếp qua WebSocket với vé một lần lấy bằng Server Action, và polling mỗi 10 giây khi socket không sống. Giao diện là một trang nhắn tin chung `/messages` (mục "Tin nhắn" của menu) cho mọi tổ chức, kèm gửi ảnh và video, xem [`chat.md`](chat.md). Tab "Chat" riêng của tổ chức đã bỏ. Nội dung tin được mã hóa AES-256-GCM bằng khóa trong `.env`. Giao diện tạo và quản lý kênh (thêm, xóa thành viên kênh giới hạn) đã xong. Còn lại: tệp không phải ảnh hay video, tab tệp đã chia sẻ, trạng thái đã xem, trạng thái online, chạy nhiều tiến trình.

## Giai đoạn 6: báo cáo, đánh giá, quản trị nền tảng

### Đã xong

- **Quản trị nền tảng** (`platform_user_roles`, `access_audit_logs`, `content_reports`): đình chỉ, ẩn và khôi phục tổ chức, xác minh pháp lý và yêu cầu xác minh của chủ tổ chức, vai trò quản trị có thời hạn và nhắc trước khi hết hạn, khóa tài khoản, báo cáo vi phạm (tổ chức, bài, bình luận, hồ sơ), thao tác hàng loạt, nhật ký có lọc và tổng hợp, thống kê và xu hướng toàn nền tảng, sức khỏe hệ thống, tìm nhanh. Chi tiết trong `docs/platform-admin.md`.
- **Xuất CSV**: danh sách tổ chức và nhật ký cho quản trị nền tảng; cho tổ chức là danh sách người đăng ký của một hoạt động (kèm điểm danh, giờ, chứng nhận, quyền `activities.registrations`) và giờ của từng tình nguyện viên theo khoảng ngày (quyền `attendance.hours`). Chi tiết trong `docs/attendance.md`.
- **Liên hệ người đăng ký**: đã quyết định. Danh sách và tệp xuất chỉ có họ tên; email chỉ hiện trên hồ sơ công khai khi chính người đó bật.

### Còn lại

- **Bảng xếp hạng** (`hours_by_student`, view `leaderboard_by_term`): theo kỳ. Cần quyết định có hiển thị công khai không.
- **Đánh giá hoạt động** (`reviews`): tình nguyện viên đánh giá sau khi tham gia.
- **Báo cáo lưu sẵn** (`report_snapshots`, `activity_daily_stats`, `org_monthly_stats`, `export_jobs`): chỉ cần khi dữ liệu lớn đến mức thống kê trực tiếp từ sổ giờ bị chậm. Hiện mọi số liệu được tính trực tiếp và mỗi tệp xuất tối đa 5000 dòng.

## Quy tắc khi làm mỗi giai đoạn

- Mỗi endpoint có đủ test unit, integration và regression. Gate 13 kiểm tra mọi route đều có test nhắc tới.
- Mỗi file `.py` và `.ts` tối đa 350 dòng, mỗi file `.tsx` tối đa 260 dòng.
- Mỗi chủ đề có một file trong `docs/` ở cả hai repo, cập nhật cùng lúc với code.
- Chỉ dùng các bảng cần thiết trong `schema.sql`, không triển khai hết một lần.
- Chạy thử luồng chính trên trình duyệt trước khi báo xong, và nói rõ phần nào chưa kiểm tra.
