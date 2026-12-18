# Cấu trúc thư mục source map

Trạng thái: đã duyệt. [Bản tiếng Anh](2026-12-18-source-map-layout.md) là bản chuẩn.

Giữ nguyên CLI và JSON. Từ `tools/source_map/__main__.py` đi đến
`pipeline/build.py`: Git chọn file theo phạm vi, catalog chọn adapter,
adapter tạo dữ kiện, assembler gán ID và nối cạnh, resolver chạy sau cùng
nếu cần dữ kiện đã gom. C# độc lập vẫn dùng Roslyn theo nhóm file, không
fallback về bộ đọc khác.

Đặt reader và resolver của một định dạng cạnh nhau dưới `adapters/`. Gom
chung các định dạng dùng logic chung, như JS/TS hoặc markup .NET. Catalog
là nơi đăng ký tường minh đuôi file, đường dẫn đặc biệt và compiler
profile. Khi mở rộng, thêm adapter, một mục trong catalog và test. Không
sửa inventory hay assembler. Không nạp adapter từ repo đang được phân tích.

Thứ tự: lưu graph và query trước khi sửa, di chuyển module, tách điều phối
và ráp graph mà không đổi thứ tự kết quả, rồi so sánh và chạy regression.
Không thêm định dạng, dependency, lệnh, tính năng theo host hoặc schema
mới. [Quyết định dùng compiler](2026-12-18-source-map-compiler.vi.md) ghi
đối chiếu Graphify: giữ cách tách trích dữ kiện và dựng graph, nhưng gom
adapter KB theo định dạng mà nó xử lý.
