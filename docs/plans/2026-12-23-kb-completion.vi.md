# Plan hoàn thiện Knowledge Base

[Bản tiếng Anh có thẩm quyền](2026-12-23-kb-completion.md) · [Kiến trúc sản phẩm](../PRODUCT_DESIGN.vi.md) · [Các gate](../specs/2026-12-22-source-map-agent-utility.vi.md) · [Báo cáo hiện trạng](../reports/2026-12-22-evidence-based-kb-pilot.vi.md)

Trạng thái: **chủ sở hữu duyệt ngày 2026-12-23; hai capability blind đã trượt P1.** Plan này thay các bước còn mở của [plan pilot](2026-12-22-evidence-based-kb-pilot.vi.md) và [plan audit builder](2026-12-23-builder-completeness-audit.vi.md). Phần đã làm và các kết quả thất bại của chúng được giữ nguyên.

## Mục tiêu

Người bảo trì dùng plugin đã cài để xây KB đã review cho một capability. Sau đó một agent mới trả lời đúng câu hỏi về capability đó mà không cần checkout, và nói rõ điều nó không biết.

| Thành phần | Đầu vào | Đầu ra |
| --- | --- | --- |
| Builder | Code, test, cấu hình, tài liệu được duyệt và source map (không bắt buộc) | Bản nháp riêng tư, investigation ledger và gap |
| Kiểm tra bỏ sót (mới) | Cùng các nguồn được duyệt và bản nháp đã khóa | Danh sách riêng tư các rule bị thiếu hoặc quá rộng, mỗi mục có locator nguồn |
| Review | Bản nháp đã sửa, danh sách bỏ sót và bằng chứng | Quyết định cho từng claim, sau đó là snapshot |
| Reader | Chỉ snapshot đang active | Câu trả lời có trích dẫn, gap và độ mới |

Plan này không chứng minh KB phủ toàn project, chạy trên host khác, đọc từ xa, nhận PDF/DOCX hay tiết kiệm trọn vòng đời.

## Vì sao chọn cách này

[Báo cáo](../reports/2026-12-22-evidence-based-kb-pilot.vi.md) cho thấy bản nháp phần lớn chính xác nhưng chưa đủ, dù có hay không có map. Review chỉ kiểm tra những gì bản nháp đã viết. Thay đổi nhỏ nhất có ích là thêm một người đọc thứ hai chỉ có một việc: tìm phần còn thiếu. Tinh chỉnh map hoặc siết ledger thêm không giải quyết nguyên nhân này.

## Các quyết định cần chủ sở hữu

Quyết định 1 và 2 thay đổi gate đã duyệt; spec hiện yêu cầu đạt tất cả. Nếu được duyệt, ghi amendment song ngữ vào spec trước slice 2. Kết luận của pilot vẫn là trượt.

1. **Đo độ đầy đủ tại lúc publish.** Thêm gate P1: *snapshot đã review* chứa 100% ý quyết định và ít nhất 95% ý bắt buộc, không có claim sai quan trọng. Đây chính là các ngưỡng của G2. G2 trên bản nháp đầu vẫn được đo và báo cáo, nhưng chỉ P1 quyết định KB có dùng được hay không.
   Khuyến nghị chọn, vì người đọc thấy snapshot chứ không bao giờ thấy bản nháp đầu.
2. **Tách kết luận về map khỏi kết luận về KB.** G3 giữ nguyên là trượt và được báo cáo là "chưa chứng minh map giúp tiết kiệm". Nó không còn chặn nghiệm thu KB, và dừng tinh chỉnh map. Spec vốn đã yêu cầu báo cáo riêng hai phần này.
3. **Duyệt một capability blind mới.** Capability này cần nguồn công khai hoặc được duyệt và ít nhất hai tài liệu. Mọi holdout cũ đều đã dùng.

Nếu có quyết định nào không được duyệt, dừng sau slice 2. Khi đó slice 2 vẫn dùng các phép đo này nhưng không gọi là P1, và KB chỉ được cung cấp như bản nháp hỗ trợ.

## Các slice

### 1. Thêm bước kiểm tra bỏ sót

- File: skill `build-knowledge`, `references/records.md` của skill, cặp spec audit builder và `tests/test_kb_builder.py`.
- Sau khi khóa bản nháp hợp lệ đầu tiên, một agent mới đọc các nguồn được duyệt và liệt kê điều kiện, blocker, ngoại lệ, kết quả và rule trong tài liệu còn thiếu. Agent này cũng liệt kê claim quá rộng. Mục nào cũng phải có locator.
- Tác giả đối chiếu từng mục với nguồn rồi lưu bản nháp đã sửa cùng investigation ledger tương ứng thành file mới và kiểm tra chúng cùng nhau. Bản nháp đầu không bao giờ đổi. Chỉ một vòng.
- Dùng lại contract và validator hiện có. Không thêm schema, lệnh hay dependency.
- Kiểm chứng: một capability synthetic có bản nháp thiếu một ngoại lệ trong code và một rule chỉ có trong tài liệu. Agent mới phải tìm ra cả hai và không bịa thêm. Chạy test tập trung cho builder và packaging.

**Đạt khi:** tìm được cả hai chỗ thiếu cài sẵn và mọi mục được báo đều có nguồn chứng minh. Nếu không, sửa câu chữ một lần và chạy lại một lần.

### 2. Chạy trọn hành trình primary

- Commit slice 1 ở local khi chủ sở hữu duyệt. Stage plugin từ commit đó, chạy setup và cài vào host được duyệt. Dùng skill đã cài, không dùng harness benchmark riêng.
- Chạy build, kiểm tra bỏ sót, review, snapshot và activate. Sau đó hỏi ba trong sáu câu hỏi hiện có, gồm hai câu từng tốn hơn khi đọc qua KB. Reader đã đạt cả sáu câu trên một snapshot trước. Ghi token của mọi phiên, kể cả review.
- Hoàn tất bài test bảo trì đang dừng trên bản sao cô lập: áp dụng thay đổi tài liệu đã review, rồi hỏi một câu về nó. Không chạm vào KB primary đang active.

**Đạt khi:** P1 đạt, cả ba câu đúng, câu hỏi về bản cập nhật phản ánh nội dung mới, và không phiên nào thiếu số token. Bước này đáp ứng G8 trên phạm vi primary. G7 vẫn chỉ đạt một phần vì chỉ lặp lại một trong bốn probe.

### 3. Một lần nghiệm thu blind

- Một người hoặc agent độc lập khóa đáp án và sáu câu hỏi trước khi build. Builder, agent kiểm tra bỏ sót và reviewer không bao giờ thấy đáp án.
- Chạy quy trình của slice 2 một lần, sau đó sáu câu trả lời từ KB, hai câu lặp lại và sáu câu trả lời từ nguồn gốc. Không chạy riêng các nhánh map.

**Đạt khi:** P1, G4, G5 và G6 đạt trên capability này.

### 4. Bàn giao

- Chạy toàn bộ test với runtime C# và plugin đã stage. Liệt kê mọi test còn bị skip.
- Cập nhật báo cáo, README và roadmap theo kết quả quan sát được. Chuẩn bị release notes.
- Báo cáo từng gate G1–G8 và P1. Gate không được chạy lại giữ trạng thái trước đó.
- Push, pull request hoặc release cần chủ sở hữu duyệt riêng.

**Đạt khi:** chủ sở hữu có kết luận cho từng gate và một plugin cài được ở local.

## Giới hạn để giữ plan ngắn

- Mức cơ sở là **32 phiên model**, tính như bảng dưới. Một đợt sửa ở slice 2 có thể thêm tối đa bốn phiên. Slice 3 không có đợt sửa. Mỗi slice dùng một phiên chấm: chấm snapshot trước, rồi chấm câu trả lời. Phần builder và reader là 20; thiết kế trước phân bổ 36 phiên chỉ cho riêng phần đó.

  | Slice | Các phiên | Tổng |
  | --- | --- | ---: |
  | 1 | Kiểm tra bỏ sót, một lần chạy lại nếu cần, review độc lập | 3 |
  | 2 | Build, kiểm tra bỏ sót, sửa, review, 3 câu trả lời, 1 câu về bản cập nhật, chấm | 9 |
  | 3 | Khóa đáp án, build, kiểm tra bỏ sót, sửa, review, 6 câu trả lời, 2 câu lặp lại, 6 câu trả lời từ nguồn gốc, chấm | 20 |

- Slice 1 và 2 mỗi slice một đợt sửa, theo sau là một lần kiểm tra lại có mục tiêu. Không có capability blind thứ hai nếu chủ sở hữu chưa quyết định mới.
- Một review độc lập cho thay đổi của slice 1 và một lần chấm độc lập cho slice 3. Không tạo reviewer theo từng file hay từng bản sửa.
- Chỉ chạy lại phiên khi lỗi do nhà cung cấp hoặc hạ tầng, một lần, và báo cáo riêng. Không bao giờ chạy lại vì câu trả lời kém.
- Chạy test tập trung trong lúc làm và chạy toàn bộ một lần ở slice 4.

## Khi nào dừng

| Quan sát | Hành động |
| --- | --- |
| Bước kiểm tra bỏ sót hai lần không tìm ra rule cài sẵn | Dừng. Cách này không hoạt động như thiết kế; báo cáo trước khi thử cách khác. |
| Hành trình primary trượt P1 sau một lần sửa | Dừng trước khi dùng đến capability blind. |
| Capability blind trượt P1 | Bỏ qua các phiên reader, giữ kết quả thất bại, và chỉ cung cấp KB như bản nháp hỗ trợ cần chuyên gia review. |
| P1 đạt nhưng câu trả lời sai | Chỉ sửa hướng dẫn reader. Capability đó trở thành dữ liệu hồi quy. |

## Checkpoint

- Đã xong: phần triển khai được commit local theo thứ tự phụ thuộc; báo cáo được rút gọn và hồ sơ cũ được lưu ngoài repository.
- Quyết định 1–3 đã được duyệt. Sau đó chủ sở hữu đồng ý tìm nguyên nhân trước, nên bài kiểm tra synthetic ở slice 1 được thay bằng lượt hồi quy trên hai bản nháp cũ. Hành trình primary riêng ở slice 2 được bỏ qua.
- Thay đổi so với slice 1: `validate-draft` có thêm một trường đầu ra, vì danh sách tính bằng code đã chỉ ra cả bảy ý bị thiếu.
- Slice 3 chạy một lần, không có map, và trượt P1 khi chấm chặt. Xem [kết quả](../reports/2026-12-22-evidence-based-kb-pilot.vi.md).
- Sau đó chủ sở hữu duyệt việc sửa chi phí đọc và suy luận thiếu bằng chứng, và duyệt capability blind thứ hai. Capability này chạy một lần: không có claim sai quan trọng và trung vị token giảm 50,7%, nhưng P1 trượt vì một ý quyết định chưa đủ, và KB trả lời đúng 4/6 so với 5/6 từ nguồn gốc. Xem [kết quả lần hai](../reports/2026-12-22-evidence-based-kb-pilot.vi.md#tiếp-theo-lần-hai-đọc-rẻ-hơn-và-claim-nằm-trong-nguồn-được-duyệt).
- Tiếp theo: chủ sở hữu quyết định P1 vẫn đòi 100% ý quyết định, hay chấp nhận thiếu một số ít ý khi không có claim sai quan trọng. Cho đến lúc đó KB vẫn là bản nháp hỗ trợ cần chuyên gia review.
