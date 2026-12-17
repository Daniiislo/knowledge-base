# Triển khai đồ thị Web Forms v1

[Bản tiếng Anh](2026-12-17-webforms-navigation-v1.md) · [Đặc tả](../specs/2026-12-17-webforms-navigation-v1.vi.md).

1. Đo output C#/JS/TS trước thay đổi. Thêm fixture CLI cho đích Web Forms chính xác, ca không nối, xuống dòng/encoding và đường dẫn ngoài phạm vi.
2. Đăng ký bộ đọc byte tách khỏi Tree-sitter. Chỉ đọc tag/directive hỗ trợ, giữ vị trí gốc, bỏ qua comment và thân block thô, không render hay thực thi thuộc tính. Gửi dữ kiện có cấu trúc sang resolver riêng.
3. Nối từ inventory graph đã duyệt và cạnh sở hữu C#. Không mở manifest project, assembly hay nguồn ngầm khác. Giữ nguyên hành vi C#/JS/TS.
4. Chạy oracle fixture, kiểm output cũ và toàn bộ regression. Chạy Graphify 0.9.130 trên cùng dữ liệu giả lập và kiểm mã Web Forms công khai đã chốt phiên bản qua CLI.
5. Review độc lập, xử lý phát hiện và ghi benchmark/giới hạn song ngữ trước commit local đã được phép. Không push.

Tham khảo [định dạng Graphify](https://docs.graphify.com/open-source/features/languages), [code-behind ASP.NET](https://learn.microsoft.com/en-us/troubleshoot/developer/webapps/aspnet/development/code-behind-model) và [đăng ký user control](https://learn.microsoft.com/en-us/previous-versions/aspnet/sbz9etab%28v%3Dvs.100%29).
