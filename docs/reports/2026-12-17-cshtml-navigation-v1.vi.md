# Kết quả kiểm định điều hướng view Razor v1

[Bản tiếng Anh](2026-12-17-cshtml-navigation-v1.md) · [Đặc tả](../specs/2026-12-17-cshtml-navigation-v1.vi.md) · [Kế hoạch](../plans/2026-12-17-cshtml-navigation-v1.vi.md)

## Fixture CLI và tương thích

Đạt 2/2 test tập trung. [Fixture CLI](../../tests/test_cshtml_navigation.py) tạo đúng 10 cạnh trên 18 view Razor, không có cạnh Razor thừa và giữ 10 tham chiếu chưa phân giải. Output lặp lại giống từng byte. Một test riêng kiểm comment Razor/HTML, markup lồng có dấu ngoặc, raw text, chuỗi C# và layout, chuỗi argument, `await`, `do/while` và các nhánh phân cách bằng comment. Không coi markup có điều kiện là liên kết chắc chắn.

So sánh CLI trước/sau với commit `0698bbf` trên bộ giả lập C#/TS/JS/Web Forms cho output giống từng byte: SHA-256 `fb207b37773635e456122bddca067085ba01f7f0daa5786dafcefe54b5284e71`.

## Đối chiếu Graphify

Hai công cụ quét cùng bộ view. Graphify **0.9.130** chạy local bằng `extract --code-only --no-cluster`, đối chiếu [tài liệu định dạng upstream](https://docs.graphify.com/open-source/features/languages). Graphify tạo sáu tham chiếu model mang tính ký hiệu và năm cạnh namespace/import. Trong bộ này, không đích model nào của Graphify là khai báo C# cụ thể. Graphify không sinh các cạnh partial/layout/asset đã kiểm. Cả hai nhận biết directive Razor, nhưng tham chiếu ký hiệu và cạnh đến khai báo cụ thể phục vụ hai nhu cầu khác nhau. Kết quả chỉ áp dụng cho fixture và phiên bản đã nêu.

## Kiểm tra mã thật công khai

Quét tĩnh trong phạm vi giới hạn của [eShopOnWeb](https://github.com/dotnet-architecture/eShopOnWeb/tree/4da8212117e87d808d4bbc7da6286fd2147ce606/src/Web), khớp 3/3 tham chiếu:

| Bằng chứng | Đích cụ thể |
| --- | --- |
| `Pages/Basket/Index.cshtml:2`, model | `Pages/Basket/Index.cshtml.cs:11`, `IndexModel` |
| `Views/Manage/ExternalLogins.cshtml:6`, partial | `Views/Manage/_StatusMessage.cshtml` |
| `Views/Shared/_Layout.cshtml:9`, stylesheet | `wwwroot/css/app.css` |

Output lặp lại giống từng byte. Không thực thi mã được kiểm, đọc cấu hình hoặc mã khách hàng, khôi phục package hay biên dịch view.

## Review độc lập

Lượt regression cuối đạt **99/99** test trong 25,107 giây.

Reviewer kết luận đạt trong phạm vi CLI: 7/7 cạnh kiểm tra trên bộ giả lập riêng 21 đường dẫn, không tạo cạnh thừa, chẩn đoán hay lộ giá trị giả lập; 3/3 đích eShop, hai build giống từng byte; 13/13 probe miền opaque, gồm `await` lồng nhau. Không có chẩn đoán C# mới ở lượt quét mã thật.

## Giới hạn chủ động

Chỉ dùng bằng chứng trong phạm vi: chưa xác thực bằng compiler, chưa nối partial bên trong khối có điều kiện, xử lý import/layout ngầm, alias, thực thi Tag Helper, đi qua project con, lấy static root legacy hay kiểm thử host plugin. `.razor` là gate riêng.
