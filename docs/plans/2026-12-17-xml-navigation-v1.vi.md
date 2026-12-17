# Triển khai điều hướng XML cho project và cấu hình v1

[Bản tiếng Anh](2026-12-17-xml-navigation-v1.md) · [Đặc tả](../specs/2026-12-17-xml-navigation-v1.vi.md).

1. Review độc lập giới hạn đọc/xuất dữ kiện, viết fixture CLI đang đỏ cho namespace MSBuild, điều kiện, đường dẫn literal, cấu trúc/bảo mật cấu hình và XML lỗi.
2. Chỉ định tuyến file project/config hỗ trợ. Dùng Expat đọc theo sự kiện với namespace, vị trí byte gốc và loại khai báo không an toàn. Tách ghi nhận tham chiếu project khỏi cấu trúc cố định của config.
3. Chỉ nối theo inventory graph được phép và chính xác, không đọc nguồn import hay chạy MSBuild. Giữ hành vi namespace Blazor và dữ kiện graph định dạng cũ.
4. Chạy test tập trung/toàn bộ, đối chiếu Graphify 0.9.130 code-only, so byte và kiểm nguồn công khai cố định phiên bản cho từng định dạng nếu có.
5. Review độc lập lần cuối, sửa lỗi và ghi bằng chứng song ngữ trước commit local. Không push, thực thi runtime hay thêm dependency.

Tham khảo [MSBuild ProjectReference](https://learn.microsoft.com/en-us/visualstudio/msbuild/common-msbuild-project-items#projectreference) và [cấu trúc cấu hình ASP.NET](https://learn.microsoft.com/en-us/previous-versions/aspnet/w7w4sb0w%28v%3Dvs.100%29).
