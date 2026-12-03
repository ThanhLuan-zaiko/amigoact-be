# Sao lưu và khôi phục cơ sở dữ liệu

Hai script trong `scripts/` sao lưu database trong `.env` thành một file `.zip` duy nhất, và nạp lại file đó vào database trong `.env` (cùng máy hoặc máy khác). Không cần cài `pg_dump`, `pg_restore` hay `psql`: script dùng `COPY` qua psycopg, nên chạy được ở mọi nơi đã `uv sync`.

## Sao lưu

```bash
uv run python scripts/backup_database.py                       # ghi vào backups/<database>-<YYYYMMDD-HHMMSSZ>.zip
uv run python scripts/backup_database.py --output D:/backups   # ghi vào một thư mục khác
uv run python scripts/backup_database.py --output ban-sao.zip  # đặt tên file
```

- Script chỉ đọc database. Mọi bảng được đọc trong một transaction `REPEATABLE READ READ ONLY`, nên file là một ảnh chụp nhất quán dù ứng dụng vẫn đang chạy.
- File được ghi ra `<tên>.part` rồi mới đổi tên, nên một lần chạy bị ngắt giữa chừng không để lại file sao lưu dở.
- Script không ghi đè file đã có.
- Thư mục `backups/` nằm trong `.gitignore`. Đừng commit file sao lưu.

## Khôi phục

```bash
uv run python scripts/restore_database.py backups/amigoact-20261203-083610Z.zip           # dry run
uv run python scripts/restore_database.py backups/amigoact-20261203-083610Z.zip --apply   # khôi phục
```

Không có `--apply`, script chỉ kiểm tra và không thay đổi gì:

1. Đọc `manifest.json`, kiểm tra định dạng và phiên bản.
2. Đọc lại từng file dữ liệu và so SHA-256 với manifest. File hỏng hoặc bị sửa sẽ bị từ chối.
3. Nạp `schema.sql` hiện tại vào một schema nháp (`amigoact_restore_check`) trong một transaction rồi rollback, để so từng bảng và cột của bản sao lưu với schema. Bảng của ứng dụng không bị đụng tới.

Với `--apply`, script yêu cầu gõ lại tên database, tạo database nếu server chưa có, rồi trong **một transaction**:

1. Xóa schema `public` và nạp `schema.sql` hiện tại (giống `reset_database.py`).
2. Tạm bỏ khóa ngoại và tắt trigger của schema, xóa các dòng seed của những bảng có trong bản sao lưu.
3. Nạp từng bảng bằng `COPY ... FROM STDIN` theo tên cột, và kiểm tra số dòng khớp manifest.
4. Bật lại trigger, thêm lại khóa ngoại (PostgreSQL kiểm tra lại mọi liên kết), chỉnh các sequence (nếu có) vượt giá trị lớn nhất.
5. Nếu `schema.sql` đã đổi kể từ lúc sao lưu, chạy `schema.sql` thêm một lần để thêm các dòng seed mới (ví dụ quyền mới).

Bất kỳ bước nào lỗi, transaction rollback và database giữ nguyên dữ liệu cũ.

### Bản sao lưu cũ hơn code

`schema.sql` được viết để chạy lại được (`CREATE TABLE IF NOT EXISTS`, `ADD COLUMN IF NOT EXISTS`, seed với `ON CONFLICT DO NOTHING`), nên bản sao lưu cũ vẫn nạp được vào code mới:

- Cột mới mà bản sao lưu không có sẽ nhận giá trị mặc định. Cột `NOT NULL` không có mặc định sẽ làm khôi phục thất bại (và rollback).
- Bảng mới mà bản sao lưu không có chỉ giữ dòng seed của `schema.sql`.
- Bảng hoặc cột có trong bản sao lưu nhưng `schema.sql` không còn thì bị từ chối ngay ở dry run, vì nạp tiếp sẽ mất dữ liệu.

## Định dạng file

File là một zip thông thường (deflate), mở được bằng mọi công cụ giải nén:

```
manifest.json        định dạng, phiên bản, tên database nguồn, phiên bản PostgreSQL,
                     SHA-256 của schema.sql, và từng bảng: cột, số dòng, SHA-256
data/<bảng>.tsv      dữ liệu của bảng theo định dạng COPY text của PostgreSQL
```

`format` là `amigoact-backup`, `format_version` là `1`. Khi đổi định dạng, tăng phiên bản; code chỉ đọc phiên bản nó biết. File không chứa địa chỉ server, tên người dùng hay mật khẩu database.

Code nằm trong `src/backup/`: `archive.py` (định dạng và manifest), `catalog.py` (đọc bảng, khóa ngoại, sequence), `dump.py` (sao lưu), `load.py` (khôi phục).

## Những gì không có trong file

- **Tệp đã tải lên** (`MEDIA_DIR`). Database chỉ lưu thông tin tệp; muốn ảnh và video hiển thị ở máy mới, chép cả thư mục `MEDIA_DIR` sang.
- **Khóa trong `.env`**. Tin nhắn chat được mã hóa bằng `CHAT_ENCRYPTION_KEY` (và `CHAT_ENCRYPTION_OLD_KEYS`); máy nhận phải dùng đúng các khóa đó, nếu không tin nhắn cũ không đọc được. Phiên đăng nhập cũ chỉ còn dùng được nếu `JWT_SECRET` giống nhau.

## Bảo mật

File sao lưu chứa dữ liệu cá nhân, hash mật khẩu, hash refresh token và tin nhắn chat đã mã hóa. Giữ file như giữ chính database: không gửi qua kênh công khai, không commit, xóa bản không còn dùng. Khi cần gửi đi, nên mã hóa file (ví dụ 7-Zip với AES-256 và mật khẩu gửi qua kênh khác).

## Kiểm thử

Test tích hợp sao lưu database trong `.env` rồi khôi phục vào một schema tạm (`test_restore_<ngẫu nhiên>`), so lại từng dòng, rồi xóa schema đó. Schema `public` không bị khôi phục đè trong test.
