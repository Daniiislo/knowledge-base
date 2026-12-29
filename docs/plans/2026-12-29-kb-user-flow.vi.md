# Kế hoạch: từ lúc cài đặt đến khi có Knowledge Base để dùng

[Bản tiếng Anh](2026-12-29-kb-user-flow.md) là bản chuẩn · [Spec](../specs/2026-12-29-kb-user-flow.vi.md)

Trạng thái: **chủ dự án đã duyệt ngày 2026-12-29,** gồm cả ngân sách token và commit local cho phần 1.

## Cách chia việc

Ba phần. Ngày 2026-12-29, chủ dự án nghiệm thu phần 1 và quyết định gộp toàn bộ code và tài liệu vào một nhánh và một pull request thay vì ba. Bản ứng viên, việc thử trên cả hai host và việc phát hành (3.1 và 3.3 đến 3.5) làm sau pull request đó, mỗi thao tác phát hành cần được đồng ý riêng. Trước đó không phát hành gì, nên user không bao giờ thấy bộ lệnh đổi tên dở dang.

```text
Phần 1: tên gọi, kb:init, kb:ask  ->  Phần 2: kb:update  ->  Phần 3: phát hành và README
```

Trong mỗi bước, hành vi của engine có test thất bại trước rồi mới viết code. Khi đang làm thì chạy các file test liên quan. Toàn bộ test chạy một lần ở cuối mỗi bước, chia cho nhiều tiến trình song song.

## Phần 1: `kb:init` và `kb:ask`

| Bước | Việc | File chính | Xong khi |
| --- | --- | --- | --- |
| **1.1 Tên gọi** | Đổi tên các thư mục, script và vai trò nêu trong spec. Không đổi hành vi. Thêm test tìm tên lệnh đã bỏ; lúc này test bao thông báo của engine, rồi thêm skill, README và hướng dẫn khi từng phần được viết lại. | `tools/knowledge_base/`, `plugins/kb/runtime/`, `tools/stage_init_preview.py`, test | Bộ test cho kết quả giống mốc ban đầu, và KB dựng trước thay đổi vẫn đọc và cập nhật được. |
| **1.2 Một runner** | Gộp hai chế độ `setup` và `init`. Kiểm tra hệ điều hành, Python, Git và engine trong một lần gọi, báo mọi thứ còn thiếu. | `runtime/workflow.py`, `runtime/knowledge.py`, `skills/init/run.py` | Một runner tạo được map, cả khi cần và không cần tải công cụ. Máy không phù hợp nhận một thông báo đầy đủ và không có gì khác. |
| **1.3 Phạm vi và tài liệu** | Kiểm tra tài liệu: thư mục nào có tài liệu, file đọc được, file không đọc được kèm lý do, file Git chưa biết. | `sources/plan.py`, `sources/pdf.py`, `__main__.py` | Markdown, text, PDF có và không có cấu trúc, Word, file quá lớn và file chưa được Git theo dõi đều được báo đúng, cả trong và ngoài repo. |
| **1.4 Các mảng và chi phí** | Ước tính token và thời gian trong `check-plan`. Chỉ dựng các mảng được chọn; mảng còn lại vẫn là "Not covered yet" và dựng được sau. | `sources/plan.py`, `build/repository.py` | Lần chạy với hai trong ba mảng hoàn tất. Lần chạy sau dựng mảng thứ ba và không làm lại gì. |
| **1.5 Tiến độ** | `build-status` thêm số đếm, giờ bắt đầu, thời gian còn lại và một trạng thái cho mỗi mảng, lấy từ file trên đĩa. | `build/repository.py` | Số liệu khớp với file khi mới bắt đầu, đang chạy, bị ngắt, bị lỗi và đã xong. Việc đối chiếu các mảng được tính là giai đoạn riêng. |
| **1.6 Điểm cần con người** | Mỗi chỗ trống ghi ai hoặc điều gì giải đáp được nó. Một lệnh liệt kê mâu thuẫn, câu hỏi chưa có câu trả lời và quy tắc còn tranh cãi, tách riêng comment trong code và các chỗ trống khác. `review.html` mở đầu bằng danh sách này. | `contracts.py`, `build/`, `read/review_page.py` | Một KB mẫu có đủ mỗi loại một mục hiện đúng những mục cần hiện. Bản ghi cũ chưa có trường mới vẫn hợp lệ. |
| **1.7 Skill `init` và `ask`** | Viết lại theo phương pháp bên dưới. `ask` nói rõ khi câu trả lời mới chỉ được agent kiểm tra, và chỉ sang `kb:init` khi chưa có KB. Bỏ `setup` và `build-knowledge`. | `skills/init/`, `skills/ask/`, `skills/about/` | Các tác vụ bên dưới đạt với agent mới. |
| **1.8 Toàn bộ flow** | Một lần chạy trên repo mẫu từ plugin đã lắp ráp, bị ngắt một lần. | `docs/reports/` | Đạt tiêu chí nghiệm thu phần 1 trong spec và có ghi lại kết quả. |

## Phần 2: `kb:update`

| Bước | Việc | File chính | Xong khi |
| --- | --- | --- | --- |
| **2.1 Tìm thay đổi** | So phạm vi đã duyệt với bản ghi đã xuất bản của mọi mảng: file đổi, file bị xóa, file mới, và các quy tắc bị ảnh hưởng. | `update/freshness.py`, `build/repository.py` | Tìm ra một file đã đổi và một tài liệu mới mà không cần nêu tên. Không có gì đổi thì kết thúc mà không dùng agent. |
| **2.2 Chỉ sửa phần bị ảnh hưởng** | Dùng luồng sửa hiện có cho các quy tắc đã đổi. Thêm tài liệu mới vào mảng có sẵn bằng cách mở lại trang của nó, như việc đối chiếu các mảng đang làm, hoặc dựng mảng mới. | `update/`, `build/settling.py` | Mảng không bị ảnh hưởng giữ nguyên snapshot. Trang cũ vẫn còn cho đến khi trang mới qua review. |
| **2.3 Quyết định của con người** | Ghi các điểm đã chốt vào `confirmations.json`. Thêm câu trả lời chưa có nguồn vào `project-decisions.md`, sau khi người đó đồng ý. | `contracts.py`, `update/`, `publish/` | Mỗi xác nhận chỉ áp dụng cho một quy tắc và hết hiệu lực khi quy tắc đó đổi. Agent không thể tự tạo xác nhận khi con người chưa nói. |
| **2.4 Độ mới trong `ask`** | Cho biết bao nhiêu file dự án đã đổi từ lúc dựng KB. Không có Git hoặc không có dự án thì chỉ hiện ngày. | `publish/snapshots.py`, `skills/ask/` | Đúng khi không có thay đổi, khi có một file đã đổi, và với người đọc không có dự án. |
| **2.5 Skill `update`** | Viết từ `curate` và phần tài liệu của `build-knowledge`. Bỏ `curate`. | `skills/update/`, `skills/about/` | Các tác vụ bên dưới đạt, và đạt tiêu chí nghiệm thu phần 2 trên KB của bước 1.8. |

## Phần 3: phát hành và README

| Bước | Việc | Xong khi |
| --- | --- | --- |
| **3.1 Các gói runtime** | Dựng gói Roslyn mới, vì chương trình phụ đã đổi từ v0.2.0, và thêm danh sách tham chiếu biên dịch đã được xem xét. Giữ gói Node và TypeScript nếu hash vẫn khớp. | Các gói khớp với catalog, và những test cần chúng được chạy thay vì bị bỏ qua. |
| **3.2 README và hướng dẫn** | Viết lại như spec mô tả. Cập nhật thiết kế sản phẩm, roadmap và quyết định về builder cùng bản tiếng Việt. | Mọi lệnh và khẳng định được đối chiếu với bản ứng viên. Người đọc mới tìm được cách cài, nơi đặt tài liệu và các giới hạn. |
| **3.3 Bản ứng viên** | Lắp ráp bản 0.3.0 trên nhánh phát hành, hai mục marketplace cùng trỏ tới một commit cố định. | Kiểm tra nội dung gói thấy có engine, đủ bảy lệnh, phiên bản khớp nhau và không có file riêng tư. |
| **3.4 Cả hai host** | Cài từ GitHub vào profile sạch của Codex và của Claude Code. Chạy `init`, `ask` và một lần `update`. Ghi lại các câu hỏi quyền xuất hiện trong lúc chạy. | Đạt tiêu chí nghiệm thu phần 3 trên cả hai host. |
| **3.5 Phát hành** | Đưa bằng chứng cho chủ dự án. Sau khi chủ dự án đồng ý: phát hành bản mới kèm các gói, merge, chuyển cả hai marketplace, rồi cài lại một lần từ mục công khai. | Người dùng mới làm theo README từ đầu đến cuối được trên cả hai host. |

Nếu một host không đạt ở bước 3.4 thì không chuyển marketplace nào. Nếu phát hiện lỗi sau bước 3.5, cả hai mục quay về commit trước đó.

## Phương pháp cho skill

1. **Liệt kê quy tắc** trong bản hiện tại và đánh dấu từng cái: giữ, gộp, chuyển vào engine, hoặc bỏ kèm lý do. Danh sách này nằm trong pull request.
2. **Mốc so sánh:** agent mới làm các tác vụ với bản hiện tại. Ghi lại những gì sai. Chỗ nào không sai thì không viết thêm hướng dẫn.
3. **Viết lại** theo năm nguyên tắc trong spec.
4. **Review** bằng `writing-skills` và `skill-creator`, và một lần bởi agent không biết spec lẫn cuộc trao đổi.
5. **Chạy lại các tác vụ.** Với mỗi lỗi, chỉ ra nguyên tắc chung đáng lẽ phải bao được nó và sửa nguyên tắc đó. Nếu một skill sai cùng một tác vụ hai lần thì dừng và báo cáo, không thêm quy tắc.

| Skill | Tác vụ |
| --- | --- |
| `init` | Lần chạy đầu có tài liệu; không có tài liệu; tài liệu riêng tư ngoài repo; user trả lời hết ngay trong tin nhắn đầu; máy thiếu yêu cầu; hỏi "tới đâu rồi?" trong lúc chạy; chạy tiếp sau khi bị ngắt |
| `ask` | Chưa có KB; câu hỏi có trong KB; câu hỏi thuộc hai mảng; mâu thuẫn; chủ đề chưa có trong KB; repo đã đổi |
| `update` | Không có gì đổi; một file đã đổi; một tài liệu mới; user trả lời một mâu thuẫn; user nói câu trả lời bị sai |

Phần lớn tác vụ giả lập user và dùng KB chuẩn bị sẵn, nên không cần dựng KB.

## Ngân sách token

Đây là ước tính từ các lần thử trước: khoảng 300.000 token cho một mảng nhỏ.

| Dùng cho | Ước tính |
| --- | --- |
| Tác vụ thử skill, trước và sau, cả ba skill | 0,8 triệu |
| Phần 1: một lần dựng hai mảng nhỏ, kèm câu hỏi | 0,7 triệu |
| Phần 2: cập nhật trên cùng KB đó | 0,4 triệu |
| Phần 3: toàn bộ flow trên hai host | 1,8 triệu |
| **Tổng** | **khoảng 3,7 triệu** |

Duyệt kế hoạch này là duyệt các lần chạy trên. Một lần dựng bị lỗi được làm lại một lần; vượt quá mức đó phải hỏi lại chủ dự án. Không dựng repo lớn nào.

## Rủi ro

| Rủi ro | Cách xử lý |
| --- | --- |
| Việc đổi tên ở 1.1 che mất một thay đổi hành vi | Làm thành commit riêng, không kèm sửa đổi khác, và so với mốc ban đầu |
| Trường mới làm hỏng KB đang có | Các trường này là tùy chọn; test có dùng một KB dựng trước thay đổi |
| Không tránh được câu hỏi quyền trên một host | Ghi lại ở 3.4, nêu trong README, hiện `cần bạn` |
| Claude Code không cài được thư mục đã cố định commit như tài liệu mô tả | Cài thử với một bản nhỏ ngay đầu phần 3 |
| Skill không đạt mục tiêu số từ | Ưu tiên hành vi đúng; báo cáo con số thật |

## Cần chủ dự án

- Duyệt kế hoạch này, gồm cả ngân sách token.
- Từng commit, push và pull request, trừ khi chủ dự án cho phép chung cho cả một phần.
- Đồng ý phát hành ở bước 3.5.

## Checkpoint

- 2026-12-29: chủ dự án đã duyệt kế hoạch, ngân sách token và việc commit trên máy cho phần 1. Các bước 1.1 đến 1.8 đã xong trên nhánh local `feat/kb-user-flow`; chưa push gì. [Báo cáo](../reports/2026-12-29-kb-user-flow-part-1.vi.md) ghi bằng chứng, số token đã dùng và các giới hạn.
- Mốc ban đầu trên Windows với Python 3.14, trước mọi thay đổi: 871 test đã chạy, 176 bị bỏ qua vì chưa cấu hình compiler, Go, Poppler hoặc plugin đã lắp ráp, và một test thất bại trong cả bốn lần chạy. Test đó đạt từ bước 1.1.
- Lần chạy toàn bộ flow dùng nhiều hơn mức 0,7 triệu token. Không dựng lại lần thứ hai.
- Chủ dự án đã nghiệm thu phần 1, kể cả số token vượt mức, và duyệt một pull request cho phần 1, phần 2 và bước 3.2, commit trong lúc làm và review code trước khi tạo pull request.
- Các bước 2.1 đến 2.5 và 3.2 đã xong. [Báo cáo](../reports/2026-12-29-kb-user-flow-part-2.vi.md) ghi bằng chứng. Các lệnh thủ công của `curate` không còn, vì `find-changes` và `start-update` thay cho chúng.
- Chủ dự án đã đồng ý merge và phát hành. Bản 0.3.0 đã được phát hành và cài được từ GitHub trên cả hai host; [báo cáo](../reports/2026-12-29-kb-user-flow-part-2.vi.md#bản-phát-hành-030) liệt kê những gì đã kiểm tra. Hai phần của kế hoạch chưa làm: danh sách tham chiếu biên dịch của 3.1, và chạy trọn `init`, `ask`, `update` trên cả hai host của 3.4.
- Tiếp theo: chạy trọn luồng của bản đã phát hành trong Codex và Claude Code.
