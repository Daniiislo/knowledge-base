# Đồ thị điều hướng view Razor v1

[Bản tiếng Anh](2026-12-17-cshtml-navigation-v1.md) là bản chuẩn.

Đọc file `.cshtml` được phép qua CLI source map. Giữ dòng và cột byte gốc tính từ 1. Chưa đọc Blazor `.razor` ở bước này.

- Nối `@model` mức ngoài cùng tới kiểu C# có tên đầy đủ chính xác hoặc tên đơn được xác nhận duy nhất bằng namespace `@using` trong cùng file. Với Razor Page (`@page` cùng `@model`), kiểu trùng khớp trong file anh em `.cshtml.cs` chính xác là bằng chứng cục bộ. Không đoán tên đơn suốt app, không phân giải generic, alias, context ngầm/import hoặc directive trong code block.
- Nối `<partial name="…">` mức ngoài cùng bằng đường dẫn literal trực tiếp trong app, hoặc một ứng viên duy nhất theo vị trí quy ước Pages/Views/Areas khi chỉ dùng tên không đuôi. Giữ mơ hồ dù framework có thứ tự chọn khác. Chỉ nối một lệnh `Layout = "…";` đứng riêng trong Razor block rõ ràng khi nó là đường dẫn `.cshtml` trực tiếp và phần code bỏ qua không nhắc thêm `Layout` khiến kết luận không chắc.
- Chỉ nối script, stylesheet, hình ở mức ngoài cùng với literal `~/` trỏ đến file `wwwroot` thuộc đúng app. Không suy app root từ gốc repo, không suy request URL từ đường dẫn file hay giả định cách bố trí nội dung legacy.
- Markup và đích phải thuộc cùng phạm vi có đúng một marker `.csproj` gần nhất đã được phép. Chỉ dùng đường dẫn marker, không đọc cấu hình, quét ngoài inventory, thực thi hay dùng mạng. Phân biệt hoa thường. Giữ comment, raw text, lệnh nhúng và chuỗi C# ngoài khả năng suy luận; không nối input mơ hồ hoặc có điều kiện. Chỉ lưu vị trí và lý do, không lưu giá trị thuộc tính/code thô.
- Giữ output ngôn ngữ cũ nếu không có `.cshtml`. Nghiệm thu bằng cạnh đúng/ca âm qua CLI, đối chiếu Graphify local, mẫu mã thật công khai, regression đầy đủ và review độc lập.

Đây là điều hướng tĩnh có giới hạn, không thay thế biên dịch Razor, override cơ chế tìm view, DI, routing hay xử lý ngầm `_ViewImports`/`_ViewStart`.
