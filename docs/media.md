# Tải tệp

Tài liệu này mô tả phần tải ảnh của backend. Code nằm trong [`src/media/`](../src/media) và bảng nằm trong [`src/models/media.py`](../src/models/media.py).

## Phạm vi

Nhận ảnh JPEG, PNG, WEBP tối đa 20 MB và video MP4, WEBM tối đa 50 MB. Video chỉ gắn được vào bộ sưu tập của tổ chức (xem [`organizations.md`](organizations.md)) và vào bài bảng tin công khai (xem [`posts.md`](posts.md)). Logo, ảnh đại diện, ảnh bìa và ảnh nền chứng nhận từ chối video bằng `unsupported_media_type`. Ảnh được dùng cho:

- ảnh đại diện của người dùng,
- logo và ảnh bìa của tổ chức,
- ảnh bìa của hoạt động,
- ảnh nền của mẫu chứng nhận,
- ảnh và video trong bài bảng tin, với bài công khai (xem [`posts.md`](posts.md)).

Ảnh nền của mẫu chứng nhận cũng tải lên qua API này, xem [`certificates.md`](certificates.md).

## Quy tắc nghiệp vụ

- Loại tệp được xác định từ vài byte đầu, không dựa vào tên file hay `Content-Type` do trình duyệt gửi. Tệp không phải ảnh thì bị từ chối dù tên có đuôi `.png`.
- Tên gốc chỉ được lưu để hiển thị, không bao giờ dùng để đặt tên file. Ký tự điều khiển, kể cả NUL, bị bỏ đi. Tên dài hơn 255 ký tự bị cắt.
- File được lưu trên ổ đĩa của server, trong thư mục `MEDIA_DIR` (mặc định `media`, tính từ thư mục khởi động server). Mỗi file nằm thẳng trong thư mục đó, tên là `<asset_id>.<đuôi>`. Tên do server sinh từ UUID, không lấy từ tên người gửi, nên không thể đoán hay đưa đường dẫn ra ngoài thư mục này. Xem [Bố cục thư mục](#bố-cục-thư-mục).
- Mỗi file được lưu đúng một lần. Ai đang dùng file, và dùng ở đâu, được ghi trong database bằng khóa ngoại trỏ tới `media_assets`, không ghi trong tên hay cấu trúc thư mục.
- Mỗi tệp mới có quyền `private`. Chỉ người tải lên mới xem được.
- Gắn ảnh vào đại diện, logo, ảnh bìa tổ chức hoặc ảnh bìa hoạt động thì ảnh chuyển thành `public`. Ai có đường link cũng xem được. Gỡ ảnh khỏi chỗ đó không đổi lại thành `private`.
- Ảnh và video gửi trong chat vẫn là `private`. Người vào được phòng chứa tin đó cũng xem được (`shared_with` trong `load_visible`, kiểm tra bằng `src/chat/attachments.py`). Tin bị xóa thì chỉ còn người tải lên xem được, cho tới khi lượt dọn tệp xóa nó. Xem [`chat.md`](chat.md#ảnh-và-video).
- Chỉ người tải lên mới được gắn tệp của mình. Gắn vào tổ chức hoặc hoạt động còn cần quyền quản lý.
- Cùng một người tải lên cùng một nội dung hai lần thì nhận lại đúng tệp cũ. Người khác tải cùng nội dung thì được một bản riêng, không chia sẻ bản của người trước, vì quyền xem thuộc về người tải lên.
- Mỗi người tối đa 60 lần tải lên trong một giờ.

## Ảnh nhiều kích thước

Code nằm trong [`src/media/images.py`](../src/media/images.py) (xử lý thuần, không database) và [`src/media/variants.py`](../src/media/variants.py) (đọc ghi trên đĩa).

- Ảnh được giải mã bằng Pillow ngay lúc tải lên. Ảnh không giải mã được, hoặc lớn hơn 80 triệu điểm ảnh, bị từ chối với `415 unsupported_media_type` và không được lưu.
- Ảnh được xoay đúng chiều theo EXIF, chuyển về hệ màu sRGB, rồi mã hóa lại thành WebP ở các bậc chiều rộng **320 / 640 / 1080 / 1600 / 2400** px. Không bao giờ phóng to quá kích thước gốc: ảnh rộng 700 px có các bản 320, 640 và 700. Ảnh có nền trong suốt giữ nguyên kênh alpha.
- Các bản này được mã hóa lại từ điểm ảnh, nên **không mang theo EXIF**, kể cả tọa độ GPS. File gốc vẫn được giữ làm bản chủ, nhưng không bao giờ được trả ra cho ảnh. Việc dựng chứng nhận PDF đọc file gốc ngay trên server.
- `width`, `height` (kích thước của bản lớn nhất) và `metadata_json.placeholder` (một ảnh WebP rộng 16 px dạng data URI, dưới 1 KB) được lưu trong `media_assets`. Frontend dùng chúng để giữ đúng tỉ lệ khung trước khi ảnh tải xong và để hiện ảnh mờ trong lúc chờ.
- Ảnh tải lên trước khi có tính năng này được tạo các bản ở lần đọc đầu tiên, và được ghi `width`, `height` cùng ảnh mờ khi đó.
- Video được lưu và trả về y như lúc tải lên.

## Điểm lấy nét

Code nằm trong [`src/media/focus.py`](../src/media/focus.py) và `guess_focus` trong [`src/media/images.py`](../src/media/images.py).

- Điểm lấy nét là chỗ quan trọng nhất của ảnh. Mỗi lần ảnh bị cắt cho vừa khung (ảnh bìa, ô bộ sưu tập, ảnh bìa bài viết ở bảng tin), phần này luôn được giữ trong khung. `x` và `y` chạy từ 0 tới 1, tính từ góc trên trái của ảnh đã xoay đúng chiều.
- Lúc tải lên, server tự đoán điểm này mà không cần nhận diện khuôn mặt. Nó lấy tâm của "năng lượng cạnh" trên một bản 64 px, có bình phương để chi tiết mạnh (người, chữ) lấn át trời hay tường trơn. Sau đó điểm được kéo 30% về phía (0.5, 0.4), để một góc nhiều chi tiết không đẩy khung cắt ra sát mép.
- Người tải ảnh lên có thể chỉnh lại bằng `PUT /media/{id}/focus` với `{ "x": 0.3, "y": 0.2 }`. Ảnh của người khác hoặc không tồn tại trả về 404 `media_not_found`, video trả về 415. Giá trị ngoài khoảng 0 tới 1, chuỗi, hoặc có trường lạ trả về 422.
- Điểm được lưu trong `metadata_json` dạng `{"focus": {"x", "y"}, "focus_source": "auto" | "user"}`. Ảnh tải lên trước khi có tính năng này được đoán điểm ở lần đọc đầu tiên, từ bản nhỏ nhất. Bước này khóa dòng và đọc lại trước khi ghi, nên không bao giờ ghi đè điểm người dùng đã chọn.
- File ảnh và URL không đổi khi điểm lấy nét thay đổi, vì việc cắt diễn ra ở chỗ ảnh được vẽ (CSS `object-position`), không phải trong file. Nhờ vậy cache một năm vẫn đúng.
- `focus` có trong `POST /media`, `PUT /media/{id}/focus`, ảnh của bài viết và các mục bộ sưu tập. Tổ chức có thêm `logo_focus` và `cover_focus`, đọc qua quan hệ `selectin`, nên một trang danh sách chỉ tốn thêm một truy vấn.

## Video

Code nằm trong [`src/media/video_plan.py`](../src/media/video_plan.py) (hàm thuần: đọc kết quả ffprobe, chọn bản, dựng lệnh ffmpeg), [`transcode.py`](../src/media/transcode.py) (chạy ffmpeg), [`video_jobs.py`](../src/media/video_jobs.py) (hàng đợi), [`video_worker.py`](../src/media/video_worker.py) (vòng lặp) và [`video_router.py`](../src/media/video_router.py) (các route).

- Video tải lên được lưu ngay và vào hàng đợi với `metadata_json.video.status = "pending"`. Trong lúc chờ, mọi route đều phát bản gốc, nên không có gì phải đợi hàng đợi.
- Worker lấy video cũ nhất bằng `FOR UPDATE SKIP LOCKED`, nên nhiều worker chạy cùng lúc không bao giờ lấy trùng một video. Video được tải lên trước khi có hàng đợi cũng được tính là đang chờ.
- Mỗi video được chuyển thành MP4 H.264/AAC (`+faststart`, xóa metadata) ở các bậc **480p / 720p / 1080p**. Bậc tính theo cạnh ngắn, nên video dọc 720p rộng 720 px. Không bao giờ phóng to quá bản gốc: video nhỏ hơn 480p giữ nguyên kích thước. Video quay bằng điện thoại được xoay đúng chiều theo metadata xoay.
- Video dài từ 20 giây trở lên có thêm **HLS**: các bản MP4 được cắt thành đoạn fMP4 dài 4 giây mà không mã hóa lại (mỗi 4 giây có một key frame), kèm `master.m3u8`. Trình phát tự hạ xuống bản nhỏ hơn khi mạng yếu.
- Một **khung hình poster** được lấy ở giây thứ 1 (hoặc 10% thời lượng với video ngắn). Nó được xử lý như một ảnh: có các bậc WebP, ảnh mờ và điểm lấy nét. `width` và `height` của dòng là kích thước hiển thị của video.
- Video dài quá 15 phút, cạnh lớn hơn 4096 px, hoặc không có luồng hình bị đánh dấu `failed` ngay. Lỗi ffmpeg được thử lại một lần rồi mới `failed`. Video `failed` vẫn phát bản gốc. Một job bị kẹt ở `processing` (worker chết giữa chừng) được lấy lại sau 8 lần `VIDEO_TIMEOUT_SECONDS`.
- Khi xong (hoặc thất bại), worker gửi sự kiện `media.video` `{id, status}` lên topic riêng của người tải lên. Trang đang mở tự tải lại và chuyển sang bản mới.
- ffmpeg chạy với định dạng vào được chỉ định sẵn (`mov` hoặc `matroska`), `-protocol_whitelist file`, `-nostdin` và giới hạn thời gian, không qua shell. Nên một file giả dạng không thể khiến ffmpeg đọc mạng hay file khác.
- Kết quả được dựng trong thư mục tạm cạnh thư mục đích rồi đổi tên một lần, nên không ai đọc phải bản dở. Nếu video bị xóa trong lúc chuyển mã, các file vừa tạo được dọn ngay.

### Chạy worker

- Cần `ffmpeg` và `ffprobe` (cài riêng, không có trong `uv sync`). Đường dẫn đặt bằng `FFMPEG_PATH` và `FFPROBE_PATH` nếu không nằm trong `PATH`.
- `VIDEO_WORKER=true` chạy worker ngay trong tiến trình API. Mặc định tắt, để test và môi trường chưa có ffmpeg không bị ảnh hưởng. Nếu bật mà không tìm thấy ffmpeg, log báo một dòng cảnh báo và API vẫn chạy bình thường.
- Hoặc chạy riêng (nên dùng khi API có nhiều worker, hoặc khi không muốn chuyển mã tranh CPU với request):

```bash
uv run python scripts/media_worker.py          # chạy liên tục, Ctrl+C để dừng
uv run python scripts/media_worker.py --once   # xử lý các video đang chờ rồi thoát
```

## API

| Method | Đường dẫn | Quyền |
| ---- | ---- | ---- |
| POST | `/media` | Đã đăng nhập, gửi multipart với trường `file` |
| GET | `/media/{id}/file` | Ảnh công khai: ai cũng xem. Ảnh riêng: chỉ người tải lên |
| PUT | `/media/{id}/focus` | Chỉ người tải ảnh lên |
| GET | `/media/{id}/video` | Như `/file`. `?q=` (144 tới 2160) chọn bản lớn nhất không vượt quá, mặc định 720p. Chưa xong thì trả bản gốc với cache 60 giây |
| GET | `/media/{id}/poster` | Như `/file`. `?w=` như ảnh. 404 khi chưa có poster |
| GET | `/media/{id}/hls/{name}` | Như `/file`. Chỉ nhận `master.m3u8` và `r<bậc>/index.m3u8`, `init.mp4`, `seg<5 chữ số>.m4s`; tên khác trả về 404 |
| PUT | `/account/me/avatar` | Đã đăng nhập |
| PUT | `/organizations/{slug}/logo` | Ban quản trị tổ chức |
| PUT | `/organizations/{slug}/cover` | Ban quản trị tổ chức |
| PUT | `/activities/{id}/cover` | Ban quản trị hoạt động |

- `POST /media` trả về 201 với `id`, `url` (dạng `/media/{id}/file`), `mime`, `size_bytes`, `visibility`, `created_at`, cùng `width`, `height`, `placeholder`, `focus` và `video`. Với video, `width`, `height`, `placeholder` và `focus` có sau khi chuyển mã xong (lấy từ poster). `video` là `{status, qualities, hls, poster, duration}` cho video và `null` cho ảnh. Ảnh và video trong bài viết (`media` của bài) và bộ sưu tập cũng có các trường này.
- Các đường dẫn gắn ảnh nhận `{ "asset_id": "<uuid>" }`. Gửi `null` để gỡ ảnh hiện tại. Trả về 204.
- Tạo và sửa tổ chức cũng nhận `logo_asset_id` và `cover_asset_id` trong body, nên ảnh có thể gắn ngay lúc tạo mà không cần gọi thêm.
- `GET /media/{id}/file` trả về nội dung tệp, kèm `X-Content-Type-Options: nosniff`.
  - Với ảnh, tham số tùy chọn `?w=<px>` (1 tới 4096) chọn bản WebP nhỏ nhất mà vẫn rộng ít nhất `w`. Nếu không có bản nào đủ rộng thì trả bản lớn nhất. Không có `w` thì trả bản lớn nhất. Giá trị ngoài khoảng hoặc không phải số trả về 422. Frontend dùng tham số này trong `srcset`, để trình duyệt tự chọn bản vừa với khung và độ nét màn hình.
  - Mỗi URL của một bản ảnh không bao giờ đổi nội dung, nên ảnh công khai có `Cache-Control: public, max-age=31536000, immutable`. Ảnh riêng có `private, max-age=3600`.
  - Video bỏ qua `w` và được trả nguyên bản, với `Cache-Control: public, max-age=86400` hoặc `private`.
- Tệp riêng của người khác, tệp chưa tải xong và tệp không tồn tại đều trả về 404 `media_not_found`. Không phân biệt các trường hợp để khỏi lộ tệp nào đang tồn tại.

## Bố cục thư mục

Gốc là `MEDIA_DIR`, và mọi file nằm thẳng trong gốc:

```
media/
  0196a1b2-3c4d-7e8f-9a0b-1c2d3e4f5a6b.png
  0196a1b2-3c4e-7f10-8b1c-2d3e4f5a6b7c.webp
  0196a1b3-0001-7a2b-9c3d-4e5f6a7b8c9d.mp4
```

- Các bản ảnh đã đổi kích thước nằm riêng trong `variants/<asset_id>/w<chiều rộng>.webp`. Mỗi file được ghi ra tên tạm rồi mới đổi tên, nên không ai đọc phải file ghi dở. Script dọn tệp xóa file gốc thì xóa luôn thư mục bản ảnh của nó.
- Video đã chuyển mã nằm trong `video/<asset_id>/` (`r480.mp4`, `r720.mp4`, ... và `hls/`). Poster của video nằm trong `variants/<asset_id>/` như ảnh. Script dọn tệp xóa cả hai thư mục cùng file gốc.
- Tên file là `<asset_id>.<đuôi>`, trong đó `asset_id` là UUIDv7 của dòng trong `media_assets`. Cột `storage_key` của dòng đó chứa đúng tên này.
- Không có thư mục theo người, theo ngày hay theo tổ chức. Không có liên kết cứng. Tổ chức, hồ sơ, hoạt động dùng ảnh nào thì database cho biết, nên cây trên đĩa không phải nguồn sự thật.
- Gỡ một chỗ dùng không xóa file. File chỉ bị xóa khi không còn khóa ngoại nào trỏ tới và đã qua thời gian chờ, xem [Dọn tệp không còn dùng](#dọn-tệp-không-còn-dùng).
- Code đường dẫn nằm trong [`src/media/storage.py`](../src/media/storage.py). Khóa không khớp `<uuid>.<đuôi>` bị từ chối, nên không thể đưa đường dẫn ra ngoài thư mục gốc.

### Chuyển từ bố cục cũ

Bố cục trước đây lưu file theo người tải lên, theo ngày, và thêm liên kết cứng vào thư mục của từng tổ chức hoặc hồ sơ. Để chuyển các file cũ sang bố cục phẳng, dùng script:

```bash
uv run python scripts/migrate_media_layout.py          # chỉ báo cáo, không đổi gì
uv run python scripts/migrate_media_layout.py --apply  # chuyển file, ghi khóa mới, xóa liên kết cũ
```

Chạy khi đã tắt server, vì việc chuyển file không được khóa với upload đang diễn ra. Script đọc `.env` như các script khác.

- Mỗi dòng có `storage_key` theo bố cục cũ (`users/<user>/by-date/...` hoặc tên 32 ký tự hex) được chuyển thành `<asset_id>.<đuôi>`, và `storage_key` được cập nhật cùng lúc.
- Việc chuyển file và cập nhật database nằm trong một transaction. Nếu commit lỗi, các file đã chuyển được đưa về chỗ cũ.
- Sau khi commit, script xóa các liên kết cứng trong cây `users/` trỏ tới file đã chuyển, rồi xóa các thư mục rỗng. Một file trong `users/` mà không phải liên kết tới file đã chuyển thì không bị xóa. Script liệt kê nó trong báo cáo để kiểm tra bằng tay.
- Nếu tên đích đã có file, dòng đó được báo là trùng và giữ nguyên. Không bao giờ ghi đè.
- File bị thiếu trên đĩa được báo, dòng giữ nguyên.

## Dọn tệp không còn dùng

Khi tổ chức bị xóa cứng trong database, hoặc một lần tải lên không bao giờ được gắn vào đâu, file vẫn nằm trên ổ đĩa. Script sau dọn các file đó:

```bash
uv run python scripts/cleanup_media.py                    # chỉ báo cáo, không đổi gì
uv run python scripts/cleanup_media.py --apply            # đánh dấu và xóa
uv run python scripts/cleanup_media.py --user <user_id>   # chỉ file của một tài khoản
uv run python scripts/cleanup_media.py --min-age-days 60  # giữ file mới hơn 60 ngày
```

Quy tắc:

- Một tệp còn dùng khi có khóa ngoại trỏ tới nó. Danh sách khóa ngoại được đọc từ `pg_constraint`, nên cả khóa không khai báo trong model, như `users.avatar_media_id`, cũng được tính. Tổ chức đã xóa mềm vẫn giữ logo và bộ sưu tập, nên ảnh của nó không bị dọn.
- Tải lên mới được giữ tối thiểu 30 ngày (mặc định). Tệp được ghi trước khi dòng trong database được commit, và người dùng có thể gắn ảnh sau khi tải lên, nên tuổi tính theo `created_at` của dòng.
- Tệp đã tải lên, quá hạn, và không có khóa ngoại nào trỏ tới: dòng chuyển sang `upload_status = 'deleted'`, ghi `deleted_at`, xóa `file_hash` để lần tải lại cùng nội dung tạo tệp mới. Tệp của dòng đó bị xóa.
- File không có dòng nào, hoặc có dòng đã `deleted`: xóa khi thời gian sửa đổi của file đã quá hạn. Vì file không có dòng thì không truy ra được người tải lên, nên mọi lần chạy có `--user` vẫn bao gồm chúng.
- Chỉ đụng tới tên có dạng `<asset_id>.<đuôi>` ngay dưới gốc `MEDIA_DIR`. Tên dạng 32 ký tự hex của bản tải lên cũ cũng được nhận. Tệp khác và thư mục con bị bỏ qua, nên các file trong `users/` của bố cục cũ không thuộc phạm vi script này, xem [Chuyển từ bố cục cũ](#chuyển-từ-bố-cục-cũ).
- Dry run không ghi gì. Có `--apply` thì DB được commit trước, rồi mới xóa file. Nếu file không xóa được, lỗi được in ra và script trả về mã 1. Lần chạy sau sẽ xóa nốt file đó, vì dòng của nó đã `deleted`.

Script khóa từng dòng trước khi kiểm tra lại, nên không xóa nhầm tệp vừa được gắn. Thứ tự là: kế hoạch được lập lúc chạy, sau đó mỗi tệp được khóa, kiểm tra lại khóa tham chiếu, rồi mới đánh dấu xóa. Việc gắn tệp (logo, ảnh bìa, bộ sưu tập, ảnh đại diện, ảnh bài viết, ảnh nền mẫu chứng nhận) cũng khóa đúng dòng đó cho đến khi commit, nên hai việc không thể xen vào nhau. Tệp đã gắn trong lúc chạy được giữ lại, và dòng kết quả của lần chạy có thể ít hơn kế hoạch in ra.

## Kiểm tra dữ liệu

| Trường | Quy tắc | Mã lỗi |
| ---- | ---- | ---- |
| `file` | Không được rỗng | `file_empty` (400) |
| `file` | Tối đa 20 MB | `file_too_large` (413) |
| `file` | Video tối đa 50 MB | `video_too_large` (413) |
| `file` | Phải là JPEG, PNG, WEBP, MP4 hoặc WEBM | `unsupported_media_type` (415) |
| `asset_id` | UUIDv7 hoặc `null` | `uuid_invalid` |
| Body | Không nhận trường lạ | `extra_forbidden` |

## Dữ liệu

`media_assets` là bảng đăng ký tệp. Mỗi dòng có người tải lên, loại ảnh, kích thước, khóa lưu trữ, quyền xem và trạng thái. `backend` hiện luôn là `local`, để sau này thêm object storage mà không đổi bảng.

Cột `file_hash` có ràng buộc UNIQUE trong schema, nên chỉ bản đầu tiên của một nội dung mới có hash. Các bản sao của người khác được lưu với `file_hash` trống.

Khi script dọn tệp đánh dấu một dòng là `deleted`, dòng đó giữ lại để tra cứu, nhưng `file_hash` được xóa và tệp không còn truy cập được (`404 media_not_found`). Một tệp khác của cùng người vẫn có thể được gắn lại trong khi chạy: không bị chặn, vì hash đã được xóa.

Khi tổ chức bị xóa mềm, logo, ảnh bìa và bộ sưu tập của nó chuyển sang `private` nếu không còn chỗ nào khác dùng tệp đó, và được công khai lại khi khôi phục. Xem [`organizations.md`](organizations.md#xóa-tổ-chức).

## Cấu hình

| Biến trong `.env` | Ý nghĩa | Mặc định |
| ---- | ---- | ---- |
| `MEDIA_DIR` | Thư mục lưu file | `media` |
| `VIDEO_WORKER` | Chạy worker chuyển mã video trong tiến trình API | `false` |
| `FFMPEG_PATH` | Lệnh hoặc đường dẫn ffmpeg | `ffmpeg` |
| `FFPROBE_PATH` | Lệnh hoặc đường dẫn ffprobe | `ffprobe` |
| `VIDEO_TIMEOUT_SECONDS` | Thời gian tối đa cho mỗi lệnh ffmpeg | `900` |

Thư mục `media/` nằm trong `.gitignore`. Tệp test dùng thư mục tạm, không ghi vào repo.

## Chưa có

- Đọc tệp lớn theo luồng. `POST /media` hiện đọc cả tệp vào bộ nhớ, nên mỗi video có thể chiếm tới 50 MB RAM trong lúc tải.
- Từ chối video hỏng ngay lúc tải lên. Hiện chỉ nhận diện định dạng từ vài byte đầu; ffprobe chỉ chạy sau, trong worker, và một video hỏng được đánh dấu `failed` nhưng vẫn được giữ.
- Chọn chất lượng bằng tay trong trình phát. HLS tự chọn theo mạng và kích thước khung.
- Kiểm duyệt ảnh (`media_moderation`). Sẽ làm cùng quản trị nền tảng ở giai đoạn 6.
- Xóa tệp qua API. Không có API nào xóa tệp. Tệp chỉ bị xóa bởi script dọn tệp, xem mục [Dọn tệp không còn dùng](#dọn-tệp-không-còn-dùng).
- Bản AVIF (WebP đã đủ cho mọi trình duyệt hiện nay) và bản video AV1/VP9.
- Nhận diện khuôn mặt khi đoán điểm lấy nét. Cách đoán hiện tại chỉ dựa vào độ chi tiết, nên người dùng có thể phải chỉnh lại.
- Ban quản trị đổi điểm lấy nét cho ảnh do người khác tải lên. Hiện chỉ người tải lên mới đổi được.
- `width`, `height` và `placeholder` trong response của logo, ảnh bìa, bộ sưu tập và chat. Hiện chỉ có trong `POST /media` và ảnh của bài viết.
- Trả về `avatar` trong response của người dùng và ảnh bìa trong response của hoạt động. Tổ chức đã trả về `logo_url` và `cover_url` (xem [`organizations.md`](organizations.md)), nhưng chưa có đường đọc ID ảnh cho hai phần còn lại.
- Object storage (S3 hoặc GCS).
- Thư mục theo tầng cho số lượng file lớn. Hiện mọi file nằm thẳng trong `MEDIA_DIR`. Khi số file đủ lớn để thư mục gốc chậm, có thể thêm một tầng theo hai ký tự cuối của `asset_id`, nhưng chưa cần lúc này.
