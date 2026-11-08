# StudyNet – Đánh giá hiện trạng (GR1) & Draft Use Case cho GR2 / ĐATN

> Draft v0.1. Dựa trên việc đọc code backend (Spring Boot) và frontend (React) ở nhánh `main`.

---

## 1. Hiện trạng: GR1 đã làm được gì

### 1.1 Kiến trúc hiện tại

```
React (Vite) ──HTTP/JSON──> Spring Boot (monolith, 1 instance) ──> PostgreSQL (1 node)
                              └── Spring Session ──> Redis (chỉ lưu session)
```

- Auth: session lưu Redis, token gửi qua header `X-Auth-Token`, mật khẩu BCrypt.
- Role trong DB hiện chỉ có `USER`; cấp nhóm có `GROUP_ADMIN` / `MEMBER`.
- Schema do Hibernate `ddl-auto=update` tự sinh, không có migration, không có index tự khai báo (ngoài unique).

### 1.2 Thực thể (8 bảng)

`users`, `subjects`, `groups`, `group_members` (role + PENDING/APPROVED), `posts` (type: QUESTION/DISCUSSION/MATERIAL/ANNOUNCEMENT), `comments`, `reactions` (unique post+user), `notifications`.

### 1.3 Chức năng đã có

| Nhóm | Chức năng | Endpoint |
|---|---|---|
| Auth | Đăng ký, đăng nhập, đăng xuất, lấy user hiện tại | `/api/auth/*` |
| Feed | Xem feed (lọc môn, loại bài, từ khóa; sort mới nhất/TRENDING), tạo bài | `GET/POST /api/feed` |
| Bài viết | Sửa, xóa; đính kèm file | `PATCH/DELETE /api/posts/{id}` |
| Tương tác | Reaction (LIKE/HEART/HAHA/WOW/SAD), bình luận, xóa bình luận | `/api/posts/{id}/reactions`, `/comments` |
| Nhóm | Tạo, danh sách (phân trang), chi tiết, xin vào, hủy yêu cầu, rời, xóa; admin duyệt/từ chối | `/api/groups/**` |
| Profile | Hồ sơ + bài viết theo user | `/api/users/{id}/profile`, `/posts` |
| Thông báo | Danh sách, số chưa đọc, đánh dấu đã đọc | `/api/users/me/notifications*` |
| Môn học | Danh sách môn (cho phép tạo môn tùy chọn khi tạo nhóm) | `/api/subjects` |
| Admin | Overview/users/groups/posts – **hiện bị `denyAll()`** | `/api/admin/**` |
| Dev | Seed dữ liệu mẫu – **đang `permitAll`** | `/api/dev/**` |

Quan sát: feed chỉ hiển thị bài **thuộc nhóm mà user là thành viên APPROVED** (không có feed công khai).

### 1.4 Vấn đề kỹ thuật phát hiện (quan trọng cho GR2)

Đây chính là "mỏ" đề tài tối ưu hiệu năng – nên đo (baseline) trước khi sửa để có số liệu so sánh trong báo cáo.

| # | Vấn đề | Vị trí | Hệ quả khi tải cao |
|---|---|---|---|
| P1 | **N+1 query**: mỗi post gọi 3 query (`countByPostId`, load **toàn bộ** comment rồi `.size()`, reaction của user) | `FeedService.mapPost` | Feed 50 bài ≈ 150+ query/request |
| P2 | **Feed không phân trang**: trả toàn bộ bài, lọc keyword và sort TRENDING trong bộ nhớ Java | `getFeed` | RAM/latency tăng tuyến tính theo số bài |
| P3 | **File lưu dạng data-URL base64 trong cột TEXT** của `posts` | `Post.fileUrl`, `postAttachments.js` | Phình DB, mỗi feed tải nặng hàng MB |
| P4 | **Thiếu index** trên `posts(group_id, created_at)`, `comments(post_id)`, `group_members(user_id, group_id, status)`, `notifications(receiver_id, is_read)` | model | Seq scan khi dữ liệu lớn |
| P5 | `getAllGroups` dùng `findAll()` rồi phân trang trong bộ nhớ; `mapGroup` có thể N+1 | `getAllGroups` | Chậm theo số nhóm |
| P6 | `getUnreadNotificationCount` tải **toàn bộ** thông báo rồi đếm | `FeedService` | Gọi liên tục (polling) → rất tốn |
| P7 | Không có cache (chỉ Redis cho session) | – | Mọi request đều đập DB |
| P8 | Không có connection-pool tuning, rate limit, health/metrics | `application.properties` | Không quan sát/giới hạn được |
| P9 | `ddl-auto=update`, không Flyway; `show-sql=true` | properties | Không an toàn cho prod; log SQL làm chậm |
| P10 | Xóa nhóm: tải rồi xóa tuần tự reaction/comment/post | `deleteGroup` | Giao dịch dài, lock lâu |
| P11 | Đăng ký/đăng nhập BCrypt tốn CPU, không rate limit | `AuthService` | Dễ bị brute-force / CPU bão hòa khi 1000 login đồng thời |
| P12 | Race condition: `joinGroup` check-then-insert không có unique `(user_id, group_id)` | `group_members` | Trùng bản ghi khi gửi đồng thời |

Vấn đề bảo mật/vận hành khác: `/api/dev/**` công khai, CORS hard-code localhost, CSRF tắt (chấp nhận được với token header), mật khẩu DB trong properties, admin API bị khóa hẳn và chưa có role ADMIN thật.

---

## 2. Actors

| Actor | Mô tả |
|---|---|
| Khách (Guest) | Chưa đăng nhập |
| Sinh viên (User) | Người dùng đã đăng nhập |
| Thành viên nhóm (Member) | User đã được duyệt vào nhóm |
| Quản trị nhóm (Group Admin) | Người tạo/quản lý nhóm |
| Quản trị hệ thống (System Admin) | Quản lý toàn hệ thống |
| Hệ thống (System) | Job nền, worker, cache, thông báo |
| Chatbot RAG (ĐATN) | Tác nhân AI trả lời dựa trên tài liệu |

---

## 3. Use case

Ký hiệu trạng thái: ✅ đã có (GR1) · 🔧 có nhưng cần sửa · ➕ mới. Giai đoạn: **GR1 / GR2 / ĐATN**.

### 3.1 Nhóm Xác thực & tài khoản

| ID | Use case | Actor | Trạng thái | GĐ |
|---|---|---|---|---|
| UC01 | Đăng ký tài khoản | Guest | ✅ | GR1 |
| UC02 | Đăng nhập / Đăng xuất | Guest/User | ✅ | GR1 |
| UC03 | Xem hồ sơ cá nhân & của người khác | User | ✅ | GR1 |
| UC04 | Chỉnh sửa hồ sơ (tên, trường, ngành, avatar) | User | ➕ | GR2 |
| UC05 | Đổi mật khẩu / quên mật khẩu (email) | User | ➕ | GR2 |
| UC06 | Giới hạn đăng nhập sai (rate limit, khóa tạm) | System | ➕ | GR2 |

### 3.2 Nhóm Bài viết & Feed

| ID | Use case | Actor | Trạng thái | GĐ |
|---|---|---|---|---|
| UC10 | Xem feed theo nhóm đã tham gia, lọc môn/loại/từ khóa | Member | 🔧 (P1, P2) | GR1→GR2 |
| UC11 | Xem feed **có phân trang cursor** (infinite scroll) | Member | ➕ | GR2 |
| UC12 | Tạo bài viết (kèm file) | Member | 🔧 (P3) | GR1→GR2 |
| UC13 | Sửa / xóa bài viết của mình | Member | ✅ | GR1 |
| UC14 | Upload file lên object storage (MinIO/S3), lưu URL | Member | ➕ | GR2 |
| UC15 | Tìm kiếm bài viết (full-text) | User | ➕ | GR2 |
| UC16 | Xem bài trending (tính trước, cache) | User | 🔧 | GR2 |
| UC17 | Ghim bài / đánh dấu lời giải cho câu hỏi (QUESTION) | Member/Group Admin | ➕ | GR2/ĐATN |
| UC18 | Lưu bài (bookmark) | User | ➕ | GR2 |

### 3.3 Nhóm Tương tác

| ID | Use case | Actor | Trạng thái | GĐ |
|---|---|---|---|---|
| UC20 | Bày tỏ / đổi / bỏ cảm xúc | Member | ✅ | GR1 |
| UC21 | Bình luận, xóa bình luận | Member | ✅ | GR1 |
| UC22 | Trả lời bình luận (comment lồng) | Member | ➕ | GR2 |
| UC23 | Ghi đếm reaction/comment bằng counter (Redis → flush DB) | System | ➕ | GR2 |

### 3.4 Nhóm học tập

| ID | Use case | Actor | Trạng thái | GĐ |
|---|---|---|---|---|
| UC30 | Tạo nhóm (gắn môn học) | User | ✅ | GR1 |
| UC31 | Duyệt danh sách nhóm, tìm, lọc môn, phân trang | User | 🔧 (P5) | GR1→GR2 |
| UC32 | Gửi yêu cầu tham gia / hủy yêu cầu | User | 🔧 (P12) | GR1 |
| UC33 | Duyệt / từ chối yêu cầu | Group Admin | ✅ | GR1 |
| UC34 | Rời nhóm / xóa nhóm | Member/Admin | 🔧 (P10) | GR1 |
| UC35 | Phân quyền trong nhóm (chuyển trưởng nhóm, mod, kick) | Group Admin | ➕ | GR2 |
| UC36 | Nhóm công khai/riêng tư, mã mời | Group Admin | ➕ | GR2 |
| UC37 | Thư viện tài liệu của nhóm (gom các bài MATERIAL) | Member | ➕ | ĐATN |

### 3.5 Nhóm Thông báo

| ID | Use case | Actor | Trạng thái | GĐ |
|---|---|---|---|---|
| UC40 | Xem thông báo, đánh dấu đã đọc | User | ✅ | GR1 |
| UC41 | Đếm chưa đọc bằng query COUNT / cache (P6) | System | 🔧 | GR2 |
| UC42 | Đẩy thông báo real-time (SSE/WebSocket) thay polling | User | ➕ | GR2 |
| UC43 | Sinh thông báo bất đồng bộ qua message queue | System | ➕ | GR2 |

### 3.6 Nhóm Quản trị hệ thống

| ID | Use case | Actor | Trạng thái | GĐ |
|---|---|---|---|---|
| UC50 | Dashboard tổng quan (user/nhóm/bài) | System Admin | 🔧 (đang `denyAll`) | GR2 |
| UC51 | Quản lý user / nhóm / bài (khóa, xóa) | System Admin | 🔧 | GR2 |
| UC52 | Báo cáo vi phạm bài/bình luận & kiểm duyệt | User/Admin | ➕ | GR2 |
| UC53 | Seed dữ liệu & sinh dữ liệu tải (1M bản ghi) – chỉ profile dev | Dev | 🔧 | GR2 |

### 3.7 Nhóm Chatbot RAG (ĐATN)

| ID | Use case | Actor | GĐ |
|---|---|---|---|
| UC60 | Hỏi đáp chatbot về nội dung học tập trong nhóm/môn | Member | ĐATN |
| UC61 | Hệ thống ingest tài liệu (PDF/DOCX/bài viết) → tách chunk → embedding → vector DB | System | ĐATN |
| UC62 | Trả lời có trích dẫn nguồn (link về bài/tài liệu gốc) | Chatbot | ĐATN |
| UC63 | Giới hạn quyền truy cập: chỉ truy xuất tài liệu của nhóm user thuộc về | System | ĐATN |
| UC64 | Gợi ý bài/tài liệu liên quan khi đăng câu hỏi (QUESTION) | Chatbot | ĐATN |
| UC65 | Tóm tắt thread dài / tóm tắt tài liệu | Chatbot | ĐATN |
| UC66 | Đánh giá chất lượng câu trả lời (👍/👎, log để cải thiện) | Member | ĐATN |

---

## 4. Use case phi chức năng cho GR2 (trọng tâm đề tài)

### 4.1 Mục tiêu đo lường (đề xuất)

| Mốc | Định nghĩa | Tiêu chí đạt (đề xuất, chỉnh theo giảng viên) |
|---|---|---|
| M1 – 1.000 concurrent users | 1.000 VU đồng thời duy trì ≥10 phút, mô phỏng hành vi thật | p95 < 500 ms, lỗi < 1%, CPU < 80% |
| M2 – 1.000.000 requests | Tổng 1 triệu request trong 1 phiên test (hoặc ≥1M bản ghi dữ liệu + tải ổn định) | Throughput ổn định, không rò rỉ bộ nhớ, lỗi < 0,1% |

> Cần chốt với giảng viên: "1 triệu request" là **tổng số request trong một lần chạy** hay **1 triệu request/giờ/ngày**? Hai cách hiểu cho ra bài toán rất khác nhau. Draft này giả định: tổng request trong một phiên test và 1 triệu bản ghi dữ liệu nền.

### 4.2 Kịch bản tải (workload mix đề xuất)

| Kịch bản | Tỷ lệ | Endpoint |
|---|---|---|
| Đọc feed | ~50% | `GET /feed` |
| Xem chi tiết/bình luận | ~20% | `GET /posts/{id}/comments` |
| Reaction | ~10% | `POST /posts/{id}/reactions` |
| Bình luận | ~5% | `POST /posts/{id}/comments` |
| Tạo bài | ~3% | `POST /feed` |
| Thông báo (polling) | ~10% | `GET /users/me/notifications/unread-count` |
| Đăng nhập | ~2% | `POST /auth/login` |

### 4.3 Use case phi chức năng

| ID | Use case | Mô tả |
|---|---|---|
| NF01 | Dựng môi trường test | Docker Compose: app + Postgres + Redis + (Nginx); script sinh dữ liệu (1M posts, 100k users...) |
| NF02 | Đo baseline | k6/Gatling/JMeter chạy 100→1000 VU; thu p50/p95/p99, RPS, error rate |
| NF03 | Giám sát | Spring Actuator + Micrometer + Prometheus + Grafana; `pg_stat_statements`; slow query log |
| NF04 | Tối ưu truy vấn | Sửa P1/P2/P5/P6: JOIN FETCH/DTO projection, `GROUP BY` đếm gộp, phân trang cursor |
| NF05 | Tối ưu schema | Thêm index (P4), unique constraint (P12), Flyway thay `ddl-auto` |
| NF06 | Cache | Redis cache feed/trending/unread-count, TTL + invalidate; Caffeine cho dữ liệu tĩnh (subjects) |
| NF07 | Tách file ra object storage | Giải quyết P3 (MinIO/S3 + presigned URL; CDN) |
| NF08 | Tune pool & server | HikariCP, Tomcat threads, thử **virtual threads** (Java 21) |
| NF09 | Xử lý bất đồng bộ | Queue (Kafka/RabbitMQ/Redis Streams) cho thông báo, counter; write-behind |
| NF10 | Scale ngang | Chạy N instance stateless sau Nginx/HAProxy (session đã ở Redis → thuận lợi) |
| NF11 | Scale DB | Read replica + routing đọc/ghi, connection pooling (PgBouncer); (nâng cao) partition `posts`/`notifications` theo thời gian |
| NF12 | Bảo vệ hệ thống | Rate limiting (Bucket4j/Nginx), timeout, circuit breaker (Resilience4j) |
| NF13 | Chịu lỗi | Kill 1 instance/Redis lag → hệ thống vẫn phục vụ (chaos test nhẹ) |
| NF14 | So sánh trước/sau | Bảng + biểu đồ từng bước tối ưu (mỗi tối ưu đo riêng để thấy đóng góp) |

### 4.4 Kiến trúc đích đề xuất cho GR2

```
Client → Nginx (LB, rate limit, cache tĩnh)
          ├─ App #1 ┐
          ├─ App #2 ├─> Redis (session, cache, counter)
          └─ App #N ┘─> PgBouncer → PostgreSQL primary ─> read replica(s)
                    └─> Queue → Worker (notification, counter flush)
                    └─> MinIO/S3 (file)
Prometheus + Grafana ← Actuator/exporters
```

---

## 5. Đề xuất lộ trình

**GR2 (thứ tự nên làm):**
1. NF01 + NF03: môi trường + giám sát + sinh dữ liệu lớn.
2. NF02: **đo baseline** (kỳ vọng hiện tại sập ở vài trăm VU – đây là số liệu mở đầu báo cáo).
3. NF04 + NF05 (phần lợi nhất, ít tốn công nhất): sửa N+1, phân trang, index → đo lại.
4. NF07 (file ra storage) → NF06 (cache) → NF08 (tune) → đo lại mỗi bước.
5. NF10 (scale ngang) → mốc 1.000 VU.
6. NF09, NF11, NF12 → mốc 1M request; NF13, NF14 tổng kết.
7. Song song nhẹ: UC04/05/06, UC11, UC15, UC42, UC50 (chọn vài cái để bài toán có ý nghĩa).

**ĐATN:** chuẩn bị nền ở GR2 bằng cách (a) tách file sang object storage (cần cho ingest tài liệu), (b) có hàng đợi (dùng lại cho pipeline ingest), (c) cân nhắc PostgreSQL + `pgvector` làm vector store để khỏi thêm hạ tầng. Sau đó làm UC61 → UC60/62/63 → UC64–66.

---

## 6. Việc nên làm ngay (nhỏ, trước khi bắt đầu GR2)

- Đóng `/api/dev/**` bằng profile `dev`; chuyển cấu hình DB/Redis sang biến môi trường.
- Tắt `spring.jpa.show-sql`; thêm Flyway; thêm `UNIQUE(user_id, group_id)` cho `group_members`.
- Thêm role `ADMIN` thật rồi mở lại `/api/admin/**` với `hasRole('ADMIN')`.
- Viết `docker-compose.yml` cho Postgres + Redis để môi trường tái lập được.
