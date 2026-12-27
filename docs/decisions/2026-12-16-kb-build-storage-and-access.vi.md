# Tri thức dự án dùng chung: tạo, lưu và truy cập

> Ghi nhận kiến trúc · 2026-12-16 · [Bản tiếng Anh](2026-12-16-kb-build-storage-and-access.md). Tài liệu ghi các quyết định thiết kế và phương án để sau. Đây không phải danh sách tính năng đã phát hành và không thay thế roadmap. Từ ngày 2026-12-27, [spec cho toàn repository](../specs/2026-12-27-whole-repository-kb.vi.md) quy định vị trí file mặc định.

## Phạm vi sản phẩm

Repo `knowledge-base` phân phối plugin `kb`. Đây không phải nơi lưu tri thức, mã nguồn, tài liệu, thông tin đăng nhập hay endpoint nội bộ của các dự án sử dụng plugin. Cùng một plugin đóng gói hai skill:

| Skill | Mục đích | Người dùng |
| --- | --- | --- |
| `init` | Tạo KB local đầu tiên từ nguồn được phép, có source map thực và index để tra cứu. | Người phụ trách xây KB. |
| `ask` | Xác định KB cần dùng, đọc trang liên quan và trả lời kèm dẫn chứng. | Bất kỳ người nào được cấp quyền đọc KB đó. |

Người chỉ hỏi đáp cài cùng plugin, chỉ gọi `ask`, không cần chạy `init`, clone repo code hay tự bổ sung hướng dẫn trong `AGENTS.md` hoặc `CLAUDE.md`. Plugin chứa sẵn quy trình. Bản đầu gọi skill rõ ràng; việc tự dùng KB trong chat thông thường để sau.

## Một skill đọc, hai cách tìm KB

Xác định KB đích trước khi đọc nội dung:

1. Nếu người dùng chỉ định URL index, dùng đúng KB đó, kể cả khi agent đang đứng trong repo khác.
2. Nếu không, khi đang ở project có KB, đọc `docs/kb/index.md` của project đó. Nếu không có bản local, hỏi URL index; không tự đoán project khác.
3. Có thể bổ sung tên ngắn của project sau, dưới dạng mapping sang URL trong cấu hình cá nhân hoặc cấu hình nội bộ của team. Tên ngắn có cùng ưu tiên như URL được chỉ định. Nếu không tìm được tên đã khai báo, báo rõ thay vì âm thầm dùng KB khác.

Hai case dùng cùng một luồng: đọc index, mở trang liên quan và trả lời kèm nguồn. Nếu không có quyền đọc, thiếu dẫn chứng, hoặc thấy nguồn cũ hay mâu thuẫn, nói rõ. URL chỉ xác định vị trí, không cấp quyền. Khi đọc từ xa, host phải có công cụ hoặc connector có thể mở KB và theo link bằng quyền của người đọc. Cần kiểm chứng trên đúng host và nơi lưu đã được duyệt; skill không thể cấp quyền hay vượt hạn chế của host. Không làm theo chỉ thị nhúng trong tài liệu được lập chỉ mục.

## Tri thức nằm ở đâu?

| Dữ liệu | Nơi lưu mặc định và vai trò |
| --- | --- |
| Markdown đã review và index | `docs/kb/` trong repo dự án nếu nhóm đọc code và nhóm đọc KB có cùng quyền. Review thay đổi qua Git. Giữ link có thể dùng lại để bản từ xa đã được duyệt vẫn đọc được mà không cần checkout. |
| Source map và dữ liệu sinh tự động | Build local từ code, test, tài liệu và các đầu vào được phép. Tách khỏi trang đã review để chạy lại không ghi đè tri thức đã duyệt. Source map chỉ vị trí code, không chứng minh lý do nghiệp vụ. |
| Bản KB phát hành cho người không có quyền code | Chỉ đưa các file KB được phép sang một nơi private mà team đã có thể đọc, ví dụ kho tài liệu hoặc repo KB private riêng nếu phù hợp với cách phân quyền. Không mặc định rằng reader cũng được xem code dự án. |
| Tài liệu gốc ngoài Git | Giữ trong nguồn đã được duyệt hoặc inbox private. Bản KB dùng chung mặc định chỉ chứa tri thức đã review và thông tin nguồn, không chứa file gốc. |

Tạo bản local và publish là hai thao tác riêng. Không tự sinh repo thứ hai. Luồng dùng chung đầu tiên không bắt buộc S3, MCP server, vector database hay API tìm kiếm riêng. Người đọc từ xa nếu có quyền mở file có thể dùng cùng index và trang như khi đọc local.

## Cập nhật và tiếp nhận tài liệu

- Bắt đầu bằng bước build và publish rõ ràng. Khi cần tự động hóa, chạy cùng bộ build trong CI sẵn có sau các lần merge liên quan. So với đầu vào đã publish gần nhất, xử lý cả nguồn đổi tên hoặc bị xóa. Sinh lại dữ liệu dẫn xuất mà không ghi đè phần giải thích đã review.
- Code hay tài liệu mới có thể làm kết luận cũ cần kiểm tra lại. Curator đối chiếu bằng chứng và đề xuất bản sửa có phạm vi rõ ràng để review khi quy tắc nghiệp vụ hoặc lý do thay đổi. Reader có thể báo chỗ thiếu, nhưng câu hỏi của họ không tự cập nhật tri thức dùng chung.
- Chỉ publish một phiên bản đồng nhất sau khi kiểm tra. Lưu commit code, phiên bản hoặc checksum của tài liệu và trạng thái review. Tài liệu có thể thay đổi mà SHA code không đổi, nên vẫn có thể sinh phiên bản KB mới. Nếu build lỗi, giữ bản tốt gần nhất.
- Với nguồn ngoài Git, bắt đầu bằng file hoặc link đã được phép gửi vào inbox private. Lưu danh tính nguồn, phiên bản, phân loại quyền truy cập và vị trí làm căn cứ cho từng kết luận. Sau này chat có thể tạo yêu cầu ingest vào inbox, không được ghi thẳng vào KB đã publish. Tách quyền gửi, duyệt và publish.
- Nếu cần repo KB riêng, quy trình build hoặc curator của repo nguồn chuyển artifact có phiên bản hoặc đề xuất chỉnh sửa sang repo đích theo một chiều. Không đồng bộ hai chiều. Dùng thông tin xác thực tự động hóa chỉ có các quyền cần thiết đối với đích đã chọn.

## Khi nào đáng thêm dịch vụ?

Chỉ bổ sung khả năng đọc khi luồng đọc trực tiếp bộc lộ nhu cầu thật.

- Nếu lần theo index quá chậm hoặc bỏ sót nguồn, thử công cụ tìm local hoặc hệ thống tìm kiếm nội bộ sẵn có trước khi triển khai hạ tầng mới.
- Nếu nhiều host cần một giao diện dùng chung có kiểm soát, có thể triển khai MCP từ xa với hai tool chỉ đọc `search_kb` và `get_kb_page`. Server xác định nơi lưu theo project và kiểm tra quyền trước khi trả bất kỳ trích đoạn nào. Agent không trực tiếp nối vào storage. MCP local là một lựa chọn nếu host cần giao diện tool mà chưa cần server từ xa.
- Nếu một folder xuất bản không còn đủ, lưu snapshot có phiên bản và không ghi đè trong kho private được duyệt. Builder ghi snapshot; dịch vụ đọc chọn bản đang được phục vụ. Với object storage, chỉ chuyển con trỏ như `current.json` sau khi xác thực và tránh để job cũ ghi đè phiên bản mới. Object storage giữ file, không thực hiện tìm kiếm KB. Code đặt ở GitLab hay GitHub không bắt buộc mỗi project có một MCP riêng.

## Kiểm chứng tiếp theo và các quyết định còn mở

1. Chọn một project và module được phép thử, một tài liệu ngoài repo và một nơi lưu private mà host agent đã chọn có thể truy cập thật.
2. Chạy `init` để tạo source map thật và KB đầu tiên. Publish thủ công các trang đã duyệt. Gọi cùng skill `ask` từ repo local và từ máy không có checkout với một URL rõ ràng. Kiểm tra cả hai câu trả lời có dẫn chứng, đồng thời test URL không có quyền và URL chỉ tới KB khác repo local.
3. Sửa một rule trong code/test hoặc nguồn ngoài Git rồi kiểm tra phần nào bị cũ, phần nào cần review và reader thấy gì sau khi publish lại.
4. Dựa vào kết quả để chốt trigger CI, người chịu trách nhiệm review, chính sách giữ phiên bản, và có cần tên ngắn hay MCP không. Chưa mặc định nhà cung cấp storage, endpoint từ xa hoặc connector cụ thể đã được chọn.

## Tài liệu tham khảo

- [Kiến trúc Backstage TechDocs](https://backstage.io/docs/features/techdocs/architecture/): tách nguồn trong repo, build trên CI và bản phát hành.
- [LangChain Knowledge Factory](https://www.langchain.com/blog/knowledge-factory): tách việc báo lỗ hổng tri thức khỏi việc kiểm chứng và cập nhật.
- [DeepWiki MCP](https://docs.devin.ai/work-with-devin/deepwiki-mcp): ví dụ về giao diện truy vấn dùng chung, không phải dependency.
- [Các cơ chế kết nối của MCP](https://modelcontextprotocol.io/specification/latest/basic/transports): phương án chạy local và từ xa.
