# Pilot KB dựa trên bằng chứng: báo cáo hiện trạng

[Bản tiếng Anh có thẩm quyền](2026-12-22-evidence-based-kb-pilot.md) · [Spec và các gate](../specs/2026-12-22-source-map-agent-utility.vi.md) · [Plan hoàn thiện](../plans/2026-12-23-kb-completion.vi.md)

Cập nhật 2026-12-23. **Kết luận: chưa nghiệm thu.** Quy trình chạy được từ đầu đến cuối và trả lời đúng trên capability primary. Với capability chưa từng thấy, bản nháp đầu vẫn thiếu rule quyết định, và source map chưa cho thấy lợi ích ổn định.

Báo cáo này chỉ giữ các kết quả quyết định bước tiếp theo. Tên target, đáp án, transcript và toàn bộ lịch sử đo nằm trong hồ sơ hạn chế truy cập. Không kết quả thất bại nào bị xóa hoặc chấm lại.

## Phần đã hoạt động

- Agent đã cài plugin có thể đăng ký code và tài liệu Markdown hoặc text được duyệt, soạn claim, xuất snapshot đã review, trả lời từ snapshot mà không cần checkout, và tìm claim có bằng chứng đã đổi.
- Một snapshot primary đã review gồm 38 claim đang active ở local. Cả 6/6 câu trả lời mới chỉ đọc KB đều đạt khi chấm độc lập, không truy cập nguồn. Snapshot này chưa có lượt đối chứng đọc nguồn gốc, và chưa rõ trạng thái working tree của nguồn. Bước review đã phải sửa một claim bỏ sót điều kiện bypass.
- Setup tự tìm reference C# được hỗ trợ từ một plan được duyệt. Không ai phải tự tìm DLL.

Phần này được kiểm chứng trên Windows x64 với Codex và marketplace local. Chưa kiểm chứng Claude Code, đọc từ xa, đầu vào PDF/DOCX và bản phát hành công khai.

## Các gate

| Gate | Kết quả | Bằng chứng |
| --- | --- | --- |
| G1 Map | Mẫu đạt | Primary: 27/30 call và 10/10 quan hệ method. Holdout thứ hai: 30/30 và 5/5. Không có liên kết bị cấm. Holdout đầu tiên trượt với 22/30. |
| G2 Builder | **Trượt** | Primary: 18/18 ý bắt buộc. Holdout thứ hai: 17/22, thiếu ba ý quyết định. Holdout thứ ba: 18/20, thiếu một ý quyết định. |
| G3 Lợi ích của map | **Trượt** | Xem bảng bên dưới. |
| G4 Reader | Chỉ primary | Đọc nguồn gốc 6/6 và đọc KB 6/6. Không chạy reader holdout vì đã biết kiến thức còn thiếu. |
| G5 Đúng và đúng quyền | Chỉ primary | Không có claim sai quan trọng, không truy cập ngoài snapshot đang active. |
| G6 Chi phí trả lời | Chỉ primary | Trung vị giảm 28,66% token theo cặp, đo trên một snapshot đã review trước đó. Hai trong sáu câu tốn hơn khi đọc qua KB. |
| G7 Bảo trì | Một phần | Câu trả lời ban đầu với tài liệu cũ đã trượt. Lượt kiểm tra riêng bốn câu cho reader đã sửa đều đạt. |
| G8 Host | Một phần | Host đã đăng nhập chạy cả bốn skill với engine cũ hơn. Còn thiếu lần kiểm tra cuối gắn đúng phiên bản. |

## So sánh builder

A không có map, B dùng map cũ, C dùng map ứng viên. Đây là các lượt hợp lệ với cấu hình cuối.

| Phạm vi | Nhánh | Ý bắt buộc | Token |
| --- | --- | ---: | ---: |
| Primary | A | 18/18 | 341.555 |
| Primary | B | 18/18 | 500.212 |
| Primary | C | 18/18 | 419.134 |
| Holdout thứ hai | A | 16/22 | 288.728 |
| Holdout thứ hai | B | 19/22 | 425.846 |
| Holdout thứ hai | C | 17/22 | 422.148 |

Lượt chạy sau đó dùng overview trượt bước bàn giao cấu trúc ở cả sáu phiên, nên không được tính cho gate nào. Nội dung của nó vẫn có giá trị tham khảo: mọi nhánh tìm được 18/18 ý ở primary và 18/20 ở holdout thứ ba. C dùng 535.400 token so với 439.798 của B ở primary, và 382.929 so với 548.886 ở holdout thứ ba nhưng mất một ý bắt buộc. Một lượt đơn trước đó có investigation ledger dùng 886.176 token và cũng trượt bước bàn giao.

B có hai lỗi provenance trong lượt primary cuối và một claim nói quá quan trọng trong một lượt trước đó.

Một lượt primary cũ cho thấy C giảm 30,92% token so với B. Phép đo cuối đã thay thế số này, và bản ghi của B trong lượt đó bị sai định danh. Không trích dẫn nó như lợi ích hiện tại.

## Kết quả cho biết điều gì

1. **Thiếu ý là vấn đề chất lượng chính.** Trong các lượt đã chấm ở trên, nhánh C không có claim sai quan trọng, nhưng bỏ sót rule ở cả hai holdout sau. Nhánh không có map cũng bỏ sót, nên chỉ sửa map sẽ không giải quyết được.
2. **Review không tìm rule bị thiếu.** Reviewer kiểm tra claim và gap đã có. Không bước nào yêu cầu người đọc thứ hai tìm điều kiện mà bản nháp chưa hề nhắc đến.
3. **Mức tiết kiệm nhờ map không ổn định.** Có lượt C tốn ít token hơn B, có lượt tốn nhiều hơn.
4. **Lỗi cấu trúc một phần đến từ harness.** Harness đã bỏ mất vòng kiểm tra mà skill cài đặt có sẵn. Một phiên sau đó có vòng này đã nộp bản nháp hợp lệ, nhưng lỗi nhà cung cấp làm phiên dừng trước câu trả lời cuối nên không rõ tổng chi phí.

## Giới hạn đã biết

- Cả ba holdout nay là dữ liệu hồi quy, không thể dùng để khẳng định kết quả blind mới.
- Một KB root phục vụ một capability. Snapshot không mô tả toàn bộ project hay trạng thái đang chạy.
- Trong snapshot đang active, 62 nguồn đã đăng ký chưa được giải quyết và cả tám khía cạnh điều tra đều còn gap mở.
- Chi phí review không được đo, nên chưa biết điểm hòa vốn tổng.
