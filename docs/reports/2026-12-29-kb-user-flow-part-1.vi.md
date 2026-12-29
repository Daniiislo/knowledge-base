# Luồng người dùng của KB, phần 1: init và ask

[Bản tiếng Anh](2026-12-29-kb-user-flow-part-1.md) là bản chuẩn. Thử ngày 2026-12-29 trên Windows, cho phần 1 của [spec](../specs/2026-12-29-kb-user-flow.vi.md).

**Kết quả:** một agent mới đi từ `kb:init`, qua một lần bị ngắt, tới một Knowledge Base hoàn chỉnh, và một agent mới khác trả lời đúng năm câu hỏi từ KB đó. Một trong các câu trả lời chỉ có trong tài liệu dự án.

## Toàn bộ flow

Dự án thử là dự án mẫu tự tạo: một dịch vụ C# nhỏ cho mượn dụng cụ và một tài liệu ghi quy định. Trong đó có những điểm khác nhau được cài sẵn giữa tài liệu, code và một comment. Plugin được lắp ráp từ mã đang làm.

| Tiêu chí | Quan sát được |
| --- | --- |
| Từ `kb:init` tới một câu trả lời `kb:ask` có trích dẫn và phụ thuộc vào tài liệu | Đạt. Tiền cọc chỉ được nhắc trong tài liệu. Câu trả lời nêu đúng số tiền và việc trả lại bằng tiền mặt, kèm link tới các quy tắc. |
| Lần chạy bị ngắt tiếp tục được | Đạt. Phiên bị dừng sau khi có hai bản nháp đầu. Lần `kb:init` sau tiếp tục từ bước 2/5, và bốn file đã xong không đổi. |
| Thiếu yêu cầu được báo trước mọi câu hỏi | Đạt với trường hợp thiếu engine trong một tác vụ thử skill, và qua test của engine. |
| Tiến độ khớp với file | Đạt trong test của engine. Không thấy chỗ nào lệch trong lần chạy. |

Lần chạy dựng hai mảng với 106 quy tắc. Agent review loại 6 quy tắc ở lần đầu, ví dụ một quy tắc về phí trễ bị sai khi phí đã chạm mức tối đa. Lần review thứ hai duyệt tất cả. Việc đối chiếu hai mảng không tìm ra mâu thuẫn ẩn nào.

Năm câu hỏi gồm: tiền cọc, trả trễ và bị hỏng thuộc cả hai mảng, giới hạn đặt chỗ bị mâu thuẫn, phí trễ tối đa với một comment đã cũ, và một chủ đề mà KB chỉ có một phần. Các câu trả lời được đối chiếu thủ công với tài liệu và code.

## Tác vụ thử skill

Mỗi tác vụ dùng một agent mới, chỉ biết skill và dự án. User được giả lập.

| Skill | Trước | Sau |
| --- | --- | --- |
| `init` | Một tác vụ: kế hoạch đúng, nhưng phạm vi bị hỏi hai lần và không chỗ nào nói nên bắt đầu từ đâu | Đạt mọi tác vụ: có và không có tài liệu, tài liệu riêng tư, thiếu yêu cầu, "tới đâu rồi?", bị ngắt, và user trả lời hết ngay từ đầu |
| `ask` | Đúng sáu trên sáu câu, nhưng không có lối đi tiếp khi chưa có KB và không nói ai đã kiểm tra câu trả lời | Đúng sáu trên sáu câu, chỉ sang `kb:init`, và nói rõ các quy tắc mới chỉ được agent kiểm tra |

Nội dung các skill còn khoảng 8.600 từ, trước đây là 14.200.

## Lỗi tìm thấy khi chạy

| Lỗi | Cách sửa | Được kiểm tra bằng |
| --- | --- | --- |
| 23 điểm cần con người cho một dự án có 13 file trong kế hoạch, nhiều điểm vụn vặt hoặc lặp lại | Hướng dẫn soạn nói rõ điều gì đáng hỏi. Mâu thuẫn chỉ do một comment gây ra được chuyển cho lập trình viên. Cùng một mâu thuẫn ở hai mảng là một điểm. | Test của engine. Một mảng được soạn lại: 2 chỗ trống cần con người thay vì 9, mỗi bên một bản nháp. |
| Trạng thái không cho biết các mảng đã được đối chiếu hay chưa | Hai giai đoạn `comparing` và `finished` | Test của engine |
| Kiểm tra một bản review đã đủ vẫn báo đang chờ review | Giờ báo `complete` hoặc nêu phần còn thiếu | Chỉ các test có sẵn |
| Link trong câu trả lời không mở được từ thư mục dự án | Thêm đường dẫn của KB vào trước | Chỉ kiểm tra nội dung |

## Token

- **Tác vụ thử skill:** khoảng 470.000 trên 800.000 dự kiến cho cả ba skill.
- **Toàn bộ flow:** vượt mức 700.000 dự kiến, và vượt mức 630.000 mà `check-plan` ước tính cho hai mảng này. Lần chạy tiếp báo khoảng 615.000 cho 7 agent và 121.000 cho agent điều phối. Không biết số token trước khi bị ngắt. Phần hỏi dùng 69.000 và bản soạn lại dùng 77.000.

Đây là số do host hiển thị, và chưa rõ chúng có tính hai lần vòng đầu của một agent được gọi lại hay không.

## Chưa chứng minh được

- Toàn bộ flow sau các chỗ sửa trong bảng trên. Mới chỉ kiểm tra từng phần.
- Danh sách ngắn hơn có bỏ sót câu hỏi quan trọng hay không. Ví dụ, bản soạn lại không còn hỏi tiền cọc sẽ ra sao khi dụng cụ bị hỏng.
- Plugin đã cài trong Codex hoặc Claude Code, với các câu hỏi cấp quyền của host. Các agent đọc file skill đã lắp ráp. Việc này thuộc phần 3.
- Dự án lớn, ngôn ngữ khác, và tài liệu chuyển từ PDF.
- Chạy lặp lại: mỗi tác vụ chỉ chạy một lần. Nội dung skill được sửa sau các tác vụ này, và không phải tác vụ nào cũng được chạy lại.

## Test

Toàn bộ có 899 test; 176 bị bỏ qua vì chưa cấu hình compiler, Go, Poppler hoặc plugin đã lắp ráp, và không test nào thất bại. Các test cần plugin đã lắp ráp và compiler C# hoặc TypeScript được chạy riêng với bản plugin cuối cùng và đều đạt.

## Từng quy tắc cũ được xử lý thế nào

Đây chỉ là bản tóm tắt; bảng đầy đủ nằm trong [bản tiếng Anh](2026-12-29-kb-user-flow-part-1.md#what-happened-to-each-old-rule). Các quy tắc an toàn được giữ và chỉ nói một lần; những gì engine tự kiểm tra được thì bỏ khỏi skill; các bước làm thủ công từng lệnh, con số token viết cứng và giới hạn ba lựa chọn được bỏ. Các giới hạn về tài liệu, gồm phần PDF làm mất mà không báo và việc giấu tên tài liệu riêng tư, được giữ trong hướng dẫn tài liệu hoặc do engine bảo đảm.
