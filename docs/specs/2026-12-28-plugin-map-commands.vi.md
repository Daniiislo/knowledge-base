# Các lệnh về map của plugin

Trạng thái: chủ dự án yêu cầu ngày 2026-12-28; chủ dự án chưa xem nội dung này. [Bản tiếng Anh](2026-12-28-plugin-map-commands.md) là bản chuẩn.

Spec này theo [kiến trúc sản phẩm](../PRODUCT_DESIGN.vi.md) và [thiết kế cài đặt runtime](2026-12-21-runtime-setup.vi.md). Các lệnh dùng [source map view](2026-12-27-source-map-view.vi.md) và [liên kết giữa các repo](2026-12-28-cross-repository-links.vi.md).

## Vấn đề và khả năng cho người dùng cuối

Plugin đã cài tạo được source map, nhưng không có gì trong đó giúp người hoặc agent dùng map. Các lệnh để dùng map chỉ có trong bản clone của repo này.

**Khả năng cho người dùng cuối:** sau khi cài plugin, người dùng nhờ agent lần theo một hàm hoặc route, ghép map của nhiều repo, hoặc vẽ map. Agent làm việc đó bằng một lệnh có hướng dẫn và không phải đoán tùy chọn.

Các lệnh này giúp định vị code. Câu trả lời về quy tắc nghiệp vụ vẫn đến từ knowledge base đã được duyệt, qua `kb:ask`.

## Hợp đồng của thành phần

| Lệnh | Đầu vào | Đầu ra |
| --- | --- | --- |
| `kb:trace` | Một source map hoặc map đã ghép | Các hàm và route khớp, ai gọi chúng và chúng đi tới đâu |
| `kb:link` | Map của nhiều repo và một file kết nối | Bảng tổng kết, và một map đã ghép |
| `kb:view` | Một map và thư mục của từng repo | Một trang riêng tư |

- `kb:setup` và `kb:init` tạo map như trước. Phần này không thay đổi chúng.
- Mỗi lệnh khởi động engine nằm trong plugin đã cài bằng Python cô lập, như các skill khác.

## Hành vi

- **Không cần compiler hay package.** Ba lệnh chỉ đọc map đã xong, nên không cần package phân tích cú pháp. Chúng chạy trên Windows, macOS và Linux với Python 3.11 trở lên.
- **Câu trả lời ngắn.** `find`, `query` và `walk` nhận `--brief`. Tùy chọn này in tên và vị trí của từng node, từng cạnh dưới dạng JSON gọn, và in số đếm thay cho danh sách file bị bỏ qua, chẩn đoán và lời gọi chưa xác định. `kb:trace` luôn dùng nó. Không có tùy chọn này thì đầu ra giữ nguyên.
- **Dòng code của từng bước.** Khi có `--brief`, `query` và `walk` nhận `--repo` là thư mục của repo, hoặc `TÊN=THƯ_MỤC` cho từng repo của map đã ghép. Mỗi bước khi đó hiện dòng code của nó. File khác với file đã được lập map thì không có dòng code và được đếm trong `changed_files`; file của repo không được chỉ ra thư mục được đếm trong `files_without_folder`. Quy tắc giống trang xem.
- **Tên trên trang dùng được khi truy vấn.** `query` và `walk` nhận một tên, kể cả phần cuối của tên đầy đủ, chẳng hạn `Client.Pay` cho `shop/billing.Client.Pay`. Khi nhiều node cùng tên, `walk` liệt kê một tên rõ ràng cho từng node rồi dừng.
- **Tên được in ra dùng được cho lần tìm tiếp theo.** Tên chỉ được thêm thư mục phía trước khi còn chưa rõ, ví dụ `contracts/disk.File.Read`. Nếu tên đầy đủ vẫn trùng, vị trí được ghi theo sau, ví dụ `save web/a.ts:1`. Các node trùng cả tên lẫn dòng thì hiện ID.
- **Một lệnh cho cả chuỗi.** `walk --behind-interfaces` đi tiếp từ method của interface tới code hiện thực nó, và đi ngược lại khi lần theo chiều vào. Với method bị ghi đè cũng vậy.
- **Code bị ẩn có lý do.** `view` đếm riêng file đã đổi và file của repo không được chỉ ra thư mục, và trang nói rõ là trường hợp nào.
- **Xem trước khi ghi.** `link` không có `--output` thì in bảng tổng kết và các kết nối được gợi ý, không ghi gì. Người dùng xác nhận server nào trả lời trước khi agent thêm kết nối.
- **Chỉ các thao tác đã nêu.** Skill từ chối mọi lệnh khác của engine, và mọi đường dẫn tương đối.

## Giới hạn an toàn

- Chỉ đọc các map và thư mục repo mà người dùng nêu tên. Không bao giờ sửa repo. File duy nhất `kb:view` có thể ghi vào đó là `docs/kb/code-map.html`, theo quy tắc của trang xem.
- Với trang đó, các lệnh chỉ khởi động Git trong Program Files trên Windows, hoặc `/usr/bin/git` ở nơi khác, và tắt hook cùng thiết lập của repo như trong `kb:setup`.
- Map đã ghép và trang của nó riêng tư ngang với repo riêng tư nhất bên trong.

## Tiêu chí chấp nhận

1. Mỗi lệnh chạy được từ plugin đã lắp ráp không chứa package phân tích cú pháp nào, bằng Python cô lập.
2. Câu trả lời ngắn cho một route trong map ghép từ bốn repo riêng tư nhiều nhất bằng một phần mười kích thước trước đó và nêu cùng các node.
3. Nội dung skill chỉ nêu các tùy chọn có thật, và `kb:about` liệt kê mọi skill của plugin.
4. Bộ test có sẵn cho kết quả như trước.
5. Một model khác trả lời được các câu hỏi đã biết đáp án về dự án mẫu, chỉ dựa vào nội dung skill. [Báo cáo đo](../reports/2026-12-28-source-map-measurement.vi.md#một-model-khác-dùng-các-lệnh) có kết quả.

## Chưa được xác lập

- `kb:setup` cho Go, và `kb:setup` hoặc `kb:init` trên macOS và Linux. Map Go vẫn được dựng từ bản clone.
- Bản phát hành đã cài có các lệnh này. Maintainer phải lắp ráp và phát hành nó trên Windows.
- Gọi lệnh bên trong Codex hoặc Claude Code.
