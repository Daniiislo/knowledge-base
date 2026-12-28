# Kế hoạch: route và yêu cầu HTTP của dự án .NET

[Spec](../specs/2026-12-28-dotnet-routes-and-requests.vi.md). [Bản tiếng Anh](2026-12-28-dotnet-routes-and-requests.md) là bản chuẩn.

Kế hoạch này mang lại các liên kết của code .NET. Nó không chứng minh câu trả lời của knowledge base hay việc dùng từ plugin đã cài.

## Thứ tự

| Phần | Nội dung | Nơi thay đổi |
| --- | --- | --- |
| A | Minimal API, controller có attribute, luật khớp của ASP.NET | Helper C#, `roslyn.py`, `link.py` |
| B | Route mặc định, Web API 2 và MVC 5 | Helper C# |
| C | `HttpClient` và hàm bọc | Helper C#, `roslyn.py` |
| D | Refit, gRPC, Blazor và Razor Pages | Helper C#, ngữ cảnh dự án, bộ đọc Razor |

Với mỗi phần: viết test không đạt trước, viết code, so với các danh sách của eShop, và phá mỗi quy tắc một lần để xem có test nào nhận ra không.

## Rủi ro

| Rủi ro | Cách xử lý |
| --- | --- |
| Một địa chỉ sai trông như chắc chắn | Chỉ văn bản đã rõ mới tạo route. Mọi thứ khác đều có lý do. |
| Thiếu kiểu của package | Tên của thư viện chỉ được tính khi namespace của nó được import. |
| Luật khớp mới làm đổi liên kết của Go hoặc TypeScript | Luật dựa vào các trường mà chỉ route .NET có. So sánh map đã ghép theo từng byte. |
| Solution lớn trở nên chậm | Lập chỉ mục nơi gọi và phép gán một lần. Giới hạn số bước, số phương án và số nơi gọi được xét. Đo trên eShop. |
| Helper đã cài cũ hơn adapter | Thiếu danh sách nghĩa là chưa ai đọc, nên helper cũ vẫn chạy và không có route. |

## Điểm kiểm tra

- Đã chấp nhận: toàn bộ phạm vi .NET của spec. Phần A đến D đã được viết.
- Viết trước khi viết code: 58 route và 20 yêu cầu dự kiến của repo công khai `dotnet/eShop` tại commit `f75cb1d`.

| eShop | Dự kiến | Tìm được |
| --- | ---: | ---: |
| Route của server | 58 | 58 |
| Yêu cầu | 20 | 20 |
| Trang có `@page`, so với tìm văn bản | 13 | 13 |

- Map có nhiều hơn danh sách hai route. Cả hai là method public của controller không trả về `IActionResult`. ASP.NET cũng phục vụ chúng, nên danh sách đã sai.
- Một yêu cầu dự kiến nằm ở dòng 17 của file và được ghi ở dòng 14, nơi thông điệp được chuẩn bị. Đây là quy tắc của bộ đọc Go.
- Map có thêm 17 yêu cầu. Sáu yêu cầu thuộc một client di động có một địa chỉ cho mỗi nền tảng, nên chúng xuất hiện hai lần. Ba là lời gọi gRPC của client di động. Tám yêu cầu không có địa chỉ rõ ràng: sáu nằm trong hàm bọc của client di động, nơi địa chỉ được nối trong vòng lặp, và hai dành cho địa chỉ do người dùng cung cấp.
- Khi ghép với chính nó, eShop nối được 13 trong 14 yêu cầu của ứng dụng web và webhook. Một yêu cầu vẫn là `uncertain_route`, vì hai phiên bản API dùng chung một địa chỉ.
- Khai báo, lời gọi và quan hệ trong map của eShop không đổi. Map đã ghép của bốn repo Go và TypeScript riêng tư giống từng byte so với trước.
- Hai lần quét cho byte giống hệt. 960 file bị làm hỏng ngẫu nhiên trong 16 lần quét không làm dừng helper. Quét 547 file C# mất 5,9 giây thay vì 5,3.
- 30 test mới bao phủ các bộ đọc và cách khớp. Phá bất kỳ quy tắc nào trong 39 quy tắc của bộ đọc C# đều khiến ít nhất một test không đạt. Toàn bộ bộ test, nay bật cả compiler C#, cho cùng danh sách lỗi như `main`, và 69 test Go đều đạt.
- Helper cũ hơn vẫn chạy với adapter mới. Map của nó không có route và không có `http_calls`.
- Đã kiểm tra trên macOS arm64 với .NET SDK 11.0.101, kể cả với phiên bản ngôn ngữ C# 14. Dự án nhắm tới .NET 10.
- Chưa chạy: Windows, biên dịch bằng .NET SDK 10, một dự án .NET Framework thật, một dự án .NET riêng tư, so sánh khi chạy với Graphify, và plugin đã cài. MVC 5, Web API 2 và Refit chỉ được kiểm tra bằng file mẫu, không có package của chúng.
- Việc tiếp theo: chủ dự án xem diff. Một repo công khai thứ hai dùng controller sẽ là bài kiểm tra độc lập.
