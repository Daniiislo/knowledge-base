# Kế hoạch điều hướng CSS @import v1
1. Review quyết định độc lập; tạo fixture lỗi trước để xác nhận liên kết, tọa độ, phạm vi và ranh giới comment, block, import đến muộn.
2. Viết bộ đọc phần đầu file có giới hạn và bộ nối đường dẫn CSS chính xác. Không thêm thư viện, không chạy mã nguồn dự án hay công cụ xử lý CSS.
3. Chạy test tập trung/toàn bộ, đối chiếu Graphify 0.9.130 trên cùng fixture, kiểm tra CSS công khai của postcss-import và giữ liên kết Razor tới CSS, chạy lặp rồi review độc lập.
