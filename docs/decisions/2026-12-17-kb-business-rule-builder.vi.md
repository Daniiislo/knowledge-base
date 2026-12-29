# Xây kiến thức về quy tắc nghiệp vụ từ code

> Ghi chú kiến trúc, 2026-12-17. Đây là hướng phát triển sau này, không phải tính năng đã có hoặc thay đổi thứ tự các mốc.

[Bản tiếng Anh](2026-12-17-kb-business-rule-builder.md)

> Cập nhật, 2026-12-29: [đặc tả luồng người dùng](../specs/2026-12-29-kb-user-flow.vi.md) chốt phần giao diện còn để mở. `kb:init` dựng KB, `kb:update` duy trì KB, và không có lệnh riêng cho builder. Một agent thứ hai kiểm tra các quy tắc; con người chỉ giải quyết điều mà nguồn không giải quyết được.

## Quyết định

Source map chỉ đường tới code liên quan, không tự giải thích hành vi của sản phẩm. Knowledge Factory cần một **Knowledge Builder** dùng chung để biến code, test, cấu hình và tài liệu được phép đọc thành các trang quy tắc theo hành vi, có thể kiểm chứng và duyệt. `init` có thể tạo nền ban đầu, nhưng xây hoặc cập nhật kiến thức nghiệp vụ đã duyệt là một quy trình riêng. `build-knowledge` chỉ là tên tạm, chưa chốt CLI hay skill. Skill `ask` đọc kiến thức đã tạo, không cần repo nguồn.

## Làm theo nghiệp vụ, không theo số file

Mỗi project cung cấp cùng loại đầu vào: nhóm nghiệp vụ hoặc hành động cần tìm hiểu, câu hỏi mẫu, nguồn được phép đọc và người phụ trách duyệt. Gợi ý về điểm vào hay từ vựng nghiệp vụ là cấu hình project, không phải code trích xuất riêng. Lập bản đồ rộng trong phạm vi được phép, rồi đọc sâu theo từng nghiệp vụ. Dùng source map để tìm các điểm vào như handler, job hoặc policy. Lần theo luồng thật qua quyền, cấu hình, phụ thuộc và test, kiểm tra cả đường bị chặn lẫn ngoại lệ. Graph không có cạnh không chứng minh rằng không có điều kiện.

Với mỗi hành động, soạn trang ghi phạm vi, điều kiện cần, trường hợp bị chặn, ngoại lệ, kết quả và phần phụ thuộc dữ liệu lúc chạy. Mỗi kết luận quan trọng cần nguồn, vị trí, phiên bản và trạng thái kiểm chứng hoặc duyệt. Tách hành vi quan sát từ code khỏi chính sách dự kiến và lý do đã xác nhận. Giữ cả hai dẫn chứng khi nguồn mâu thuẫn; không biến suy luận thành chính sách hoặc coi một test đường thành công là đủ. Chỉ xuất bản nội dung đã duyệt và dẫn chứng phù hợp quyền người đọc; mặc định không mang code riêng tư hay tài liệu gốc sang bản chia sẻ.

## Phạm vi bao phủ, độ mới và phần còn thiếu

Theo dõi từng nghiệp vụ và câu hỏi được hỗ trợ bằng các trạng thái như **đã xác minh**, **một phần**, **chưa bao phủ** và **cần kiểm lại**. Xác minh chỉ có giá trị trong phạm vi và phiên bản nguồn đã ghi, không phải bảo đảm cho mọi câu hỏi về sau. Theo dõi code, test, cấu hình và tài liệu mà mỗi trang dựa vào. Khi bằng chứng đổi, chỉ đánh dấu trang chịu ảnh hưởng để duyệt lại. Đo chất lượng bằng bộ câu hỏi thực tế và câu trả lời đã kiểm chứng, không bằng số file quét hay số trang sinh ra.

Agent không có checkout chỉ dùng kiến thức đã xuất bản mà nó có quyền đọc. Nếu bằng chứng thiếu, hết hạn hoặc không truy cập được, nêu rõ phần chưa kết luận. Người phụ trách hoặc curator có quyền mới điều tra chỗ thiếu và xuất bản bản cập nhật đã duyệt; báo thiếu không tự cấp quyền đọc code hay tự xuất bản. Tách câu hỏi về điều kiện chung khỏi câu hỏi một đối tượng cụ thể có đủ điều kiện **ngay bây giờ** hay không, vì câu sau cần dữ liệu hiện tại từ nguồn được phép.

## Tiêu chí kiểm chứng đầu tiên

Dùng fixture giả lập mà quy tắc đủ điều kiện chỉ có trong code. Sau khi xuất bản trang đã duyệt, kiểm tra agent **không có checkout hay connector đọc code** vẫn trả lời đúng câu “Provider loại A cần điều kiện gì để thực hiện action B?”, nêu điều kiện, trường hợp bị chặn hoặc ngoại lệ và trích dẫn được phép. Sau đó bỏ bằng chứng quyết định hoặc đánh dấu nó cũ, xác nhận agent không đoán. Kiểm tra riêng rằng khi quy tắc nguồn thay đổi, trang đúng được đánh dấu cần duyệt lại.

Giữ ca kiểm chứng quy tắc chỉ có trong tài liệu ngoài code như một ca riêng. Hai ca này không bắt buộc thêm MCP server. Xem [kiến trúc tạo, lưu và truy cập KB](2026-12-16-kb-build-storage-and-access.vi.md) và [Knowledge Factory của LangChain](https://www.langchain.com/blog/knowledge-factory#context-vs-knowledge).
