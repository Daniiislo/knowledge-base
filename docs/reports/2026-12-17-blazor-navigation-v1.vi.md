# Kết quả kiểm định điều hướng component Blazor v1

[Bản tiếng Anh](2026-12-17-blazor-navigation-v1.md) · [Đặc tả](../specs/2026-12-17-blazor-navigation-v1.vi.md) · [Kế hoạch](../plans/2026-12-17-blazor-navigation-v1.vi.md)

## Fixture CLI và tương thích

Đạt 5/5 test tập trung. [Fixture giả lập](../../tests/test_blazor_navigation.py) quét 21 file Blazor và tạo đúng cả 10 cạnh theo vị trí, không có cạnh thừa; 11 quan sát khác giữ trạng thái chưa phân giải. Hai lượt build giống từng byte. Ca riêng kiểm tag giả trong đối số Razor và using block, slot có tên và tag PascalCase dễ nhầm void/raw HTML, metadata namespace và marker lỗi, có điều kiện, quá lớn hay chứa DTD. Fixture Razor view dùng chung vẫn đạt 2/2.

Trên bộ fixture hỗn hợp C#/TS/JS/Web Forms/`.cshtml`, CLI trước và sau gate cho output giống từng byte so với `55f072f` (SHA-256 `be410b3560f6887b3769e5547a73a8f968d340ce0dbf22ab31bed88e38c90dda`).

## Đối chiếu Graphify

Tham chiếu [tài liệu định dạng Graphify](https://docs.graphify.com/open-source/features/languages). Chạy Graphify **0.9.130** local bằng `extract --code-only --no-cluster` trên cùng fixture. Graphify tạo 12 cạnh `calls` mang tính ký hiệu và năm import namespace. Không đích call ký hiệu nào là file component cụ thể được kiểm ở đây. Một số vị trí nằm trong comment hoặc code thô; gate này chủ động bỏ qua để không coi chữ giống tag là liên kết chắc chắn. Kết quả chỉ áp dụng cho phiên bản và fixture đã nêu.

## Mã thật công khai

Quét tĩnh 13 file `.razor` được phép trong [eShopOnWeb BlazorAdmin](https://github.com/dotnet-architecture/eShopOnWeb/tree/4da8212117e87d808d4bbc7da6286fd2147ce606/src/BlazorAdmin), khớp 2/2 liên kết cụ thể:

| Bằng chứng | Đích cụ thể | Căn cứ namespace đích |
| --- | --- | --- |
| `Shared/MainLayout.razor:9` | `Shared/NavMenu.razor` | Quy ước tên SDK project |
| `Shared/MainLayout.razor:20` | `Shared/Toast.razor` | Namespace khai báo tường minh |

Output mã thật lặp lại giống từng byte. Dùng grammar Tree-sitter C# đã duyệt để chỉ xác định dấu đóng của `@code` giúp giảm chẩn đoán từ sáu xuống ba, không đổi hai liên kết đã kiểm. Ba vị trí còn lại thuộc khối điều khiển Razor ngoài hỗ trợ (Delete, Details, List), không coi kết quả này là biên dịch Blazor toàn project. Tag `RedirectToLogin` ở `App.razor:9` nằm trong khối có điều kiện và chủ động không nối.

## Review độc lập và regression

Regression cuối đạt **104/104** test trong 26,884 giây. Review độc lập kết luận đạt: 5/5 cạnh trên fixture riêng và 16 probe âm ở vòng thứ hai; thêm sáu probe cuối về code thô, dấu đóng, tọa độ và rào chắn sau thay đổi `@code`. Mẫu eShop hẹp của reviewer đạt 2/2 cạnh, hai output giống nhau và không có chẩn đoán; lượt quét 13 file rộng hơn báo ba chẩn đoán như trên. Cả 13/13 probe Razor view trước đó vẫn đạt.

## Giới hạn

Chưa đánh giá project, render component, nối route/handler/thuộc tính, suy slot hoặc tìm component xuyên project. Tên mặc định lấy bằng chứng SDK, không khẳng định giá trị MSBuild hiệu lực trong cấu hình chưa quét. Chỉ đọc marker project khi quét Blazor trong đúng phạm vi và theo quy tắc namespace giới hạn. Chưa kiểm thử trên host plugin hay runtime ứng dụng.
