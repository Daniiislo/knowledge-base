# Đồ thị điều hướng JavaScript v1

[Bản tiếng Anh](2026-12-17-javascript-navigation-v1.md) là bản chuẩn.

Mở rộng khả năng điều hướng dựa trên cú pháp cho các file Git theo dõi: `.js`, `.jsx`, `.mjs`, và `.cjs`. Giữ schema, với `language: javascript` cho các file và symbol tương ứng. Dùng grammar TSX đã duyệt; đây là phạm vi trích xuất giới hạn, không phải bộ kiểm tra ECMAScript hay dependency mới.

- Đọc khai báo theo phạm vi, thành viên lớp, lời gọi thường và lời gọi trong biểu thức JSX. Nối đích cùng file và ES module tương đối khi đủ căn cứ. Lưu các lời gọi chưa xác định mà không tạo cạnh.
- Dùng đường dẫn runtime tường minh cho JavaScript, cho phép đường dẫn tương đối không có đuôi nếu chỉ có một đích JavaScript. Không thay đích import JavaScript bằng TypeScript. TypeScript giữ cách thay đuôi runtime cũ và có thể nối tới file JavaScript thật khi đích duy nhất. Không chọn theo thứ tự duyệt nếu nhiều đích hợp lệ.
- Không diễn giải type argument hay assertion của TypeScript thành lời gọi JavaScript. Phát hiện thận trọng cú pháp chỉ có trong TypeScript và không nối cạnh runtime khi không thể tin cậy file. Giữ dữ kiện khai báo đọc được và chẩn đoán.
- Không suy luận CommonJS export, biến toàn cục chia sẻ giữa script trình duyệt, cạnh từ JSX tag, template Vue, tuyến frontend → backend, package alias hay import động. Không chạy code hoặc script build.

Nghiệm thu: fixture đủ các đuôi, ca nối đúng và không nối, đường dẫn JS/TS mơ hồ, cú pháp lỗi, bẫy grammar JS/JSX và regression cho TypeScript. Chạy CLI offline trên mã JavaScript công khai đã chốt phiên bản sau khi tải, kiểm ít nhất một đích xuyên file theo source, đo chẩn đoán và tính lặp lại. So sánh cùng fixture với Graphify, sau đó review độc lập.
