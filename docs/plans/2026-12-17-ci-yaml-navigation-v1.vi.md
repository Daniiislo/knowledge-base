# Kế hoạch điều hướng CI YAML
1. Review đặc tả độc lập. Tạo fixture với đáp án job, needs, script và bí mật không được xuất; chạy test đỏ trước.
2. Định tuyến trước khi đọc, đọc cấu trúc theo thụt lề có giới hạn, nối đường dẫn tĩnh sau khi graph tập hợp các file cho phép. Không thêm thư viện.
3. Chạy test toàn bộ, đối chiếu Graphify cùng fixture và kiểm tra workflow Git công khai theo vị trí chính xác. Chạy lặp và review độc lập trước commit.
