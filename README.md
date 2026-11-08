# StudyNet

StudyNet là ứng dụng mạng học tập dành cho sinh viên, hỗ trợ đăng bài học tập, trao đổi theo môn học, tham gia nhóm học, bình luận, bày tỏ cảm xúc và nhận thông báo. Project gồm hai phần chính:

- `backend`: REST API xây dựng bằng Spring Boot.
- `frontend`: Giao diện web xây dựng bằng React + Vite.

## Tính năng chính

- Đăng ký, đăng nhập và đăng xuất người dùng.
- Lưu phiên đăng nhập bằng Redis, frontend gửi token qua header `X-Auth-Token`.
- Xem bảng tin học tập, lọc theo môn học, từ khóa, loại bài viết và cách sắp xếp.
- Tạo, sửa, xóa bài viết.
- Bình luận và xóa bình luận trong bài viết.
- Bày tỏ cảm xúc với bài viết.
- Tạo nhóm học tập, xem danh sách nhóm, tham gia hoặc rời nhóm.
- Quản lý yêu cầu tham gia nhóm dành cho quản trị viên nhóm.
- Xem hồ sơ cá nhân và bài viết theo người dùng.
- Nhận và đánh dấu đã đọc thông báo.
- Seed dữ liệu mẫu để thử nghiệm nhanh.
- **Trợ lý học tập (chatbot RAG)**: hỏi đáp dựa trên bài viết, bình luận và tài liệu (PDF/DOCX/PPTX/XLSX) của nhóm,
  kèm trích dẫn tới đúng bài/trang; chỉ dùng nội dung của các nhóm người hỏi đã được duyệt.
  Hỏi trong một nhóm (trang nhóm → "Hỏi trợ lý học tập") hoặc trên mọi nhóm (Bảng tin → "Hỏi trợ lý").
  Service Python riêng trong [`rag-service/`](rag-service/README.md) · thiết kế: [`docs/chatbot/PLAN_chatbot_rag.md`](docs/chatbot/PLAN_chatbot_rag.md).

## Công nghệ sử dụng

### Backend

- Java 17
- Spring Boot 3.5
- Spring Web
- Spring Security
- Spring Data JPA
- Spring Session Data Redis
- PostgreSQL
- Lombok
- Maven

### Frontend

- React 19
- Vite
- React Router
- Material UI
- Tailwind CSS
- Framer Motion
- Lucide React

## Cấu trúc thư mục

```text
.
├── backend/
│   ├── src/main/java/com/gr1/studynet_backend/
│   │   ├── config/        # Cấu hình bảo mật, session, CORS
│   │   ├── controller/    # REST controllers
│   │   ├── dto/           # Request/response DTO
│   │   ├── model/         # Entity JPA
│   │   ├── repository/    # Spring Data repositories
│   │   ├── security/      # Thông tin người dùng xác thực
│   │   └── service/       # Business logic
│   └── src/main/resources/application.properties
└── frontend/
    ├── src/
    │   ├── components/    # Component dùng lại
    │   ├── context/       # Auth context
    │   ├── pages/         # Các trang chính
    │   ├── services/      # API client
    │   └── utils/         # Helper frontend
    └── package.json
```

## Yêu cầu môi trường

- Java 17 trở lên
- Node.js và npm
- PostgreSQL
- Redis

Backend mặc định kết nối tới:

```properties
spring.datasource.url=jdbc:postgresql://localhost:5432/studynet_db
spring.datasource.username=postgres
spring.datasource.password=postgres
spring.data.redis.host=localhost
spring.data.redis.port=6379
```

Nếu môi trường local khác các giá trị trên, hãy chỉnh trong `backend/src/main/resources/application.properties`.

## Cách chạy project

### 1. Chuẩn bị PostgreSQL

Tạo database:

```sql
CREATE DATABASE studynet_db;
```

Hibernate đang dùng `spring.jpa.hibernate.ddl-auto=update`, nên bảng sẽ được tạo/cập nhật tự động khi backend khởi động.

### 2. Khởi động Redis

Đảm bảo Redis đang chạy ở `localhost:6379`.

Ví dụ:

```bash
redis-server
```

### 3. Chạy backend

```bash
cd backend
./mvnw spring-boot:run
```

Backend mặc định chạy tại:

```text
http://localhost:8080
```

Các API chính nằm dưới prefix:

```text
http://localhost:8080/api
```

### 4. Chạy frontend

```bash
cd frontend
npm install
npm run dev
```

Frontend mặc định chạy tại:

```text
http://localhost:5173
```

Frontend gọi API qua biến môi trường `VITE_API_BASE_URL`. Nếu không cấu hình, giá trị mặc định là:

```text
http://localhost:8080/api
```

Có thể tạo file `frontend/.env` nếu cần đổi API URL:

```env
VITE_API_BASE_URL=http://localhost:8080/api
```

## Dữ liệu mẫu

Backend có service tự tạo dữ liệu demo khi ứng dụng chạy. Ngoài ra có thể gọi các endpoint sau:

```text
POST /api/dev/seed
POST /api/dev/seed-demo
```

Một số tài khoản demo trong code dùng mật khẩu:

```text
12345678
```

Ví dụ email:

```text
an@studynet.com
binh@studynet.com
nam@studynet.com
```

## Script hữu ích

### Backend

```bash
cd backend
./mvnw test
./mvnw spring-boot:run
```

### Frontend

```bash
cd frontend
npm run dev
npm run build
npm run lint
npm run preview
```

## Ghi chú

- CORS backend hiện cho phép frontend chạy từ `http://localhost:5173` và `http://127.0.0.1:5173`.
