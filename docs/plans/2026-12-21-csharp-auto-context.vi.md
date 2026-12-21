# Kế hoạch triển khai ngữ cảnh C# tự động

Xem [English](2026-12-21-csharp-auto-context.md) và [đặc tả](../specs/2026-12-21-csharp-auto-context.vi.md).

1. Kiểm tra kế thừa và import dạng literal, file dùng chung, thiếu framework, metadata NuGet đã duyệt và dữ liệu ngoài phạm vi.
2. Nối bản đề xuất vào runner đã cài; gắn xác nhận với metadata và phạm vi. Test việc dừng trước giả định và từ chối xác nhận cũ nếu metadata thay đổi.
3. So output của candidate cài sạch với bản ổn định và manifest đối chứng trên một ứng dụng và hai thư viện công khai. Không làm mất các đích gọi đã kiểm. Thử cài offline từ cache trống riêng.
4. Giữ nguyên release hiện tại và map cũ cho đến khi phát hành được duyệt. Có thể bỏ candidate local mà không thay đổi file nguồn hay map ban đầu.
