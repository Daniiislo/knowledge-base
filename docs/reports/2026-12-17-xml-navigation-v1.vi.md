# Kết quả kiểm định điều hướng XML v1

[Bản tiếng Anh](2026-12-17-xml-navigation-v1.md) · [Đặc tả](../specs/2026-12-17-xml-navigation-v1.vi.md) · [Kế hoạch](../plans/2026-12-17-xml-navigation-v1.vi.md)

## Fixture CLI và tương thích

Đạt 2/2 trong [test XML tập trung](../../tests/test_xml_navigation.py). Fixture quét tám manifest project và năm Web.config. Năm cạnh khai báo khớp file, dòng, cột byte và bằng chứng điều kiện; 11 vị trí khác giữ chưa phân giải. Sáu mục cấu hình trực tiếp khớp đúng vị trí, không tạo node setting lồng/custom hay lộ giá trị. Hai lần build giống từng byte. Đã kiểm BOM/UTF-8 Unicode, namespace XML legacy, tên item MSBuild viết thường, đường dẫn không an toàn, exclude/update/remove, item sinh bởi target, XML lỗi, DTD, file ngoài phạm vi, loại encoding và giới hạn đọc.

Phần graph định dạng cũ trước và sau `e4d554e` giống từng byte (SHA-256 `7ce164ebfc1145eb32d0c1d0129518f35ad9d9403f5dcff5d3ac1e23ebd5c5eb`), gồm mười cạnh dùng component Blazor. Phép so loại node, cạnh, chẩn đoán và skip từ .csproj vì đây chính là định dạng được bổ sung.

## Đối chiếu Graphify

Chạy Graphify **0.9.130** local với `extract --code-only --no-cluster` trên cùng fixture. Graphify tạo 11 cạnh `imports` từ project và một tham chiếu SDK, không có vị trí gốc trên các cạnh import project này. Kết quả cũng ghi nhận đường dẫn wildcard, escape, symbolic hoặc namespace không khớp nằm ngoài phạm vi của mình. Graphify không phân loại các file Web.config trong fixture. Đây là đối chiếu theo phiên bản và fixture, không khẳng định toàn bộ mức hỗ trợ XML của Graphify.

## Mã thật công khai

CLI khớp **7/7** khai báo tham chiếu trên năm project đã cho phép trong [eShopOnWeb](https://github.com/dotnet-architecture/eShopOnWeb/tree/4da8212117e87d808d4bbc7da6286fd2147ce606/src): Web dòng 43–46 tới ApplicationCore, BlazorAdmin, BlazorShared và Infrastructure; ApplicationCore dòng 17 tới BlazorShared; BlazorAdmin dòng 15 tới BlazorShared; Infrastructure dòng 16 tới ApplicationCore. Trên [Web.config khu Admin của Wingtip Toys](https://github.com/CoreForms/WingtipToys-Demo/blob/3acf5d406cd6f0b31d7d80bb7d17b802dd6034cc/CSharp/WingtipToys/Admin/Web.config) đã chốt phiên bản, CLI ghi đúng **1/1** mục trực tiếp (`system.web`, dòng 3 cột 3), không xuất authorization lồng hay giá trị. Cả hai lượt quét lặp lại cho graph giống từng byte, không có file bỏ qua hay chẩn đoán.

## Review độc lập và regression

Regression cuối đạt **110/110** test trong 29,181 giây. Reviewer độc lập kết luận đạt: bốn tham chiếu project và bốn mục cấu hình an toàn trên fixture riêng; bảy đích eShop và một mục Wingtip đúng theo mã công khai; thêm bốn probe hoa/thường và mười probe về ranh giới.

## Giới hạn

Cạnh project là khai báo literal trong source, không phải dependency assembly/build đã đánh giá. Không đánh giá điều kiện, import, metadata reference, runtime hay cấu hình kế thừa. Web.config chỉ xuất tên trực tiếp cố định; các XML/config khác không được mở.
