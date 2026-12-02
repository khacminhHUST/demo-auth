# Tích hợp Hicas IAM (SSO) — demo-auth trên STG

Theo tài liệu bàn giao Hicas (Phần A — SSO). **Hicas IAM là cách đăng nhập duy nhất**: app không có đăng ký,
mật khẩu hay quên mật khẩu riêng; bảng `users` chỉ là bản sao (khoá `iam_sub`) cập nhật mỗi lần đăng nhập. Mô hình: **client `web` + BFF**. Trình duyệt chỉ giữ phiên của
demo-auth (cookie refresh httpOnly). Token IAM nằm ở backend, được mã hoá trong bảng `sso_sessions`.

| Thành phần | Giá trị STG |
|---|---|
| Issuer IAM | `https://id.lakehouse-stg.hawee.com.vn` |
| Portal | `https://portal.lakehouse-stg.hawee.com.vn` |
| Launch URL (Portal mở app) | `https://test.hawee.com.vn:544/auth/sso/login` |
| redirect_uri | `https://test.hawee.com.vn:544/auth/sso/callback` |
| post_logout_redirect_uri | `https://test.hawee.com.vn:544/login` |
| Product / audience / scope | `demo-auth` / `demo-auth-api` / `demo-auth` |
| Client web (đăng nhập) | `demo-auth-web` (confidential) |
| Client machine (hỏi quyền) | `demo-auth-service` (`decisionCaller: true`, scope `iam-internal`) |
| Quyền | `demo-auth.dashboard.view`, `demo-auth.user.read` |
| Mẫu vai trò | `DemoAuthViewer` (chỉ xem), `DemoAuthAdmin` (xem + danh sách người dùng) |

## 1. Đăng ký sản phẩm (một lần, trên Portal)

1. Portal → **Platform → Products → Import** → chọn `iam/demo-auth.json` → xem **preview**. Môi trường của IAM
   STG tên là `lakehouse2-stg` (khoá trong `launchUrls` và `clients[].environments` phải đúng tên này).
2. Bật **publish** khi import để phát hành danh mục quyền và mẫu vai trò.
3. Mở trang client `demo-auth-web`, tạo **client secret**. Làm tương tự với `demo-auth-service`.
4. Bật sản phẩm `demo-auth` (giấy phép) cho tổ chức thử nghiệm. Gán vai trò cho người test, ở cấp tổ chức hoặc
   trong một dự án (app role "Xem" / "Quản trị").

## 2. Cấu hình server và deploy

Thêm vào `/opt/demo-auth/.env` trên server (không commit file này):

```
IAM_ISSUER=https://id.lakehouse-stg.hawee.com.vn
IAM_WEB_CLIENT_ID=demo-auth-web
IAM_WEB_CLIENT_SECRET=<secret của demo-auth-web>
IAM_SERVICE_CLIENT_ID=demo-auth-service
IAM_SERVICE_CLIENT_SECRET=<secret của demo-auth-service>
```

Sau đó chạy `docker compose up -d` trong `/opt/demo-auth` (hoặc chạy lại workflow Deploy). Thiếu các biến này thì
không ai đăng nhập được. Kiểm tra bằng `GET /auth/sso/status`, kết quả phải là
`{"enabled": true, "decisions_enabled": true}`.

## 3. Kịch bản test

| # | Làm gì | Kết quả mong đợi |
|---|---|---|
| 1 | `/login` → **Đăng nhập bằng Hicas IAM** | Màn đăng nhập IAM (chọn tổ chức nếu thuộc nhiều tổ chức) → về `/dashboard`, hiện tổ chức, quyền, claims |
| 2 | Đăng nhập Portal trước, rồi mở demo-auth từ một dự án | Vào thẳng, không hỏi mật khẩu (`prompt=none`), "Dự án đang mở" = dự án đó |
| 3 | Người có vai trò **Xem** | Mục "Người dùng đã đăng ký" báo `IAM từ chối quyền demo-auth.user.read: NO_PERMISSION` |
| 4 | Đổi vai trò sang **Quản trị** trên Portal, sau đó bấm **Đọc lại quyền** (hoặc chờ khoảng 15 giây để feed sự kiện tự cập nhật) | Danh sách người dùng hiện ra, không cần đăng nhập lại |
| 5 | Mở demo-auth bằng một tab ẩn danh khi chưa đăng nhập IAM | IAM trả `login_required` → app tự chuyển sang màn đăng nhập |
| 6 | **Đăng xuất ứng dụng** | Thoát demo-auth; Portal vẫn đăng nhập; mở lại demo-auth thì vào thẳng |
| 7 | **Đăng xuất toàn bộ (SSO)** | Thoát cả IAM/Portal và về `/login` |
| 8 | Đăng xuất trên Portal, sau đó tải lại demo-auth (chờ tới 5 phút để access token IAM hết hạn) | demo-auth tự đăng xuất (refresh IAM nhận `invalid_grant`) |
| 9 | Một người thuộc hai tổ chức | Mỗi lần đăng nhập chỉ gắn với một tổ chức; mở từ Portal ở tổ chức khác thì app đăng nhập lại cho tổ chức đó |

## 4. Endpoint backend

- `GET /auth/sso/login?organization=&project=`: launch URL. Bắt đầu authorization code + PKCE S256, có state và nonce.
- `GET /auth/sso/callback`: đổi code, kiểm tra id_token (chữ ký JWKS, iss, aud, nonce, at_hash) và access token
  (`typ=at+jwt`, `aud=demo-auth-api`), rồi tạo phiên.
- `GET /auth/sso/context`: claims và permission snapshot (`/internal/v1/authorization/permission-snapshots`).
- `GET /users`: với phiên SSO, mỗi lần gọi hỏi IAM `/internal/v1/authorization/decisions` cho quyền
  `demo-auth.user.read`. `TOKEN_INVALID` hoặc `TOKEN_INACTIVE` trả 401, các lý do từ chối khác trả 403, IAM lỗi trả 503.
- `POST /auth/logout?sso_everywhere=true`: thu hồi refresh token IAM và trả URL `/connect/logout`.
- Scheduler đọc `/internal/v1/context-events` mỗi 15 giây (A7.3).

Chạy local thì cần thêm `http://localhost:5173/auth/sso/callback` và `http://localhost:5173/login` vào client
`demo-auth-web` trên IAM, rồi điền `IAM_*` trong `be/.env`.
