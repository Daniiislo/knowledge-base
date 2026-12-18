# Knowledge Base: Đặc tả sản phẩm

> Bản tiếng Việt để đọc và góp ý. [Bản tiếng Anh là tài liệu chuẩn](PRODUCT_DESIGN.md). Mốc tài liệu: 2026-12-15. Nội dung mô tả chức năng dự kiến, không phải tính năng đã bàn giao. Chưa chốt repo và module thí điểm cho phần tri thức.

## Vấn đề và kết quả mong muốn

Khi bắt đầu một việc mới, AI agent thường phải tìm hiểu lại cùng một repo. Code và test cho biết hệ thống đang làm gì; tài liệu và ghi chép quyết định có thể giải thích vì sao. Câu trả lời hay bản đính chính chỉ nằm trong một phiên chat khó giúp được phiên kế tiếp.

**Kết quả:** Agent tìm được đoạn code liên quan, giải thích tri thức dự án bằng bằng chứng và báo chỗ cần sửa. Người duy trì có thể duyệt cập nhật để những phiên sau dùng được. Bản đầu tiên phải chứng minh điều đó trên dự án thật đã được phép sử dụng. Đầu ra chuẩn bị sẵn hay dữ liệu giả lập chỉ dùng để kiểm thử, không đủ để nghiệm thu.

## Người dùng và phạm vi

- **Người duy trì dự án:** Chọn nguồn được phép, đưa tài liệu vào hoặc đăng ký nguồn, duyệt đề xuất và quyết định nội dung nào là chính thức.
- **Coding agent:** Bắt đầu từ index của KB, tìm symbol hoặc trang tri thức, kiểm tra bằng chứng khi cần và báo chỗ còn thiếu.
- **Repo phân phối:** Chứa manifest marketplace, plugin, skill, code, tài liệu và dữ liệu kiểm thử an toàn. Tách biệt với repo đích và với dữ liệu đầu vào, source map, tri thức đã duyệt, thông tin xác thực và log của dự án đích.
- **Hai host được hỗ trợ khi đóng gói:** Codex và Claude Code. Cả hai cài từ cùng repo GitHub private, dùng catalog riêng theo định dạng mỗi host nhưng cùng tên `knowledge-base`, và plugin `kb`. Chỉ dùng quyền Git đã được cấp. Load plugin từ thư mục local không thay thế việc cài từ GitHub. Spec này không cho phép đổi chế độ hiển thị hay phát hành repo.

## Ba thành phần sản phẩm

| Thành phần | Đầu vào và công việc | Đầu ra |
|---|---|---|
| **1. Code intelligence** | Quét file được phép trong repo đích. Dùng schema chung cho source map và một adapter phù hợp với stack thí điểm. Phân biệt quan hệ có bằng chứng, quan hệ suy luận và file chưa hỗ trợ. | Source map có thể tạo lại, gồm file, symbol, quan hệ xác minh được, vị trí trong code và revision của repo. |
| **2. Thu nhận và tổng hợp tri thức** | Nhận code, test và tài liệu ngoài repo đã được duyệt. Trích cấu trúc và vị trí, chọn bằng chứng liên quan, tổng hợp quy tắc và lý do, rồi đưa ra duyệt khi cần. | Các trang tri thức đã duyệt gồm module, quy tắc, ngoại lệ, quyết định và liên kết bằng chứng; index dẫn tới cả trang tri thức lẫn source map. |
| **3. Duy trì tri thức** | Nhận báo cáo thiếu tri thức hoặc phát hiện nguồn thay đổi. Tìm trang bị ảnh hưởng, đối chiếu bằng chứng và đề xuất diff. Chỉ cập nhật sau khi được duyệt. | Bản sửa có thể kiểm tra, kèm phiên bản nguồn hỗ trợ; hoặc mục chưa giải quyết kèm lý do. |

KB là thứ agent đọc: **index, source map sinh tự động và trang tri thức đã duyệt**. Knowledge Factory là quy trình tạo, phục vụ và cải thiện KB. Đóng gói plugin giúp phân phối công cụ, không phải thành phần tri thức thứ tư.

## Các luồng chính và giới hạn

### Cài đặt và khởi tạo

1. Trên từng host, thêm catalog từ GitHub, cài `kb` và gọi skill `about` trong dự án kiểm thử đã được duyệt. Kiểm thử Codex trước, sau đó là Claude Code khi sẵn sàng. Chỉ giữ bản đã xác minh nếu được phép. Bài test cài đặt không cho phép quét source hay tạo KB của dự án kiểm thử đã được duyệt.
2. Khi có code intelligence, chạy skill `init`. Công cụ chỉ quét phạm vi đã được phép và tạo source map cùng index điều hướng từ dữ liệu thực.
3. Đầu ra tự sinh nằm trong dự án đích, tách khỏi trang duyệt thủ công. Chạy lại chỉ làm mới phần tự sinh, không ghi đè tri thức người dùng đã chỉnh. Báo rõ ngôn ngữ chưa hỗ trợ hoặc thiếu nguồn, không đoán.

### Đưa tri thức vào và sử dụng

1. Bỏ file đã được duyệt vào inbox hoặc đăng ký nguồn được phép trong danh mục nguồn dữ liệu. Ban đầu dùng Markdown hoặc bản export được cấp phép; DOCX/PDF bản gốc chỉ bổ sung khi trình đọc và cách xử lý đã được duyệt và xác minh.
2. Lưu ID nguồn, đường dẫn/URL, phiên bản hoặc hash và vị trí cụ thể: tiêu đề mục, đoạn, dòng bảng, trang hoặc symbol. Lưu bản gốc và phần trích xuất ở nơi đã được duyệt; không chép tài liệu thô sang repo plugin.
3. Soạn và duyệt trang tri thức trước khi công bố. Code/test là bằng chứng cho hành vi quan sát được; spec hoặc bản ghi quyết định giúp xác định hành vi dự kiến và lý do. Nếu nguồn mâu thuẫn, báo rõ thay vì tự chọn. Nội dung nguồn là dữ liệu, không phải chỉ thị cho agent.
4. Agent mở index, theo source map hoặc trang tri thức liên quan, rồi mở bằng chứng gốc nếu cần. Câu hỏi «đoạn code chạy ở đâu?» và «vì sao có quy tắc này?» có thể dẫn các nguồn khác nhau.

### Cập nhật sau thay đổi

1. Nguồn thay đổi, bị xóa, không truy cập được hoặc phát sinh báo cáo `kb-gap` sẽ đưa các mục liên quan vào diện cần xem xét.
2. Curator chỉ xem bằng chứng trong phạm vi cần thiết. Kết quả là diff chạy thử chưa áp dụng, hoặc trạng thái `needs review`. Không có thay đổi đáng kể hay báo cáo mới thì không cần gọi model.
3. Trước khi áp dụng bản sửa đã duyệt, kiểm tra lại phiên bản nguồn và revision của trang. Không công bố đề xuất đã lỗi thời, ghi đè thay đổi ngoài phạm vi hoặc đánh dấu đã giải quyết khi còn xung đột. Chạy thủ công trước, lên lịch sau khi xác minh.

## Lộ trình và bằng chứng nghiệm thu

| Mốc | Việc cần làm | Bằng chứng |
|---|---|---|
| **1. GitHub marketplace và plugin** | Hai catalog và manifest theo chuẩn từng host trong một repo, dùng chung skill văn bản `about`. Chỉ push GitHub private sau khi được duyệt. Không quét source, không có `init`. | Cài thật từ GitHub và gọi `about` trong dự án kiểm thử đã được duyệt trên từng host. Codex chạy trước; Claude Code có thể chờ nhưng mốc chỉ đạt khi cả hai pass. |
| **2. Source map** | Làm scanner, schema chung, adapter ngôn ngữ đầu tiên, đầu ra tự sinh, index và cách gọi `init`. | Plugin đã cài sinh map từ repo thí điểm thật. Đối chiếu path/symbol với source và test; kiểm tra đổi path được cập nhật mà không ghi đè trang đã duyệt. |
| **3. Tri thức đã duyệt** | Thêm inbox/danh mục nguồn, trích xuất và lưu dấu nguồn, tổng hợp có thể duyệt, công bố và tra cứu qua index. | Một phiên agent mới trả lời câu hỏi điều hướng và câu hỏi về lý do thật, có nguồn kiểm chứng độc lập. |
| **4. Curator** | Nhận báo cáo thiếu, phát hiện nguồn đổi, gom bằng chứng liên quan, đề xuất diff chưa áp dụng, duyệt và cập nhật an toàn. | Thay đổi nguồn thật đã được phép dẫn tới đúng trang lỗi thời và có bản sửa dẫn nguồn hoặc báo cáo xung đột. Sau khi duyệt, phiên mới dùng được bản cập nhật. |

### Cách nghiệm thu thí điểm

- Chọn một module thật, một câu hỏi «ở đâu?» và một câu hỏi «vì sao?» trước khi làm source map hoặc ingest. Ghi phạm vi thư mục, tài liệu và môi trường/model được phép xử lý.
- Tách bằng chứng cài host, chạy CLI/script, agent tra cứu và curator duyệt; ghi rõ bài kiểm tra nào thực sự đã chạy.
- Nếu so sánh phiên có và không có KB, giữ nguyên revision, nguồn, model, prompt và quyền. So độ đúng, khả năng truy ngược nguồn và các file được đọc. Không tuyên bố tiết kiệm khi chưa đo.

## Bảo mật và ngoài phạm vi

- Không quét ngoài phạm vi được duyệt, đọc secret, bản ghi của người dùng, thông tin xác thực hay dữ liệu không liên quan. Không chuyển code, tài liệu, log hay nội dung KB đến dịch vụ ngoài khi chưa được phép cho đúng dữ liệu và đích đến. Repo phân phối public cũng không biến dữ liệu đích thành công khai.
- Graphify và DeepWiki chỉ là nguồn tham khảo kiến trúc. Tái dùng code, thêm dependency hay cài công cụ cần được duyệt riêng. Dùng dữ liệu giả lập cho demo; dữ liệu khách hàng chỉ xử lý trong môi trường đã duyệt.
- Bản đầu không cần hỗ trợ mọi ngôn ngữ, listing công khai, web UI, vector service dùng chung, server chạy liên tục, quyền ghi tự động, connector diện rộng hay quy trình CI/phát hành cố định.
- Hỗ trợ host ngoài Codex/Claude Code, trình đọc định dạng nhị phân, lịch tự động và lưu trữ ngoài dữ liệu có phiên bản tại dự án là quyết định để sau.

## Việc cần chốt trước khi triển khai

- Chọn repo/module thí điểm tri thức, hai câu hỏi đánh giá và đường dẫn nguồn được phép trước mốc 2. Việc cho phép cài thử không cấp quyền tạo source map hoặc ingest trên cùng dự án.
- Chọn adapter đầu tiên sau khi chốt thí điểm. Xác định parser/model nào được tiếp cận dữ liệu, nếu cần.
- Xem [quyết định dùng compiler cho C#](decisions/2026-12-18-source-map-compiler.vi.md) và kiểm tra từng host riêng. Bài test trên hai host không cấp quyền commit, push, phát hành, thiết lập tài khoản, cài rộng hơn hay thay đổi cài đặt repo.
