# Pilot KB dựa trên bằng chứng: báo cáo hiện trạng

[Bản tiếng Anh có thẩm quyền](2026-12-22-evidence-based-kb-pilot.md) · [Spec và các gate](../specs/2026-12-22-source-map-agent-utility.vi.md) · [Báo cáo sau đó cho toàn repository](2026-12-27-whole-repository-kb.vi.md)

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

## Tiếp theo: kiểm tra quy tắc bị thiếu và capability blind mới

Nhật ký đọc giải thích bảy ý bị thiếu trong các bản nháp dùng map ứng viên ở hai holdout gần nhất. Builder đã đọc nguồn chính của năm ý nhưng không ghi đủ. Với hai ý còn lại, nó chưa từng mở file. Không ý nào mất vì map thiếu cạnh. `validate-draft` nay liệt kê mọi đoạn và file chưa claim nào trích, và một agent mới kiểm tra danh sách đó trước review.

Sau đó toàn bộ quy trình chạy một lần trên một repository công khai mới, gồm 105 file code và hai tài liệu. Một agent độc lập khóa trước 30 ý và sáu câu hỏi. **Kết luận theo tiêu chí chặt: P1 trượt.**

| Kiểm tra | Kết quả |
| --- | --- |
| Ý bắt buộc, bản nháp đầu và KB cuối | Cả hai đều 29/30; ý quyết định 25/26. Thứ tự kiểm tra các quy tắc chưa đầy đủ. |
| Claim sai quan trọng trong KB cuối | 1 trên 118. Claim này suy ra một kết quả phụ thuộc vào code lưu trữ nằm ngoài nguồn được duyệt. Reviewer đã duyệt nó. |
| Trả lời chỉ từ KB | 5/6. Câu trượt bắt nguồn từ claim sai đó và được chấm là sát ngưỡng. |
| Trả lời từ nguồn gốc | 4/6. Một câu trượt được chấm là sát ngưỡng. |
| Token host báo cho sáu câu trả lời | KB 142.351; nguồn gốc 96.078. Dùng KB tốn hơn 48%. |

Điều này cho thấy và chưa cho thấy gì:

- Bước kiểm tra quy tắc bị thiếu đã thêm 12 claim và sửa một số claim khác, nhưng không làm thay đổi điểm. Lợi ích của nó mới chỉ thấy trên hai bản nháp cũ, nơi nó tìm lại đầy đủ năm trong bảy ý.
- Review đã loại hai claim giấu ngoại lệ, nhưng vẫn để lọt một suy luận không có đủ bằng chứng.
- Builder, agent kiểm tra, reviewer, reader và người chấm đều là agent con của Claude, vì Codex hết hạn mức. Không thể so trực tiếp với các lượt Codex trước đó, và giới hạn truy cập dựa vào chỉ dẫn chứ không được cưỡng chế.
- Không dùng source map. Mỗi nhánh có một reader trả lời cả sáu câu trong một phiên, và chưa chạy các lượt lặp lại đã lên kế hoạch. Vì vậy G4 và G6 vẫn còn mở.

## Tiếp theo lần hai: đọc rẻ hơn và claim nằm trong nguồn được duyệt

Hai vấn đề của lượt trước được sửa trước: reader mở nhiều file lặp lại nội dung trang, và một claim vượt quá nguồn được duyệt. Xem [mục 6 của spec builder](../specs/2026-12-23-builder-completeness-audit.vi.md#6-trang-gọn-và-claim-nằm-trong-nguồn-được-duyệt-chủ-sở-hữu-duyệt-2026-12-23). Sau đó quy trình chạy một lần trên một repository công khai khác, thuộc lĩnh vực khác, gồm 68 file code và test cùng bốn tài liệu. Một agent độc lập khóa trước 30 ý và sáu câu hỏi. **Kết luận theo tiêu chí chặt: P1 trượt vì một ý chưa đủ.**

| Kiểm tra | Kết quả |
| --- | --- |
| Ý bắt buộc | Bản nháp đầu 27/30, KB cuối 29/30 |
| Ý quyết định | Bản nháp đầu 22/25, KB cuối 24/25. KB không nói rằng một lỗ hổng được mô tả trong tài liệu chính sách nay đã được sửa. |
| Claim sai quan trọng trong KB cuối | 0 trên 128 |
| Trả lời chỉ từ KB | 4/6. Cả hai câu trượt được chấm là sát ngưỡng. |
| Trả lời từ nguồn gốc | 5/6. Câu trượt được chấm là sát ngưỡng. |
| Token host báo cho sáu câu trả lời | KB 364.485; nguồn gốc 852.778. Câu nào đọc qua KB cũng tốn ít hơn, từ 32% đến 77%. Trung vị mức giảm theo cặp là 50,7%. |

Điều này cho thấy và chưa cho thấy gì:

- Đọc từ KB nay rẻ hơn nhiều so với đọc code. Phần chi phí của G6 đạt ở đây, nhưng câu trả lời từ KB không tốt hơn từ nguồn gốc, nên G4 chưa đạt.
- Một câu trượt của KB bắt nguồn từ ý bị thiếu. Ở câu còn lại, KB không ghi rằng một phản hồi đã được mô tả trong code và rằng lượt từ chối không được ghi log, nên câu trả lời coi cả hai là chưa rõ.
- Bước kiểm tra quy tắc bị thiếu trả về 26 quy tắc thiếu, 6 claim quá rộng và 3 điều chưa rõ. Sau đó reviewer loại 18 trên 128 claim, trong đó có hai claim phụ thuộc vào code chưa được duyệt. Sau một vòng thu hẹp, cả 128 claim được duyệt.
- Không thể so trực tiếp số chi phí với lượt trước. Lần này mỗi câu hỏi có một phiên riêng, và nguồn được duyệt lớn hơn nhiều, khoảng 1,06 triệu ký tự.
- Các agent vẫn là agent con của Claude, không dùng source map. Giới hạn truy cập dựa vào chỉ dẫn. Builder tự báo một wildcard đã in ra 10 file chưa được duyệt; reviewer không thấy claim nào dùng chúng. Các lượt lặp lại không được chạy. Các phiên reader chạy song song với việc chấm P1, dù plan yêu cầu chờ kết quả đó, vì chi phí của chúng chính là điều cần kiểm tra.
- Người chấm không được cho biết nguồn gốc câu trả lời, nhưng kiểu trích dẫn có thể làm lộ.

## Giới hạn đã biết

- Cả ba holdout và hai capability ở các phần tiếp theo nay là dữ liệu hồi quy, không thể dùng để khẳng định kết quả blind mới.
- Một KB root phục vụ một capability. Snapshot không mô tả toàn bộ project hay trạng thái đang chạy.
- Trong snapshot đang active, 62 nguồn đã đăng ký chưa được giải quyết và cả tám khía cạnh điều tra đều còn gap mở.
- Chi phí review không được đo, nên chưa biết điểm hòa vốn tổng.
