# Kế hoạch KB cho toàn repository

[Bản tiếng Anh](2026-12-27-whole-repository-kb.md) là bản chuẩn · [Spec](../specs/2026-12-27-whole-repository-kb.vi.md)

Trạng thái: chủ sở hữu duyệt ngày 2026-12-27. Kế hoạch này thay các bước còn mở của bản thử đầu tiên; kết quả của bản thử đó nằm trong [báo cáo thử nghiệm](../reports/2026-12-22-evidence-based-kb-pilot.vi.md).

| Bước | Phần bị ảnh hưởng | Xong khi |
| --- | --- | --- |
| 1. Một KB, nhiều chức năng | `publish/snapshots.py`, `maintain/freshness.py`, `read/retrieval.py`, `contracts.py`, `__main__.py`; các skill `ask`, `build-knowledge` và `curate` | Hai chức năng synthetic được activate, cập nhật và đánh dấu cũ độc lập, và mục lục cùng trạng thái của bản pilot vẫn dùng được. |
| 2. Danh sách chức năng | Lệnh giải trình file, skill `build-knowledge` | Mọi file trong một repository synthetic được phân công, loại trừ hoặc báo ra, và danh sách đã duyệt xuất hiện trong mục lục. |
| 3. Một lần chạy | Trạng thái chạy trong thư mục làm việc, điều phối bằng skill | Lần chạy bị ngắt trên một repository nhỏ hoàn tất mà không làm lại chức năng đã xong. |
| 4. Nghiệm thu | Một repository công khai mới | Các gate W1 đến W5 có kết quả được báo cáo. |

- Bước 1 cũng thêm ba câu hỏi vào bước tìm quy tắc thiếu hiện có: lỗi hoặc ví dụ trong tài liệu có còn đúng với code không, comment có nêu chủ đích không, và việc từ chối hoặc lỗi có được ghi log hay báo lại không. Bài test blind gần nhất trượt ở những chi tiết như vậy.
- Viết test trước. Chạy song song các file test liên quan khi làm, và chạy toàn bộ một lần cho mỗi bước.
- Hỏi chủ sở hữu trước bước 4 về repository và lượng token dự kiến. Commit, push và cài package vẫn cần được duyệt như thường lệ.
- Nếu một bước trượt kiểm tra hai lần thì dừng và báo cáo, không thêm quy trình.

## Checkpoint

- Đã quyết định: một KB cho mỗi repository; nghiệm thu bằng câu hỏi trên toàn repository.
- Bước 1 đã xong. Mười sáu test mới kiểm tra hai chức năng được activate, cập nhật và đánh dấu cũ độc lập, cùng mục lục và trạng thái ở dạng của bản pilot. Toàn bộ bộ test chạy 592 test, không có lỗi; 83 test bị bỏ qua vì chưa cấu hình Go, Poppler, runtime của compiler hoặc plugin đã staged.
- Plugin đã staged gộp hai trang đã review trước đây, từ hai repository khác nhau, vào một KB. Sau đó một agent trả lời ba câu hỏi: một trang, hai trang, và một chủ đề được ghi là chưa có. Agent chỉ mở mục lục và hai trang cần thiết, và không bịa câu trả lời cho chủ đề còn thiếu. Các câu trả lời không được chấm theo đáp án, nên đây là kiểm tra đường đọc, không phải nghiệm thu.
- Bước 2 đã xong. `check-plan` tính đủ mọi file và tài liệu được Git theo dõi trong phạm vi đã duyệt; có mười hai test mới, và toàn bộ bộ test chạy 604 test, không có lỗi, 83 test bị bỏ qua. Một agent dùng hướng dẫn đã cài trên một repository công khai có 1.218 file code và 32 tài liệu trong phạm vi. Ngay đề xuất đầu tiên đã gán hoặc loại trừ mọi file: 18 chức năng, trong đó 6 là kỹ thuật. Chưa có chủ sở hữu nào đánh giá danh sách đó, nên chất lượng của nó chưa được xác nhận. Hướng dẫn giờ có thêm phần về file chứa bí mật, tài liệu chung và code kỹ thuật lặp lại, và yêu cầu ít chức năng kỹ thuật hơn.
- Hai nhánh đang mở, thay đổi theo khối và dashboard, cùng sửa bảng lệnh. Merge nhánh thay đổi theo khối cần xử lý tay một chỗ nhỏ trong `runtime/knowledge.py`.
- Bước 3 đã xong. `start-build` đăng ký mọi file đã gán trong một lần, `build-status` suy ra việc tiếp theo từ các file đã hoàn tất, và `publish-ready` xuất rồi activate lần lượt các review đã đủ. Có mười lăm test mới, trong đó một test chạy trên plugin đã staged; toàn bộ bộ test chạy 619 test, không có lỗi, 83 test bị bỏ qua.
- Sau đó plugin đã staged build một repository giả lập gồm chín file với ba chức năng, dùng agent riêng cho người viết và người review. Một agent bị dừng giữa chừng; lượt chạy tiếp tục đúng bước đó và không lặp lại phần nào khác. Mỗi lần review đầu đều từ chối một số claim (một, hai và sáu), mỗi lần review thứ hai đều duyệt hết. Mỗi bước tốn 60.000 đến 100.000 token, khoảng 300.000 cho mỗi chức năng.
- Một agent so sánh đã tìm ra cả hai mâu thuẫn được cài sẵn giữa các chức năng. Một agent đọc trả lời đúng bốn câu hỏi khi đối chiếu với source, gồm hai mâu thuẫn, một câu cần hai trang, và một chủ đề chưa có. Repository rất nhỏ và do chính người triển khai viết, nên đây không phải nghiệm thu.
- Bước 4 đã chạy trên một repository công khai mới; xem [báo cáo](../reports/2026-12-27-whole-repository-kb.vi.md). W1, W4 và W5 đạt. **W2 và W3 không đạt**, vì mỗi agent viết chỉ thấy các file của một chức năng và để lại gap mà trang hoặc file khác đã trả lời.
- Sau đó chủ sở hữu duyệt [một thư mục](../specs/2026-12-27-whole-repository-kb.vi.md) cho các trang, map, dashboard và bản ghi riêng tư, và dashboard được ghi mỗi lần đăng. Cả hai đã xong. Toàn bộ bộ test chạy 671 test, không có lỗi; ba test bị bỏ qua vì helper thay thế của chúng là script POSIX.
- Trang xem source map ở một nhánh đang mở khác merge được mà không xung đột. Nó vẫn từ chối ghi vào trong repository, nên việc đưa trang đó vào `docs/kb` làm sau khi cả hai đã merge.
- Chủ sở hữu duyệt một lượt nhìn cả repository và tên rõ hơn cho hai trang: "Kiểm tra KB" (`review.html`) và "Bản đồ code" (`code-map.html`). Phía này đã xong cả hai. Sau thay đổi cuối, 703 test chạy không có lỗi, ba test bị bỏ qua; các test Go trước đó cần helper được build lại từ source đã merge.
- Thử lại với 14 câu hỏi mới: không có phát biểu sai, nhưng KB trả lời đúng 12 hoặc 13 trên 14, nguồn đúng 14. Mức giảm token còn 4,3%. **W3 và W4 không đạt**; xem [lượt thứ hai](../reports/2026-12-27-whole-repository-kb.vi.md#lượt-thứ-hai-trên-toàn-repository).
- Sau đó chủ sở hữu duyệt hai trong ba việc tiếp theo và yêu cầu không tạo lại KB cho repository thử, vì chi phí. Cả hai đã xong: `check-plan` liệt kê file chương trình bị loại trừ mà một chức năng dùng tới, và `start-settling` chỉ mở trang liên quan tới một mâu thuẫn được nêu hoặc một gap trả lời được. Trên kế hoạch đã lưu của repository thử, danh sách mới nêu 20 file, và file từng làm một câu trả lời sai đứng thứ hai. Phép kiểm tra đó không dùng model. **Ảnh hưởng tới câu trả lời và chi phí của lượt hẹp hơn chưa được đo.**
- Trang xem source map đã được merge. Trang giờ có tên "Bản đồ code", được phép ghi vào `docs/kb/code-map.html`, và có liên kết tới "Kiểm tra KB"; cả hai trang đã được tạo cho repository thử. Bộ test đầy đủ chạy 721 test không có lỗi, ba test bị bỏ qua.
- Sau đó chủ sở hữu duyệt việc đọc từng câu hỏi và một lượt lặp lại nhỏ trên repository thử, không tạo KB mới. Mỗi snapshot giờ có một file cho mỗi câu hỏi, và mục lục liệt kê các câu hỏi. Với 14 câu hỏi mới, KB và nguồn đều trả lời đúng 14 câu: **W2 và W3 đạt, W4 không đạt** (5,9%). Lượt mở lại hẹp hơn tốn 8,45 USD cho bốn trang. Xem [lượt thứ ba](../reports/2026-12-27-whole-repository-kb.vi.md#lượt-thứ-ba-đọc-từng-câu-hỏi-và-lượt-mở-lại-hẹp-hơn).
- Còn mở: W4. Sau lượt chạy, hướng dẫn cho người đọc được sửa để tránh đọc lại; muốn đo tác dụng cần câu hỏi mới và chủ sở hữu duyệt.
