# Kế hoạch điều hướng shell tĩnh v1
1. Review độc lập thiết kế, tạo fixture lỗi trước cho khai báo hàm, cạnh source có đích và ranh giới vùng mờ.
2. Viết bộ đọc shell có giới hạn, chỉ tạo dữ kiện có bằng chứng và nối đúng đường dẫn được phép. Không thêm thư viện hay chạy shell.
3. Chạy test tập trung/toàn bộ, đối chiếu Graphify 0.9.130 cùng fixture, xác nhận trên repo Git công khai và giữ cạnh CI, chạy lặp và review độc lập.
