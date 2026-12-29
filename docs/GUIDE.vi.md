# Hướng dẫn sử dụng

[Bản tiếng Anh](GUIDE.md) là bản chuẩn · [README](../README.md) · [Số đo về độ đúng và tốc độ](reports/2026-12-28-source-map-measurement.vi.md)

Plugin cho agent viết code hai thứ: **Knowledge Base** (KB), chứa các quy tắc của dự án kèm nguồn, và **source map**, cho biết code nằm ở đâu và nối với nhau ra sao.

## Các lệnh

Trong Claude Code, gõ `/kb:<tên>`. Trong Codex, gõ `$` rồi chọn `kb:<tên>`. Mọi lệnh chỉ chạy khi bạn yêu cầu.

| Lệnh | Dùng khi bạn muốn | Cần có |
| --- | --- | --- |
| `kb:init` | tạo KB cho dự án, chạy tiếp sau khi bị ngắt, thêm mảng, hoặc chỉ tạo source map | Windows x64, Git, Python 3.14 bản 64-bit |
| `kb:ask` | nhận câu trả lời kèm nguồn | Một KB |
| `kb:update` | cập nhật theo code và tài liệu đã đổi, ghi lại một quyết định, hoặc sửa một quy tắc sai | Như `kb:init`, và thư mục riêng tư của lần dựng |
| `kb:trace` | tìm một hàm hoặc route, xem ai gọi nó, lần theo nó đi tới đâu | Một map, Python 3.11 trở lên |
| `kb:link` | ghép map của giao diện với map của các server | Map của chúng, Python 3.11 trở lên |
| `kb:view` | xem map dưới dạng một trang | Một map, Python 3.11 trở lên |
| `kb:about` | xem danh sách này trong agent | Không cần gì |

Bạn viết điều mình muốn ngay sau lệnh, ví dụ:

```text
/kb:init     Dùng src và tests, cùng tài liệu trong docs/references.
/kb:ask      Khi nào thì từ chối hoàn tiền?
/kb:update   1 theo tài liệu, 2 là 90 ngày, bỏ qua 3.
/kb:trace    Ai gọi POST /v1/orders/{id}/pay?
/kb:link     Ghép map của web, orders và billing. Lưu kết quả ở D:\private\shop.
/kb:view     Vẽ map đã ghép với nhãn tiếng Việt.
```

## Hiện nay dùng được gì

| Ở đâu | Dùng được gì |
| --- | --- |
| Bản đã phát hành 0.2.0, Codex trên Windows | Chỉ có source map, cho C#, JavaScript và TypeScript, với tên lệnh khác |
| Bản 0.3.0, chưa phát hành | Mọi lệnh ở trên. Hướng dẫn này mô tả bản đó. |
| Bản clone của repo này, trên mọi hệ điều hành | Các lệnh về map chạy từ dòng lệnh, có cả Go. Xem [Dùng bản clone](#dùng-bản-clone). |

Plugin cài thẳng từ thư mục mã nguồn thì không có engine. Khi đó các lệnh dừng lại với thông báo "engine is missing". Đây là thứ Claude Code cài được cho đến khi bản 0.3.0 phát hành.

## Cài đặt

Codex, chạy từ dự án bạn muốn tạo map:

```text
codex plugin marketplace add Daniiislo/knowledge-base
codex plugin add kb@knowledge-base
```

Claude Code, gõ trong một phiên:

```text
/plugin marketplace add Daniiislo/knowledge-base
/plugin install kb@knowledge-base
```

Sau đó mở phiên mới. Để gỡ, dùng `codex plugin remove kb@knowledge-base` hoặc `/plugin uninstall kb@knowledge-base`.

## Các việc thường làm

### Tạo Knowledge Base

Chạy `kb:init` trong dự án. Lệnh kiểm tra máy trước. Sau đó bạn có ba quyết định chính:

1. **Phạm vi:** dùng những thư mục code nào và thư mục tài liệu nào. Trong dự án, chỉ những file Git đang theo dõi mới được đọc.
2. **Công cụ,** chỉ khi thiếu: bạn thấy tên, phiên bản, dung lượng và nguồn. Không có gì được tải về trước khi bạn đồng ý.
3. **Mảng:** các mảng nghiệp vụ của dự án, phần nào bị bỏ ra và vì sao, cùng số token và thời gian ước tính. Bạn chọn dựng mảng nào trước và bao nhiêu mảng cùng lúc. Mảng để sau hiện là "Not covered yet".

Sau đó một agent viết từng mảng và một agent khác kiểm tra. Phiên làm việc vẫn mở và hiện tiến độ, ví dụ "8 trên 15 bước". Nếu bị ngắt, hãy chạy lại `kb:init`; các bước đã xong được giữ. Mảng nào kiểm tra xong thì hỏi được ngay.

Kết quả nằm ở `docs/kb`. Tin nhắn cuối cho biết `review.html` nằm ở đâu; trang này đặt từng quy tắc bên cạnh nguồn của nó. Trang nằm trong `docs/kb` khi mọi nguồn đã được commit trong dự án, còn không thì nằm trong thư mục riêng tư `docs/kb/work`, vì trang có trích nguồn. Khi muốn chia sẻ, hãy commit thư mục này; Git bỏ qua phần riêng tư `docs/kb/work`.

### Thêm tài liệu

Đặt tài liệu vào thư mục đã chọn trong `kb:init`. Với tài liệu mới dùng chung, `kb:init` có thể tạo `docs/references/`. Tài liệu riêng tư nên nằm ở một thư mục ngoài dự án, nhưng các quy tắc rút ra từ đó vẫn xuất hiện trong `docs/kb`. Một KB có một thư mục tài liệu; thư mục cha có thể bao nhiều thư mục con. Trong dự án, Git phải biết một file thì file đó mới được đọc; agent chỉ ra những file còn lại và đề nghị thêm chúng.

| File | Cách xử lý |
| --- | --- |
| Markdown, text | Đọc trực tiếp |
| PDF có chữ thật | Được chuyển đổi nếu máy có Poppler; phần bị mất được báo lại |
| Word, PDF scan, file quá lớn | Được liệt kê là không đọc, kèm việc bạn có thể làm |

Nếu KB đã có, hãy chạy `kb:update` sau đó.

### Hỏi

Chạy `kb:ask` với câu hỏi bằng lời của bạn. Câu trả lời dẫn tới quy tắc và nguồn của nó. Câu trả lời cũng nói điều gì chưa xác định được, chỗ nào các nguồn mâu thuẫn, và quy tắc nào dựa trên file đã thay đổi từ đó.

Đồng nghiệp chỉ cần plugin này và thư mục `docs/kb` đã commit, không cần Python. Nếu có Python 3.14, câu trả lời còn cho biết bao nhiêu file của dự án đã thay đổi và quy tắc nào dựa trên chúng. Tài liệu nằm ngoài dự án không được kiểm tra. Để chia sẻ KB cho người không được xem code, chỉ đưa `index.md`, `snapshots`, `status.json` và `confirmations.json`.

### Giữ KB cập nhật

Chạy `kb:update`. Lệnh tự tìm file đã đổi, đã xóa và file mới, cho thấy chúng ảnh hưởng tới quy tắc nào và tốn khoảng bao nhiêu, rồi chỉ bắt đầu khi bạn đồng ý. Chỉ những quy tắc đó được kiểm tra lại. Người đọc vẫn dùng trang cũ, có cảnh báo ở các quy tắc liên quan, cho đến khi trang mới được kiểm tra xong. Nếu không có gì đổi, không agent nào chạy.

Việc cập nhật cần thư mục riêng tư `docs/kb/work` của lần dựng, thư mục này không được chia sẻ qua Git. Hãy chạy trên cùng máy đó và giữ một bản sao lưu. Nếu mất thư mục này, KB vẫn hỏi được, nhưng muốn cập nhật thì phải dựng lại.

### Giải quyết các điểm còn mở

`kb:init` và `review.html` liệt kê những điều chỉ con người mới quyết được: mâu thuẫn, câu hỏi không nguồn nào trả lời, và quy tắc mà người viết với người kiểm tra không thống nhất. Bạn trả lời lúc nào cũng được và bỏ qua điểm nào tùy ý:

```text
/kb:update 1 theo tài liệu, 2 là 90 ngày, bỏ qua 3. Tôi là product owner.
```

- **Bạn nêu bên nào của mâu thuẫn mới đúng ý định:** cả hai bên vẫn hiện. `kb:ask` nói bên nào là đúng ý định và chương trình hiện đang làm gì.
- **Bạn đưa ra câu trả lời không nguồn nào có:** agent cho bạn xem câu sẽ ghi, rồi thêm vào `project-decisions.md` trong thư mục tài liệu, kèm vai trò của bạn và ngày.
- **Một quy tắc bị sai:** cứ nói ra. Agent xem lại nguồn rồi sửa quy tắc, hoặc cho bạn thấy nguồn nói gì.

Quyết định về quy tắc đã có được lưu trong `docs/kb/confirmations.json` với vai trò, không có tên người. Mỗi quyết định chỉ áp dụng cho đúng quy tắc của nó và hết hiệu lực khi quy tắc đó thay đổi. Mâu thuẫn xuất hiện sau đó sẽ được hiện lại. Đây là ghi chú, không phải bằng chứng ai đã nói.

### Chỉ tạo map cho code

1. Chạy `kb:init` và nói rằng bạn chỉ cần source map.
2. Map nằm ở `docs/kb/source-map.json` trong dự án. Sau khi code thay đổi, hãy yêu cầu thay map.

### Lần theo một hàm hoặc route

Chạy `kb:trace` với một cái tên hoặc vài từ. Agent trả lời bằng đường dẫn và số dòng của từng bước, và mở mã nguồn trước khi giải thích code.

### Ghép giao diện với các server

1. Tạo map cho từng repo.
2. Chạy `kb:link`, nêu các map và một thư mục riêng tư.
3. Agent cho bạn xem từng địa chỉ server mà code dùng, kèm repo phù hợp nhất. Bạn xác nhận server nào trả lời ở mỗi địa chỉ, vì địa chỉ đó là một thiết lập mà code không cho thấy.
4. Agent ghi map đã ghép và liệt kê các yêu cầu không có route nào nhận. Đó là đầu mối: hai map có thể thuộc hai phiên bản khác nhau.

### Xem map

Chạy `kb:view`. Mở trang bằng trình duyệt:

- **Toàn bộ** hiện mọi hàm. Trong map đã ghép, mỗi repo có một vùng riêng, và phần chú giải có thể chỉ hiện các yêu cầu giữa chúng.
- **Mạng** lần theo các lời gọi từ một hàm hoặc tới một hàm, tối đa ba tầng. **+N** mở thêm.
- **Danh sách** hiện các hàm gọi trực tiếp và được gọi trực tiếp.
- Khung code đánh dấu từng lời gọi. Ngay dưới dòng gửi yêu cầu, nó nêu tên route nhận yêu cầu đó.

## Dùng bản clone

Dùng cách này cho Go, cho macOS và Linux, hoặc để thử các lệnh trước bản phát hành tiếp theo. Các ví dụ dùng shell kiểu Unix.

```bash
KB=/path/to/knowledge-base       # bản clone của repo này
WORK=/path/to/private/folder     # nằm ngoài mọi dự án; map và trang là riêng tư
cd "$KB"
python3 -m venv "$WORK/venv"
"$WORK/venv/bin/python" -m pip install -r tools/source_map/requirements.txt
```

### Go

Bạn cần Go 1.26 trở lên. Build chương trình phụ một lần. Nó chỉ đọc dự án, không bao giờ chạy hay build dự án:

```bash
(cd tools/source_map/adapters/golang/compiler && go build -trimpath -o "$WORK/kb-go-helper" .)
"$WORK/venv/bin/python" -m tools.source_map build --repo "$ORDERS" \
  --allow go.mod --allow app --allow routes \
  --adapter go-types --adapter-option helper="$WORK/kb-go-helper" --adapter-option goroot="$(go env GOROOT)" \
  --output "$WORK/orders.json"
```

Hãy cho phép `go.mod` cùng với các thư mục code. Route của Goravel sẽ có trong map.

### JavaScript và TypeScript

Bạn cần Node 20 trở lên và compiler TypeScript phiên bản 5. Cả hai phải nằm ngoài dự án được quét:

```bash
"$WORK/venv/bin/python" -m tools.source_map build --repo "$WEB" \
  --allow src \
  --adapter jsx-tsx-compiler --adapter-option node="$(readlink -f "$(command -v node)")" \
  --adapter-option compiler="$TYPESCRIPT/lib/typescript.js" \
  --output "$WORK/web.json"
```

### Đọc, ghép và vẽ

```bash
"$WORK/venv/bin/python" -m tools.source_map find --brief --graph "$WORK/orders.json" --text "pay order"
"$WORK/venv/bin/python" -m tools.source_map walk --brief --graph "$WORK/orders.json" --seed "POST /v1/orders/{id}/pay" \
  --repo "$ORDERS" --direction out --relation calls --relation requests --behind-interfaces --depth 8
"$WORK/venv/bin/python" -m tools.source_map link --config "$WORK/links.json"
"$WORK/venv/bin/python" -m tools.source_map link --config "$WORK/links.json" --output "$WORK/joined.json"
"$WORK/venv/bin/python" -m tools.source_map view --graph "$WORK/joined.json" \
  --repo web="$WEB" --repo orders="$ORDERS" --output "$WORK/map.html"
```

`--brief` in tên, vị trí và số đếm thay cho toàn bộ bản ghi. Khi có `--repo`, mỗi bước còn hiện dòng code của nó, miễn là file vẫn là file đã được lập map. Với map đã ghép, hãy nêu tên từng thư mục như khi dùng `view`.

File `links.json` có dạng như sau. Ở lần chạy đầu, hãy bỏ `connections`; lệnh sẽ gợi ý chúng:

```json
{
  "repositories": {"web": "web.json", "orders": "orders.json"},
  "connections": [{"from": "web", "base": "window.backendUrl", "to": "orders"}]
}
```

Một repo có thể chứa cả giao diện lẫn các server của nó, như nhiều solution .NET. Hãy nêu map của repo đó một lần trong `repositories`, rồi dùng tên ấy cho cả `from` và `to`.

### Map biết những địa chỉ nào

| Code | Route mà nó nhận | Yêu cầu mà nó gửi |
| --- | --- | --- |
| Go | Goravel | `net/http` |
| TypeScript | | `fetch`, `axios` |
| C# | Minimal API và controller của ASP.NET Core, Web API 2, MVC 5, gRPC | `HttpClient`, Refit, gRPC |
| Razor và Blazor | `@page` | |

Những gì mỗi bộ đọc bỏ qua được liệt kê trong spec về [liên kết](specs/2026-12-28-cross-repository-links.vi.md#chưa-được-xác-lập) và về [.NET](specs/2026-12-28-dotnet-routes-and-requests.vi.md#không-bao-gồm).

## Có thể trông đợi gì

- Liên kết có trong map gần như luôn đúng: ở các dự án đã đo, 1 trong 24.000 lời gọi bị sai. Thiếu liên kết thì không chứng minh được gì: code có thể được framework gọi, được gọi qua một giá trị chỉ biết lúc chạy, hoặc theo cách mà bộ đọc không lần theo. [Báo cáo đo](reports/2026-12-28-source-map-measurement.vi.md) có số liệu cho từng ngôn ngữ.
- Một lần quét mất vài giây: khoảng 5 giây cho 600 file TypeScript và 10 giây cho 700 file Go.
- Một lần quét nhận tối đa 32 MB mã nguồn cho mỗi ngôn ngữ. Mức đó tương đương khoảng 3.000 file TypeScript cỡ như dự án đã đo, và cần 1,5 GB bộ nhớ. Với dự án lớn hơn, hãy quét từng phần.
- Agent có map trả lời đủ ý thường xuyên hơn. Nó cần ít token hơn khi tìm ai dùng một thứ hoặc một thay đổi ảnh hưởng tới đâu, và nhiều hơn khi hỏi cách ứng dụng khởi động. Xét chung, [khác biệt đo được](reports/2026-12-28-source-map-measurement.vi.md#token-khi-có-và-không-có-map) là nhỏ.
- Map và trang chứa tên hoặc mã nguồn của dự án. Hãy giữ chúng riêng tư như chính dự án. Không lệnh nào gửi chúng đi đâu.

## Khi một lệnh dừng lại

| Thông báo | Ý nghĩa và bước tiếp theo |
| --- | --- |
| `engine is missing` | Plugin được cài mà không có engine. Hãy dùng bản phát hành, hoặc bản clone nếu chỉ cần source map. |
| `The source map requires Windows x64 and 64-bit Python 3.14` | `kb:init` và `kb:update` chỉ chạy ở đó. Trên hệ điều hành khác, hãy dùng bản clone để tạo source map. |
| `already exists` | Map hoặc trang không bao giờ bị thay do nhầm lẫn. Hãy yêu cầu thay map, hoặc chọn tên mới. |
| `JSX/TSX files require the JS/TS compiler` | Chọn adapter `jsx-tsx-compiler`, hoặc chạy `kb:init`. |
| `Compiler runtime paths must be outside the inspected repository` | Dùng Node, TypeScript hoặc chương trình phụ không thuộc dự án. |
| `input exceeds the batch size limit` | Các thư mục chứa hơn 32 MB mã nguồn của một ngôn ngữ. Hãy quét ít thư mục hơn. |
| `TypeScript compiler helper could not complete` | Thường là máy còn quá ít bộ nhớ trống. Hãy quét ít thư mục hơn. |
| `Write the page outside the repository` | Trang chứa mã nguồn. Hãy dùng một thư mục riêng tư. |
| `A joined graph needs --repo NAME=FOLDER` | Nêu tên từng thư mục như trong file kết nối, ví dụ `web=/work/web`. |
| `nodes are called` | Nhiều hàm có cùng tên này. Hãy dùng phần dài hơn của tên đầy đủ, ví dụ `Client.Pay`, hoặc một trong các tên được liệt kê, đặt trong dấu nháy. |
| `changed_files` khác 0 | Các file này đã đổi sau lần quét và được vẽ không kèm code. Hãy tạo lại map. |
