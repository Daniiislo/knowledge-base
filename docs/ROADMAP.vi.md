# Roadmap Knowledge Base

[Bản tiếng Anh](ROADMAP.md) · [Thiết kế sản phẩm](PRODUCT_DESIGN.vi.md) · [Quyết định kiến trúc](decisions/2026-12-16-kb-build-storage-and-access.vi.md)

**Trạng thái, 2026-12-29:** bản 0.3.0 đã phát hành dưới dạng preview cho Windows. Bản này có `kb:init`, `kb:ask` và `kb:update`, bao phủ phần engine của các mốc 2 đến 4 cho KB nằm trong chính repo. Chúng đã được thử với một [dự án giả lập](reports/2026-12-29-kb-user-flow-part-2.vi.md) và, riêng phần dựng và hỏi, với một [repo công khai](reports/2026-12-27-whole-repository-kb.vi.md). Bản này cài được từ GitHub trên cả hai host, và `about` cùng `ask` đã chạy trong Claude Code. Còn mở: chạy các lệnh của bản này trong một phiên Codex, đọc KB qua URL, và nghiệm thu trên dự án thật. [Đặc tả luồng người dùng](specs/2026-12-29-kb-user-flow.vi.md) thay cho lối vào riêng cho tài liệu ở mốc 3 và việc một người duyệt từng trang.

Bản đầu cần giúp agent tìm đúng code, giải thích quy tắc có dẫn chứng và dùng được KB đã cập nhật trong phiên mới. Cùng một plugin đóng gói `init` để tạo KB và `ask` để đọc. Bốn mốc dưới đây xác định phần cần xây và cách kiểm chứng.

| Mốc | Phạm vi | Kết quả cần kiểm chứng |
| --- | --- | --- |
| 1 | Marketplace và plugin | Cài `kb` từ GitHub và gọi được `about` trong Codex lẫn Claude Code. |
| 2 | Source map và hỏi trong repo | Chạy `init` trên project thật, rồi dùng `ask` để tìm code qua KB local. |
| 3 | Nhập tài liệu ngoài code và hỏi ngoài repo | Nhập một quy tắc nghiệp vụ không có trong code, duyệt rồi xuất bản, sau đó hỏi bằng `ask` mà không cần clone repo. |
| 4 | Duy trì KB | Phát hiện nội dung lỗi thời, duyệt bản sửa, xuất bản và kiểm tra kết quả người đọc nhận được. |

## 1. Marketplace và plugin

**Trạng thái:** Repo phân phối đã public. Đã xác nhận cài và gọi `about` trong Codex. Bản 0.3.0 cũng đã được cài từ GitHub trong Claude Code, và `about` đã chạy ở đó.

1. Duy trì hai mục marketplace và hai manifest theo host trong cùng repo GitHub, trỏ tới cùng gói `kb` và skill `about`.
2. Kiểm tra cấu trúc gói của cả hai host và tài liệu cài đặt. `about` không đọc source, chạy lệnh hay ghi file trong project.
3. Kiểm tra từng host: đăng ký catalog từ GitHub, cài plugin và gọi rõ ràng `about` trong phiên mới của project thử nghiệm đã được duyệt. Ghi riêng host và revision đã test.

**Hoàn thành khi:** Cả hai host cài và gọi skill thật thành công. Nạp local hoặc kiểm tra schema chưa đủ. Mốc này chưa có `init`, `ask` hay quét source.

## 2. Source map và hỏi trong repo

**Phụ thuộc:** Mốc 1 và phê duyệt repo, module, phạm vi dữ liệu thử nghiệm thật.

1. Chọn một câu hỏi dẫn đường trong code và một câu hỏi về lý do nghiệp vụ. Chọn bộ phân tích ngôn ngữ đầu tiên theo stack của project thử nghiệm.
2. Định nghĩa schema chung: đường dẫn tương đối, định danh và vị trí symbol, quan hệ được hỗ trợ, revision nguồn. Chỉ quét các đường dẫn Git theo dõi và được phép. Báo loại đầu vào chưa hỗ trợ, không tự suy đoán symbol hay quan hệ.
3. Nối `init` với bộ quét thật. Sinh source map và `docs/kb/index.md`, tách đầu ra sinh tự động khỏi các trang đã duyệt. Chạy lại phải loại mục sinh tự động đã lỗi thời mà không ghi đè phần đã duyệt.
4. Đóng gói `ask` trong cùng plugin. Khi người dùng gọi skill trong repo và không chỉ định KB khác, skill đọc index local, mở đúng trang và dẫn nguồn. Không cần viết thêm `AGENTS.md` hay `CLAUDE.md`.

**Hoàn thành khi:** `init` đã cài sinh map thật từ project được duyệt. Đối chiếu một file, một symbol và một quan hệ được hỗ trợ với source. Trong phiên mới, gọi `ask` và trả lời câu hỏi dẫn đường với tham chiếu đúng. Sau một thay đổi được phép, chạy lại phải phản ánh thay đổi và giữ nguyên phần đã duyệt.

Với C#, xem [quyết định dùng Roslyn](decisions/2026-12-18-source-map-compiler.vi.md).

## 3. Nhập tài liệu ngoài code và hỏi ngoài repo

**Phụ thuộc:** Mốc 2, các nguồn bên ngoài được phép, nơi xuất bản và host agent được duyệt.

1. **Xây thao tác ingest riêng với `init`.** Người phụ trách đặt file đã được phép vào inbox riêng, đăng ký trong danh mục nguồn và chủ động chạy ingest. Hỗ trợ Markdown local và bản xuất văn bản được phép trước để team thêm quy tắc nghiệp vụ, bảng ngoại lệ hoặc quyết định chính sách không có trong code. Chỉ thêm bộ đọc DOCX/PDF sau khi duyệt công cụ và cách xử lý dữ liệu.
2. **Xây bước trích xuất và soạn bản nháp.** Đọc file đã đăng ký, trích ra các quy tắc cần xem xét và tạo bản nháp kèm ID nguồn, phiên bản hoặc checksum, và mục hoặc trang cụ thể. Nhập lại nguồn chưa thay đổi không được sinh rule trùng. Tài liệu mới hơn chỉ tạo đề xuất sửa, không ghi đè trang đã duyệt.
3. **Duyệt trước khi đưa vào KB.** Phân biệt hành vi quan sát được, chính sách dự kiến và lý do đã xác nhận. Nếu tài liệu chính sách và test nói khác nhau, giữ dẫn chứng của cả hai và báo mâu thuẫn thay vì tự chọn.
4. Xuất bản thủ công chỉ các file KB đã duyệt, với link đọc được từ nơi lưu mới. Nếu người đọc không được phép xem code, chọn nơi private riêng cho KB. Mặc định không xuất bản file gốc.
5. Mở rộng cùng skill `ask` để mở URL index được chỉ định bằng công cụ hoặc connector đã có quyền. URL được ưu tiên hơn KB local. Nếu không có KB local hay URL, hỏi lại. Nói rõ khi không đọc được hoặc không đủ dẫn chứng.

**Hoàn thành khi:** Người phụ trách nhập một tài liệu được phép có quy tắc không nằm trong code, duyệt bản nháp và xuất bản. Trên máy không checkout repo, người đọc gọi `ask` qua URL index, nhận câu trả lời đúng và dẫn đến mục cụ thể trong tài liệu. Kiểm tra URL không có quyền đọc không sinh câu trả lời bịa, và URL chỉ định thắng một KB local khác. Không bắt buộc MCP server hay nền tảng lưu trữ mới.

Kiến trúc cần lưu ý: [Tạo quy tắc nghiệp vụ từ code](decisions/2026-12-17-kb-business-rule-builder.vi.md). Kiểm chứng riêng ca quy tắc chỉ có trong code và ca quy tắc chỉ có trong tài liệu ở trên.

## 4. Duy trì KB

**Phụ thuộc:** Mốc 3, gồm trang đã duyệt kèm phiên bản nguồn.

1. Tiếp nhận báo cáo `kb-gap` và nhận biết nguồn thay đổi, di chuyển, bị xóa hoặc không còn truy cập được, kể cả tài liệu ngoài Git. Xác định dữ liệu sinh tự động và trang đã duyệt bị ảnh hưởng.
2. Chạy thủ công trước. Sinh lại đầu ra bị ảnh hưởng; curator đề xuất bản sửa kèm dẫn chứng hoặc báo mâu thuẫn để review. Không xử lý lại nếu không có thay đổi.
3. Kiểm tra lại phiên bản nguồn và trang trước khi áp dụng bản sửa đã duyệt. Chặn đề xuất lỗi thời, giữ thay đổi không liên quan và giữ bản tốt gần nhất nếu cập nhật thất bại.
4. Sau khi luồng thủ công chạy đúng, dùng CI hoặc lịch sẵn có của project nếu cần. Chạy cùng các bước kiểm tra, chỉ xuất bản khi đạt.

**Hoàn thành khi:** Một thay đổi nguồn đã được phép đánh dấu đúng trang, tạo bản sửa được duyệt hoặc báo mâu thuẫn rõ ràng, và sau khi xuất bản lại, phiên đọc mới thấy nội dung đã duyệt. Kiểm tra lần chạy không có thay đổi không ghi gì và đề xuất cũ không thể áp dụng.

## Phạm vi phát hành và bước tiếp theo

- Kiểm chứng riêng việc cài, sinh KB, tra cứu local/từ xa và cập nhật. Fixture dùng cho kiểm tra nhỏ, không thay cho thử nghiệm trên project đã duyệt.
- Không đưa code, tài liệu, thông tin đăng nhập, log hay KB của project đích vào repo phân phối public. Chỉ dùng đầu vào, nơi lưu, công cụ và model đã được duyệt.
- Tên ngắn cho URL, MCP dùng chung, S3 hoặc object storage khác, vector search và lịch curator là phần mở rộng tùy nhu cầu. Không bắt buộc repo Git thứ hai.
- Tiếp theo: chạy `init`, `ask` và `update` của bản đã phát hành trên cả hai host. Trước khi quét hoặc ingest, chốt project, module, bộ phân tích, nguồn, quyền và host thử nghiệm.
