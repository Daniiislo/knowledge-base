# Route và yêu cầu HTTP của dự án .NET

Trạng thái: chủ dự án duyệt ngày 2026-12-28, sau đó mở rộng thành toàn bộ phạm vi .NET dưới đây. [Bản tiếng Anh](2026-12-28-dotnet-routes-and-requests.md) là bản chuẩn. [Kế hoạch](../plans/2026-12-28-dotnet-routes-and-requests.vi.md).

Spec này tuân theo [kiến trúc sản phẩm](../PRODUCT_DESIGN.vi.md), [quyết định về compiler](../decisions/2026-12-18-source-map-compiler.vi.md) và [quyết định về bố cục](../decisions/2026-12-18-source-map-layout.vi.md). Nó bổ sung C# vào [liên kết giữa các repo](2026-12-28-cross-repository-links.vi.md), và các quy tắc ở đó vẫn giữ nguyên.

## Vấn đề và khả năng cho người dùng cuối

Bộ đọc C# biết các hàm, lời gọi và interface. Nó chưa biết địa chỉ nào đi tới một hàm, hoặc một hàm gọi địa chỉ nào. Vì vậy một server .NET chưa nối được với giao diện của nó hay với server khác.

**Khả năng cho người dùng cuối:** người bảo trì hoặc agent lần theo một yêu cầu đi vào server .NET rồi đi ra tiếp, xuyên qua các repo, bằng những lệnh đã có.

Map chỉ ra vị trí của code. Nó không giải thích quy tắc nghiệp vụ và không phải bằng chứng cho quy tắc đó.

## Hợp đồng của thành phần

| | Hợp đồng |
| --- | --- |
| Đầu vào | Các file C# đã duyệt, và ngữ cảnh dự án nếu có. Không chạy code dự án, analyzer hay generator nào. |
| Đầu ra | Khai báo `route` kèm một lời gọi loại `route_handler`, và danh sách `http_calls`, giống như bộ đọc Go. |
| Mới trên node route | `ignore_case`, và `accepts` cho mỗi tham số route có ràng buộc: `integer`, `guid`, `boolean`, `letters`, `version` hoặc `other`. |
| Thành phần liền kề | `find`, `query`, `walk`, `link` và `view` giữ nguyên tùy chọn. |
| Không đổi | Khai báo, lời gọi và quan hệ của C#. Map của Go và TypeScript. |

## Route

Một route có tên gồm method và đường dẫn đầy đủ, ví dụ `GET /api/items/{id}`. Ràng buộc và giá trị mặc định không nằm trong tên: `{id:int?}` thành `{id?}`, còn `{*path}` giữ nguyên. Dấu gạch chéo ở cuối được bỏ, vì ASP.NET bỏ qua nó.

| Nguồn | Những gì được đọc |
| --- | --- |
| Minimal API | `MapGet`, `MapPost`, `MapPut`, `MapDelete`, `MapPatch`, `MapMethods` và `Map` trên một router, kèm tiền tố của `MapGroup` |
| Controller của ASP.NET Core | `[Route]`, `[HttpGet]` và các attribute method khác, `[AcceptVerbs]`, `[NonAction]`, `[ActionName]`, `[Area]`, và các token `[controller]`, `[action]`, `[area]` |
| Route mặc định của ASP.NET Core | `MapControllerRoute`, `MapDefaultControllerRoute` và `MapAreaControllerRoute` |
| Web API 2 (.NET Framework) | `[RoutePrefix]`, `[Route]`, `MapHttpRoute`, và tên method bắt đầu bằng `Get`, `Post`, v.v. |
| MVC 5 (.NET Framework) | `[RoutePrefix]`, `[Route]`, `[RouteArea]`, `MapRoute`, và area |
| gRPC | Các method của lớp dịch vụ ghi đè lớp cơ sở được sinh ra, dưới dạng `POST /package.Service/Method`. Địa chỉ lấy từ file `.proto` đã duyệt của dự án, hoặc từ code được sinh ra nằm trong repo. |
| Blazor và Razor Pages | `@page`, là địa chỉ của file cho mọi method. Vị trí bên dưới `Pages`, và area, cho Razor Page đường dẫn của nó. |

Quy tắc:

- **Router nào được tính.** `WebApplication` không có tiền tố. Một nhóm thêm tiền tố của nó. Router mà một hàm nhận vào mang tiền tố của từng nơi gọi; nếu không có nơi gọi nào trong các file đã duyệt thì route của nó được báo là `dynamic_route`. Method của thư viện trả về đúng kiểu router của nó thì giữ nguyên tiền tố. Mọi nguồn router khác là không xác định.
- **Chỉ văn bản đã rõ.** Đường dẫn hoặc method được tính lúc chạy thì không tạo route và được báo là `dynamic_route`.
- **Hàm xử lý.** Hàm có tên và hàm viết ngay tại route đều được liên kết. Hàm xử lý nằm trong biến thì để ngỏ kèm lý do.
- **Route mặc định.** Mỗi action không có route riêng nhận các địa chỉ mà mẫu cho nó, kể cả dạng ngắn, như `/`, `/Home` và `/Home/Index/{id?}`. Controller không có địa chỉ nào trong các file đã duyệt được báo là `dynamic_route`.
- **Thiếu kiểu của thư viện.** Package của dự án .NET Framework thường không có sẵn. Khi đó một attribute hoặc kiểu cơ sở chỉ được tính theo tên nếu file, hoặc một global using, nêu namespace của thư viện và dự án không tự khai báo tên đó.
- **Điều kiện.** Route nằm trong điều kiện, vòng lặp hoặc sau một lệnh trả về sớm được đánh dấu `conditional`.

## Yêu cầu HTTP

Hai quy tắc của phần liên kết giữa các repo vẫn đúng ở đây: yêu cầu được ghi tại nơi gọi cung cấp văn bản cố định, và code test không gửi yêu cầu nào. Ở đây, code test là mọi file của một dự án, hoặc từng file riêng lẻ khi không có ngữ cảnh dự án, có khai báo test của xUnit, NUnit hoặc MSTest.

| Nguồn | Những gì được đọc |
| --- | --- |
| `HttpClient` | Các method cho từng động từ, phần mở rộng JSON, `Send` và `SendAsync` với `HttpRequestMessage` |
| Refit | Mỗi method của interface có `[Get]`, `[Post]`, v.v. Method của interface là nơi gửi yêu cầu. |
| gRPC | Mỗi lời gọi của client được sinh ra |

Địa chỉ được lần theo qua hằng số, văn bản nối và nội suy, `string.Format`, `Uri`, dấu gạch chéo bị cắt, hàm có một kết quả, và các biến, trường, thuộc tính chỉ nhận giá trị ở đúng một chỗ.

Base là mục đầu tiên dưới đây mà mã nguồn xác định được:

1. phần gốc của một địa chỉ đầy đủ;
2. `BaseAddress` của client, lấy từ `AddHttpClient`, `AddRefitClient` hoặc `AddGrpcClient`, hoặc từ một phép gán;
3. tên của thiết lập, ví dụ `CatalogUrl` cho `configuration["CatalogUrl"]`;
4. tên đầy đủ của lớp client, trường hoặc biến.

Đường dẫn trong `BaseAddress` được nối theo cách của `HttpClient`: địa chỉ bắt đầu bằng dấu gạch chéo sẽ thay thế nó.

## Cách khớp trong `link`

- Văn bản cố định của route có `ignore_case` khớp với văn bản viết hoa hay thường đều được.
- `{id?}` khớp khi có và khi không có phần cuối. `{*path}` khớp với số phần bất kỳ và nhường mọi route khác.
- Phần như `v{version}` khớp với văn bản có cùng các ký tự cố định.
- Văn bản cố định mà tham số không nhận thì không khớp, ví dụ `items/new` và `{id:int}`. Khi không kiểm tra được ràng buộc, kết quả là `uncertain_route`.
- Route không có các trường này khớp như trước.

## Giới hạn an toàn

- Chỉ đọc các file đã duyệt. Không bao giờ đọc file thiết lập, vì chúng chứa bí mật.
- Giới hạn: 8 bước từ giá trị này sang giá trị kế tiếp, 16 phương án cho một yêu cầu, và 200.000 nơi gọi được xét. Phần còn lại được tính là chưa biết.
- Helper trả về vị trí và văn bản ngắn. Adapter đối chiếu từng dòng với mã nguồn, như với lời gọi.

## Không bao gồm

- RestSharp, Flurl, `WebClient`, `WebRequest`, OData, SignalR, WCF, Carter và FastEndpoints.
- Yêu cầu nằm trong code của file `.razor` và `.cshtml`.
- Quy ước viết lại route lúc chạy. Dự án dùng `IOutboundParameterTransformer` nhận `dynamic_route` cho các route có token.
- Middleware, `UsePathBase` và reverse proxy.

## Đối chiếu với Graphify

Đã xem Graphify v0.9.130, commit `8eb5e25e13da200fd8bef51aa07a45626f690acc`: `extractors/csharp.py`, `extractors/razor.py`, `extractors/engine.py`, `extract.py` và `cross_repo_calls.py`. Đây là xem mã nguồn, không phải so sánh khi chạy.

| Chủ đề | Graphify | Thiết kế này |
| --- | --- | --- |
| Attribute của method C# | Thu thập tên của chúng | Đọc thành route, kèm tham số |
| Route của ASP.NET, và yêu cầu HTTP | Tìm `MapGet`, `MapGroup`, `HttpGet`, `RoutePrefix`, `HttpClient` và `BaseAddress` không thấy quy tắc nào như vậy | Có |
| Cách gắn một cái tên | Theo tên sau khi phân tích cú pháp | Theo compiler; chỉ theo tên khi thiếu thư viện mà file đã import |

## Tiêu chí chấp nhận

1. Dự án mẫu bao phủ mỗi nguồn và quy tắc ở trên, kèm các trường hợp phủ định.
2. Trên repo công khai `dotnet/eShop` tại commit `f75cb1d`, route và yêu cầu khớp với hai danh sách được viết tay từ mã nguồn trước khi viết code. Mọi khác biệt đều được giải thích.
3. Khai báo, lời gọi và quan hệ trong map của eShop không đổi. Map của dự án Go và TypeScript giống từng byte.
4. Lần quét thứ hai cho byte giống hệt, và file bị làm hỏng ngẫu nhiên không làm dừng helper.
5. Bộ test sẵn có cho kết quả như trước.

## Chưa được xác lập

- Một dự án .NET Framework thật, một dự án .NET riêng tư, và plugin đã cài trên Windows. eShop đã được dùng trong các phần việc trước, nên không phải bài kiểm tra độc lập.
