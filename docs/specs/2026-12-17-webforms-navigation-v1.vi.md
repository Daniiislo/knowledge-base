# Đồ thị điều hướng Web Forms v1

[Bản tiếng Anh](2026-12-17-webforms-navigation-v1.md) là bản chuẩn.

Tạo liên kết source map tĩnh từ markup UTF-8 `.aspx`, `.ascx`, và `.master` được phép. Giữ dòng và cột byte tính từ 1 theo file gốc, kể cả CRLF và BOM UTF-8 đầu file.

- Dùng `CodeBehind` hoặc `CodeFile` tường minh và `Inherits` phân biệt hoa thường để tìm đúng class C# trong file đó. Với các thuộc tính sự kiện server được hỗ trợ, chỉ nối khi có đúng một method cùng tên khai báo trực tiếp trên class đã xác định. Không suy ra method kế thừa, phần partial ngoài file đó, overload, designer sinh tự động hay tự nối sự kiện.
- Nối `MasterPageFile`, khai báo `Register Src/TagPrefix/TagName` duy nhất, và vị trí dùng control có `runat="server"`. Chỉ nối stylesheet/script nội bộ khai báo trực tiếp. Bỏ qua comment, phần thân script/style/raw-text, client handler và biểu thức ASP nhúng; không công bố giá trị thuộc tính ngoài hỗ trợ.
- Chỉ dùng file trong inventory của graph. Ưu tiên đường dẫn đúng hoa thường; riêng adapter .NET cũ có thể dò không phân biệt hoa thường nếu chỉ có một kết quả. Với `~/` phía server, dùng thư mục gần nhất có đúng một marker `.csproj` đã được phép và Git theo dõi, không mặc định về gốc repo. Chỉ dùng tên marker, không đọc nội dung. Loại URL tùy ý, đường dẫn lỗi, đích thiếu, mơ hồ, không được phép hoặc bị chuyển hướng.
- Chỉ ghi loại liên kết, vị trí và đích hoặc lý do chưa phân giải. Không xuất thuộc tính thô, code nhúng hay secret. Không đổi output ngôn ngữ cũ khi không có markup.

Nghiệm thu bằng CLI với bộ đích chính xác cho cả ba loại file, ca mơ hồ/lỗi/ngăn ngoài phạm vi và output lặp lại. Chạy Graphify 0.9.130 code-only trên cùng dữ liệu giả lập, quét bộ mã công khai đã chốt phiên bản với các đường dẫn cụ thể được phép, chạy regression đầy đủ và review độc lập. Không suy ra đã kiểm chứng runtime ASP.NET hay tích hợp plugin.
