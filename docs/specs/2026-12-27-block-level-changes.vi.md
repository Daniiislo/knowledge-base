# Phát hiện thay đổi của tài liệu theo từng khối

Trạng thái: chủ dự án đã duyệt ngày 2026-12-27. [Bản tiếng Anh](2026-12-27-block-level-changes.md) là bản chuẩn. [Kế hoạch](../plans/2026-12-27-block-level-changes.vi.md).

Spec này làm rõ bước bảo trì của [kiến trúc sản phẩm](../PRODUCT_DESIGN.vi.md), vốn yêu cầu bằng chứng thay đổi chỉ đánh dấu những trang bị ảnh hưởng.

## Vấn đề và khả năng cho người dùng cuối

Bước phát hiện thay đổi hiện so cả file. Sửa một dòng trong một đặc tả dài sẽ đánh dấu mọi claim trích dẫn tài liệu đó. Trong một lần thử, sửa một dòng của tài liệu 41 trang đã đánh dấu 18/35 claim, trong khi chỉ một claim trích dẫn dòng đó. Người duyệt phải xác nhận lại nhiều claim không đổi sẽ dần không còn đọc kỹ.

**Khả năng cho người dùng cuối:** sau khi tài liệu thay đổi, người bảo trì thấy claim nào trích dẫn đoạn đã đổi, claim nào nằm cạnh chỗ thay đổi, và đoạn mới nào chưa có claim nào phủ.

## Hành vi

Một khối là một tiêu đề, một đoạn văn hoặc một dòng bảng đã chuyển đổi. Danh tính của khối gồm nội dung của nó, các tiêu đề phía trên và câu dẫn đứng trước. Câu dẫn là đoạn gần nhất trong mục kết thúc bằng dấu hai chấm, ví dụ "Các trường hợp sau không được chi trả:". Vì vậy, đổi tiêu đề hoặc câu dẫn sẽ làm đổi mọi khối phụ thuộc vào nó.

| Thay đổi trong tài liệu | Kết quả |
| --- | --- |
| Khối được trích dẫn bị sửa hoặc xóa | Claim bị ảnh hưởng và trở thành cần xác minh lại với người đọc. |
| Khối được trích dẫn chỉ bị dời chỗ | Claim vẫn còn hiệu lực. Bản ghi ánh xạ địa chỉ cũ sang địa chỉ mới. |
| Có khối được thêm hoặc sửa | Khối được liệt kê ở `added` để người bảo trì đọc. |
| Khối khác trong cùng mục thay đổi | Claim được liệt kê là nằm gần. Nó không bị coi là cũ. |
| Cùng một nội dung nay xuất hiện nhiều hoặc ít lần hơn | Mọi claim trích dẫn nội dung đó bị ảnh hưởng, vì không xác định được khối tương ứng. |

- Người bảo trì có thể thêm claim bằng `--recheck <mã claim>`. Tùy chọn này chỉ mở rộng kết quả.
- Code, test, cấu hình, tài liệu bị gỡ và tài liệu đổi mức phân loại vẫn theo quy tắc cả file.
- Bản ghi phụ thuộc viết trước thay đổi này không có danh tính khối. Nó vẫn theo quy tắc cả tài liệu.
- `check-changes` báo số khối thay đổi, số địa chỉ bị dời và số claim nằm gần.
- `carry-draft` chép bản nháp trước sang phiên bản nguồn mới, dời các địa chỉ có trong ánh xạ và liệt kê những trích dẫn còn phải xử lý. Lệnh này không bao giờ đổi nội dung claim.

## An toàn

- `propose-update` chỉ nhận một claim không bị ảnh hưởng khi nó giống hệt bản cũ, trừ đúng các địa chỉ đã ánh xạ.
- Bản ghi thay đổi mang theo danh tính các khối đã so. Mọi bước sau lặp lại phép so, và `apply-update` còn tính lại danh tính từ file hiện tại. Sửa bản ghi không thể giấu một claim bị ảnh hưởng.
- Danh tính khối là mã băm trong bản ghi riêng tư. Snapshot vẫn chỉ lưu mã băm của bản ghi phụ thuộc.
- Quy tắc chọn báo thừa thay vì bỏ sót. Tiêu đề bị đánh số lại sẽ đánh dấu các khối bên dưới.

## Đánh đổi đã biết

Một dòng mới không làm claim cũ trở thành cần xác minh lại, kể cả khi dòng đó là ngoại lệ của claim. Chương trình không thể tự biết điều này. Người bảo trì phải đọc mọi khối ở `added`, rồi dùng `--recheck` hoặc soạn claim mới. Trước lúc đó, người đọc vẫn thấy claim cũ là hiện hành, giống như hiện nay khi có một nguồn mới được thêm.

## Chưa chứng minh

- Thay đổi theo dòng hoặc theo ký hiệu trong code.
- Phát hiện nghĩa thay đổi mà chữ không đổi, như ảnh hoặc màu tô bị sửa.
- Tự động kiểm tra. Người bảo trì vẫn phải chạy lệnh so sánh.

## Tiêu chí chấp nhận

1. Test bao phủ mọi dòng trong bảng, cả hai cách mở rộng, bản ghi phụ thuộc cũ và mọi ca từ chối, bằng tài liệu giả.
2. Trên một đặc tả riêng tư, sửa một dòng chỉ đánh dấu đúng các claim trích dẫn dòng đó; chèn một dòng phía trên các dòng khác không đánh dấu claim nào và ánh xạ đủ mọi trích dẫn bị dời.
3. Một bản nháp đã sửa đi được từ `check-changes` tới `apply-update` với địa chỉ đã dời.
4. Test có sẵn chỉ đổi ở những chỗ khẳng định quy tắc cả tài liệu.
