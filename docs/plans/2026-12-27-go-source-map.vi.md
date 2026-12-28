# Kế hoạch source map cho Go

Trạng thái: chủ dự án đã duyệt ngày 2026-12-27. Phần 1 đến phần 3 đã xong; phần 4 chưa bắt đầu. Kế hoạch này thực hiện [spec source map cho Go](../specs/2026-12-27-go-source-map.vi.md). [Bản tiếng Anh](2026-12-27-go-source-map.md) là bản chuẩn.

Mỗi phần kiểm tra được riêng và kết thúc bằng một diff để review. Dừng lại sau một phần nếu phần đó không qua kiểm tra.

## Trước phần 1

- Có phê duyệt cho spec và hai quyết định trong đó.
- Có phê duyệt để cài ba gói đã ghim sẵn trong `tools/source_map/requirements.txt` vào một môi trường ảo nằm ngoài repo. Danh mục adapter import `tree_sitter`, nên thiếu các gói này thì không lệnh build nào chạy được.
- Ghi lại kết quả test hiện tại làm mốc, gồm cả các lỗi sẵn có do nền tảng hoặc phiên bản Python.

## Phần 1: khai báo, lời gọi và module

| File | Thay đổi |
| --- | --- |
| `tools/source_map/adapters/golang/compiler/main.go`, `go.mod` | Chương trình phụ đọc JSON từ đầu vào chuẩn, kiểm tra kiểu và ghi dữ kiện JSON. Chỉ dùng thư viện chuẩn. |
| `tools/source_map/adapters/golang/adapter.py` | Đường dẫn tin cậy, môi trường cắt gọn, giới hạn, kiểm tra đầu ra và định danh compiler. |
| `tools/source_map/adapters/catalog.py` | Đăng ký profile chọn rõ `go-types` cho `.go` và `.mod`. Không có adapter mặc định. |
| `tests/test_go_adapter.py`, `tests/fixtures/go/` | Các module giả và dữ kiện mong đợi. |

1. Viết test chưa đạt qua lệnh `build` và `query` cho một module có hai package.
2. Viết chương trình phụ và adapter cho tới khi test đạt.
3. Thêm ca phủ định cho trùng tên, che tên, nhúng kiểu, generic, file test, điều kiện build, hai module trùng đường dẫn, thiếu `go.mod` và lỗi cú pháp.
4. Thêm ca an toàn: chương trình phụ hoặc bản cài Go nằm trong repo, đầu ra không hợp lệ, hết thời gian và vượt giới hạn kích thước.
5. So đầu ra của các ngôn ngữ khác trước và sau thay đổi.

Profile nhận `helper` và `goroot`, cùng các tùy chọn `goos`, `goarch` và `tags`. Người bảo trì build chương trình phụ một lần bằng lệnh `go build` có hướng dẫn. Bản thân lần quét không biên dịch gì. Đuôi `.mod` chỉ áp dụng cho file tên `go.mod`; file `.mod` khác vẫn có node file và nhận một chẩn đoán.

**Hoàn thành khi:** mọi ca giả đều đạt, và các mục chấp nhận 3, 5 và 6 của spec đúng với phần lời gọi.

## Phần 2: hiện thực interface

| File | Thay đổi |
| --- | --- |
| `tools/source_map/models.py`, `pipeline/batch.py`, `pipeline/assemble.py` | Một bản ghi tùy chọn cho quan hệ giữa hai khai báo ở hai file, được kiểm tra như đích của lời gọi. |
| Chương trình phụ, adapter và test | Dữ kiện `implements` cùng các ca phủ định. |

1. Test receiver con trỏ, receiver giá trị, kiểu nhúng, method trùng tên nhưng khác chữ ký, interface rỗng và ràng buộc kiểu.
2. Xác nhận `walk` đi được từ method của interface tới phần hiện thực với `--direction in`.
3. Xác nhận đầu ra của các ngôn ngữ khác giữ nguyên từng byte.

**Hoàn thành khi:** mọi ca giả đều đạt, và 10 interface chọn trước trên một server riêng tư khớp với mã nguồn.

## Phần 3: route của Goravel

1. Test đường dẫn viết sẵn và hằng, prefix lồng nhau, chuỗi middleware, closure `Group`, router truyền vào hàm, một hàm dùng với hai prefix, route động và một kiểu không liên quan có method `Get`.
2. Thêm phần trích xuất route vào chương trình phụ, là một lượt riêng trên các file đã kiểm tra kiểu.
3. Kiểm 20 route đã chọn trước khi chạy trên mỗi server riêng tư.

**Hoàn thành khi:** mục chấp nhận 4 đúng và không route giả nào sai đường dẫn hoặc handler.

## Phần 4: so sánh và tài liệu

1. Chạy cùng fixture giả qua Graphify trong một môi trường riêng. Ghi lại chỗ khớp, chỗ cố ý khác và phần chưa kiểm. Bước này cần phê duyệt cho gói grammar Go của Graphify.
2. Ghi cách build chương trình phụ và quét một module Go vào `README.md`.
3. Ghi lựa chọn compiler đã duyệt vào `docs/decisions/`, kèm bản tiếng Việt.
4. Đối chiếu diff cuối với spec, rồi báo phần đã chạy và phần chưa chạy.

## Rủi ro

| Rủi ro | Cách xử lý |
| --- | --- |
| Thiếu kiểu của bên thứ ba làm mất một lời gọi nội bộ. | Giữ mức kiểm 99% và lý do `missing_type_information`. Nạp gói bên thứ ba là lựa chọn về sau và cần phê duyệt. |
| Kết quả khác nhau giữa các phiên bản Go. | Ghi phiên bản Go vào định danh của map. Test một phiên bản được nêu rõ. |
| Nạp thư viện chuẩn mất vài giây. | Chấp nhận trong bản này. Các lần quét đã đo mất khoảng 10 giây. |
| Quy tắc route không phủ cách viết của dự án khác. | Báo `dynamic_route`, không đoán. |

## Quy tắc khi làm

- Giữ logic dùng một lần ngay tại chỗ gọi. Chỉ tách hàm khi thật sự dùng lại hoặc khi môi trường chạy yêu cầu. Không bao giờ tách hàm chỉ để phục vụ test.
- Không đưa tên, đường dẫn và code của dự án riêng tư vào repo hay fixture.
- Chỉ commit, push, mở pull request hoặc cài gói sau khi chủ dự án phê duyệt rõ ràng.

## Điểm dừng hiện tại

- Quyết định đã duyệt: spec, cả hai quyết định của chủ dự án và việc cài ba gói đã ghim bên ngoài repo.
- Test phần 1: 34 test Go đạt trên macOS arm64 với Go 1.26.0 và Python 3.13. Bộ test có sẵn cho cùng kết quả như trước thay đổi: 382 đạt, 6 không đạt, 3 lỗi nạp file, 71 bỏ qua. Các lỗi sẵn có đến từ nền tảng, phiên bản Python hoặc thiếu cấu hình Roslyn.
- Hai server riêng tư, tính cả file test: 12.185/12.190 và 2.300/2.300 lời gọi nội bộ khớp với mốc có gói bên thứ ba, không có đích khác nhau. Bốn trong năm lời gọi thiếu đi qua interface không tên, vốn không có khai báo để trỏ tới. Lời gọi thứ năm phụ thuộc vào một kiểu của bên thứ ba.
- Test phần 2: 51 test Go và 6 test adapter dùng chung đạt trên cùng máy, trong đó 19 test là mới. Làm hỏng bất kỳ quy tắc nào trong tám quy tắc về interface đều khiến ít nhất một test không đạt. Bộ test có sẵn cho cùng danh sách lỗi như trước; hai test đạt thêm là test dùng chung mới.
- Phần 2 trên hai server riêng tư, không tính file test: 117/117 và 30/30 cặp kiểu và interface khớp với mốc có gói bên thứ ba, không có cặp sai. Mười interface chọn trước khi viết code cũng được so với kết quả tìm văn bản trong mã nguồn. Mọi cạnh đều đúng. Các kiểu chỉ trùng tên đều có chữ ký khác hoặc là văn bản nằm trong một chuỗi, trừ một kiểu trong test không thể import package chứa interface.
- Phần 2 giữ kết quả của phần 1: 12.186/12.190 và 2.300/2.300 lời gọi khớp, hơn trước một lời gọi, vì kiểu của lời gọi thứ năm nay còn giữ tên. Phép chuyển sang một kiểu bị thiếu mà khai báo có nhắc tên không còn bị ghi là lời gọi chưa phân giải. Mọi method nay đều có nơi sở hữu, kể cả khi khác file.
- Các lần quét lặp lại cho kết quả giống hệt nhau. Đầu ra của fixture Markdown, JavaScript và TypeScript không đổi, trừ mã băm của công cụ.
- Giới hạn đã biết: hai server báo 66 và 12 kiểu có nhúng một kiểu bị thiếu, phần lớn là model cơ sở dữ liệu. `query` in mọi chẩn đoán của map, nên đầu ra của nó dài thêm bấy nhiêu mục.
- Bản sửa sau khi merge phần 1 theo review: file viết dở, chú thích `//line` đứng trước lỗi cú pháp hoặc đường dẫn module, import không dùng được không còn làm dừng lần quét. Khi chưa có phần 2, 38 test Go đã chạy trên Windows x64 với Go 1.26.12 và Python 3.14; ba test trong đó dùng chương trình giả kiểu POSIX nên bị bỏ qua ở đây.
- Phần 2 sau lần merge đó: interface hoặc chữ ký method bị hỏng có thể khớp chỉ nhờ phần còn hợp lệ, ví dụ khi dấu xung đột của Git cắt ngang một interface. Nay các khai báo như vậy được báo lại thay vì đem so. Toàn bộ 56 test Go đạt trên macOS arm64, và map của hai server riêng tư không thay đổi.
- Test phần 3: 69 test Go đạt trên macOS arm64 với Go 1.26.0 và Python 3.13, trong đó 13 test cho route. Làm hỏng bất kỳ quy tắc nào trong mười quy tắc về route đều khiến ít nhất một test không đạt. Bộ test có sẵn cho cùng danh sách lỗi như trước. 4.000 file route bị làm hỏng ngẫu nhiên không làm dừng chương trình phụ.
- Phần 3 trên hai server riêng tư: 20 route mỗi server, được chọn và đọc bằng tay trước khi viết code, đều khớp về phương thức HTTP, đường dẫn đầy đủ và handler. Một bộ đọc riêng dựa trên văn bản tìm được 336 và 92 route. Map có đủ tất cả, cùng ba route nữa viết trên hai dòng và đã được xác nhận trong mã nguồn. Hai trong 431 route có handler viết tại chỗ.
- Một server đăng ký 17 route từ một bảng trong vòng lặp. Map báo bốn dòng đăng ký là `dynamic_route` và không nêu tên route nào trong 17 route đó.
- Số method controller chưa thấy ai gọi giảm từ 290 xuống 22 ở server lớn hơn: 17 handler trong bảng, bốn method của kiểu lỗi và một handler không có route. Kết quả của phần 1 và phần 2 không đổi, và thời gian quét vẫn như cũ.
- Phần 3 đặt trên thay đổi [phân giải source map](2026-12-28-source-map-resolution.vi.md): toàn bộ 69 test Go đạt, và bộ test cho cùng danh sách lỗi như `main`. Map của hai server riêng tư chỉ đổi một điểm: lời gọi tới thư viện chuẩn nay mang lý do `standard_library_target`.
- Chưa chạy: phần 2 và phần 3 trên Windows hoặc Python 3.14, các phiên bản Go ngoài 1.26, so sánh với Graphify, đầu ra C# với Roslyn và kiểm tra plugin đã cài.
- Một phần của phần 4 đã xong: [hướng dẫn sử dụng](../GUIDE.vi.md#go) giải thích cách build chương trình phụ và quét dự án Go, và [báo cáo đo](../reports/2026-12-28-source-map-measurement.vi.md) lặp lại các phép kiểm tra của cả ba phần trên mã cuối cùng.
- Việc tiếp theo: chủ dự án xem diff của phần 3, sau đó làm phần 4.
