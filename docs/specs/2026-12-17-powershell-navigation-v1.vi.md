# Điều hướng PowerShell v1
Chỉ đọc .ps1 UTF-8 được phép, do Git theo dõi, tối đa 256 KiB. Ghi khai báo hàm cấp ngoài đã đóng, có scope rõ hoặc mặc định. Chỉ nối dot-source qua biến gốc file và đường dẫn .ps1 tương đối tĩnh. Không suy CWD/provider, chạy lệnh, nạp module hoặc xuất nội dung lệnh.
Cô lập comment, chuỗi, here-string, escape, nội suy, cấu trúc lồng và stop-parsing, giữ cột byte gốc. Chỉ mô tả dữ kiện tĩnh, không khẳng định hành vi chạy.
