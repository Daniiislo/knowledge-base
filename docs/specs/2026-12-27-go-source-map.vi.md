# Source map cho Go

Trạng thái: chủ dự án đã duyệt ngày 2026-12-27, gồm cả hai quyết định. Phần 1 đến phần 3 đã làm xong; xem điểm dừng trong kế hoạch. Phần 2 và phần 3 có làm rõ thêm nội dung đã duyệt; xem [Điểm làm rõ từ phần 2](#điểm-làm-rõ-từ-phần-2) và [Điểm làm rõ từ phần 3](#điểm-làm-rõ-từ-phần-3). [Bản tiếng Anh](2026-12-27-go-source-map.md) là bản chuẩn. [Kế hoạch](../plans/2026-12-27-go-source-map.vi.md).

Spec này theo [kiến trúc sản phẩm](../PRODUCT_DESIGN.vi.md), [quyết định về adapter dùng compiler](../decisions/2026-12-18-source-map-compiler.vi.md) và [quyết định về bố cục](../decisions/2026-12-18-source-map-layout.vi.md).

## Vấn đề và khả năng cho người dùng cuối

Hiện một file `.go` chỉ thành một node file với lý do `unsupported_language`. Người xây kiến thức cho server Go phải tìm handler, service và phần hiện thực bằng tìm kiếm văn bản.

**Khả năng cho người dùng cuối:** người bảo trì quét các thư mục Go đã duyệt, rồi lần theo một tính năng từ route HTTP tới handler, qua các service được gọi, và qua interface tới các kiểu hiện thực nó. Bước xây kiến thức dùng kết quả này để tìm code cần đọc. Map không giải thích quy tắc và không phải bằng chứng cho quy tắc.

## Hợp đồng giữa các phần

| | Hợp đồng |
| --- | --- |
| Đầu vào | Các file `.go` và `go.mod` đã duyệt và được Git theo dõi, do luồng batch hiện có đọc dưới dạng byte. Mã nguồn thư viện chuẩn lấy từ một bản cài Go tin cậy nằm ngoài repo được quét. |
| Đầu ra | Các bản ghi node, cạnh, lời gọi và chẩn đoán hiện có, thêm loại khai báo `route` và quan hệ `implements`. |
| Nơi sử dụng | `query`, `find`, `walk`, `record-map` và `prepare`, không đổi lệnh. |

## Cách làm

Một chương trình phụ nhỏ viết bằng Go sẽ phân tích các file đã duyệt và kiểm tra kiểu bằng `go/parser` và `go/types` của thư viện chuẩn. Nó không phụ thuộc gói bên thứ ba. Python khởi chạy nó như một batch adapter, giống cách làm với TypeScript compiler, và kiểm tra mọi dữ liệu trả về.

Các gói bên thứ ba không được nạp. Chương trình phụ thay mỗi gói bằng một gói thế chỗ và đi tiếp qua các lỗi kiểu phát sinh. Gói thế chỗ chỉ giữ tên các kiểu mà method, struct và interface đã duyệt dùng tới.

### Các phương án đã cân nhắc

| Phương án | Kết quả |
| --- | --- |
| **`go/types`, không nạp gói bên thứ ba** | Khuyến nghị. Đích chính xác, không tải gì, không thêm gói. Cần một bản cài Go tin cậy. |
| `go/types`, có nạp gói bên thứ ba | Tìm được cùng các lời gọi nội bộ trong phép đo dưới đây. Chậm hơn và phụ thuộc vào cache module khớp với dự án. |
| Tree-sitter kèm quy tắc theo tên và receiver | Không cần cài Go. Thêm một gói grammar và phải viết lại các quy tắc kiểu mà thư viện Go đã có. |

### Phép đo tính khả thi

Ngày 2026-12-27, một chương trình thử dùng xong bỏ đã so hai phương án `go/types` trên hai server Goravel riêng tư. Phép đo không tính file test. Một lời gọi được coi là khớp khi vị trí và đích giống nhau ở cả hai lần chạy.

| | Server A | Server B |
| --- | ---: | ---: |
| Số file Go, không tính test | 527 | 156 |
| Lời gọi tới hàm trong repo, khi có gói bên thứ ba | 8.684 | 1.915 |
| Số lời gọi đó tìm được khi không có gói bên thứ ba | 8.683 | 1.915 |
| Đích khác nhau | 0 | 0 |
| Thời gian khi không có / có gói bên thứ ba | 10,5 s / 50,7 s | 7,9 s / 42,9 s |
| Đăng ký route dạng chuỗi có handler phân giải được | 322/323 | 91/92 |

Kết quả cho thấy bỏ gói bên thứ ba gần như không mất gì ở hai dự án này. Nó chưa đo dự án khác, file test, prefix của route hay cạnh `implements`. Mốc so sánh là bộ kiểm tra kiểu tĩnh, không phải hành vi lúc chạy.

## Hành vi

### Khai báo và lời gọi

- Ghi hàm, method, struct, interface, các kiểu có tên khác, type alias, field của struct, method của interface, biến và hằng ở cấp package, kèm nơi sở hữu.
- Chỉ tạo cạnh `calls` khi bộ kiểm tra kiểu xác định được hàm hoặc method khai báo trong các file đã duyệt. Lời gọi qua interface trỏ tới method của interface.
- Bỏ qua phép chuyển kiểu và hàm dựng sẵn, vì chúng không phải lời gọi tới mã nguồn.
- Giữ mọi lời gọi còn lại ở trạng thái chưa phân giải với một lý do: `standard_library_target`, `external_target` cho gói chưa được nạp, `dynamic_call`, `missing_type_information` hoặc `outside_scope`.
- Gán lời gọi trong hàm vô danh cho khai báo bao quanh. Lời gọi trong phần khởi tạo cấp package thuộc về biến, hoặc thuộc về file khi không có biến.
- Ghi `imports` dưới dạng namespace, giống C#.

### Module, test và điều kiện build

- Mỗi `go.mod` đã duyệt mở một module riêng tại thư mục của nó. Hai module trong một repo có thể trùng đường dẫn module, và các package của chúng không được lẫn vào nhau.
- Khi không có `go.mod` đã duyệt, chỉ phân giải lời gọi trong cùng một package và báo `module_context_missing`.
- Không đi theo `go.work`, `vendor` và `replace`. Các lời gọi liên quan giữ trạng thái chưa phân giải.
- Kiểm tra file `_test.go` cùng package của nó. Lời gọi trong test có thể trỏ tới code chính, nhưng code chính không bao giờ trỏ tới khai báo trong test.
- Xét điều kiện build cho một nền tảng được nêu rõ: mặc định `linux/amd64`, tắt cgo, có tùy chọn cho nền tảng hoặc tag khác. File ngoài nền tảng đó vẫn có node file và nhận chẩn đoán `excluded_by_build_constraint`. Định danh của map ghi lại các thiết lập này.
- File hỏng hoặc đang viết dở nhận `syntax_error` tại đúng vị trí thật và không làm dừng lần quét. Các phần hợp lệ của file được giữ lại. Khi không có tên package, file chỉ còn node file. Đường dẫn module hoặc import bị trống, có ký tự không in được hoặc dài hơn 1.024 byte thì bị bỏ qua. Định danh dài hơn 4.096 ký tự vẫn bị từ chối.

### Hiện thực interface

- Tạo `implements` từ kiểu tới interface, và từ method của kiểu tới method của interface, khi `types.Implements` xác nhận. Cả hai phải được khai báo trong các file đã duyệt.
- Bỏ qua interface rỗng và interface chỉ dùng làm ràng buộc kiểu. Nếu kiểu hoặc interface nhúng một thành phần chưa được nạp, không tạo cạnh và báo lại.
- Cạnh `implements` nghĩa là kiểu đó dùng được ở vị trí này. Nó không cho biết kiểu nào thực sự chạy.
- Chỉ so kiểu và interface trong cùng một module, hoặc trong cùng một package khi không có `go.mod` đã duyệt. Kiểu trong test có thể hiện thực interface của code chính, nhưng không cạnh nào đi từ code chính tới khai báo trong test.
- Kiểu của một gói bị thiếu chỉ khớp với kiểu có cùng đường dẫn import và cùng tên. Nếu chữ ký vẫn còn kiểu chưa biết, không tạo cạnh.
- Báo `implementation_context_missing` khi kiểu được nhúng hoặc chữ ký chưa được nạp, và `generic_implementation_unsupported` cho kiểu hoặc interface generic. Kiểu hay interface nhúng một thể hiện cụ thể, chẳng hạn `Repo[int]`, vẫn được so bình thường.
- Nối method với kiểu của nó bằng `method`, kể cả khi hai bên ở hai file khác nhau.
- Không so kiểu, interface hoặc chữ ký method có chứa lỗi cú pháp, và cũng không so kiểu lấy method từ chúng. Báo `implementation_context_missing`. Lỗi nằm trong thân hàm thì không ảnh hưởng.

### Điểm làm rõ từ phần 2

Ba gạch đầu dòng đầu tiên ở trên đã được duyệt trước khi viết code. Phần 2 giữ nguyên các quy tắc đó và thêm năm gạch cuối. Chi tiết:

- **Tên của kiểu bị thiếu.** Bộ kiểm tra kiểu coi mọi kiểu chưa biết là cùng một kiểu. Vì vậy khi dùng gói rỗng, `Save(a.X)` khớp với `Save(b.Y)`. Bảng dưới cho thấy ảnh hưởng trên hai server riêng tư. Mốc so sánh có nạp đủ gói bên thứ ba.

| Cặp kiểu và interface, không tính file test | Server A | Server B |
| --- | ---: | ---: |
| Mốc so sánh | 117 | 30 |
| Gói rỗng: tìm được / sai | 2.411 / 2.294 | 111 / 81 |
| Gói rỗng, bỏ qua chữ ký có kiểu chưa biết: tìm được / sai | 106 / 0 | 30 / 0 |
| Gói thế chỗ có giữ tên kiểu: tìm được / sai | 117 / 0 | 30 / 0 |

- **Generic.** `types.Implements` không quy định kết quả cho một kiểu generic chưa có tham số kiểu.
- **"Interface chỉ dùng làm ràng buộc kiểu"** là những interface mà Go chỉ cho phép dùng làm ràng buộc, chẳng hạn `interface{ ~int }`. Interface chỉ gồm method vẫn được so, dù dự án dùng nó làm ràng buộc.
- **Interface không được ghi là phần hiện thực của interface khác.** Một kiểu thỏa cả hai sẽ có cạnh tới từng interface.
- **Kiểu khai báo bên trong một hàm** không có khai báo trong map, nên không có cạnh.
- **Kiểu trong test của package `p` có method dùng kiểu của `p`** không có cạnh tới interface nằm trong một package import `p`. Go không cho test bên trong `p` import package đó.

### Route của Goravel

- Nhận ra lời gọi route qua đường dẫn import `github.com/goravel/framework/contracts/route` và lời gọi `facades.Route()`, không bao giờ chỉ dựa vào tên method.
- Tạo khai báo `route` đặt tên bằng method và đường dẫn đầy đủ, ví dụ `POST /v1/orders/{id}/pay`. Lời gọi của nó có loại `route_handler` và trỏ tới handler.
- Ghép prefix qua `Prefix`, `Middleware`, `Group` và các hàm nhận router làm tham số. Một hàm được gọi với hai prefix tạo ra hai route.
- Chấp nhận chuỗi viết sẵn và hằng. Khi method, đường dẫn hoặc handler được tính lúc chạy, không tạo route và báo `dynamic_route`.
- Middleware được ghi dưới dạng lời gọi, không phải quy tắc phân quyền.

### Điểm làm rõ từ phần 3

Năm gạch đầu dòng ở trên đã được duyệt trước khi viết code. Phần 3 giữ nguyên chúng. Chi tiết:

- **Cách tìm đường dẫn.** Chương trình phụ đi theo từng câu lệnh của mỗi hàm và mang theo prefix. Nó cũng mang theo hằng số mà nơi gọi truyền vào, nên `register(router, false)` không nhận các route đứng sau `if !all { return }`. Nó không bao giờ chạy code.
- **Router nào được tính.** Router lấy từ `facades.Route()` của framework, hoặc từ mọi giá trị có kiểu `Route` trong gói contracts, chẳng hạn `facades.Route()` riêng của dự án. Giá trị có kiểu `Router` có thể đã mang sẵn prefix, nên route của nó chưa xác định cho tới khi có nơi gọi truyền router vào.
- **Đường dẫn** theo driver Gin của framework: một dấu gạch chéo giữa các phần, bỏ dấu lặp và giữ dấu ở cuối.
- **Điều kiện.** Route nằm trong điều kiện, vòng lặp hoặc hàm dạng giá trị, hoặc đứng sau một lệnh return sớm, được đánh dấu `conditional`.
- **Handler.** Handler viết ngay tại route không có khai báo, nên route không có đích và mang lý do `inline_handler`, được bảng tổng kết phân giải tính vào `adapter_limit`. Handler chưa được nạp vẫn giữ route và nhận lý do của lời gọi chưa phân giải. Handler nằm trong biến hoặc do một lời gọi trả về được coi là tính lúc chạy.
- **`Resource`** trở thành sáu route: `GET`, `POST`, `GET /{id}`, `PUT /{id}`, `PATCH /{id}` và `DELETE /{id}`.
- **Hàm có lỗi cú pháp** không tạo route nào, vì bộ phân tích có thể đẩy một câu lệnh sang group khác. Các chỗ đăng ký trong đó được báo là `dynamic_route`.
- **Chưa bao gồm.** File test, file tĩnh và `Fallback` không tạo route. Router truyền cho code nằm ngoài các file đã duyệt không được lần theo và không được báo. Map không kiểm tra xem có ai gọi hàm đăng ký route hay không. Lời gọi middleware được ghi dưới hàm chứa nó, không ghi theo từng route.

## Giới hạn an toàn

- Không bao giờ chạy, build, restore, test hay sinh code cho dự án được quét, và không chạy chỉ thị toolchain của nó.
- Khởi chạy chương trình phụ từ đường dẫn tuyệt đối tin cậy với môi trường đã cắt gọn, không có thiết lập mạng và không kế thừa thiết lập Go. Chương trình phụ đọc mã nguồn từ đầu vào và chỉ mở file trong bản cài Go tin cậy.
- Từ chối chương trình phụ hoặc bản cài Go nằm trong repo được quét.
- Áp dụng giới hạn kích thước file và batch hiện có, giới hạn thời gian và kiểm tra chặt đầu ra. Nếu chương trình phụ lỗi, không ghi graph.
- Khi không dùng adapter Go, file `.go` giữ kết quả `unsupported_language` như hiện nay, để các lần quét nhiều ngôn ngữ đang chạy không bị lỗi.
- Cùng đầu vào, thiết lập và phiên bản Go thì tạo ra cùng một chuỗi byte.

## Đối chiếu Graphify

Đã đọc mã nguồn Graphify v0.9.129, commit `10e7522ede1b4ddd1421bdc6c710988dfe9bc35a`: `graphify/extractors/go.py`, `graphify/go_dispatch.py` và các hàm cho Go trong `graphify/extractors/resolution.py`. Đây là đọc mã nguồn, không phải so sánh khi chạy.

| Chủ đề | Graphify | Thiết kế này |
| --- | --- | --- |
| Tách trích xuất và lắp ráp | Có | Giống |
| Đích của lời gọi | Tree-sitter kèm quy tắc cho receiver, field và import | Bộ kiểm tra kiểu của Go |
| Hiện thực interface | So tên method; độ tin cậy giảm khi có nhiều ứng viên | So đầy đủ chữ ký; không tạo cạnh khi thiếu kiểu |
| Interface có hơn 10 kiểu khớp | Bỏ qua, vì khi đó trùng tên gần như không nói lên điều gì | Giữ lại, vì mỗi cặp khớp đều được kiểm tra |
| Method đến từ kiểu được nhúng | Không khớp | Có khớp; cạnh bắt đầu từ method được đưa lên |
| Interface nhúng interface chưa biết, rỗng hoặc có tập kiểu | Bỏ qua | Giống; interface nhúng phần chưa biết còn được báo lại |
| Kết quả ghi lại | `dispatches_to`, chỉ giữa các method | `implements` giữa các kiểu và giữa các method |
| Method truyền làm tham số | Ghi là lời gọi gián tiếp | Chỉ xử lý handler của route trong bản này |
| Route của Goravel | Lời gọi gián tiếp từ hàm đăng ký tới một method dạng giá trị như `s.Handle`; không có phương thức HTTP hay đường dẫn | Khai báo route với phương thức HTTP, đường dẫn đầy đủ và handler |

## Tiêu chí chấp nhận

1. Fixture giả bao phủ mọi quy tắc ở trên, gồm cả ca phủ định: method trùng tên, tên bị che, hai module trùng đường dẫn, thiếu `go.mod`, khai báo chỉ có trong test, nền tảng bị loại và route động.
2. Không fixture nào tạo ra đích sai. Kết quả chưa phân giải kèm đúng lý do được chấp nhận ở những chỗ spec cho phép.
3. Trên hai server riêng tư, có mặt ít nhất 99% lời gọi nội bộ tìm được khi có gói bên thứ ba, và không có đích khác nhau. Lần này tính cả file test.
4. Trên mỗi server riêng tư, 20 route chọn trước khi chạy khớp với mã nguồn về method, đường dẫn đầy đủ và handler.
5. Đầu ra graph hiện có của các ngôn ngữ khác giữ nguyên từng byte, trừ mã băm của công cụ.
6. Hai lần chạy trên đầu vào không đổi tạo ra cùng một chuỗi byte.
7. Cùng một fixture giả được chạy qua Graphify, và cả hai đầu ra được đối chiếu với mã nguồn.

Chỉ được công bố ở đây các số liệu đã làm sạch từ dự án riêng tư.

## Những gì phần việc này không chứng minh

- Cạnh nối UI với server, hoặc giữa hai server, qua HTTP.
- Một map gộp Go với một compiler thứ hai được chọn rõ, chẳng hạn compiler mà TSX bắt buộc phải có. Lệnh hiện chỉ nhận một adapter chọn rõ.
- Quét nhiều repo trong một lần.
- Các web framework Go khác.
- Đóng gói trong plugin đã cài và luồng `setup`, vốn chỉ hỗ trợ Windows x64.
- Lợi ích đo được cho việc xây kiến thức. Điều đó cần so sánh có và không có map trên cùng một tính năng.

## Các quyết định cần chủ dự án chốt

1. Dùng bộ kiểm tra kiểu trong thư viện chuẩn của Go và yêu cầu một bản cài Go tin cậy.
2. Cho phép thêm một bản ghi trung lập về ngôn ngữ cho các cạnh `implements` giữa hai file, trong model và phần lắp ráp dùng chung. Quyết định về bố cục nói adapter mới không sửa phần lắp ráp, nên đây là một ngoại lệ cần nêu rõ.
