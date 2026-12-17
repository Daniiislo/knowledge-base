# Tham chiếu project XML và cấu trúc Web.config v1

[Bản tiếng Anh](2026-12-17-xml-navigation-v1.md) là bản chuẩn.

Chỉ đọc file `.csproj` được Git theo dõi và được phép, cùng tên chính xác `Web.config` hoặc `web.config`. Giới hạn đọc 256 KiB; chỉ chấp nhận XML UTF-8 đúng cú pháp, có thể có BOM. Không mở XML/config khác. Không chạy MSBuild, không áp dụng cấu hình, không mở nguồn bên ngoài hay xử lý DTD/entity, không giữ giá trị thô.

- Đọc `ProjectReference Include` literal không namespace cho thuộc tính, nằm trực tiếp trong `ItemGroup` ở cấp project, thuộc hình thức SDK/XML không namespace hoặc namespace MSBuild legacy. Chuẩn hóa slash/backslash và nối tới đúng file `.csproj` Git được phép trong repo. Loại đường dẫn tuyệt đối/drive/UNC, wildcard/danh sách/property, đích không hợp lệ/ngoài phạm vi và thao tác không literal.
- Ghi vị trí byte gốc của thẻ mở. Chỉ ghi có `Condition` ở project/group/reference, không đánh giá hay xuất biểu thức. Cạnh thể hiện khai báo, không khẳng định dependency build/assembly thực tế hay vô điều kiện. Không nối `Update`, `Remove`, `Exclude`, item sinh từ target hay `Choose`.
- Với Web.config, chỉ ghi tên mục trực tiếp có trong allowlist cố định dưới gốc `configuration` không namespace, kèm vị trí gốc. Không ghi settings lồng, tên mục custom, thuộc tính, text, connection string, giá trị app settings, đường dẫn như `configSource` hay cấu hình kế thừa.
- Chỉ hoàn tất dữ kiện sau khi parse thành công hết tài liệu. File lỗi, encoding/namespace ngoài hỗ trợ hoặc cú pháp không an toàn không được nối. Chỉ dùng thư viện chuẩn.

Nghiệm thu vị trí/đường dẫn synthetic chính xác, ca âm, review độc lập, đối chiếu Graphify code-only và mẫu công khai đã chốt phiên bản. Kiểm output byte-stable của các định dạng đã hỗ trợ; file project được phép có thêm cấu trúc XML đúng theo phạm vi mới. Không khẳng định tích hợp runtime.
