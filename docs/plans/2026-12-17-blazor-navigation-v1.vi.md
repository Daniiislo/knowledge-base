# Triển khai điều hướng component Blazor v1

[Bản tiếng Anh](2026-12-17-blazor-navigation-v1.md) · [Đặc tả](../specs/2026-12-17-blazor-navigation-v1.vi.md).

1. Chốt hợp đồng bằng chứng với reviewer độc lập; viết fixture giả lập đang đỏ cho namespace theo phạm vi, tên đầy đủ, metadata mặc định/tường minh, ca trùng và ngoài phạm vi, code động và RenderFragment dễ nhầm.
2. Dùng lại rào chắn byte Razor đã review và chỉ thêm ghi nhận declaration/markup cho Blazor. Giữ nguyên output các định dạng trước.
3. Chỉ phân giải trong project duy nhất đã được phép và các file imports tổ tiên theo thứ tự. Chỉ đọc metadata project hẹp khi resolver Blazor chạy, không đánh giá project.
4. So output từng byte, regression đầy đủ, đối chiếu cùng fixture với Graphify 0.9.130 và kiểm cạnh cụ thể trên mã Blazor công khai đã chốt. Ghi rõ ca không nối chủ động.
5. Review độc lập lần cuối, xử lý lỗi chặn và cập nhật kết quả song ngữ trước commit local. Không push.

Tham khảo [tên và namespace của component Blazor](https://learn.microsoft.com/en-us/aspnet/core/blazor/components/#namespaces), [namespace imports Razor](https://learn.microsoft.com/en-us/aspnet/core/mvc/views/razor#namespace).
