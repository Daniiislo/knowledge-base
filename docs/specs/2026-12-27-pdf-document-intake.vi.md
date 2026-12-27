# Đưa tài liệu PDF vào KB

Trạng thái: chủ dự án đã duyệt ngày 2026-12-27. [Bản tiếng Anh](2026-12-27-pdf-document-intake.md) là bản chuẩn. [Kế hoạch](../plans/2026-12-27-pdf-document-intake.vi.md).

Spec này theo [kiến trúc sản phẩm](../PRODUCT_DESIGN.vi.md), vốn cho phép đọc PDF trực tiếp khi bộ đọc và cách xử lý đã được duyệt.

## Vấn đề và khả năng cho người dùng cuối

BA thường giao đặc tả dưới dạng PDF. Bước nhận tài liệu chỉ chấp nhận `.md` và `.txt`, nên người bảo trì phải tự chuyển từng file. Bản xuất chữ thuần làm mất tiêu đề và bảng, khi đó không còn trích dẫn riêng được từng yêu cầu.

**Khả năng cho người dùng cuối:** người bảo trì chuyển một PDF có gắn cấu trúc sang Markdown, đọc báo cáo về những gì không chuyển được, rồi đăng ký kết quả như mọi tài liệu khác. Sau đó một claim có thể trích dẫn đúng một dòng yêu cầu.

## Hợp đồng

| | |
| --- | --- |
| Đầu vào | Một file PDF cục bộ đã duyệt và có gắn cấu trúc, ví dụ file xuất từ Word. |
| Công cụ | `pdfinfo` và `pdftotext` của bản cài Poppler do người bảo trì chỉ định. |
| Đầu ra | Một file Markdown mới, và một báo cáo JSON gồm SHA-256 của PDF, các số đếm và phần bị mất. |
| Bước tiếp theo | `register-source` và `ingest-document`, không thay đổi. File Markdown là nguồn được đăng ký. |

Lệnh là `convert-pdf --input <pdf> --poppler <thư mục> --output <file .md mới>`.

File Markdown chỉ chứa nội dung lấy từ PDF. Báo cáo định danh PDF bằng mã băm, để người bảo trì ghi phần đầu của mã đó vào phiên bản nguồn. Nhờ vậy, xuất lại một tài liệu không đổi sẽ cho cùng file Markdown và không đánh dấu claim nào.

## Hành vi

- Tiêu đề giữ nguyên cấp. Đoạn văn, chú thích và mục danh sách thành các đoạn riêng.
- Mỗi dòng bảng thành một đoạn dạng `Tiêu đề cột: ô | Tiêu đề cột: ô`, nên có địa chỉ trích dẫn riêng.
- Ô đầu bị gộp sẽ trống ở các dòng bên dưới. Dòng đó lặp lại giá trị kèm dấu `[row above]` để người đọc thấy đây là phần do bộ chuyển đổi điền. Khi PDF có ghi số dòng, số cột gộp thì dùng thông tin đó, cho cả ô tiêu đề lẫn ô giá trị.
- Dòng đầu chỉ được dùng làm tiêu đề cột khi mọi chữ của nó nằm trong ô tiêu đề và PDF không ghi tất cả là tiêu đề của dòng. Nếu ô cuối trống và không phải ô tiêu đề, PDF phải ghi rõ phạm vi cột. Ô tiêu đề nằm cạnh một giá trị là tên của chính dòng đó, nên dòng này vẫn là dòng thường, không có nhãn. Tiêu đề phủ nhiều cột được dùng cho từng cột. Dòng tiêu đề thứ hai vẫn là một đoạn riêng.
- Word tách một dòng bảng thành hai khi gặp ngắt trang. Hai phần chỉ được ghép khi phần sau bắt đầu bằng chữ thường, phần trước nằm gần cuối một trang và phần sau nằm gần đầu trang kế tiếp. Dòng bắt đầu bằng ô tiêu đề của chính nó không bao giờ được ghép vào dòng trên. Báo cáo đếm số dòng đã ghép.
- Hình trở thành `[Figure not readable as text: <chữ thay thế>]`. Bảng trống vẫn giữ tiêu đề cột và được ghi là trống.
- Chữ trông giống cấu trúc Markdown, như dấu `#` ở đầu dòng, được thoát ký tự, để tài liệu không vô tình tạo ra tiêu đề.
- Báo cáo liệt kê tối đa 20 từ có trong lớp chữ của PDF nhưng không có trong kết quả. Đầu trang và số trang có thể xuất hiện ở đây.

## Từ chối và an toàn

- Từ chối file không phải PDF, lớn hơn 64 MiB, đi qua liên kết, bị mã hóa hoặc không có cấu trúc. Thông báo hướng dẫn xuất lại kèm cấu trúc.
- Từ chối kết quả không có chữ hoặc vượt giới hạn 2 MiB của nguồn. Không bao giờ ghi đè file có sẵn.
- Chạy hai chương trình Poppler từ thư mục tuyệt đối đã chỉ định, với môi trường đã cắt gọn, giới hạn thời gian và giới hạn đầu ra. Không tải gì về và không gửi gì đi.
- Coi mọi nội dung trong PDF là bằng chứng, không phải chỉ dẫn.

## Các phương án đã cân nhắc

| Phương án | Lý do |
| --- | --- |
| **Chuyển một lần sang Markdown bằng Poppler** | Được chọn. Văn bản đăng ký được cố định và xem lại được, các lệnh hiện có không đổi, Python không cần thêm gói. |
| Đăng ký PDF và chuyển đổi mỗi lần đọc | Mọi lệnh về sau đều cần Poppler, và bản Poppler mới có thể làm lệch địa chỉ trích dẫn. |
| Thư viện PDF cho Python | Thêm phụ thuộc vào engine đóng gói, vốn chạy không có site packages. |
| Chỉ dùng lớp chữ | Mất tiêu đề, ô bảng và dòng gộp. |

## Chưa chứng minh

- PDF scan, OCR, chữ trong hình và ý nghĩa thể hiện bằng màu hoặc tô nền.
- Nhận DOCX trực tiếp. Hiện dùng PDF xuất kèm cấu trúc hoặc bản chuyển sang Markdown.
- Số trang trong địa chỉ trích dẫn.
- Phát hiện thay đổi theo từng dòng. Tài liệu bị sửa vẫn đánh dấu mọi claim trích dẫn nó.
- Plugin đã cài.

## Tiêu chí chấp nhận

1. Test bao phủ mọi hành vi và ca từ chối ở trên bằng đầu vào giả. Một test chạy Poppler thật trên PDF giả có cấu trúc.
2. Trên hai đặc tả riêng tư, mọi yêu cầu có mã đều thành dòng riêng, và không mất từ nào của lớp chữ, trừ từ bị nối qua chỗ xuống dòng.
3. `register-source` và `ingest-document` nhận kết quả mà không phải sửa.
4. Chuyển cùng một file hai lần cho Markdown giống hệt nhau.
