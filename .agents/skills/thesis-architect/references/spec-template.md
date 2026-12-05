# Mẫu Đặc Tả Kỹ Thuật Đồ Án (`PROJECT_SPEC.md`)

Sử dụng cấu trúc dưới đây khi khởi tạo hoặc nâng cấp lớn cho bất kỳ đồ án phần mềm nào:

```markdown
# ĐẶC TẢ KIẾN TRÚC & LỘ TRÌNH: <TÊN ĐỀ TÀI>

## 1. Tổng quan & Giá trị Thực tiễn
- **Bài toán giải quyết:** <Mô tả ngắn gọn nỗi đau thực tế>
- **Công nghệ sử dụng:** <Frontend / Backend / Database / Thư viện chuyên biệt>
- **Điểm nhấn kỹ thuật ăn điểm Hội đồng:**
  1. <Điểm nhấn 1 — ví dụ: Xử lý bất đồng bộ / AI / Tối ưu truy vấn / Đối chiếu dữ liệu>
  2. <Điểm nhấn 2 — ví dụ: Bảo mật RBAC + Audit Log / Xuất báo cáo PDF QR / Excel đa sheet>

## 2. Lược đồ Cơ sở Dữ liệu (ERD)
```mermaid
erDiagram
    USERS ||--o{ MAIN_RECORDS : creates
    USERS {
        int id PK
        string email UK
        string password_hash
        string full_name
        string role
        string preferences_json
        datetime created_at
    }
    MAIN_RECORDS {
        int id PK
        int user_id FK
        string code UK
        string status
        datetime created_at
        datetime updated_at
    }
```

## 3. Ma trận Phân quyền (RBAC)
| Chức năng / Tài nguyên | Khách (Chưa đăng nhập) | Người dùng chuẩn | Quản trị / Giảng viên / Nhân viên |
| :--- | :---: | :---: | :---: |
| Xem trang giới thiệu / Tra cứu mã công khai | Có | Có | Có |
| Tạo & Quản lý dữ liệu cá nhân | Không (`401`) | Chỉ dữ liệu của mình | Toàn quyền theo phạm vi phụ trách |
| Phê duyệt / Xử lý lô / Thống kê tổng hợp | Không (`401`) | Không (`403`) | Có |

## 4. Chu trình Trạng thái Nghiệp vụ
```mermaid
stateDiagram-v2
    [*] --> Draft
    Draft --> Submitted: Gửi yêu cầu
    Submitted --> Approved: Phê duyệt
    Submitted --> NeedsRevision: Yêu cầu chỉnh sửa
    NeedsRevision --> Submitted: Nộp bản cập nhật
    Approved --> [*]
```

## 5. Danh mục API Trọng tâm & Ngoại lệ Cần Chặn
- `POST /api/v1/auth/...`: Đăng ký, đăng nhập JWT, quên mật khẩu (có nhánh fallback cục bộ khi offline).
- `GET/POST/PATCH /api/v1/...`: Phân trang, lọc đa chiều (ngày, trạng thái, từ khóa không dấu), chống IDOR.
- `GET /api/v1/.../export`: Xuất báo cáo `.XLSX` / `.CSV` (UTF-8 BOM) / `.PDF`.

## 6. Lộ trình Triển khai Theo Đợt
- [ ] **Đợt 1 — Nền tảng CSDL, Xác thực JWT/RBAC & Dữ liệu mẫu thực tế**
- [ ] **Đợt 2 — Luồng nghiệp vụ cốt lõi & Giao diện chính sạch chuẩn Product**
- [ ] **Đợt 3 — Tiện ích nâng cao (Thống kê, So sánh/Đối chiếu, Xuất PDF/Excel)**
- [ ] **Đợt 4 — Tối ưu trải nghiệm (Phím tắt/Tìm nhanh), Bọc thép bộ Test & Sẵn sàng Demo**
```
