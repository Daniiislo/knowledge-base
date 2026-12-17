# Đặc tả điều hướng CI YAML v1
Chỉ đọc .gitlab-ci.yml ở gốc và .github/workflows/*.yml hoặc *.yaml trực tiếp. Lập graph cho job, needs nội bộ có tên tĩnh và script GitHub đơn giản trong phạm vi. Không chạy workflow, Includes hoặc lệnh, không xuất bí mật.
Giới hạn dung lượng, giữ tọa độ byte gốc kể cả BOM/CRLF. Không tạo dữ kiện khi cấu trúc cần đọc mơ hồ. Giữ block scalar nguyên trạng, không phân tích lệnh bên trong. Quan hệ chỉ là khai báo tĩnh.
