# Điều hướng shell tĩnh v1
Chỉ đọc file .sh và .bash UTF-8 được phép, do Git theo dõi, tối đa 256 KiB. Ghi vị trí hàm đơn giản đã đóng đúng cấu trúc và lệnh dot/source đầu file có mốc đường dẫn rõ ràng. Đây là dữ kiện viết trong file, không phải hàm hay lệnh được chạy.
Mốc script đầu vào đòi hỏi chạy qua đường dẫn có dấu gạch chéo, thư mục ổn định và không bị tách từ hay glob làm đổi tên file. Không suy từ CWD/PATH hoặc áp dụng khi source script đầu vào. Dạng BASH_SOURCE cần đúng file nguồn Bash. Chỉ nối đích .sh/.bash chính xác trong phạm vi.
Không lấy chữ giả từ chuỗi, comment, substitution, here-doc hoặc here-string. Không chạy shell hay xuất nội dung lệnh.
