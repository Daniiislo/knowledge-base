# Hướng dẫn sử dụng

[Bản tiếng Anh](GUIDE.md) là bản chuẩn · [README](../README.md) · [Số đo về độ đúng và tốc độ](reports/2026-12-28-source-map-measurement.vi.md)

Plugin cho agent viết code hai thứ: **source map**, cho biết code nằm ở đâu và nối với nhau ra sao, và **knowledge base**, giải thích các quy tắc đã được duyệt kèm nguồn.

## Các lệnh

Trong Claude Code, gõ `/kb:<tên>`. Trong Codex, gõ `$` rồi chọn `kb:<tên>`. Mọi lệnh chỉ chạy khi bạn yêu cầu.

| Lệnh | Dùng khi bạn muốn | Cần có |
| --- | --- | --- |
| `kb:setup` | chuẩn bị công cụ và tạo source map cho một dự án | Windows x64, Git, Python 3.14 |
| `kb:init` | tạo hoặc thay map khi công cụ đã sẵn sàng | Như trên |
| `kb:trace` | tìm một hàm hoặc route, xem ai gọi nó, lần theo nó đi tới đâu | Một map, Python 3.11 trở lên |
| `kb:link` | ghép map của giao diện với map của các server | Map của chúng, Python 3.11 trở lên |
| `kb:view` | xem map dưới dạng một trang | Một map, Python 3.11 trở lên |
| `kb:build-knowledge` | dựng các trang đã duyệt từ code và tài liệu được phép | Windows, Python 3.14 |
| `kb:ask` | nhận câu trả lời từ kiến thức đã duyệt, kèm nguồn | Một knowledge base |
| `kb:curate` | tìm kiến thức có bằng chứng đã thay đổi | Windows, Python 3.14 |
| `kb:about` | xem danh sách này trong agent | Không cần gì |

Bạn viết điều mình muốn ngay sau lệnh, ví dụ:

```text
/kb:setup    Tạo map cho src và tests của dự án này.
/kb:trace    Ai gọi POST /v1/orders/{id}/pay?
/kb:link     Ghép map của web, orders và billing. Lưu kết quả ở D:\private\shop.
/kb:view     Vẽ map đã ghép với nhãn tiếng Việt.
```

## Hiện nay dùng được gì

| Ở đâu | Dùng được gì |
| --- | --- |
| Bản phát hành v0.2.0, Codex trên Windows | `kb:setup`, `kb:init`, `kb:about`, cho C#, JavaScript và TypeScript |
| Bản phát hành tiếp theo | Mọi lệnh ở trên. Maintainer phải lắp ráp và phát hành nó. |
| Bản clone của repo này, trên mọi hệ điều hành | Các lệnh về map chạy từ dòng lệnh, có cả Go. Xem [Dùng bản clone](#dùng-bản-clone). |

Plugin cài thẳng từ thư mục mã nguồn thì không có engine. Khi đó các lệnh dừng lại với thông báo "engine is missing". Việc gọi lệnh trong Claude Code chưa được kiểm chứng.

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

### Tạo map cho một dự án

1. Chạy `kb:setup` và nêu các thư mục cần quét. Chỉ những file Git đang theo dõi mới được đọc.
2. Nếu thiếu công cụ, bạn thấy tên, phiên bản, dung lượng và nguồn của nó. Không có gì được tải về trước khi bạn đồng ý.
3. Map nằm ở `docs/kb/source-map.json` trong dự án. Sau khi code thay đổi, hãy yêu cầu thay map.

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

### Dựng và dùng kiến thức

`kb:build-knowledge` liệt kê các nghiệp vụ của dự án và soạn các trang nháp. Một người duyệt danh sách và xem lại các trang. Sau đó `kb:ask` trả lời từ các trang này, và `kb:curate` tìm những gì trở nên không chắc chắn sau khi code thay đổi. Ba lệnh này là bản thử và chưa được nghiệm thu; xem [báo cáo](reports/2026-12-27-whole-repository-kb.vi.md).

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
| `engine is missing` | Plugin được cài mà không có engine. Hãy dùng bản phát hành, hoặc bản clone. |
| `This preview requires Windows x64 and 64-bit Python 3.14` | `kb:setup` và `kb:init` chỉ chạy ở đó. Trên hệ điều hành khác, hãy dùng bản clone. |
| `already exists` | Map hoặc trang không bao giờ bị thay do nhầm lẫn. Hãy yêu cầu thay map, hoặc chọn tên mới. |
| `JSX/TSX files require the JS/TS compiler` | Chọn adapter `jsx-tsx-compiler`, hoặc chạy `kb:setup`. |
| `Compiler runtime paths must be outside the inspected repository` | Dùng Node, TypeScript hoặc chương trình phụ không thuộc dự án. |
| `input exceeds the batch size limit` | Các thư mục chứa hơn 32 MB mã nguồn của một ngôn ngữ. Hãy quét ít thư mục hơn. |
| `TypeScript compiler helper could not complete` | Thường là máy còn quá ít bộ nhớ trống. Hãy quét ít thư mục hơn. |
| `Write the page outside the repository` | Trang chứa mã nguồn. Hãy dùng một thư mục riêng tư. |
| `A joined graph needs --repo NAME=FOLDER` | Nêu tên từng thư mục như trong file kết nối, ví dụ `web=/work/web`. |
| `nodes are called` | Nhiều hàm có cùng tên này. Hãy dùng phần dài hơn của tên đầy đủ, ví dụ `Client.Pay`, hoặc một trong các tên được liệt kê, đặt trong dấu nháy. |
| `changed_files` khác 0 | Các file này đã đổi sau lần quét và được vẽ không kèm code. Hãy tạo lại map. |
