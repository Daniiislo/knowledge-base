# Source map: nối đủ liên kết và đếm đúng phần chưa phân giải

Trạng thái: chủ dự án đã duyệt ngày 2026-12-28. [Bản tiếng Anh](2026-12-28-source-map-resolution.md) là bản chuẩn. [Plan](../plans/2026-12-28-source-map-resolution.vi.md).

Spec này xử lý [báo cáo review adapter](../reports/2026-12-27-source-map-adapter-review.vi.md). Nó theo [kiến trúc sản phẩm](../PRODUCT_DESIGN.md), [quyết định bố trí](../decisions/2026-12-18-source-map-layout.vi.md) và [quy tắc nghiệm thu map theo project](../decisions/2026-12-21-project-aware-source-map-acceptance.md).

## Vấn đề và khả năng cho người dùng

Map báo hàng nghìn lời gọi chưa phân giải. Phần lớn là gọi thư viện, nên con số đó không cho người bảo trì biết trong repo có thiếu liên kết hay không.

**Khả năng cho người dùng:** người bảo trì thấy bao nhiêu lời gọi tới mã nguồn, bao nhiêu ra khỏi repo và bao nhiêu adapter không xác định được, kèm lý do. Các liên kết mà mã nguồn xác định được thì đều có.

## Đo trước và sau

Repo công khai `dotnet/eShop` được quét ở commit `f75cb1d`. Bộ đáp án được tạo bằng một chương trình Roslyn riêng, dùng đủ kết quả NuGet cho từng project. Nó liệt kê mọi lời gọi và phép tạo đối tượng có đích được khai báo trong các file C# đã quét. Không có phần nào của eShop được build hoặc chạy.

| C# | Trước | Sau |
| --- | ---: | ---: |
| Lời gọi trong bộ đáp án | 7.486 | 7.486 |
| Lời gọi tới mã nguồn eShop | 1.270 | 1.270 |
| Nối đúng | 1.055 (83,1%) | 1.267 (99,8%) |
| Nối sai đích | 0 | 0 |
| Thẻ Blazor gọi tên component của eShop, đã nối | 0/18 | 17/18 |
| View model Razor gọi tên class của eShop, đã nối | 0/10 | 10/10 |
| Hàm được truyền như giá trị, như hàm xử lý route | 0/49 | 49/49 |
| Cặp kiểu và interface của eShop | 0/102 | 102/102 |
| Cặp method và method interface mà nó hiện thực | 0/139 | 139/139 |
| Method ghi đè một method của eShop | 0/28 | 28/28 |

Trong 184 lời gọi dừng ở method của interface, 183 lời gọi giờ có code phía sau. Phép tìm văn bản trên các khai báo class thấy 71 cặp class và interface; tất cả đều có trong map.

Trước thay đổi, 132 lời gọi bị thiếu vì class không viết constructor, và 63 vì class có primary constructor. Các lời gọi còn lại thiếu tham chiếu hoặc thiếu kiểu sinh tự động. Bộ đáp án có các kiểu gRPC mà công cụ công khai `protoc` sinh từ file `.proto`. Số liệu Blazor và Razor đến từ một phép tìm văn bản độc lập.

Phần vẫn còn thiếu và nguyên nhân:

- `new Program()` trong một project di động biên dịch chung nhiều class `Program` cho các nền tảng khác nhau.
- Hai lời gọi có đối số lấy từ thành viên của một kiểu gRPC sinh tự động. Map chỉ biết tên của các kiểu này.
- Một thẻ Blazor nằm trong phần con của một component thư viện, nên cũng có thể là tên tham số của component đó.

Chính bộ đáp án cũng không xác định được thêm 16 lời gọi có nhắc tên mã eShop, vì chúng phụ thuộc vào mã sinh tự động cho project di động hoặc test mà nó không có.

## Hành vi

### Báo cáo

- Mọi lệnh query, walk và trang bản đồ code dùng cùng một `resolution_summary` cho phạm vi của mình. Nó được tính từ graph đã lưu, nên map cũ dùng được mà không cần quét lại.
- Mỗi lời gọi được đếm một lần: `resolved_source`, `resolved_declaration_only` hoặc `unresolved`. Lời gọi chưa phân giải được chia thành `external_known`, `external_reference_unverified`, `external_or_implicit_legacy`, `outside_scope`, `dynamic`, `ambiguous`, `analysis_error`, `missing_context`, `adapter_limit` và `unknown`.
- Lý do mà bảng không biết được đếm là `unknown`. Không đoán gì từ tên hàm.
- Có số đếm riêng cho từng ngôn ngữ, loại lời gọi và lý do gốc. Import, thẻ component, link tài liệu và các tham chiếu khác có số đếm riêng và không bao giờ cộng vào lời gọi.
- Map không có danh sách lời gọi thì báo là không có dữ liệu, không báo là bằng 0.
- Trường, lý do, ID node và cạnh của map đã lưu giữ nguyên.

### C#

- `new X()` nối tới constructor khi có viết, còn không thì nối tới class, struct hoặc record khai báo nó. Quy tắc này áp dụng cho constructor ngầm định và primary constructor. Kiểu tách thành nhiều khai báo vẫn chưa phân giải khi không khai báo nào chứa constructor.
- Kiểu cha có đối số, như `class A(int x) : B(x)`, là một lời gọi constructor.
- `nameof(...)` không phải lời gọi nên được bỏ ra.
- Các lý do mới thay cho lý do gộp: `external_metadata_target` cho thành viên mà thư viện tham chiếu khai báo, `implicit_member` cho thành viên mà trình biên dịch thêm vào một kiểu trong mã nguồn, `dynamic_call` cho lời gọi qua delegate hoặc gắn muộn, và `missing_type_information` khi đối tượng, kiểu được tạo hoặc đối số có kiểu chưa biết.
- Lỗi chỉ chặn một liên kết khi nằm trong tên được gọi hoặc trong đối số của nó, ngoài thân lambda. Lỗi ở chỗ khác trong chuỗi gọi thì không.
- Bộ dò đi theo tối đa 512 gói cho mỗi project thay vì 64. Khi project tự nêu phiên bản, phiên bản đó được dùng, như NuGet, và plan hiện cảnh báo thay vì báo gói bị thiếu.
- Global using vô điều kiện mà một gói được tham chiếu khai báo trong metadata của nó được áp dụng.
- `IsTargetFrameworkCompatible` được tính cho framework theo nền tảng như `net11.0-windows`.
- Với mỗi mục `Protobuf`, tên các kiểu mà công cụ gRPC sẽ sinh được đọc từ file `.proto`, nếu file đó nằm trong phạm vi được duyệt. Khi thiếu chúng, `new BasketItem()` trong một dịch vụ gRPC từng bị nối tới class khác cùng tên. Bản thân công cụ không bao giờ được chạy.

### Hiện thực và hàm được truyền trong C#

- `implements` đi từ kiểu tới mỗi interface trong mã nguồn mà nó hiện thực, trực tiếp hoặc qua kiểu cha hay interface khác, và từ method của nó tới method của interface. Method do kiểu cha cung cấp cũng được nối. Interface không được liệt kê là hiện thực của interface khác.
- `overrides` đi từ method tới method trong mã nguồn mà nó thay thế. Thành viên mà trình biên dịch thêm vào record không tham gia.
- Khi một kiểu có nhiều phần, phần nêu tên kiểu cha là nơi hiện quan hệ.
- Nêu tên một method mà không gọi, ví dụ `MapGet("/items", GetItems)` hoặc `Changed += OnChanged`, là một vị trí gọi có loại `method_reference`. Cạnh của nó có quan hệ `calls` và cùng loại này, nên người đọc phân biệt được với lời gọi. Tên có thể chỉ nhiều method thì vẫn chưa phân giải. Method của thư viện, `nameof` và `-=` được bỏ ra.
- Trang bản đồ code hiện method ghi đè giống như hiện thực. Trang nói rằng method được đưa cho code khác, không nói là nó được gọi.
- Các liên kết này nghĩa là code có thể chạy ở đó. Chúng không cho biết lớp hiện thực nào thực sự chạy.

### Razor và Blazor

- `Directory.Build.props` hoặc `Directory.Build.targets` phía trên project chỉ chặn tên component khi nó đặt thứ có thể đổi các tên này.
- `@using static` không thêm namespace component nào và không còn che các namespace khác.
- Thẻ component có thể tới component của project mà project này tham chiếu.
- Thẻ component trong các khối code như `@if` và `@foreach` được ghi lại. Trước đây chúng bị bỏ qua mà không báo.
- Dòng `@using` cố định trong `_ViewImports.cshtml` áp dụng cho các view bên dưới.

### Go

- `standard_library_target` đánh dấu hàm do thư viện chuẩn đã nạp khai báo. `external_target` dùng cho gói chưa được nạp.

## Ranh giới

- Không đoán đích. Liên kết sai tệ hơn liên kết thiếu.
- Không bao giờ restore, build hoặc chạy repo được quét, và không tải gói trong lúc quét.
- Bộ quét C# cũ vẫn dùng được. Lý do gộp của nó được đếm là `external_or_implicit_legacy`.

**So sánh Graphify:** bản review mã nguồn cho C# trong [spec compilation support](2026-12-23-csharp-compilation-support.vi.md) (v0.9.130) và cho Go trong [spec Go](2026-12-27-go-source-map.vi.md) (v0.9.129) vẫn áp dụng. Graphify nối theo cú pháp và tên; thiết kế này giữ cách gắn đích của trình biên dịch. Không có so sánh khi chạy.

## Nghiệm thu

1. Mỗi nhóm và mỗi lý do mới có fixture tổng hợp, kèm trường hợp phủ định.
2. Trên eShop, không liên kết C# nào khác bộ đáp án, và mỗi liên kết thiếu được liệt kê cùng nguyên nhân.
3. Mỗi thẻ Blazor và view model gọi tên class hoặc component của eShop đều được nối, hoặc được liệt kê cùng nguyên nhân.
4. Test có sẵn cho cùng kết quả như trước, trừ chỗ chúng kiểm tra lý do cũ.
5. Cùng đầu vào cho ra byte giống hệt nhau.

## Những điều chưa được xác lập

- C# bên trong file `.razor` và `.cshtml`.
- Phương thức HTTP và đường dẫn của route. Map nối tới hàm xử lý, nhưng không nêu tên `GET /items`.
- Liên kết mà thư viện tạo theo kiểu lúc chạy, như từ `mediator.Send(command)` tới hàm xử lý của lệnh đó.
- Các repo khác. eShop được dùng để tìm ra các chỗ hổng này, nên nó không phải phép thử độc lập cho kết quả.
- Lý do của profile trình biên dịch TypeScript, vì cần một gói TypeScript để kiểm tra.
