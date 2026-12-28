# Kế hoạch cho phân giải source map

Trạng thái: chủ dự án đã duyệt ngày 2026-12-28. Kế hoạch này thực hiện [spec phân giải](../specs/2026-12-28-source-map-resolution.vi.md). [Bản tiếng Anh](2026-12-28-source-map-resolution.md) là bản chuẩn.

| Bước | Phần bị ảnh hưởng | Xong khi |
| --- | --- | --- |
| 1. Báo cáo | `tools/source_map/resolution.py`, `__main__.py`, `navigation.py`, `view.py`, `view.html` | Query, walk và trang cho cùng số liệu với cùng phạm vi, và map cũ dùng được. |
| 2. Liên kết và lý do C# | `compiler/Program.cs`, `roslyn.py` | Các trường hợp constructor, lời gọi kiểu cha, `nameof`, delegate, thư viện và thiếu kiểu đều đạt. |
| 3. Ngữ cảnh C# | `context_discovery.py` | Các trường hợp giới hạn gói, phiên bản riêng, using của gói và điều kiện nền tảng đều đạt. |
| 4. Blazor và Razor | `razor/blazor`, `razor/cshtml` | Các trường hợp build props, `@using static`, tham chiếu project và `_ViewImports` đều đạt. |
| 5. Lý do Go | `golang/compiler/main.go`, `adapter.py` | Thư viện chuẩn và gói chưa nạp có lý do khác nhau. |
| 6. Hiện thực và hàm được truyền | `compiler/Program.cs`, `roslyn.py`, `assemble.py`, `view.py`, `view.html` | Các trường hợp interface, ghi đè, nhiều phần, nhiều project và hàm xử lý đều đạt, và trang hiện cả hai. |
| 7. Đo lại eShop | Chỉ trong thư mục tạm | Mục nghiệm thu 2 và 3 của spec có kết quả. |

- Viết test thất bại trước. Test qua các điểm vào có sẵn.
- Giữ logic dùng một lần tại chỗ.
- .NET SDK, các gói NuGet và eShop nằm trong thư mục tạm ngoài repo.

| Rủi ro | Cách xử lý |
| --- | --- |
| Liên kết tới class bị hiểu nhầm là constructor có viết. | Node đích giữ loại của nó, như `class`. |
| Nhiều gói hơn làm đầu vào trình biên dịch quá lớn. | Bộ quét vẫn giới hạn số tham chiếu cho một project. |
| Bảng thiếu một lý do mới. | Một test so bảng với các lý do mà mỗi adapter có thể trả về. |

## Điểm dừng hiện tại

- Đã quyết định: phạm vi của spec này, bản sao eShop tạm, .NET SDK và các gói công khai của nó.
- Bước 1 đến 7 đã xong ở máy cục bộ. Bước 6 được thêm sau lần đo đầu, chủ dự án đã duyệt. [Spec](../specs/2026-12-28-source-map-resolution.vi.md#đo-trước-và-sau) có số liệu. Không liên kết cũ nào bị mất, và hai lần quét cùng phiên bản công cụ cho byte giống hệt nhau.
- Tìm thấy khi đo và thêm vào phạm vi: một liên kết sai do thiếu kiểu gRPC, và thẻ component trong khối code.
- Test trên macOS arm64 với Python 3.13, .NET SDK 11.0.101 và Go 1.26.0: các test trình biên dịch C# lần đầu chạy trên nền tảng này và đều đạt. Bộ test vẫn có đúng 6 lỗi và 3 lỗi nạp file như trước thay đổi; chúng đến từ nền tảng hoặc phiên bản Python.
- Go: đã quét lại hai server riêng tư. Node, cạnh và vị trí lời gọi không đổi, chỉ lý do thay đổi.
- Chưa chạy: Windows, Python 3.14, bộ quét C# đóng gói sẵn và plugin đã cài. Phải build lại bộ quét đóng gói thì plugin đã cài mới có các liên kết C# mới; bộ quét cũ vẫn chạy nhưng không có chúng.
- Chưa đổi: lý do của profile trình biên dịch TypeScript, vì không có gói TypeScript để kiểm tra.
- Tiếp theo, theo mức hữu ích khi lần theo một request qua eShop: lệnh và sự kiện mà thư viện chuyển theo kiểu, như `mediator.Send`; C# bên trong 23 trên 40 file `.razor`; một repo thứ hai làm phép thử độc lập.
