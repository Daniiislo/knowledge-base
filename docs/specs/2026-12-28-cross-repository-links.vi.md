# Liên kết giữa các repo

Trạng thái: chủ dự án đã duyệt ngày 2026-12-28. Phần A đến phần C đã làm xong; xem điểm dừng trong kế hoạch. [Bản tiếng Anh](2026-12-28-cross-repository-links.md) là bản chuẩn. [Kế hoạch](../plans/2026-12-28-cross-repository-links.vi.md).

Spec này theo [kiến trúc sản phẩm](../PRODUCT_DESIGN.vi.md) và [quyết định về bố cục](../decisions/2026-12-18-source-map-layout.vi.md). Nó dựa trên các route của [source map cho Go](2026-12-27-go-source-map.vi.md).

## Vấn đề và khả năng cho người dùng cuối

Một dự án thường có giao diện và nhiều server nằm ở các repo khác nhau. Mỗi repo có source map riêng, và mỗi map dừng lại ở chỗ code gửi một yêu cầu HTTP. Không ai đi được từ một nút bấm tới code server phía sau, hoặc thấy được màn hình nào dùng một route.

**Khả năng cho người dùng cuối:** maintainer hoặc agent đi theo một yêu cầu từ hàm gửi nó tới route nhận nó, theo cả hai chiều, xuyên qua các repo của một dự án. Cùng bước đó cũng liệt kê các yêu cầu không có route nào nhận.

Các liên kết giúp định vị code. Chúng không giải thích quy tắc và không phải bằng chứng cho quy tắc.

## Hợp đồng của thành phần

| | Hợp đồng |
| --- | --- |
| Đầu vào | Mỗi repo một map, được dựng riêng, và một file cho biết địa chỉ nào thuộc repo nào. |
| Đầu ra | Một map mới chứa tất cả, có cạnh `requests` từ hàm gửi tới route. |
| Lệnh | `link --config FILE --output MAP` |
| Thành phần liền kề | `query`, `find` và `walk` đọc được map đã ghép mà không cần thay đổi. |
| Không đổi | Phạm vi và việc phê duyệt của từng repo. Không repo nào bị đọc lại. |

## Hành vi

### Yêu cầu trong map

Adapter nào đọc yêu cầu HTTP thì thêm danh sách `http_calls` vào map. Map không có danh sách này nghĩa là chưa ai tìm, khác với danh sách rỗng. Mỗi mục có hàm gọi, vị trí, và:

- `method`, hoặc null khi mã nguồn không xác định được;
- `base`, tên gọi của địa chỉ server: đoạn mã nguồn như `window.backendUrl`, hoặc tên thiết lập trong Go; là origin nếu địa chỉ viết đầy đủ; rỗng nếu địa chỉ nằm trên cùng server;
- `address`, đường dẫn với `{}` cho mỗi phần chỉ biết lúc chạy, bỏ query và fragment; null khi mã nguồn không xác định được;
- `conditional`, khi lời gọi có thể gửi nhiều yêu cầu khác nhau. Mỗi yêu cầu là một mục riêng.

Hai quy tắc áp dụng cho mọi ngôn ngữ:

- Hàm chuyển tiếp tham số của chính nó thành địa chỉ hoặc method là hàm bọc. Ghi yêu cầu tại nơi gọi đã truyền chuỗi viết sẵn, không ghi bên trong hàm bọc. Khi nơi gọi chỉ thêm giá trị lúc chạy, chẳng hạn một ID, yêu cầu ở lại hàm chứa địa chỉ.
- File test và code có lỗi cú pháp không gửi yêu cầu nào. Số định nghĩa và số nơi gọi được dò có giới hạn, nên cây lời gọi rộng không làm dừng lần quét. Phần còn bỏ ngỏ được tính là chưa biết.

Adapter TypeScript đọc `fetch` và `axios`:

- Đi theo hằng, template, chuỗi nối và hàm trả về địa chỉ, kể cả khi nằm ở file khác.
- Mỗi điều kiện chỉ được tính một lần, nên `id ? put(a) : post(b)` không bao giờ thành `put(b)`.
- Khi kiểu của một giá trị giới hạn nó trong vài chuỗi cố định, ghi một yêu cầu cho mỗi chuỗi.
- Một tên chỉ được tính là `axios` khi nó được import từ gói đó, và chỉ là `fetch` khi dự án không tự khai báo nó.

Adapter Go đọc gói `net/http`: `NewRequest`, `NewRequestWithContext`, cùng `Get`, `Head`, `Post` và `PostForm` của gói và của `Client`:

- Đi theo hằng, chuỗi nối, `fmt.Sprintf`, việc cắt dấu gạch chéo và hàm có một kết quả, kể cả khi nằm ở package khác.
- Chỉ đi theo một biến hoặc một field của struct khi code đã duyệt gán giá trị cho nó ở đúng một chỗ và không bao giờ lấy địa chỉ của nó. Việc nối thêm query vào địa chỉ không tính là giá trị thứ hai.
- Base là tên của thiết lập khi code đọc thiết lập đó bằng `GetString`, `Getenv` hoặc `Env`, chẳng hạn `ORDERS_URL`. Nếu không thì base là tên đầy đủ của field hoặc biến, chẳng hạn `orders.Client.BaseURL`, nên hai field trùng tên ngắn vẫn tách biệt.

### File kết nối

Địa chỉ server là một thiết lập, nên mã nguồn không cho biết repo nào trả lời. Maintainer khai báo một lần:

```json
{
  "repositories": {"web": "web.json", "orders": "orders.json"},
  "connections": [{"from": "web", "base": "window.backendUrl", "to": "orders", "prefix": "/v1"}]
}
```

`prefix` là phần đường dẫn đã nằm sẵn trong thiết lập; bỏ qua khi không có. Đường dẫn tới map tính từ vị trí của file này. Với mỗi base chưa được kết nối, lệnh in ra repo và prefix sẽ ghép được nhiều yêu cầu nhất, và chỉ đếm những yêu cầu có chuỗi cố định của chính nó khớp với chuỗi cố định của route. Lệnh không bao giờ tự dùng gợi ý.

### Ghép

Một route phù hợp khi method bằng nhau, hoặc route nhận mọi method, và từng phần của đường dẫn đều phù hợp:

- chuỗi cố định khớp với chuỗi giống hệt hoặc tham số của route; giá trị lúc chạy khớp với tham số của route;
- khi nhiều route phù hợp, route có chuỗi cố định tại điểm khác nhau đầu tiên được chọn, như router của framework được hỗ trợ;
- dấu gạch chéo ở cuối được bỏ qua, trừ khi hai route chỉ khác nhau ở dấu đó.

Mỗi yêu cầu có đúng một kết quả:

| Kết quả | Ý nghĩa |
| --- | --- |
| Đã liên kết | Đúng một route phù hợp. |
| `uncertain_route` | Giá trị lúc chạy gặp chuỗi cố định, method chưa biết, hoặc nhiều route phù hợp ngang nhau. Các ứng viên được liệt kê và không tạo liên kết. |
| `no_route` | Repo được kết nối không có route phù hợp. |
| `not_connected` | File kết nối không nhắc tới base này. |
| `dynamic_address` | Mã nguồn không xác định được địa chỉ. |

`no_route` là đầu mối, không phải kết luận. Hai map có thể thuộc hai phiên bản khác nhau, hoặc server đăng ký route theo cách mà adapter của nó báo là `dynamic_route`.

### Map đã ghép

- Mỗi ID và đường dẫn của node bắt đầu bằng tên repo, nên các đường dẫn trùng nhau vẫn tách biệt. Mỗi node cũng ghi `repository` của nó.
- Dữ kiện, lý do và chẩn đoán của từng map giữ nguyên. Provenance gốc của mỗi map được giữ dưới tên của nó, và digest của từng map đầu vào được ghi lại.
- Cùng đầu vào cho ra byte giống hệt. File đã có không bao giờ bị ghi đè.

### Trang cho map đã ghép

`view` vẽ map đã ghép với đủ ba kiểu xem như cũ. Hãy nêu thư mục của từng repo mà trang được phép hiện code:

```text
view --graph joined.json --repo web=<thư mục> --repo orders=<thư mục> --output PAGE
```

- Repo không có thư mục vẫn được vẽ, nhưng không kèm code.
- Mỗi repo có một vùng và một màu riêng. Yêu cầu giữa hai hàm có kiểu đường riêng, và người đọc có thể chỉ hiện các yêu cầu.
- Ngay dưới dòng gửi yêu cầu, trang nêu tên route. Chọn nó thì mở code của server. Yêu cầu chưa có liên kết thì nêu lý do, chẳng hạn không có route nào nhận. Các ghi chú này không thuộc mã nguồn.
- Trang cho map của một repo giữ nguyên như cũ.

## Giới hạn an toàn

- Chỉ đọc các map được nêu tên. Không bao giờ mở repo, file thiết lập hay kết nối mạng.
- Bỏ query, fragment và thông tin đăng nhập khỏi địa chỉ.
- Map đã ghép riêng tư ngang với đầu vào riêng tư nhất. Giữ nó bên ngoài các repo mà không phải ai cũng được đọc.
- Trang của map đã ghép chứa mã nguồn của nhiều repo, nên không được ghi vào bên trong repo nào trong số đó, kể cả dưới dạng `docs/kb/code-map.html` dùng chung.
- Chỉ đọc một file từ thư mục của chính repo chứa nó, và chỉ hiện khi byte của nó khớp digest trong map.

## Các phương án đã cân nhắc

| Phương án | Kết quả |
| --- | --- |
| **Ghép các map đã xong theo địa chỉ HTTP** | Được chọn. Mỗi repo giữ phạm vi, compiler và phiên bản riêng, và có thể dựng lại kết quả mà không đọc code. |
| Quét thư mục cha như một repo | Chỉ một lệnh, nhưng một phiên bản Git và một thiết lập compiler không mô tả được nhiều dự án, và khoảng trống HTTP vẫn còn. |
| Dùng file OpenAPI | Nêu tên route rõ, nhưng chỉ phủ phần có người viết ra. Sau này có thể cung cấp route cho server chưa có adapter. |
| Đọc địa chỉ từ file môi trường | Tránh được file kết nối, nhưng các file đó chứa bí mật và khác nhau theo từng môi trường. |

## Đối chiếu với Graphify

Đã xem ở Graphify v0.9.129, commit `10e7522ede1b4ddd1421bdc6c710988dfe9bc35a`: `global_graph.py`, `cross_repo_calls.py`, `cross_repo_types.py`, `tree_html.py`. Đây là đọc mã nguồn, không phải so sánh khi chạy.

| Chủ đề | Graphify | Thiết kế này |
| --- | --- | --- |
| Ghép các graph đã xong và đưa tên repo vào từng ID | Có | Giống |
| Giữ các node tách biệt, chỉ thêm cạnh | Có | Giống |
| Ghi lại khi quét những gì chỉ bước ghép mới xác định được | Có, cho lời gọi method | Giống, cho yêu cầu HTTP |
| Một kết quả rõ ràng, nếu không thì không liên kết | Có | Giống, và giữ lại lý do cùng ứng viên |
| Liên kết theo tên kiểu và method, hoặc theo kiểu dùng chung | Có | Không có; các dịch vụ riêng dùng chung địa chỉ, không dùng chung kiểu |
| Liên kết yêu cầu HTTP với route | Không thấy trong các file đã đọc | Có |
| Repo nào trả lời | Xác định theo tên | Maintainer khai báo |
| Hiện nhiều repo | Một cây có gốc riêng cho từng repo | Một hình với màu riêng cho từng repo, và các yêu cầu giữa chúng |

## Tiêu chí chấp nhận

1. Các dự án mẫu phủ từng dạng yêu cầu, hàm bọc, quy tắc ghép và kết quả nêu trên.
2. Trong hai giao diện riêng tư, 30 yêu cầu được chọn ngẫu nhiên và đọc bằng tay trước khi viết code có kết quả như dự kiến. Trong hai server riêng tư, toàn bộ yêu cầu đã được đọc bằng tay từ trước, và map có đúng những yêu cầu đó.
3. Trong một mẫu ngẫu nhiên của kết quả thật, không liên kết nào chỉ tới sai route.
4. Đi ngược từ một route tới được màn hình dùng nó, và một yêu cầu tới được code phía sau route, bằng `walk` và trên trang.
5. Map của các adapter không đọc yêu cầu giữ nguyên từng byte, trừ phiên bản công cụ.
6. Bộ test có sẵn cho kết quả như trước.

## Các phần sau

- **Các địa chỉ còn lại:** địa chỉ mà component nhận qua thuộc tính, và route mà server đăng ký từ một bảng.

## Chưa được xác lập

- WebSocket, webhook, hàng đợi, file OpenAPI và client sinh tự động.
- Instance của `axios.create`, thư viện gửi yêu cầu khác ở cả hai ngôn ngữ, và proxy bỏ bớt một phần đường dẫn.
- Hàm Go có nhiều kết quả, địa chỉ ghép bằng `net/url`, và lời gọi qua interface. Các yêu cầu đó được tính là chưa biết hoặc ở lại hàm gửi chúng.
- Trong TypeScript, hai biến có cùng cách viết được tính là một base.
- Yêu cầu trong file Vue, Razor hoặc JavaScript thường mà không có compiler TypeScript nào đọc.
- Quy tắc KB trải trên nhiều repo. KB vẫn được dựng cho từng repo.
- Dùng từ plugin đã cài.
