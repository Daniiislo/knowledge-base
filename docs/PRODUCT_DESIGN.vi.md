# Knowledge Base: Đặc tả sản phẩm

> Bản tiếng Việt để đọc và góp ý. [Bản tiếng Anh là tài liệu chuẩn](PRODUCT_DESIGN.md). Mốc tài liệu: 2026-12-15. Nội dung mô tả chức năng dự kiến, không phải tính năng đã bàn giao. [Roadmap](ROADMAP.vi.md) cho biết phần nào đã xong.

Làm rõ kiến trúc: 2026-12-22.

## Thẩm quyền kiến trúc và thứ tự đọc

Đây là kiến trúc sản phẩm và hợp đồng kết quả chuẩn. Đọc tài liệu này trước khi đề xuất feature spec, implementation plan, benchmark hoặc thay đổi kiến trúc. Sau đó đọc quyết định đã chấp nhận liên quan và [roadmap](ROADMAP.md). Chi tiết kiến trúc nằm ở [build, storage and access](decisions/2026-12-16-kb-build-storage-and-access.md) và [xây knowledge về quy tắc nghiệp vụ](decisions/2026-12-17-kb-business-rule-builder.md). Bản nháp riêng của task, slide hoặc benchmark thành phần không được âm thầm thay thế hợp đồng này. Quyết định được chấp nhận sau có thể thay đổi rõ ràng; đồng bộ tài liệu này thay vì dùng câu chữ cũ để phủ quyết quyết định mới.

Công việc thành phần có thể chủ ý giới hạn. Spec phải nêu capability người dùng cuối được hỗ trợ, input/output cung cấp cho thành phần liền kề và phần chưa kiểm chứng ở cấp sản phẩm. Không được hiểu phạm vi hẹp của task source map là loại bỏ tổng hợp knowledge, bằng chứng tài liệu ngoài hoặc maintenance khỏi sản phẩm.

## Vấn đề và kết quả mong muốn

Khi bắt đầu một việc mới, AI agent thường phải tìm hiểu lại cùng một repo. Code và test cho biết hệ thống đang làm gì; tài liệu và ghi chép quyết định có thể giải thích vì sao. Câu trả lời hay bản đính chính chỉ nằm trong một phiên chat khó giúp được phiên kế tiếp.

**Kết quả:** Agent tìm được đoạn code liên quan, giải thích tri thức dự án bằng bằng chứng và báo chỗ cần sửa. Người duy trì có thể duyệt cập nhật để những phiên sau dùng được. Bản đầu tiên phải chứng minh điều đó trên dự án thật đã được phép sử dụng. Đầu ra chuẩn bị sẵn hay dữ liệu giả lập chỉ dùng để kiểm thử, không đủ để nghiệm thu.

Kết quả hỏi đáp chính là kiến thức tái sử dụng về hành vi dự án: điều kiện, yếu tố chặn, ngoại lệ và lý do có bằng chứng. Ví dụ người hỏi khi nào hiển thị thao tác payment phải nhận được điều kiện và ngoại lệ có nguồn, không phải điều tra lại toàn bộ code ở mỗi câu hỏi. Knowledge có thể đến từ code, test, cấu hình, tài liệu dự án hoặc kết hợp; rule chỉ có trong tài liệu là đầu vào đầy đủ ngay cả khi chưa có implementation tương ứng.

## Luồng knowledge xuyên suốt

```mermaid
flowchart TD
    C[Code, test và cấu hình được phép] --> M[Tạo source map]
    C --> B[Knowledge Builder: điều tra và soạn claim]
    D[Tài liệu dự án được phép] --> B
    M -->|Định vị code và quan hệ liên quan| B
    B --> R[Review claim, bằng chứng và xung đột]
    R --> K[Knowledge page đã review]
    K --> I[Index KB và snapshot được phép]
    M -->|Chỉ dữ liệu map được phép| I
    I --> A[ask: truy xuất và trả lời có citation]
    E[Bằng chứng đổi hoặc agent báo gap] --> U[Curator: điều tra và đề xuất cập nhật giới hạn]
    U --> R
```

Knowledge Factory bao gồm tạo, truy cập và duy trì các artifact này. Source map định vị implementation và quan hệ; Knowledge Builder đọc, xác minh bằng chứng có giới hạn để giải thích hành vi. Hai phần bổ sung nhau. Parser tốt hơn hay graph lớn hơn chưa chứng minh KB hữu ích. Xây knowledge theo capability và có thể tái sử dụng, không viết logic riêng cho từng dự án hoặc đổ ra bản tóm tắt từng file. Tên workflow ở đây mô tả trách nhiệm, chưa cam kết tên CLI mới hoặc tuyên bố tính năng đã bàn giao.

Tách điều tra lúc xây với trả lời lúc đọc. Builder có quyền có thể xem nguồn gốc để soạn page. Reader bắt đầu từ index, truy xuất page đã review và dữ liệu map được phép. Reader không có checkout phải trả lời được câu hỏi đã được cover chỉ từ snapshot xuất bản; không được yêu cầu quyền nguồn ẩn để trả lời đủ. Reader local được kiểm tra nguồn khi cần và được phép, nhưng không phải tìm hiểu lại cả codebase mỗi lần hỏi.

Mỗi page hành vi phải giữ phạm vi, điều kiện tiên quyết, yếu tố chặn, ngoại lệ, kết quả quan sát được, phụ thuộc trạng thái runtime và bằng chứng cho từng claim đáng kể. Lưu ID nguồn, locator, revision/hash và trạng thái review. Phân biệt implementation quan sát được, policy dự định và lý do đã xác nhận. Giữ rõ xung đột, không tự hòa giải thành rule. Điều kiện chung chưa xác lập một đối tượng cụ thể có đủ điều kiện ngay lúc này nếu thiếu bằng chứng trạng thái hiện thời được phép.

Theo dõi coverage theo capability/câu hỏi: verified, partial, not covered hoặc needing re-verification. Bằng chứng đổi có thể làm page lỗi thời dù code không đổi. Ask phải nêu gap, nguồn cũ, xung đột hoặc không truy cập được có liên quan; báo gap không tự sửa hay publish knowledge. Curator đề xuất sửa để review và kiểm tra lại revision nguồn/page trước áp dụng.

## Luồng người dùng

Chấp nhận ngày 2026-12-29. [Đặc tả luồng người dùng](specs/2026-12-29-kb-user-flow.vi.md) có chi tiết; chỗ nào lời văn cũ trong tài liệu này khác đi thì theo đặc tả đó.

- `kb:init` dẫn từ một dự án tới một KB hỏi được: phạm vi, công cụ, source map, mảng, dựng và kiểm tra. `kb:ask` đọc KB. `kb:update` làm phần việc mà tài liệu này giao cho curator.
- Người dùng duyệt phạm vi, các lượt tải, danh sách mảng và chi phí. Một agent thứ hai kiểm tra từng quy tắc với nguồn trước khi xuất bản. Không cần ai duyệt từng quy tắc, và câu trả lời nói rõ là chưa có người nào duyệt.
- Con người giải quyết điều mà nguồn không giải quyết được: mâu thuẫn, câu hỏi còn mở và quy tắc bị tranh cãi, lúc nào cũng được hoặc không bao giờ. Quyết định được ghi kèm vai trò và ngày, và hết hiệu lực khi quy tắc thay đổi.

## Nghiệm thu sản phẩm và thành phần

Tách ba mức bằng chứng:

1. **Độ đúng map:** facts và quan hệ khớp source, hiện rõ context thiếu/chưa chắc chắn, vòng đời map hoạt động. Fixture, số cạnh và scan thành công không thay kiểm tra dự án thật.
2. **Xây knowledge:** builder tìm đủ bằng chứng bắt buộc và tạo điều kiện/ngoại lệ đúng, có thể review từ đầu vào chỉ-code, chỉ-tài-liệu và kết hợp. Muốn tuyên bố cải thiện map có lợi cho KB, đo đóng góp ở bước này thay vì chỉ tìm symbol.
3. **Đọc và duy trì knowledge:** agent phiên mới trả lời câu hỏi hành vi đã cover từ KB đã review, gồm reader không checkout/connector source. Kiểm tra citation được phép, xung đột, nguồn thiếu/cũ và re-review page bị ảnh hưởng khi code hoặc tài liệu đổi. Không cứu bài nghiệm thu KB xuất bản bằng quyền truy cập nguồn không công bố.

Đóng băng câu hỏi đại diện và đáp án có thể kiểm tra độc lập trước tuning. Giữ nguồn, revision, model, quyền và ngân sách giống nhau khi tuyên bố hữu ích hoặc tiết kiệm; đo riêng chi phí xây và trả lời. Hoàn thành thành phần không ngụ ý hoàn thành các mức sau. Cỡ mẫu, ngưỡng số và ngân sách chạy cụ thể nằm trong pilot spec đã duyệt, không trong hợp đồng kiến trúc này. Giữ thứ tự milestone bên dưới; hợp đồng này không cho phép triển khai tất cả thành phần cùng lúc.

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
