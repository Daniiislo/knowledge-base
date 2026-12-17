# Triển khai điều hướng view Razor v1

[Bản tiếng Anh](2026-12-17-cshtml-navigation-v1.md) · [Đặc tả](../specs/2026-12-17-cshtml-navigation-v1.vi.md).

1. Lưu phạm vi đã thống nhất và review độc lập hợp đồng bằng chứng. Viết fixture CLI đang đỏ với cạnh model/partial/layout/asset chính xác và ca âm về C# nhúng, phạm vi, ứng viên trùng và đường dẫn bị ngăn.
2. Thêm bộ đọc Razor thô có giới hạn, dùng lại các rào chắn markup phù hợp và giữ vị trí byte gốc. Tách ghi nhận cú pháp khỏi bước nối graph.
3. Chỉ nối đích được phép qua marker project duy nhất và node kiểu C# đã có. Tham khảo [cú pháp Razor của Microsoft](https://learn.microsoft.com/en-us/aspnet/core/mvc/views/razor) và [quy ước tìm partial](https://learn.microsoft.com/en-us/aspnet/core/mvc/views/partial#partial-view-discovery), không khẳng định giống runtime hoàn toàn.
4. Chạy test tập trung, toàn bộ regression, so output định dạng cũ từng byte, đối chiếu Graphify 0.9.130 code-only trên cùng fixture và kiểm tra điểm trên bộ mã eShop đã chốt phiên bản. Ghi khác biệt và phần chưa hỗ trợ.
5. Review độc lập, sửa lỗi chặn rồi commit local. Không push, không dùng mã khách hàng, không khẳng định tích hợp plugin.
