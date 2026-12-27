# Một Knowledge Base cho toàn repository

[Bản tiếng Anh](2026-12-27-whole-repository-kb.md) là bản chuẩn · [Kiến trúc sản phẩm](../PRODUCT_DESIGN.vi.md) · [Kế hoạch](../plans/2026-12-27-whole-repository-kb.vi.md)

Trạng thái: **chủ sở hữu duyệt ngày 2026-12-27.** Bước 1 được triển khai trước. Bước 2 đến 4 làm lần lượt sau đó.

## Kết quả mong muốn

Người bảo trì chạy một quy trình cho repository, duyệt một danh sách chức năng, và nhận một KB bao gồm tất cả. Người đọc hỏi ở một chỗ và không cần biết phần nào chứa câu trả lời.

Bản pilot chỉ cho phép một chức năng trong mỗi KB root. Đó là giới hạn của pilot, không phải thiết kế sản phẩm. Từ nay việc nghiệm thu được đo bằng câu hỏi trên toàn repository. Kết quả trước đây trên từng chức năng chỉ cho thấy cách xây dựng hoạt động được.

## Vì sao KB vẫn có nhiều phần

Một agent không thể đọc cả repository trong một phiên, và người đọc không nên phải tải cả KB cho một câu hỏi. Đơn vị để xây dựng, review và cập nhật vẫn là một chức năng nghiệp vụ, ví dụ quyền truy cập hoặc thanh toán. Nó không bao giờ là một file hay một class. Các phần này là chuyện bên trong: chỉ có một mục lục, một file trạng thái và một chỗ để hỏi.

## Hành vi

### 1. Một KB chứa nhiều chức năng

- `index.md` dẫn tới snapshot đang active của từng chức năng và ghi vocabulary của nó, nên người đọc chọn được trang mà không phải mở các trang khác. Chức năng đã duyệt nhưng chưa có trang nằm trong mục "Not covered yet".
- Mỗi snapshot còn có một file ngắn cho từng câu hỏi, `questions/q01.md` và tiếp theo, chứa đầy đủ các phát biểu, mâu thuẫn và gap của câu hỏi đó. Mục lục liệt kê tên câu hỏi của mọi chức năng, nên người đọc chỉ mở vài câu thay vì cả trang. Câu trả lời vẫn trích dẫn trang. Chủ dự án duyệt ngày 2026-12-27, vì đọc cả trang đã làm mất gần hết mức giảm token.
- `activate` và `apply-update` chỉ đổi mục của chính chức năng đó. Mọi mục khác giữ nguyên. Snapshot bị hỏng của chức năng khác sẽ làm dừng thay đổi, chứ không được mang theo.
- `plan-capabilities` ghi danh sách đã duyệt vào mục lục. Lệnh này không bao giờ gỡ một trang. Chức năng rời khỏi "Not covered yet" khi snapshot đầu tiên của nó được activate.
- `status.json` có một mục freshness cho mỗi chức năng. Kiểm tra một chức năng giữ nguyên mục của các chức năng khác. Dạng cũ chỉ có một mục vẫn đọc được.
- `inspect` trả về các trang khớp nhất, mặc định ba trang, và trạng thái của mọi chức năng: `covered`, `needs_reverification` hoặc `not_covered`.
- Snapshot hiện có vẫn hợp lệ. Snapshot không có file câu hỏi được đọc cả trang. Mục lục do bản pilot ghi sẽ được nâng cấp ở lần activate kế tiếp.

| Thành phần | Đầu vào | Đầu ra |
| --- | --- | --- |
| `plan-capabilities` | Danh sách công khai đã duyệt gồm ID chức năng và mô tả ngắn | `index.md` được cập nhật |
| `activate`, `apply-update` | Snapshot đã review của một chức năng | Mục tương ứng trong `index.md` được cập nhật |
| `check-changes` | Bản ghi thay đổi của một chức năng | Mục tương ứng trong `status.json` được cập nhật |
| `ask` | `index.md`, `status.json` và các file câu hỏi được chọn | Câu trả lời có trích dẫn, nêu cả phần chưa có |
| `inspect` | `index.md`, `status.json` và các trang khớp | Câu trả lời có trích dẫn, nêu cả phần chưa có |

### 2. Lập danh sách chức năng của repository

- Agent dùng source map, danh sách file và tài liệu để đề xuất các chức năng nghiệp vụ. Bản đề xuất là riêng tư và nêu các file của từng chức năng. Một file dùng chung có thể thuộc nhiều chức năng.
- Code tính việc giải trình file: mọi file được Git theo dõi trong phạm vi đã duyệt phải thuộc một chức năng hoặc một mục loại trừ có lý do. Phần còn lại được báo là chưa phân công.
- Chủ sở hữu duyệt danh sách một lần, và có thể loại các phần như code sinh tự động. Chỉ ID và mô tả ngắn được đưa vào mục lục đã xuất bản.

### 3. Xây dựng tất cả trong một lần chạy

- Một lần chạy skill đi qua toàn bộ danh sách đã duyệt: đăng ký, viết nháp, tìm quy tắc thiếu, review, xuất và activate. Agent của host viết kiến thức. Python không bao giờ gọi model.
- Có thể xây dựng nhiều chức năng cùng lúc, nhưng việc activate diễn ra lần lượt.
- Tiến độ được lưu trong thư mục làm việc riêng tư. Lần chạy bị ngắt sẽ tiếp tục với các chức năng chưa xong và không làm lại phần đã xong.
- Chức năng bị lỗi vẫn nằm ở "Not covered yet", lý do được ghi trong báo cáo lần chạy. Nó không chặn các chức năng khác.
- Khi hai chức năng nêu quy tắc mâu thuẫn, lần chạy ghi lại mâu thuẫn để review thay vì tự chọn một bên.

### 4. Nghiệm thu KB trên toàn repository

- Dùng một repository công khai chưa từng dùng trong bài test nào. Một agent độc lập khóa các ý và câu hỏi trước khi build.
- Hỏi ít nhất 12 câu mà không nêu tên chức năng. Ít nhất bốn câu cần từ hai chức năng trở lên, và ít nhất hai câu hỏi về điều mà nguồn được duyệt không đủ để kết luận.

| Gate | Yêu cầu |
| --- | --- |
| W1 Độ phủ | Mọi file trong phạm vi đã duyệt được phân công hoặc loại trừ có lý do, và mọi chức năng đã duyệt có trang đã review. |
| W2 Độ đúng | Không có claim sai quan trọng trong các trang đã xuất bản mà câu hỏi dựa vào. |
| W3 Câu trả lời | Số câu KB trả lời đúng ít nhất bằng nguồn gốc, và ít nhất 10 trên 12. |
| W4 Chi phí | Trung vị mức giảm token theo cặp ít nhất 20% so với nguồn gốc. |
| W5 Cập nhật | Một nguồn thay đổi chỉ đánh dấu các chức năng phụ thuộc vào nó, và một bản sửa đã review giữ nguyên các chức năng khác. |

Báo cáo cũng nêu chi phí xây dựng, tỷ lệ tìm được ý quyết định, và mọi gate bị trượt. Các kết quả thất bại trước đây không bị sửa.

#### Nhìn cả repository

Lần nghiệm thu đầu cho thấy agent chỉ thấy chức năng của mình sẽ ghi gap mà file khác đã trả lời, và viết quy tắc bị file khác làm cho sai. Chủ dự án duyệt các quy tắc sau ngày 2026-12-27:

- Agent viết và agent review được đọc mọi file của kế hoạch đã duyệt. `add-sources` đăng ký file giúp xác định một quy tắc. File bị kế hoạch loại trừ hoặc không nêu tên vẫn đóng.
- Sau khi mọi trang đã đăng, một agent so sánh chúng. Sau đó `start-settling` chỉ mở lại một lần những trang có mâu thuẫn được nêu, hoặc có gap mà trang hay file khác trả lời được. Agent viết nhận các mục này và những claim liên quan, không phải kiểm tra lại cả trang. Agent viết sửa claim đọc sai nguồn và trả lời gap từ nguồn. Khi các nguồn khác nhau, cả hai phát biểu vẫn hiện ra.
- Một agent review riêng kiểm tra kết quả trước khi người đọc thấy. Có một lượt và một lần sửa; trang không đạt giữ bản đã review gần nhất.
- File bị loại trừ vẫn đóng ở mọi bước sau. Vì vậy `check-plan` liệt kê các file chương trình bị loại trừ mà tên của chúng xuất hiện trong file thuộc một chức năng, và chủ dự án thấy những file vẫn bị loại trừ trước khi duyệt danh sách. Tên chỉ là gợi ý, nên việc này không bao giờ chặn kế hoạch.

Chủ dự án duyệt quy tắc cuối và lượt mở lại hẹp hơn ngày 2026-12-27, sau khi một lượt trên mọi trang tốn bằng lần tạo KB. Lượt hẹp hơn không còn kiểm tra lại mọi claim quyết định, vì agent viết và agent review giờ đã nhìn cả repository ngay lúc tạo. Chi phí và ảnh hưởng của nó tới câu trả lời chưa được đo.

### 4. Để mọi thứ trong một thư mục

Chủ dự án duyệt ngày 2026-12-27, sau khi một lần thử để source map, các trang và trang xem quy tắc ở ba nơi. Mục này thay vị trí mặc định trong [quyết định lưu trữ](../decisions/2026-12-16-kb-build-storage-and-access.vi.md) cho nhóm mà người đọc KB cũng được đọc code.

| Trong `docs/kb` | Git | Lý do |
| --- | --- | --- |
| `index.md`, `status.json`, `snapshots/` | Chia sẻ | Tri thức đã duyệt. Câu trả lời chỉ dùng các file này, nên mọi người ở cùng một commit có cùng tri thức. |
| `source-map.json` | Chia sẻ | Một map chung cho những người cập nhật KB. Map tạo trên máy khác có thể khác, vì framework và package đã cài khác nhau. |
| `review.html`, tên hiển thị "Kiểm tra KB" | Chia sẻ, nếu mọi nguồn trích dẫn được Git theo dõi và nội dung khớp catalog đã được commit trong `HEAD` (chấp nhận khác biệt CRLF/LF khi checkout) | Mọi người kiểm tra quy tắc có đúng không, ngay cạnh nguồn. Nếu không, trang được ghi vào `work`. |
| `code-map.html`, tên hiển thị "Bản đồ code" | Chia sẻ với cùng điều kiện | Mọi người xem code nối với nhau thế nào. [Trang xem source map](2026-12-27-source-map-view.vi.md) vẽ trang này; hai trang liên kết tới nhau khi cả hai tồn tại. |
| `work/` | Bỏ qua | Chứa đường dẫn tuyệt đối và bản sao của tài liệu riêng tư. |

- `prepare-folder` tạo thư mục, quy tắc bỏ qua, và quy tắc giữ nguyên ký tự xuống dòng, vì các trang được kiểm tra từng byte và Git trên Windows sẽ đổi chúng. Engine chỉ ghi bản ghi riêng tư trong repository vào thư mục `work` này, và chỉ khi quy tắc còn đó.
- `publish-ready` và `apply-update` ghi lại trang "Kiểm tra KB", nên trang không bị cũ so với KB.
- `setup --replace-map` chỉ thay map sau khi map mới đã tạo xong.
- Chưa giải quyết: chỉ máy giữ `work` mới cập nhật được KB, vì catalog chứa đường dẫn tuyệt đối.

## Ngoài phạm vi

Tìm kiếm vector, dịch vụ dùng chung, hosting từ xa, lập lịch tự động, gộp nhiều repository, và phát hành bản release.

## Rủi ro

| Rủi ro | Cách xử lý |
| --- | --- |
| Danh sách bỏ sót một mảng nghiệp vụ | Việc giải trình file chỉ ra file chưa phân công; chủ sở hữu xem lại danh sách. |
| Câu hỏi trải qua nhiều trang | Mục lục ghi vocabulary của mọi trang, và người đọc được mở nhiều trang. Bước 4 kiểm tra điều này. |
| Lần xây dựng đầu tốn kém | Ước tính chi phí từ danh sách và xin duyệt trước khi chạy. |
| Hai phiên activate cùng lúc | Mỗi lần ghi mục lục và trạng thái đều nêu phiên bản mà nó mong đợi. Lần ghi sau bị từ chối và phải làm lại. |

## Điều bước 1 chưa chứng minh

Bước 1 được kiểm tra bằng các chức năng synthetic. Nó không cho thấy agent đề xuất được danh sách tốt, xây dựng được cả repository, hay trả lời đúng câu hỏi liên quan nhiều chức năng.
