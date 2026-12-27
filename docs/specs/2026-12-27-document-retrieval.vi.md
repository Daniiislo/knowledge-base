# Tìm kiếm tài liệu khi số lượng lớn

Trạng thái: đề xuất và để dành. Ngày 2026-12-27, chủ dự án yêu cầu viết thiết kế này để dùng khi dự án có nhiều đặc tả. Chưa có phần nào được duyệt để làm. [Bản tiếng Anh](2026-12-27-document-retrieval.md) là bản chuẩn.

Spec này theo [kiến trúc sản phẩm](../PRODUCT_DESIGN.vi.md) và [quyết định về lưu trữ và truy cập](../decisions/2026-12-16-kb-build-storage-and-access.vi.md). Cả hai coi tìm kiếm vector là tùy chọn, và yêu cầu thử công cụ tìm kiếm cục bộ trước khi dựng hạ tầng mới.

## Vấn đề và khả năng cho người dùng cuối

Khi có ít tài liệu, người xây KB đọc thẳng mục liên quan. Khi có nhiều tài liệu, họ phải tìm ra mục đó trước, và có thể bỏ sót một ngoại lệ nằm ở file khác. Người hỏi cũng có thể dùng từ không xuất hiện trong trang đã duyệt nào.

**Khả năng cho người dùng cuối:** người bảo trì hỏi các đoạn nói về một tính năng trong toàn bộ tài liệu đã duyệt, và nhận một danh sách ngắn có địa chỉ, gồm cả đoạn dùng từ khác. Khi câu hỏi chưa có câu trả lời đã duyệt, người hỏi có thể xem các đoạn khớp, được ghi rõ là chưa duyệt.

## Vai trò trong sản phẩm

- Tìm kiếm chỉ ra đoạn cần đọc. Nó không bao giờ quyết định điều gì đúng và không tạo claim.
- Trang kiến thức đã duyệt trả lời trước. Đoạn tài liệu chỉ hiện khi các trang đó không phủ câu hỏi.
- Kết quả là một địa chỉ trong tài liệu, như `rules#H12P3`, nên claim trích dẫn nó như bình thường.
- Danh sách kết quả không chứng minh là đã đủ. Người xây KB vẫn đọc cả mục quanh kết quả.

## Khi nào bắt đầu

Chỉ bắt đầu một giai đoạn khi đã quan sát và ghi lại dấu hiệu của nó. Thống nhất con số cụ thể trước khi đo.

| Giai đoạn | Dấu hiệu | Thêm gì |
| --- | --- | --- |
| 0. Hiện nay | Vài tài liệu | Tiêu đề mục, mã yêu cầu và tìm theo từ |
| 1. Danh mục tài liệu | Có hai phiên bản của một tài liệu, hoặc một claim trích dẫn tài liệu đã bị thay thế | Tài liệu nào đang có hiệu lực |
| 2. Chỉ mục từ khóa | Hơn khoảng 20 tài liệu, hoặc người xây KB bỏ sót đoạn có chứa chính từ đang tìm | Tìm toàn văn cục bộ có xếp hạng |
| 3. Tìm theo nghĩa | Giai đoạn 2 vẫn sót vì khác cách diễn đạt, đo trên bộ câu hỏi | Embedding kết hợp với từ khóa |

## Giai đoạn 1: danh mục tài liệu

Ghi cho mỗi tài liệu: tên, phiên bản, ngày hiệu lực, người phụ trách, trạng thái (`draft`, `current`, `replaced`) và tài liệu thay thế nó. Mặc định chỉ tìm trong tài liệu đang có hiệu lực, và nói rõ khi kết quả đến từ trạng thái khác. Danh mục không đoán: thiếu ngày hoặc trạng thái thì để là chưa biết.

## Giai đoạn 2: chỉ mục từ khóa

- Dựng chỉ mục cục bộ bằng tìm kiếm toàn văn của SQLite, có sẵn trong Python. Một phép thử nhanh đã tìm ra `hủy gói` từ câu hỏi `huy goi`, vì bộ tách từ có thể bỏ qua dấu tiếng Việt.
- Lập chỉ mục trên các khối hiện có, mỗi đoạn hoặc dòng bảng một hàng. Không cắt chữ theo độ dài.
- Lưu đường dẫn tiêu đề, phiên bản tài liệu và mã yêu cầu cạnh nội dung. Khớp chính xác mã thì xếp đầu.
- Mở rộng câu hỏi bằng bộ từ vựng đã duyệt của tính năng, ví dụ từ đồng nghĩa do người bảo trì thêm.
- Trả kết quả kèm các đoạn liền kề, vì ngoại lệ thường nằm ngay sau quy tắc.
- Chỉ mục là dữ liệu riêng, dựng lại được, và ghi mã băm của các tài liệu đã dùng. Chỉ mục cũ bị từ chối.

## Giai đoạn 3: tìm theo nghĩa

- Kết hợp thứ hạng của từ khóa và embedding. Không bao giờ thay thế tìm từ khóa, vì embedding dễ nhầm các mã gần giống như `NB-05` và `NB-06`.
- Tạo embedding cho một khối cùng tên tài liệu và đường dẫn tiêu đề, để một dòng bảng ngắn vẫn giữ ngữ cảnh.
- Ưu tiên mô hình chạy cục bộ. Gửi chữ tới dịch vụ embedding bên ngoài là chuyển dữ liệu, và cần chủ dự án duyệt riêng cho dữ liệu và nơi nhận đó.
- Ghi lại mô hình và phiên bản. Đổi mô hình thì dựng lại chỉ mục.
- Bắt đầu bằng một file cục bộ. Dịch vụ vector dùng chung cần một quyết định riêng.

## Đoạn chưa duyệt dành cho người hỏi

Phần này là tùy chọn và mặc định tắt. Khi các trang đã duyệt không phủ câu hỏi, `ask` có thể trích đoạn có địa chỉ dưới nhãn "Chưa duyệt". Nó phải nêu phiên bản tài liệu và không được ghép nhiều đoạn thành một quy tắc. Bản KB xuất cho người không có quyền xem tài liệu không bao giờ chứa các đoạn này.

## Đo lường

Chuẩn bị ít nhất 30 câu hỏi trước khi làm giai đoạn 2, mỗi câu kèm các địa chỉ mà câu trả lời đúng cần tới. Bộ câu hỏi gồm cách diễn đạt khác, mã yêu cầu, ngoại lệ ở file khác, tài liệu đã bị thay thế và câu không có câu trả lời.

- **Độ phủ:** tỉ lệ địa chỉ cần thiết nằm trong 10 kết quả đầu. Đây là con số chính, vì sót một ngoại lệ sẽ dẫn tới quy tắc sai.
- **Nhiễu:** tỉ lệ kết quả mà không câu trả lời nào cần.
- **Không có câu trả lời:** tần suất tìm kiếm không có gì hữu ích và nói rõ điều đó.
- **Chi phí:** thời gian dựng, thời gian tìm và số token phải đọc.

So mỗi giai đoạn với giai đoạn trước trên cùng câu hỏi và tài liệu. Giữ giai đoạn đơn giản hơn khi mức cải thiện nhỏ.

## Các phương án không chọn

| Phương án | Lý do |
| --- | --- |
| Làm embedding trước | Yếu với mã và tên riêng, cần mô hình, và khó biết vì sao ra kết quả. |
| Cắt đoạn theo độ dài cố định | Tách quy tắc khỏi ngoại lệ và làm hỏng địa chỉ trích dẫn. |
| Graph do mô hình ngôn ngữ tạo ra | Sinh ra quan hệ chưa duyệt nhưng trông như sự thật. |
| Trả lời thẳng từ đoạn tìm được | Bỏ qua bước duyệt, và không cho thấy nguồn đã cũ hoặc trái với code. |

## Ngoài phạm vi

Kết nối tới hệ thống tài liệu, dịch vụ tìm kiếm dùng chung, lập chỉ mục theo lịch, ảnh và file scan, và phân quyền ngoài thư mục cục bộ đã duyệt.

## Các quyết định còn mở cho chủ dự án

1. Số tài liệu để bắt đầu giai đoạn 2, và mức độ phủ để bắt đầu giai đoạn 3.
2. Có cho người hỏi xem đoạn chưa duyệt hay không.
3. Mô hình embedding và môi trường nào được duyệt, nếu làm giai đoạn 3.
